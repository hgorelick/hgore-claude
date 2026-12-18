#!/usr/bin/env python3
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pr_ready as P  # noqa: E402  (sibling module)

HEAD = "a" * 40
OLD = "b" * 40


def verdict(word, head=HEAD, at="2026-12-08T10:00:00Z", where="reviews", assoc="OWNER"):
    body = f"## Tribunal v2 — Verdict: {word}\n\n**Invocation:** 1\n**HEAD reviewed:** {head}\n"
    key = "submittedAt" if where == "reviews" else "createdAt"
    return where, {"body": body, key: at, "authorAssociation": assoc}


def view(branch="issue275-fix", files=("backend/src/a.ts",), verdicts=(), state="OPEN",
         base="main", mergeable="MERGEABLE", draft=False, authored=("2026-12-08T08:00:00Z",), body=""):
    v = {"number": 5, "state": state, "headRefName": branch, "headRefOid": HEAD, "baseRefName": base,
         "mergeable": mergeable, "isDraft": draft, "url": "u/5", "body": body,
         "files": [{"path": f} for f in files], "reviews": [], "comments": [],
         "commits": [{"authoredDate": d} for d in authored]}
    for where, item in verdicts:
        v[where].append(item)
    return v


TWO_APPROVED = (verdict("APPROVED", at="2026-12-08T10:00:00Z"), verdict("APPROVED", at="2026-12-08T11:00:00Z"))


