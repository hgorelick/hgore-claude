import json
import os
import subprocess
import sys
import tempfile
import unittest

import board

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = {"title": "t", "owner": "orch", "stage": "ci"}


class Merge(unittest.TestCase):
    def test_merges_deletes_and_replaces(self):
        got = board.merge({"work": {"a": {"x": 1, "y": 2}, "b": {}}, "next": ["old"]},
                          {"work": {"a": {"x": 3}, "b": None}, "next": ["new"]})
        self.assertEqual(got, {"work": {"a": {"x": 3, "y": 2}}, "next": ["new"]})


class Problems(unittest.TestCase):
    def test_flags_bad_shapes(self):
        self.assertEqual(board.problems({"work": {"a": WORK}}), [])
        for bad in ({"wrok": {}}, {"work": []}, {"work": {"a": {"title": "t"}}}, {"next": {}},
                    {"decisions": {"d": {"question": "q", "state": "maybe"}}}):
            self.assertTrue(board.problems(bad), bad)

    def test_dashboard_fields(self):
        ok = {"lines": {"Chat": ["chat"]}, "work": {"a": {**WORK, "line": "Chat", "at": "in review", "hold": "waits for 9"}},
              "decisions": {"d": {"question": "q", "state": "waiting", "asked_at": "2026-12-17T10:00:00-05:00"}}}
        self.assertEqual(board.problems(ok), [])
        for bad in ({"work": {"a": {**WORK, "at": "flying"}}}, {"work": {"a": {**WORK, "line": "Nope"}}},
                    {"lines": []}, {"lines": {"Chat": "chat"}}, {"lines": {"Chat": [""]}},
                    {"decisions": {"d": {"question": "q", "state": "waiting", "asked_at": "noon"}}}):
            self.assertTrue(board.problems(bad), bad)

    def test_a_new_decision_is_stamped_once(self):
        b = board.stamped({"decisions": {"d": {"question": "q", "state": "waiting"}}})
        self.assertTrue(board.is_time(b["decisions"]["d"]["asked_at"]))
        self.assertEqual(board.stamped(b), b)


class Update(unittest.TestCase):
    def test_a_bad_change_leaves_the_file_alone(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "board.json")
            board.update(lambda b: {"work": {"a": WORK}}, p)
            with self.assertRaises(SystemExit):
                board.update(lambda b: {"work": {"a": {}}}, p)
            self.assertEqual(board.load(p)["work"], {"a": WORK})


class Show(unittest.TestCase):
    def test_long_log_is_cut_and_says_so(self):
        b = {"rules": ["keep me"], "log": [{"at": str(i), "text": "x" * 100} for i in range(200)]}
        out = board.show(b)
        self.assertLessEqual(len(out), board.SHOW_LIMIT)
        self.assertIn("keep me", out)
        self.assertIn("- 199 ", out)
        self.assertIn("older lines", out)

    def test_long_body_is_cut_and_says_so(self):
        out = board.show({"rules": ["x" * 20000]})
        self.assertLessEqual(len(out), board.SHOW_LIMIT)
        self.assertIn("CUT:", out)


class Identity(unittest.TestCase):
    O = {"name": "orch", "pid": 5, "proc_start": "A"}

    def test_same_process_after_a_clear_even_if_the_name_is_gone(self):
        self.assertTrue(board.is_orchestrator(self.O, {"pid": 5, "procStart": "A"}, {}))

    def test_a_reused_pid_or_another_session_is_not_it(self):
        self.assertFalse(board.is_orchestrator(self.O, {"pid": 5, "procStart": "B", "name": "mcc"}, {}))
        self.assertFalse(board.is_orchestrator(self.O, {}, {}))
        self.assertFalse(board.is_orchestrator({}, {}, {}))

    def test_a_new_process_with_the_name(self):
        self.assertTrue(board.is_orchestrator(self.O, {"pid": 9, "procStart": "C", "name": "orch"}, {}))


class HookEndToEnd(unittest.TestCase):
    def run_hook(self, d, name, cmd="hook", check=True):
        sessions = os.path.join(d, "sessions")
        os.makedirs(sessions, exist_ok=True)
        with open(os.path.join(sessions, f"{os.getpid()}.json"), "w") as f:
            json.dump({"pid": os.getpid(), "procStart": "A", "name": name}, f)
        env = {**os.environ, "ORCH_BOARD": os.path.join(d, "board.json"), "ORCH_SESSIONS": sessions}
        return subprocess.run([sys.executable, os.path.join(HERE, "board.py"), cmd], env=env, text=True,
                              capture_output=True, check=check,
                              input=json.dumps({"session_id": "new", "transcript_path": "/t/new.jsonl", "source": "clear"})).stdout

    def test_prints_only_for_the_orchestrator_and_keeps_the_old_transcript(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "board.json")
            board.update(lambda b: {"orchestrator": {"name": "orch", "pid": 1, "session_id": "old", "transcript": "/t/old.jsonl"},
                                    "rules": ["rule one"]}, p)
            stamp = "2026-01-01T00:00:00+00:00"
            board.update(lambda b: {**b, "updated_at": stamp}, p, touch=False)
            self.assertEqual(self.run_hook(d, "mcc"), "")
            self.assertEqual(board.load(p)["orchestrator"]["session_id"], "old")
            out = self.run_hook(d, "orch")
            self.assertIn("rule one", out)
            self.assertIn("/t/old.jsonl", out)
            self.assertEqual(board.load(p)["orchestrator"]["pid"], os.getpid())
            self.assertEqual(board.load(p)["updated_at"], stamp)

    def test_resume_takes_the_role_in_any_session_unless_a_live_one_has_it(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "board.json")
            board.update(lambda b: {"orchestrator": {"name": "orch", "pid": 1, "proc_start": "old"}, "rules": ["rule one"]}, p)
            self.assertIn("rule one", self.run_hook(d, "brand new", "resume"))
            self.assertEqual(board.load(p)["orchestrator"]["pid"], os.getpid())
            live = os.getppid()
            with open(os.path.join(d, "sessions", f"{live}.json"), "w") as f:
                json.dump({"pid": live, "procStart": "L", "name": "orch"}, f)
            board.update(lambda b: {**b, "orchestrator": {"name": "orch", "pid": live, "proc_start": "L"}}, p)
            self.assertEqual(self.run_hook(d, "brand new", "resume", check=False), "")
            self.assertEqual(board.load(p)["orchestrator"]["pid"], live)


if __name__ == "__main__":
    unittest.main()
