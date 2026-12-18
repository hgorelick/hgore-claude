import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

import board
import lane

BLOCK = """LANE: slug
VERDICT: {v}
ROUND: 2
PR: https://x/1
STATE: none
HEAD: abc
PUSHED: {p}
BLOCKERS:
{b}NOTES: {n}"""


def block(v="APPROVED", p="no", b="", n="-"):
    return BLOCK.format(v=v, p=p, b=b, n=n)


class Report(unittest.TestCase):
    def test_reads_the_last_block(self):
        got = lane.report("text\n" + block("REFUSED") + "\nmore\n" + block("NEEDS USER INPUT", b="- [A] one\n- [B] two\n", n="see it"))
        self.assertEqual((got["verdict"], got["blockers"], got["notes"], got["pushed"]), ("NEEDS USER INPUT", ["[A] one", "[B] two"], "see it", "no"))

    def test_no_block_is_never_a_verdict(self):
        for text in ("", None, "APPROVED", "I will end with LANE: soon", "LANE: x\nno verdict line"):
            self.assertIsNone(lane.report(text), text)


class AfterRound(unittest.TestCase):
    def test_every_exit(self):
        for text, bar, rounds, idle, want in ((block(p="yes"), False, 1, 0, "running"), (block(), True, 2, 1, "bar"),
                                              (block(), False, 2, 1, "running"), (block(), False, 3, 2, "failed"),
                                              (block(p="yes"), False, 10, 0, "blocked"), (block(), True, 10, 1, "bar"),
                                              (block("NEEDS USER INPUT", b="- x\n"), False, 1, 0, "blocked"), (block("REFUSED"), False, 1, 0, "failed")):
            self.assertEqual(lane.after_round(lane.report(text), bar, rounds, 10, idle)[0], want, (text, bar, rounds, idle))


class Prompt(unittest.TestCase):
    def test_the_skill_templates_still_fill_completely(self):
        got = lane.review_prompt({"pr": 7, "slug": "my-slug", "worktree": "/w/t", "main_root": "/w"}, "", ["an extra fact"])
        self.assertTrue(got.startswith("You are one lane of /parallel-review-pr for PRs, wave 7. Your chunk: my-slug."))
        for text in ("- none", "never here (_review-common/ci-gates.md)", "- an extra fact", "LANE: my-slug", "Never merge a PR."):
            self.assertIn(text, got)
        self.assertNotRegex(got, r"\{[a-z_]+\}|```")


class Env(unittest.TestCase):
    def test_this_sessions_identity_and_any_key_stay_out(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/c", "CLAUDE_PID": "1", "CLAUDECODE": "1", "ANTHROPIC_API_KEY": "k"}):
            env = lane.child_env()
        self.assertEqual(env["CLAUDE_CONFIG_DIR"], "/c")
        self.assertFalse({"CLAUDE_PID", "CLAUDECODE", "ANTHROPIC_API_KEY"} & set(env))


class Rounds(unittest.TestCase):
    """one_round against a stand-in for claude that speaks the same event stream."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = d.name
        patch = mock.patch.object(lane, "LANES", os.path.join(self.d, "lanes"))
        patch.start()
        self.addCleanup(patch.stop)
        self.lane = lane.save("a", id="a", worktree=self.d, main_root=self.d, kind="review", state="running")

    def fake(self, body):
        path = os.path.join(self.d, "claude")
        with open(path, "w") as f:
            f.write(f"#!{sys.executable}\nimport json, sys, time\n"
                    "def say(text, **more): print(json.dumps({'type': 'result', 'result': text, **more}), flush=True)\n"
                    f"BLOCK = {block()!r}\n" + body)
        os.chmod(path, stat.S_IRWXU)
        return (path,)

    def test_a_turn_that_only_waits_does_not_end_the_round(self):
        cmd = self.fake("first = json.loads(sys.stdin.readline())\nsay('waiting on CI')\ntime.sleep(0.3)\n"
                        "say(first['message']['content'] + '\\n' + BLOCK)\nsys.stdin.read()\n")
        got, text, error = lane.one_round(self.lane, 1, "hello", command=cmd)
        self.assertEqual((got["verdict"], error, text.startswith("hello")), ("APPROVED", None, True))

    def test_an_error_and_an_early_exit_are_failures(self):
        got, _, error = lane.one_round(self.lane, 1, "x", command=self.fake("sys.stdin.readline()\nsay('usage limit', is_error=True)\n"))
        self.assertEqual((got, error), (None, "usage limit"))
        got, _, error = lane.one_round(self.lane, 1, "x", command=self.fake("sys.stdin.readline()\nsys.exit(3)\n"))
        self.assertIsNone(got)
        self.assertIn("exit 3", error)

    def test_a_quiet_round_is_asked_once_then_stopped(self):
        cmd = self.fake("sys.stdin.readline()\nsys.stdin.readline()\nsay(BLOCK)\nsys.stdin.read()\n")
        self.assertEqual(lane.one_round(self.lane, 1, "x", quiet=0.6, command=cmd)[0]["verdict"], "APPROVED")
        got, _, error = lane.one_round(self.lane, 1, "x", quiet=0.6, command=self.fake("time.sleep(60)\n"))
        self.assertEqual((got, error), (None, "went quiet and was stopped"))

    def test_review_rounds_run_until_the_bar(self):
        lane.save("a", pr=1, slug="s", round=0, limit=10)
        texts = iter([block(p="yes", n="look at x"), block(), block()])
        prompts = []

        def round_(l, n, prompt):
            prompts.append(prompt)
            text = next(texts)
            return lane.report(text), text, None
        with mock.patch.object(lane, "one_round", round_), mock.patch.object(lane, "at_bar", side_effect=[False, True]):
            lane.drive("a")
        got = lane.load("a")
        self.assertEqual((got["state"], got["round"], len(prompts)), ("bar", 2, 2))
        self.assertNotIn("look at x", prompts[0])
        self.assertIn("look at x", prompts[1])

    def test_a_dead_driver_is_failed_and_wait_tells_once(self):
        lane.save("a", pid=os.getpid(), proc_start="some other time", started_at="1")
        self.assertEqual(lane.every()[0]["state"], "failed")
        with mock.patch.object(board, "BOARD", os.path.join(self.d, "board.json")), mock.patch("builtins.print") as out:
            lane.wait()
            lane.wait()
        self.assertIn("a | failed", out.call_args_list[0][0][0])
        self.assertEqual(out.call_args_list[1][0][0], "no lanes are running")


if __name__ == "__main__":
    unittest.main()