class Assess(unittest.TestCase):
    def test_two_consecutive_approvals_at_head_are_ready(self):
        r = P.assess(view(verdicts=TWO_APPROVED), ["pass"], equivalent=set())
        self.assertEqual((r["status"], r["kind"]), ("ready", "impl"))

    def test_an_approval_after_needs_input_is_only_a_streak_of_one(self):
        vs = (verdict("APPROVED", at="2026-12-08T09:00:00Z"),
              verdict("NEEDS USER INPUT", at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", at="2026-12-08T11:00:00Z"))
        r = P.assess(view(verdicts=vs), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "blocked")
        self.assertIn("1 consecutive", r["reason"])

    def test_a_fix_round_can_be_the_first_approval(self):
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=HEAD, at="2026-12-08T11:00:00Z"))
        v = view(verdicts=vs, authored=("2026-12-08T08:00:00Z", "2026-12-08T09:55:00Z"))
        r = P.assess(v, ["pass"], equivalent=set())
        self.assertEqual((r["status"], r["at_bar"]), ("ready", True))

    def test_a_commit_after_the_first_approval_has_had_one_review_at_most(self):
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=HEAD, at="2026-12-08T11:00:00Z"))
        v = view(verdicts=vs, authored=("2026-12-08T08:00:00Z", "2026-12-08T10:30:00Z"))
        r = P.assess(v, ["pass"], equivalent=set())
        self.assertEqual((r["status"], r["at_bar"]), ("blocked", False))
        self.assertIn("one review", r["reason"])

    def test_the_short_verdict_header_parses(self):
        body = f"## Tribunal v2 — APPROVED (with fixes)\n\n**HEAD reviewed:** {HEAD}\n"
        v = view(verdicts=(("reviews", {"body": body, "submittedAt": "2026-12-08T10:00:00Z",
                                        "authorAssociation": "OWNER"}),
                           verdict("APPROVED", at="2026-12-08T11:00:00Z")))
        self.assertEqual(P.assess(v, ["pass"], equivalent=set())["status"], "ready")

    def test_verdicts_posted_as_comments_count_and_sort_by_time(self):
        vs = (verdict("APPROVED", at="2026-12-08T11:00:00Z", where="comments"),
              verdict("NEEDS USER INPUT", at="2026-12-08T09:00:00Z"),
              verdict("APPROVED", at="2026-12-08T10:00:00Z"))
        r = P.assess(view(verdicts=vs), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "ready")

    def test_code_that_differs_from_the_last_reviewed_head_blocks(self):
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=OLD, at="2026-12-08T11:00:00Z"))
        r = P.assess(view(verdicts=vs), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "blocked")
        self.assertEqual(r["reviewed_head"], OLD)
        self.assertIn("differs", r["reason"])

    def test_a_rebase_that_kept_the_reviewed_code_is_still_ready(self):
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=OLD, at="2026-12-08T11:00:00Z"))
        r = P.assess(view(verdicts=vs), ["pass"], equivalent={OLD})
        self.assertEqual(r["status"], "ready")

    def test_a_main_sync_merge_after_two_approvals_keeps_the_pr_ready(self):
        merge = "c" * 40
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=OLD, at="2026-12-08T11:00:00Z"))
        v = view(verdicts=vs, authored=("2026-12-08T08:00:00Z", "2026-12-08T12:00:00Z"))
        v["commits"][-1]["oid"] = merge
        r = P.assess(v, ["pass"], equivalent=set(), sync={"merges": {merge}, "base": OLD})
        self.assertEqual((r["status"], r["at_bar"]), ("ready", True))

    def test_a_plain_commit_beside_a_sync_merge_still_needs_a_review(self):
        merge = "c" * 40
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=OLD, at="2026-12-08T11:00:00Z"))
        v = view(verdicts=vs, authored=("2026-12-08T10:30:00Z", "2026-12-08T12:00:00Z"))
        v["commits"][0]["oid"], v["commits"][1]["oid"] = "d" * 40, merge
        r = P.assess(v, ["pass"], equivalent=set(), sync={"merges": {merge}, "base": OLD})
        self.assertEqual(r["status"], "blocked")
        self.assertIn("one review", r["reason"])

    def test_a_log_only_commit_after_two_approvals_keeps_the_pr_ready(self):
        log = "f" * 40
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=OLD, at="2026-12-08T11:00:00Z"))
        v = view(verdicts=vs, authored=("2026-12-08T08:00:00Z", "2026-12-08T12:00:00Z"))
        v["commits"][-1]["oid"] = log
        r = P.assess(v, ["pass"], equivalent={OLD}, sync={"merges": set(), "base": None, "logs": {log}})
        self.assertEqual((r["status"], r["at_bar"]), ("ready", True))

    def test_a_code_commit_beside_a_log_only_commit_still_needs_a_review(self):
        log = "f" * 40
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=OLD, at="2026-12-08T11:00:00Z"))
        v = view(verdicts=vs, authored=("2026-12-08T10:30:00Z", "2026-12-08T12:00:00Z"))
        v["commits"][0]["oid"], v["commits"][1]["oid"] = "d" * 40, log
        r = P.assess(v, ["pass"], equivalent={OLD}, sync={"merges": set(), "base": None, "logs": {log}})
        self.assertEqual(r["status"], "blocked")
        self.assertIn("one review", r["reason"])

    def test_a_sync_merge_onto_unreviewed_code_still_needs_a_review(self):
        merge = "c" * 40
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=OLD, at="2026-12-08T11:00:00Z"))
        v = view(verdicts=vs, authored=("2026-12-08T12:00:00Z",))
        v["commits"][0]["oid"] = merge
        r = P.assess(v, ["pass"], equivalent=set(), sync={"merges": {merge}, "base": "e" * 40})
        self.assertEqual(r["status"], "blocked")
        self.assertIn("differs", r["reason"])

    def test_a_verdict_from_someone_without_write_access_is_ignored(self):
        vs = (verdict("APPROVED", at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", at="2026-12-08T11:00:00Z", where="comments", assoc="CONTRIBUTOR"))
        r = P.assess(view(verdicts=vs), ["pass"], equivalent=set())
        self.assertEqual((r["status"], r["streak"]), ("blocked", 1))

    def test_a_docs_only_plan_pr_needs_no_tribunal_verdicts(self):
        r = P.assess(view(branch="issue713-type-plan", files=("fixes/issue713-type.md",)), [], equivalent=set())
        self.assertEqual((r["status"], r["kind"]), ("ready", "plan"))

    def test_an_ep_viz_page_counts_as_docs(self):
        files = ("features/f/implementation/07-x.md", "features/g/engineering-plan.html")
        r = P.assess(view(branch="x-plan", files=files), [], equivalent=set())
        self.assertEqual((r["status"], r["kind"]), ("ready", "plan"))

    def test_the_planning_lint_config_counts_as_docs(self):
        files = ("features/f/implementation/09-x.md", "features/lint-config.json")
        r = P.assess(view(branch="x-plan", files=files), [], equivalent=set())
        self.assertEqual((r["status"], r["kind"]), ("ready", "plan"))

    def test_other_json_is_held_to_the_code_bar(self):
        r = P.assess(view(branch="x-plan", files=("fixes/x.md", "features/f/lint-config.json")), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "blocked")

    def test_other_html_is_held_to_the_code_bar(self):
        r = P.assess(view(branch="x-plan", files=("fixes/x.md", "mobile/web/index.html")), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "blocked")

    def test_a_plan_branch_that_touches_code_is_held_to_the_code_bar(self):
        r = P.assess(view(branch="x-plan", files=("fixes/x.md", "backend/a.ts")), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "blocked")

    def test_failing_ci_blocks(self):
        r = P.assess(view(verdicts=TWO_APPROVED), ["pass", "fail"], equivalent=set())
        self.assertEqual(r["status"], "blocked")
        self.assertIn("CI", r["reason"])

    def test_running_ci_is_pending(self):
        r = P.assess(view(verdicts=TWO_APPROVED), ["pass", "pending"], equivalent=set())
        self.assertEqual(r["status"], "pending")

    def test_a_skipped_check_does_not_block(self):
        r = P.assess(view(verdicts=TWO_APPROVED), ["pass", "skipping"], equivalent=set())
        self.assertEqual(r["status"], "ready")

    def test_a_conflict_is_reported_as_such(self):
        r = P.assess(view(verdicts=TWO_APPROVED, mergeable="CONFLICTING"), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "conflict")

    def test_code_whose_green_ci_predates_current_main_is_behind(self):
        r = P.assess(view(verdicts=TWO_APPROVED), ["pass"], equivalent=set(), behind=True)
        self.assertEqual(r["status"], "behind")
        self.assertTrue(r["at_bar"])

    def test_a_docs_only_pr_behind_main_is_still_ready(self):
        r = P.assess(view(branch="x-plan", files=("fixes/x.md",)), ["pass"], equivalent=set(), behind=True)
        self.assertEqual(r["status"], "ready")

    def test_failing_ci_outranks_behind(self):
        r = P.assess(view(verdicts=TWO_APPROVED), ["fail"], equivalent=set(), behind=True)
        self.assertEqual(r["status"], "blocked")

    def test_a_stacked_pr_is_blocked(self):
        r = P.assess(view(verdicts=TWO_APPROVED, base="other-branch"), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "blocked")
        self.assertIn("other-branch", r["reason"])

    def test_a_draft_is_blocked(self):
        r = P.assess(view(verdicts=TWO_APPROVED, draft=True), ["pass"], equivalent=set())
        self.assertEqual(r["status"], "blocked")

    def test_merged_and_closed_states(self):
        self.assertEqual(P.assess(view(state="MERGED"), [], equivalent=set())["status"], "merged")
        self.assertEqual(P.assess(view(state="CLOSED"), [], equivalent=set())["status"], "closed")


class FeatureRef(unittest.TestCase):
    def ref(self, **kw):
        return P.assess(view(**kw), [], equivalent=set())["feature_ref"]

    def test_a_tracked_chunk_plan_in_the_body_names_feature_track_and_chunk(self):
        body = "Chunk `title-tag-input` (`features/team-chat/plans/chat-core/implementation/40-title-tag-input.md`)."
        self.assertEqual(self.ref(body=body), "team-chat/chat-core/title-tag-input")

    def test_a_flat_chunk_plan_names_feature_and_chunk(self):
        self.assertEqual(self.ref(branch="x-plan", files=("features/onboarding/implementation/07-invite-landing.md",)),
                         "onboarding/invite-landing")

    def test_a_fix_plan_is_its_fixes_path(self):
        self.assertEqual(self.ref(branch="issue713-type-plan", files=("fixes/issue713-type.md",)),
                         "fixes/issue713-type.md")

    def test_the_body_breaks_a_tie_between_several_changed_plans(self):
        files = ("features/f/implementation/03-a.md", "features/f/implementation/09-b.md")
        self.assertEqual(self.ref(files=files, body="Implements features/f/implementation/09-b.md"), "f/b")

    def test_the_chunk_the_body_names_first_wins_over_another_plan_the_diff_edits(self):
        body = ("Chunk `login-deleted-parity` of user-visibility "
                "(`features/user-visibility/implementation/05-login-deleted-parity.md`). "
                "Also corrects fixes/issue161-account-deletion.md.")
        files = ("backend/src/a.ts", "fixes/issue161-account-deletion.md")
        self.assertEqual(self.ref(files=files, body=body), "user-visibility/login-deleted-parity")

    def test_a_pr_touching_one_feature_but_no_plan_names_the_feature(self):
        files = ("features/README.md", "features/signed-out-redirect/residuals.md")
        self.assertEqual(self.ref(files=files), "signed-out-redirect")

    def test_logs_across_two_features_name_no_ref(self):
        files = ("features/f/decisions.md", "features/g/plans/t/residuals.md", "fixes/README.md")
        self.assertIsNone(self.ref(files=files))

    def test_a_pr_with_no_plan_has_no_ref(self):
        self.assertIsNone(self.ref())


class SyncMerges(unittest.TestCase):
    """Real git: which trailing merges of main count as conflict fixes only."""

    def setUp(self):
        import subprocess
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.sp = subprocess

        def git(*args):
            return subprocess.run(["git", *args], cwd=self.dir, check=True,
                                  capture_output=True, text=True).stdout.strip()
        self.git = git
        git("init", "-q", "-b", "main")
        git("config", "user.email", "t@example.com")
        git("config", "user.name", "t")
        self.write("decisions.md", "# Log\n\n## base\n")
        self.write("app.ts", "export const a = 1;\n")
        git("add", ".")
        git("commit", "-qm", "base")
        git("checkout", "-qb", "feature")

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def commit(self, name, text, msg):
        self.write(name, text)
        self.git("add", name)
        self.git("commit", "-qm", msg)
        return self.git("rev-parse", "HEAD")

    def merge_main(self, resolve):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        r = self.sp.run(["git", "merge", "-q", "--no-edit", "origin/main"], cwd=self.dir, capture_output=True)
        if r.returncode != 0:
            resolve()
            self.git("add", ".")
            self.git("commit", "-q", "--no-edit")
        return self.git("rev-parse", "HEAD")

    def test_a_merge_whose_only_fix_is_the_decision_log_counts(self):
        reviewed = self.commit("decisions.md", "# Log\n\n## base\n\n## branch\n", "branch entry")
        self.git("checkout", "-q", "main")
        self.commit("decisions.md", "# Log\n\n## base\n\n## main\n", "main entry")
        self.git("checkout", "-q", "feature")
        merge = self.merge_main(lambda: self.write("decisions.md", "# Log\n\n## base\n\n## main\n\n## branch\n"))
        self.assertEqual(P.sync_merges(self.dir, merge), ({merge}, reviewed))

    def test_a_clean_merge_of_main_counts(self):
        reviewed = self.commit("app.ts", "export const a = 2;\n", "branch code")
        self.git("checkout", "-q", "main")
        self.commit("other.ts", "export const b = 1;\n", "main code")
        self.git("checkout", "-q", "feature")
        merge = self.merge_main(lambda: None)
        self.assertEqual(P.sync_merges(self.dir, merge), ({merge}, reviewed))

    def test_a_merge_that_hand_fixes_code_does_not_count(self):
        self.commit("app.ts", "export const a = 2;\n", "branch code")
        self.git("checkout", "-q", "main")
        self.commit("app.ts", "export const a = 3;\n", "main code")
        self.git("checkout", "-q", "feature")
        merge = self.merge_main(lambda: self.write("app.ts", "export const a = 4;\n"))
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_a_merge_with_an_extra_code_edit_does_not_count(self):
        self.commit("decisions.md", "# Log\n\n## base\n\n## branch\n", "branch entry")
        self.git("checkout", "-q", "main")
        self.commit("decisions.md", "# Log\n\n## base\n\n## main\n", "main entry")
        self.git("checkout", "-q", "feature")

        def resolve():
            self.write("decisions.md", "# Log\n\n## base\n\n## main\n\n## branch\n")
            self.write("app.ts", "export const a = 9;\n")
        merge = self.merge_main(resolve)
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_a_merge_that_moves_code_into_a_log_does_not_count(self):
        self.commit("decisions.md", "# Log\n\n## base\n\n## branch\n", "branch entry")
        self.git("checkout", "-q", "main")
        self.commit("decisions.md", "# Log\n\n## base\n\n## main\n", "main entry")
        self.git("checkout", "-q", "feature")

        def resolve():
            self.write("decisions.md", "# Log\n\n## base\n\n## main\n\n## branch\n")
            os.makedirs(os.path.join(self.dir, "docs"), exist_ok=True)
            self.git("mv", "app.ts", "docs/decisions.md")
        merge = self.merge_main(resolve)
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_a_merge_that_deletes_a_log_does_not_count(self):
        self.commit("residuals.md", "# Residuals\n", "branch residuals")
        self.commit("decisions.md", "# Log\n\n## base\n\n## branch\n", "branch entry")
        self.git("checkout", "-q", "main")
        self.commit("decisions.md", "# Log\n\n## base\n\n## main\n", "main entry")
        self.git("checkout", "-q", "feature")

        def resolve():
            self.write("decisions.md", "# Log\n\n## base\n\n## main\n\n## branch\n")
            self.git("rm", "-q", "residuals.md")
        merge = self.merge_main(resolve)
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_a_merge_whose_only_fix_is_a_plan_doc_counts(self):
        plan = "| row a | base |\n| row b | base |\n"
        self.commit("plan.md", plan, "plan")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "feature")
        self.git("checkout", "-q", "feature")
        reviewed = self.commit("plan.md", "| row a | branch |\n| row b | base |\n", "branch row")
        self.git("checkout", "-q", "main")
        self.commit("plan.md", "| row a | base |\n| row b | main |\n", "main row")
        self.git("checkout", "-q", "feature")
        merge = self.merge_main(lambda: self.write("plan.md", "| row a | branch |\n| row b | main |\n"))
        self.assertEqual(P.sync_merges(self.dir, merge), ({merge}, reviewed))

    def test_a_merge_that_fixes_a_doc_and_code_does_not_count(self):
        self.commit("plan.md", "| row a | base |\n| row b | base |\n", "plan")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "feature")
        self.git("checkout", "-q", "feature")
        self.commit("plan.md", "| row a | branch |\n| row b | base |\n", "branch row")
        self.git("checkout", "-q", "main")
        self.commit("plan.md", "| row a | base |\n| row b | main |\n", "main row")
        self.git("checkout", "-q", "feature")

        def resolve():
            self.write("plan.md", "| row a | branch |\n| row b | main |\n")
            self.write("app.ts", "export const a = 9;\n")
        merge = self.merge_main(resolve)
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_a_branch_without_mains_tip_is_behind(self):
        head = self.commit("app.ts", "export const a = 2;\n", "branch")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.assertFalse(P.behind_main(self.dir, head))
        self.git("checkout", "-q", "main")
        self.commit("other.ts", "export const b = 1;\n", "main moves")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.assertTrue(P.behind_main(self.dir, head))
        self.git("checkout", "-q", "feature")
        self.assertFalse(P.behind_main(self.dir, self.merge_main(lambda: None)))

    def test_an_unknown_head_counts_as_behind(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.assertTrue(P.behind_main(self.dir, "f" * 40))

    def code_conflict(self):
        """app.ts conflicts: the branch and main each rewrite the same line."""
        base = "import { x } from './x';\nexport const a = 1;\nexport const z = 0;\n"
        self.commit("app.ts", base, "base code")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "feature")
        self.git("checkout", "-q", "feature")
        reviewed = self.commit("app.ts", base.replace("a = 1", "a = branchValue()"), "branch code")
        self.git("checkout", "-q", "main")
        self.commit("app.ts", base.replace("a = 1", "a = await mainValue()"), "main code")
        self.git("checkout", "-q", "feature")
        return base, reviewed

    def test_a_code_conflict_resolved_to_the_branch_side_counts(self):
        base, reviewed = self.code_conflict()
        merge = self.merge_main(lambda: self.write("app.ts", base.replace("a = 1", "a = branchValue()")))
        self.assertEqual(P.sync_merges(self.dir, merge), ({merge}, reviewed))

    def test_a_code_conflict_resolved_to_the_main_side_counts(self):
        base, reviewed = self.code_conflict()
        merge = self.merge_main(lambda: self.write("app.ts", base.replace("a = 1", "a = await mainValue()")))
        self.assertEqual(P.sync_merges(self.dir, merge), ({merge}, reviewed))

    def test_a_code_conflict_keeping_lines_from_both_sides_counts(self):
        base, reviewed = self.code_conflict()
        both = base.replace("export const a = 1;\n",
                            "export const a = branchValue();\nexport const a = await mainValue();\n")
        merge = self.merge_main(lambda: self.write("app.ts", both))
        self.assertEqual(P.sync_merges(self.dir, merge), ({merge}, reviewed))

    def test_a_code_conflict_resolved_with_a_line_from_neither_side_does_not_count(self):
        base, _ = self.code_conflict()
        merge = self.merge_main(lambda: self.write("app.ts", base.replace("a = 1", "a = branchValue() + 1")))
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_deleting_a_line_outside_the_conflicts_does_not_count(self):
        self.commit("lib.ts", "one\ntwo\nthree\nfour\nfive\nsix\n", "lib")
        base, _ = self.code_conflict()
        self.commit("lib.ts", "one\ntwo\nthree\nfour\nfive\ndup\nsix\n", "branch dup")
        self.git("checkout", "-q", "main")
        self.commit("lib.ts", "one\ndup\ntwo\nthree\nfour\nfive\nsix\n", "main dup")
        self.git("checkout", "-q", "feature")

        def resolve():
            self.write("app.ts", base.replace("a = 1", "a = branchValue()"))
            self.write("lib.ts", "one\ndup\ntwo\nthree\nfour\nfive\nsix\n")
        merge = self.merge_main(resolve)
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_dropping_a_line_main_merged_in_cleanly_does_not_count(self):
        body = "".join(f"export const f{i} = {i};\n" for i in range(10))
        base = "export const a = 1;\n" + body
        self.commit("svc.ts", base, "svc")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "feature")
        self.git("checkout", "-q", "feature")
        branch = base.replace("a = 1", "a = branchValue()")
        self.commit("svc.ts", branch, "branch svc")
        self.git("checkout", "-q", "main")
        self.commit("svc.ts", base.replace("a = 1", "a = mainValue()") + "requireAuth();\n", "main svc")
        self.git("checkout", "-q", "feature")
        merge = self.merge_main(lambda: self.write("svc.ts", branch))
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))
        kept = self.git("show", "HEAD:svc.ts")
        self.assertNotIn("requireAuth", kept)

    def test_a_conflict_filled_with_a_line_from_elsewhere_in_the_file_does_not_count(self):
        base, _ = self.code_conflict()
        merge = self.merge_main(lambda: self.write("app.ts", base.replace("export const a = 1;\n", "export const z = 0;\n")))
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_main_side_then_branch_side_counts(self):
        base, reviewed = self.code_conflict()
        both = base.replace("export const a = 1;\n",
                            "export const a = await mainValue();\nexport const a = branchValue();\n")
        merge = self.merge_main(lambda: self.write("app.ts", both))
        self.assertEqual(P.sync_merges(self.dir, merge), ({merge}, reviewed))

    def test_a_carriage_return_cannot_splice_two_side_lines_into_one(self):
        base, _ = self.code_conflict()
        spliced = base.replace("export const a = 1;\n",
                               "export const a = branchValue();\rexport const a = await mainValue();\n")
        merge = self.merge_main(lambda: self.write("app.ts", spliced))
        self.assertEqual(P.sync_merges(self.dir, merge), (set(), None))

    def test_a_doc_path_with_a_space_is_read_whole(self):
        self.assertTrue(P.resolution_reuses_parents(self.dir, "HEAD", "HEAD", "HEAD", "M\0features/a b/decisions.md\0"))
        self.assertTrue(P.resolution_reuses_parents(self.dir, "HEAD", "HEAD", "HEAD", "M\0features/a b/engineering-plan.md\0"))
        self.assertTrue(P.resolution_reuses_parents(self.dir, "HEAD", "HEAD", "HEAD", "M\0features/x/engineering-plan.html\0"))
        self.assertFalse(P.resolution_reuses_parents(self.dir, "HEAD", "HEAD", "HEAD", "M\0src/evil file.ts\0"))
        self.assertFalse(P.resolution_reuses_parents(self.dir, "HEAD", "HEAD", "HEAD", "M\0a.md\0M\0src/app.ts\0"))
        self.assertFalse(P.resolution_reuses_parents(self.dir, "HEAD", "HEAD", "HEAD", "M\0src/page.html\0"))
        self.assertFalse(P.resolution_reuses_parents(self.dir, "HEAD", "HEAD", "HEAD", "A\0features/new/decisions.md\0"))
        self.assertFalse(P.resolution_reuses_parents(self.dir, "HEAD", "HEAD", "HEAD", "D\0spec.md\0"))

    def test_commits_that_only_append_to_the_shared_logs_are_log_only(self):
        os.makedirs(os.path.join(self.dir, "features/x"))
        entry = self.commit("decisions.md", "# Log\n\n## base\n\n## probe read\n", "decision entry")
        new_log = self.commit("features/x/residuals.md", "# Residuals\n", "new residuals log")
        code = self.commit("app.ts", "export const a = 2;\n", "branch code")
        self.write("decisions.md", "# Log\n\n## base\n\n## probe read\n\n## more\n")
        self.write("app.ts", "export const a = 3;\n")
        self.git("add", ".")
        self.git("commit", "-qm", "log and code")
        mixed = self.git("rev-parse", "HEAD")
        self.git("rm", "-q", "decisions.md")
        self.git("commit", "-qm", "drop log")
        dropped = self.git("rev-parse", "HEAD")
        self.assertEqual(P.log_only_commits(self.dir, [entry, new_log, code, mixed, dropped]), {entry, new_log})

    def test_rewriting_a_past_log_entry_is_not_log_only(self):
        self.commit("decisions.md", "# Log\n\n## base\n\n## probe read\n", "decision entry")
        rewrite = self.commit("decisions.md", "# Log\n\n## base, reversed\n\n## probe read\n\n## new\n", "rewrite")
        self.assertEqual(P.log_only_commits(self.dir, [rewrite]), set())

    def test_a_merge_is_never_log_only(self):
        self.git("checkout", "-q", "main")
        self.commit("other.ts", "export const b = 1;\n", "main code")
        self.git("checkout", "-q", "feature")
        self.commit("decisions.md", "# Log\n\n## base\n\n## branch\n", "branch entry")
        merge = self.merge_main(lambda: None)
        self.assertEqual(P.log_only_commits(self.dir, [merge]), set())

    def test_a_plain_commit_is_not_a_sync_merge(self):
        head = self.commit("app.ts", "export const a = 2;\n", "branch code")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.assertEqual(P.sync_merges(self.dir, head), (set(), None))


