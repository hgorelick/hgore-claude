import json
import os
import tempfile
import unittest

import progress


def at(minute):
    return f"2026-01-01T10:{minute:02d}:00.000Z"


def says(minute, text, parent=None):
    return {"type": "assistant", "timestamp": at(minute), "parent_tool_use_id": parent, "message": {"content": [{"type": "text", "text": text}]}}


def agent(minute, name, key):
    return {"type": "assistant", "timestamp": at(minute), "parent_tool_use_id": None,
            "message": {"content": [{"type": "tool_use", "name": "Agent", "id": key, "input": {"description": name}}]}}


def ended(key, minute=0):
    return {"type": "system", "subtype": "task_notification", "tool_use_id": key, "status": "completed", "written_at": at(minute)}


def pushed(minute):
    return {"type": "system", "subtype": "code_change_published", "action": "pushed", "written_at": at(minute)}


class Files(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, "round-1.jsonl")
        self.reader = progress.Reader()

    def add(self, *events, end="\n"):
        with open(self.path, "a", encoding="utf8") as f:
            f.write("\n".join(json.dumps(e) for e in events) + end)


class Round(Files):
    def step(self, *events):
        self.add(*events)
        return self.reader.round(self.path)["step"]

    def test_the_step_follows_the_round(self):
        self.assertEqual(self.step(says(0, "Reading")), 0)
        self.assertEqual(self.step(agent(1, "Testing persona", "a")), 1)
        self.assertEqual(self.step(ended("a"), agent(2, "Structural sweep: guards", "b")), 2)
        self.assertEqual(self.step(ended("b")), 3)
        self.assertEqual(self.step(agent(3, "Class sweep: waits", "c")), 2)
        self.assertEqual(self.step(agent(4, "Re-pass: hook", "d")), 3)
        self.assertEqual(self.step(pushed(5)), 4)
        got = self.reader.round(self.path)
        self.assertEqual((got["pushed"], got["since"]), (True, progress.stamp(at(5))))

    def test_a_merge_of_main_before_the_reviewers_start_is_not_the_last_step(self):
        self.assertEqual(self.step(pushed(1), agent(2, "Testing persona", "a")), 1)
        self.assertTrue(self.reader.round(self.path)["pushed"])

    def test_counts_the_helpers_of_the_current_step_only(self):
        self.add(agent(1, "Testing persona", "a"), ended("a"), agent(2, "Class sweep: x", "b"), agent(2, "Class sweep: y", "c"), ended("b"))
        self.assertEqual(self.reader.round(self.path)["helpers"], {"done": 1, "total": 2})

    def test_keeps_the_lanes_own_words_and_not_its_helpers(self):
        self.add(says(1, "**Both** fixes in `a.ts`"), says(2, "helper talk", parent="x"), says(3, "Approved.\n\nLANE: a\nVERDICT: APPROVED"), says(4, "LANE: a"))
        self.assertEqual([w["text"] for w in self.reader.round(self.path)["words"]], ["Approved.", "Both fixes in a.ts"])

    def test_a_half_written_line_waits_for_its_end(self):
        self.add(says(1, "one"))
        line = json.dumps(says(2, "two"))
        with open(self.path, "a", encoding="utf8") as f:
            f.write(line[:20])
        self.assertEqual(len(self.reader.round(self.path)["words"]), 1)
        with open(self.path, "a", encoding="utf8") as f:
            f.write(line[20:] + "\n")
        self.assertEqual(len(self.reader.round(self.path)["words"]), 2)

    def test_a_file_started_over_is_read_afresh(self):
        self.add(says(1, "one"), says(2, "two"))
        self.reader.round(self.path)
        os.remove(self.path)
        self.add(says(3, "new"))
        self.assertEqual([w["text"] for w in self.reader.round(self.path)["words"]], ["new"])

    def test_no_file_is_no_progress(self):
        self.assertIsNone(self.reader.round(self.path))


class Transcript(Files):
    def test_last_words_come_from_the_end_of_a_long_file(self):
        self.add(says(1, "old"), {"type": "user", "pad": "x" * progress.TAIL}, says(2, "new"), {**says(3, "side"), "isSidechain": True})
        self.assertEqual([w["text"] for w in self.reader.transcript(self.path)["words"]], ["new"])

    def test_a_question_waits_until_the_director_types(self):
        def open_question():
            got = self.reader.transcript(self.path)["asks"]
            return got and got["question"]
        self.add(says(1, "Two runs left.\n\n**Should I drop the rule?**"))
        self.assertEqual(open_question(), "Should I drop the rule?")
        self.add(says(2, "Is it done? Yes."), {"type": "user", "origin": {"kind": "peer"}, "message": {"content": "hi"}})
        self.assertEqual(open_question(), "Should I drop the rule?")
        self.add({"type": "user", "origin": {"kind": "human"}, "message": {"content": "yes"}})
        self.assertIsNone(open_question())


class Tidy(unittest.TestCase):
    def test_tidy(self):
        self.assertEqual(progress.tidy("See [the PR](https://x.y/z) and\n\n- **this** `one`"), "See the PR and - this one")
        self.assertEqual(progress.tidy("word " * 200)[-5:], "word…")
        self.assertLessEqual(len(progress.tidy("word " * 200)), progress.LONGEST + 1)


if __name__ == "__main__":
    unittest.main()
