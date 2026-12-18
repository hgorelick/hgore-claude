#!/usr/bin/env python3
"""Tests for ci_gates.py. Run: python3 test_ci_gates.py"""
import unittest

import ci_gates

SHA = "a" * 40


def run(status="completed", event="pull_request", rid=1, conclusion="success", prs=(1,), name="CI"):
    return {"id": rid, "name": name, "event": event, "status": status, "conclusion": conclusion,
            "pull_requests": [{"number": n} for n in prs]}


def job(name, conclusion):
    return {"name": name, "conclusion": conclusion, "log": "gh run view"}


class Harness:
    """Feeds each poll the next scripted read; the last one repeats. `jobs` is one list for every
    run, or a dict of run id to list."""

    def __init__(self, runs, jobs=(), head=SHA, mergeable="MERGEABLE", state="OPEN"):
        self.runs, self.jobs, self.head, self.state = list(runs), jobs, head, state
        self.mergeable = [mergeable] if isinstance(mergeable, str) else list(mergeable)
        self.now = 0

    @staticmethod
    def step(items):
        return items.pop(0) if len(items) > 1 else items[0]

    def read_pr(self, _pr):
        return {"number": 1, "headRefOid": self.head, "state": self.state, "mergeable": self.step(self.mergeable)}

    def read_runs(self, _sha):
        item = self.step(self.runs)
        if isinstance(item, Exception):
            raise item
        return item

    def read_jobs(self, rid):
        return list(self.jobs.get(rid, [])) if isinstance(self.jobs, dict) else list(self.jobs)

    def sleep(self, s):
        self.now += s

    def wait(self, sha=SHA, timeout=600, appear=90):
        return ci_gates.wait("1", sha, self.read_pr, self.read_runs, self.read_jobs, timeout, appear,
                             clock=lambda: self.now, sleep=self.sleep)


class CiGates(unittest.TestCase):
    def test_green_when_every_job_passed_or_was_skipped(self):
        h = Harness([[run()]], [job("test", "success"), job("e2e", "skipped")])
        self.assertEqual(h.wait()["status"], "green")

    def test_red_names_each_job_that_did_not_pass(self):
        h = Harness([[run(conclusion="failure")]], [job("a", "failure"), job("b", "cancelled"), job("c", "success")])
        out = h.wait()
        self.assertEqual(out["status"], "red")
        self.assertEqual([j["name"] for j in out["failed"]], ["a", "b"])

    def test_a_run_that_failed_without_a_failed_job_is_red(self):
        for conclusion in ("startup_failure", "action_required", "failure", "cancelled", "stale", None):
            with self.subTest(conclusion=conclusion):
                h = Harness([[run(), run(rid=2, name="gates", conclusion=conclusion)]], {1: [job("a", "success")]})
                out = h.wait()
                self.assertEqual(out["status"], "red")
                self.assertEqual([(j["workflow"], j["conclusion"]) for j in out["failed"]], [("gates", conclusion)])

    def test_a_passed_run_with_no_jobs_is_red_but_a_skipped_one_is_not(self):
        h = Harness([[run(), run(rid=2, name="gates")]], {1: [job("a", "success")]})
        self.assertEqual(h.wait()["status"], "red")
        h = Harness([[run(), run(rid=2, conclusion="skipped")]], {1: [job("a", "success")]})
        self.assertEqual(h.wait()["status"], "green")

    def test_waits_for_a_run_still_in_progress(self):
        h = Harness([[run("in_progress")], [run("in_progress")], [run()]], [job("a", "success")])
        self.assertEqual(h.wait()["status"], "green")
        self.assertGreaterEqual(h.now, 3 * ci_gates.POLL_SECONDS)

    def test_a_workflow_that_registers_late_is_waited_for(self):
        h = Harness([[run()], [run(), run("queued", rid=2)], [run(), run(rid=2)]], [job("a", "success")])
        self.assertEqual(len(h.wait()["jobs"]), 2)

    def test_all_skipped_is_not_green(self):
        h = Harness([[run(conclusion="skipped")]], [job("e2e", "skipped")])
        self.assertEqual(h.wait()["status"], "no_ci")

    def test_no_run_at_all_is_no_ci(self):
        self.assertEqual(Harness([[]]).wait()["status"], "no_ci")

    def test_a_push_run_does_not_count(self):
        self.assertEqual(Harness([[run(event="push")]], [job("a", "success")]).wait()["status"], "no_ci")

    def test_another_prs_run_on_the_same_commit_does_not_count(self):
        for prs in ((2,), ()):
            with self.subTest(prs=prs):
                h = Harness([[run(prs=prs)]], [job("a", "success")])
                self.assertEqual(h.wait()["status"], "no_ci")

    def test_conflict_is_reported_without_waiting(self):
        for runs in ([], [run()]):
            with self.subTest(runs=len(runs)):
                h = Harness([runs], [job("a", "success")], mergeable="CONFLICTING")
                self.assertEqual(h.wait()["status"], "conflict")
                self.assertEqual(h.now, 0)

    def test_green_waits_until_github_knows_the_pr_merges(self):
        h = Harness([[run()]], [job("a", "success")], mergeable=["UNKNOWN", "UNKNOWN", "UNKNOWN", "CONFLICTING"])
        self.assertEqual(h.wait()["status"], "conflict")
        h = Harness([[run()]], [job("a", "success")], mergeable="UNKNOWN")
        self.assertEqual(h.wait(timeout=120)["status"], "timeout")

    def test_a_closed_pr_is_an_error(self):
        self.assertEqual(Harness([[run()]], [job("a", "success")], state="MERGED").wait()["status"], "error")

    def test_a_different_head_is_drift(self):
        self.assertEqual(Harness([[run()]], head="b" * 40).wait()["status"], "drift")

    def test_short_sha_matches_its_head(self):
        out = Harness([[run()]], [job("a", "success")]).wait(sha=SHA[:9])
        self.assertEqual((out["status"], out["sha"]), ("green", SHA))

    def test_timeout_is_never_green(self):
        self.assertEqual(Harness([[run("in_progress")]]).wait(timeout=90)["status"], "timeout")

    def test_one_gh_failure_is_retried_and_many_are_an_error(self):
        err = ci_gates.GhError("boom")
        self.assertEqual(Harness([err, [run()]], [job("a", "success")]).wait()["status"], "green")
        self.assertEqual(Harness([err]).wait()["status"], "error")


class Pages(unittest.TestCase):
    def test_every_page_is_joined(self):
        pages = [{"total_count": 3, "jobs": [{"id": 1}, {"id": 2}]}, {"total_count": 3, "jobs": [{"id": 3}]}]
        self.assertEqual([x["id"] for x in ci_gates.join_pages(pages, "jobs")], [1, 2, 3])

    def test_a_short_or_shifted_list_is_an_error(self):
        short = [{"total_count": 3, "jobs": [{"id": 1}, {"id": 2}]}]
        repeated = [{"total_count": 2, "jobs": [{"id": 1}]}, {"total_count": 2, "jobs": [{"id": 1}]}]
        for pages in (short, repeated, []):
            with self.subTest(pages=pages), self.assertRaises(ci_gates.GhError):
                ci_gates.join_pages(pages, "jobs")


if __name__ == "__main__":
    unittest.main()