class Helpers(unittest.TestCase):
    def test_reviewed_head_of_the_latest_verdict(self):
        vs = (verdict("APPROVED", head=OLD, at="2026-12-08T10:00:00Z"),
              verdict("APPROVED", head=HEAD, at="2026-12-08T11:00:00Z"))
        self.assertEqual(P.verdicts(view(verdicts=vs))[-1]["head"], HEAD)


class BranchNameNeverReachesGit(unittest.TestCase):
    def test_fetches_the_pull_ref(self):
        seen, real = [], P.run
        P.run = lambda cmd, cwd: (seen.append(cmd), (1, ""))[1]
        try:
            v = {"number": 5, "headRefName": "--upload-pack=touch x", "headRefOid": "a" * 40, "commits": [],
                 "comments": [], "reviews": [{"authorAssociation": "OWNER", "submittedAt": "t",
                     "body": "## Tribunal v2 — Verdict: APPROVED\n**HEAD reviewed:** " + "b" * 40}]}
            P.sync_info(".", v)
            P.equivalent_heads(".", v)
        finally:
            P.run = real
        self.assertEqual(seen.count(["git", "fetch", "-q", "origin", "main", "refs/pull/5/head"]), 2)
        self.assertFalse([c for c in seen if any("upload-pack" in a for a in c)])


if __name__ == "__main__":
    unittest.main(verbosity=1)
