#!/usr/bin/env python3
"""Tests for verdict_banner.py. Run: python3 ~/.claude/skills/_review-common/test_verdict_banner.py"""
import unittest

import verdict_banner as B  # noqa: E402  (sibling module)


def next_line(out):
    return next(l for l in out.splitlines() if l.startswith("Next: "))


class AuthorSourceNamesItsReviewer(unittest.TestCase):
    def test_with_and_without_the_slash_render_the_same_banner(self):
        for status in ("DECISIONS PENDING", "RESOLVED"):
            self.assertEqual(B.render(status, "1", 1, "plan-author", ""),
                             B.render(status, "1", 1, "/plan-author", ""))

    def test_decisions_pending_on_an_author_names_the_paired_reviewer(self):
        out = B.render("DECISIONS PENDING", "1", 1, "plan-author", "")
        self.assertEqual(next_line(out), "Next: make the calls above, then run /plan-review-v2")

    def test_rerun_still_names_the_author(self):
        out = B.render("DECISIONS PENDING", "1", 1, "plan-author", "", rerun=True)
        self.assertEqual(next_line(out), "Next: make the calls above, then re-invoke /plan-author")

    def test_a_reviewer_source_is_reinvoked_itself(self):
        out = B.render("RESOLVED", "3", 2, "plan-review-v2", "")
        self.assertEqual(next_line(out), "Next: re-invoke /plan-review-v2 to validate the resolutions")


class ParallelSourceNamesTheRunningRun(unittest.TestCase):
    def test_resolved_in_a_parallel_run_says_nothing_to_invoke(self):
        out = B.render("RESOLVED", "3", 1, "/review-pr-v2", "", parallel="parallel-review-pr")
        self.assertEqual(next_line(out),
                         "Next: nothing to invoke; the running /parallel-review-pr starts the next /review-pr-v2 run")

    def test_decisions_pending_in_a_parallel_run_names_the_running_run(self):
        out = B.render("DECISIONS PENDING", "2", 1, "/plan-review-v2", "", parallel="/parallel-plan-review")
        self.assertEqual(next_line(out),
                         "Next: make the calls above; the running /parallel-plan-review then starts the next /plan-review-v2 run")

    def test_single_review_is_unchanged(self):
        self.assertEqual(B.render("RESOLVED", "3", 1, "/review-pr-v2", ""),
                         B.render("RESOLVED", "3", 1, "/review-pr-v2", "", parallel=""))

    def test_parallel_is_ignored_on_reviewer_statuses(self):
        out = B.render("NEEDS USER INPUT", "1", 1, "/review-pr-v2", "", parallel="/parallel-review-pr")
        self.assertEqual(next_line(out),
                         "Next: resolve the blockers above (or /explain-blockers), then re-invoke /review-pr-v2")



def pr(status, at_bar, reason=None):
    return {"status": status, "at_bar": at_bar, "reason": reason}


class PrReviewApprovedReadsReadiness(unittest.TestCase):
    """An APPROVED /review-pr-v2 banner states merge readiness only from pr_ready.py, never from --next."""

    def test_a_hand_written_next_never_reaches_the_banner(self):
        out = B.render("APPROVED", "3", 0, "/review-pr-v2", "third consecutive APPROVED; merge on ask",
                       pr_state=pr("blocked", False, "a commit is newer than the first of the last two approvals, "
                                   "so it has had one review at most; run /review-pr-v2 again"))
        self.assertNotIn("merge on ask", out)
        self.assertEqual(next_line(out),
                         "Next: below the merge bar (a commit is newer than the first of the last two approvals, "
                         "so it has had one review at most); run /review-pr-v2 again from a fresh context")

    def test_at_the_bar_and_ready_says_merge_on_ask(self):
        out = B.render("APPROVED", "4", 0, "/review-pr-v2", "", pr_state=pr("ready", True))
        self.assertEqual(next_line(out), "Next: merge bar met; merge on ask with /merge-and-cleanup")

    def test_at_the_bar_but_ci_running_names_what_is_left(self):
        out = B.render("APPROVED", "4", 0, "/review-pr-v2", "", pr_state=pr("pending", True, "CI running"))
        self.assertEqual(next_line(out), "Next: review bar met, but CI running; then /merge-and-cleanup")

    def test_below_the_bar_in_a_parallel_run_names_the_running_run(self):
        out = B.render("APPROVED", "1", 0, "/review-pr-v2", "", parallel="/parallel-review-pr",
                       pr_state=pr("blocked", False, "1 consecutive APPROVED verdicts; the merge bar is 2; "
                                   "run /review-pr-v2 again"))
        self.assertEqual(next_line(out),
                         "Next: below the merge bar (1 consecutive APPROVED verdicts; the merge bar is 2); "
                         "the running /parallel-review-pr starts the next /review-pr-v2 run")

    def test_unknown_readiness_never_claims_a_merge(self):
        out = B.render("APPROVED", "2", 0, "/review-pr-v2", "merge on ask", pr_state=None)
        self.assertEqual(next_line(out), "Next: merge readiness unknown (pr_ready.py failed); run /merge-and-cleanup to check")

    def test_other_reviewers_keep_their_next(self):
        out = B.render("APPROVED", "2", 0, "/plan-review-v2", "plan-doc PR auto-opened")
        self.assertEqual(next_line(out), "Next: plan-doc PR auto-opened")

    def test_needs_user_input_is_unchanged(self):
        out = B.render("NEEDS USER INPUT", "2", 1, "/review-pr-v2", "", pr_state=pr("ready", True))
        self.assertEqual(next_line(out),
                         "Next: resolve the blockers above (or /explain-blockers), then re-invoke /review-pr-v2")


if __name__ == "__main__":
    unittest.main()
