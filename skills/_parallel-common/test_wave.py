#!/usr/bin/env python3
"""Tests for resolve_wave.py. Run: python3 ~/.claude/skills/_parallel-common/test_wave.py"""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import textwrap
import unittest

import resolve_wave as W  # noqa: E402  (sibling module)


def ep(rows, closed=False):
    head = "<!-- Status: closed — done -->\n" if closed else ""
    return head + textwrap.dedent("""\
        # Engineering plan

        ## Chunk index

        | Slug | Chunk | Intent | Wave | Code deps |
        |---|---|---|---|---|
        """) + "\n".join(rows) + "\n\n## Dependency graph\n\n```\nalpha → gamma\n```\n"


ROWS = [
    "| `alpha` | first | Foundation | 1 | — |",
    "| `beta` | second | Foundation | 1 | — |",
    "| `gamma` | third | Behavior | 2 | `alpha` (imports its types) |",
    "| `delta` | fourth | Behavior | 3 | `alpha`, `gamma` |",
    "| `omega` | sink | Hardening | 4 | `*` |",
]
EP = ep(ROWS)


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


class Repo:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.state = os.path.join(self.root, "_state")
        os.makedirs(os.path.join(self.state, "author-state"))
        os.makedirs(os.path.join(self.state, "review-state"))
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@t")
        git(self.root, "config", "user.name", "t")

    def write(self, rel, text):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def commit_as_origin_main(self):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "c", "--allow-empty")
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")

    def run(self, ref, wave, mode):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = W.main([ref, wave, "--mode", mode, "--repo", self.root, "--no-gh",
                           "--state-home", self.state])
        return code, json.loads(buf.getvalue())


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.r = Repo()

    def tearDown(self):
        self.r.tmp.cleanup()

    def by(self, out):
        return {c["slug"]: c for c in out["chunks"]}


class Resolution(RepoCase):
    def test_flat_feature_reads_the_wave_column(self):
        self.r.write("features/f/engineering-plan.md", EP)
        code, out = self.r.run("f", "1", "author")
        self.assertEqual(code, 0)
        self.assertEqual([c["slug"] for c in out["chunks"]], ["alpha", "beta"])
        self.assertEqual(out["waves"], ["1", "2", "3", "4"])
        self.assertIsNone(out["track"])

    def test_inserted_wave_labels_sort_between_neighbours(self):
        rows = [ROWS[0], ROWS[1].replace("| 1 |", "| 1b |")] + ROWS[2:]
        self.r.write("features/f/engineering-plan.md", ep(rows))
        _, out = self.r.run("f", "1b", "author")
        self.assertEqual(out["waves"], ["1", "1b", "2", "3", "4"])
        self.assertEqual([c["slug"] for c in out["chunks"]], ["beta"])

    def test_several_tracks_need_a_track_name(self):
        self.r.write("features/f/plans/t1/engineering-plan.md", EP)
        self.r.write("features/f/plans/t2/engineering-plan.md", EP)
        code, out = self.r.run("f", "1", "author")
        self.assertEqual(code, 2)
        self.assertIn("t1, t2", out["error"])

    def test_bare_track_name_resolves(self):
        self.r.write("features/f/plans/core/engineering-plan.md", EP)
        self.r.write("features/f/plans/other/engineering-plan.md", EP)
        code, out = self.r.run("core", "2", "author")
        self.assertEqual(code, 0)
        self.assertEqual((out["feature"], out["track"]), ("f", "core"))
        self.assertEqual(out["chunks"][0]["state_slug"], "f__core__gamma")

    def test_flat_and_tracked_together_is_malformed(self):
        self.r.write("features/f/engineering-plan.md", EP)
        self.r.write("features/f/plans/t/engineering-plan.md", EP)
        code, out = self.r.run("f", "1", "author")
        self.assertEqual(code, 2)
        self.assertIn("both a flat and a tracked", out["error"])

    def test_unknown_wave_lists_the_waves(self):
        self.r.write("features/f/engineering-plan.md", EP)
        code, out = self.r.run("f", "9", "author")
        self.assertEqual(code, 2)
        self.assertIn("1, 2, 3, 4", out["error"])

    def test_missing_wave_column_fails(self):
        text = EP.replace("| Wave |", "|").replace("|---|---|---|---|---|", "|---|---|---|---|")
        for w in ("1", "2", "3", "4"):
            text = text.replace(f"| {w} |", "|")
        self.r.write("features/f/engineering-plan.md", text)
        code, out = self.r.run("f", "1", "author")
        self.assertEqual(code, 2)
        self.assertIn("Wave column", out["error"])

    def test_closed_plan_fails(self):
        self.r.write("features/f/engineering-plan.md", ep(ROWS, closed=True))
        code, out = self.r.run("f", "1", "author")
        self.assertEqual(code, 2)
        self.assertIn("closed", out["error"])

    def test_a_feature_in_the_closed_list_fails(self):
        self.r.write("features/lint-config.json", '{"closed_features": ["f"]}')
        self.r.write("features/f/engineering-plan.md", EP)
        code, out = self.r.run("f", "1", "author")
        self.assertEqual(code, 2)
        self.assertIn("closed", out["error"])

    def test_bad_wave_label_fails(self):
        self.r.write("features/f/engineering-plan.md", ep([ROWS[0].replace("| 1 |", "| A |")] + ROWS[1:]))
        code, out = self.r.run("f", "1", "author")
        self.assertEqual(code, 2)
        self.assertIn("alpha='A'", out["error"])

    def test_a_same_wave_dep_blocks_its_wave_only(self):
        rows = ROWS[:3] + [ROWS[3].replace("| 3 |", "| 2 |")] + ROWS[4:]
        self.r.write("features/f/engineering-plan.md", ep(rows))
        _, out = self.r.run("f", "2", "author")
        self.assertIn("delta (wave 2) depends on gamma in wave 2", out["problems"])
        _, out = self.r.run("f", "1", "author")
        self.assertEqual(out["problems"], [])
        self.assertIn("delta (wave 2) depends on gamma in wave 2", out["other_problems"])


class Modes(RepoCase):
    def setUp(self):
        super().setUp()
        self.r.write("features/f/engineering-plan.md", EP)

    def test_author_assigns_distinct_indices_after_existing_plans(self):
        self.r.write("features/f/implementation/01-alpha.md", "# a\n")
        self.r.commit_as_origin_main()
        _, out = self.r.run("f", "1", "author")
        self.assertEqual((self.by(out)["beta"]["action"], self.by(out)["beta"]["creation_index"]), ("run", 2))

    def test_author_index_counts_plans_in_plan_worktrees(self):
        self.r.write("features/f/implementation/01-alpha.md", "# a\n")
        self.r.commit_as_origin_main()
        self.r.write(".worktrees/beta-plan/features/f/implementation/02-beta.md", "# b\n")
        _, out = self.r.run("f", "2", "author")
        self.assertEqual(self.by(out)["gamma"]["creation_index"], 3)

    def test_author_holds_a_chunk_whose_dep_has_not_merged(self):
        _, out = self.r.run("f", "2", "author")
        gamma = self.by(out)["gamma"]
        self.assertEqual(gamma["action"], "hold")
        self.assertIn("alpha", gamma["reason"])

    def test_author_skips_existing_plan(self):
        self.r.write("features/f/implementation/01-alpha.md", "# a\n")
        _, out = self.r.run("f", "1", "author")
        self.assertEqual(self.by(out)["alpha"]["action"], "skip")
        self.assertEqual(self.by(out)["beta"]["action"], "run")

    def test_review_runs_plan_in_worktree_and_skips_pending_blockers(self):
        self.r.write(".worktrees/alpha-plan/features/f/implementation/01-alpha.md", "# a\n")
        self.r.write(".worktrees/beta-plan/features/f/implementation/02-beta.md",
                     "---\nStatus: needs-user-input\n---\n# b\n")
        _, out = self.r.run("f", "1", "review")
        self.assertEqual(self.by(out)["alpha"]["action"], "run")
        self.assertEqual(self.by(out)["beta"]["action"], "skip")
        self.assertIn("pending blockers", self.by(out)["beta"]["reason"])

    def test_review_skips_draft(self):
        self.r.write(".worktrees/gamma-plan/features/f/implementation/03-gamma.md", "# g\n")
        self.r.write("_state/author-state/f__gamma.json", json.dumps({"authoring_mode": "draft"}))
        _, out = self.r.run("f", "2", "review")
        self.assertEqual(self.by(out)["gamma"]["action"], "skip")

    def test_execute_holds_on_an_unmerged_earlier_chunk(self):
        for name in ("01-alpha", "02-beta", "03-gamma", "04-delta", "05-omega"):
            self.r.write(f"features/f/implementation/{name}.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.r.run("f", "2", "execute")
        self.assertEqual(self.by(out)["gamma"]["action"], "hold")
        self.assertIn("alpha", self.by(out)["gamma"]["reason"])

    def test_execute_runs_a_chunk_with_no_deps(self):
        for name in ("01-alpha", "02-beta"):
            self.r.write(f"features/f/implementation/{name}.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.r.run("f", "1", "execute")
        self.assertEqual(self.by(out)["alpha"]["action"], "run")

    def test_star_makes_the_sink_wait_on_every_chunk(self):
        self.r.write("features/f/implementation/05-omega.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.r.run("f", "4", "execute")
        omega = self.by(out)["omega"]
        self.assertEqual(sorted(omega["deps"]), ["alpha", "beta", "delta", "gamma"])
        self.assertEqual(omega["action"], "hold")

    def test_execute_holds_a_chunk_whose_deps_cell_is_prose(self):
        rows = ROWS[:4] + ["| `omega` | sink | Hardening | 4 | every delivering chunk above |"]
        self.r.write("features/f/engineering-plan.md", ep(rows))
        self.r.write("features/f/implementation/05-omega.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.r.run("f", "4", "execute")
        self.assertEqual(self.by(out)["omega"]["action"], "hold")
        self.assertIn("deps-cell-prose", self.by(out)["omega"]["reason"])

    def test_execute_skips_unmerged_plan(self):
        self.r.write(".worktrees/alpha-plan/features/f/implementation/01-alpha.md", "# a\n")
        _, out = self.r.run("f", "1", "execute")
        self.assertIn("not merged", self.by(out)["alpha"]["reason"])


class CrossPlanDeps(RepoCase):
    def setUp(self):
        super().setUp()
        self.r.write("features/f/plans/core/engineering-plan.md", EP)

    def group(self, deps):
        self.r.write("features/f/plans/group/engineering-plan.md", ep([
            f"| `group-read` | a | Behavior | 1 | {deps} |",
            "| `group-sink` | b | Hardening | 2 | `*` |",
        ]))
        self.r.write("features/f/plans/group/implementation/01-group-read.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.r.run("f/group", "1", "execute")
        return self.by(out)["group-read"]

    def test_a_sibling_track_ref_becomes_a_dep(self):
        c = self.group("`core/gamma`")
        self.assertEqual([d["slug"] for d in c["dep_status"]], ["gamma"])
        self.assertFalse(c["dep_status"][0]["in_index"])
        self.assertEqual(c["action"], "hold")
        self.assertIn("outside this plan", c["reason"])

    def test_a_track_star_expands_to_its_index(self):
        c = self.group("`core/*`")
        self.assertEqual(sorted(d["slug"] for d in c["dep_status"]),
                         ["alpha", "beta", "delta", "gamma", "omega"])

    def test_an_unresolved_ref_holds(self):
        c = self.group("`core/no-such-chunk`")
        self.assertEqual(c["action"], "hold")
        self.assertIn("core/no-such-chunk", c["reason"])

    def test_a_ref_into_a_closed_plan_is_satisfied(self):
        self.r.write("features/f/plans/core/engineering-plan.md", ep(ROWS, closed=True))
        for ref in ("`core/*`", "`core/gamma`"):
            with self.subTest(ref=ref):
                c = self.group(ref)
                self.assertEqual(c["dep_status"], [])
                self.assertEqual(c["deps_unresolved"], [])
                self.assertNotEqual(c["action"], "hold")

    def test_an_unknown_slug_in_a_closed_plan_still_holds(self):
        self.r.write("features/f/plans/core/engineering-plan.md", ep(ROWS, closed=True))
        c = self.group("`core/no-such-chunk`")
        self.assertEqual(c["action"], "hold")
        self.assertIn("core/no-such-chunk", c["reason"])


class Decide(unittest.TestCase):
    def entry(self, **kw):
        e = {"plan": {"main_path": None, "origin_main_path": "x", "worktree_path": None,
                      "status": None, "authoring_mode": "ship"},
             "impl_pr": None, "plan_pr": None, "impl_worktree": False,
             "dep_status": [], "deps_prose": None, "deps_unresolved": []}
        e.update(kw)
        return e

    def test_execute_skips_open_pr(self):
        a, r = W.decide("execute", self.entry(impl_pr={"number": 7, "state": "OPEN", "url": ""}), [])
        self.assertEqual((a, r), ("skip", "implementation PR already open"))

    def test_execute_skips_existing_worktree(self):
        a, _ = W.decide("execute", self.entry(impl_worktree=True), [])
        self.assertEqual(a, "skip")

    def test_execute_runs_once_every_dep_has_merged(self):
        dep = {"slug": "gamma", "in_index": True, "in_wave": False, "state": "merged"}
        a, _ = W.decide("execute", self.entry(dep_status=[dep]), ["delta"])
        self.assertEqual(a, "run")

    def test_execute_holds_on_an_unmerged_dep_outside_the_plan(self):
        dep = {"slug": "other-track-chunk", "in_index": False, "in_wave": False, "state": "unknown"}
        a, r = W.decide("execute", self.entry(dep_status=[dep]), [])
        self.assertEqual(a, "hold")
        self.assertIn("other-track-chunk", r)

    def no_plan(self):
        return {"main_path": None, "origin_main_path": None, "worktree_path": None,
                "status": None, "authoring_mode": None}

    def test_author_holds_until_every_dep_has_merged(self):
        for state, want in (("open", "hold"), ("unknown", "hold"), ("merged", "run")):
            with self.subTest(state=state):
                dep = {"slug": "gamma", "in_index": True, "in_wave": False, "state": state}
                a, _ = W.decide("author", self.entry(plan=self.no_plan(), dep_status=[dep]), ["delta"])
                self.assertEqual(a, want)

    def test_author_holds_on_a_prose_deps_cell(self):
        a, _ = W.decide("author", self.entry(plan=self.no_plan(), deps_prose="every chunk above"), [])
        self.assertEqual(a, "hold")

    def test_author_skips_a_chunk_whose_plan_pr_is_open(self):
        plan = {"main_path": None, "origin_main_path": None, "worktree_path": None,
                "status": None, "authoring_mode": None}
        a, _ = W.decide("author", self.entry(plan=plan, plan_pr={"number": 9, "state": "OPEN", "url": ""}), [])
        self.assertEqual(a, "skip")

    def test_author_skips_a_chunk_whose_plan_worktree_has_no_plan_yet(self):
        plan = {"main_path": None, "origin_main_path": None, "worktree_path": None,
                "worktree_dir": "/wt/alpha-plan", "status": None, "authoring_mode": None}
        a, r = W.decide("author", self.entry(plan=plan), [])
        self.assertEqual(a, "skip")
        self.assertIn("worktree", r)

    def test_merge_picks_the_open_plan_pr(self):
        e = self.entry(plan_pr={"number": 9, "state": "OPEN", "url": ""})
        self.assertEqual(W.decide("merge", e, [])[0], "run")
        self.assertEqual(W.merge_pr_of(e)["number"], 9)

    def test_merge_picks_the_open_implementation_pr(self):
        e = self.entry(plan_pr={"number": 9, "state": "MERGED", "url": ""},
                       impl_pr={"number": 12, "state": "OPEN", "url": ""})
        self.assertEqual(W.decide("merge", e, [])[0], "run")
        self.assertEqual(W.merge_pr_of(e)["number"], 12)

    def test_merge_skips_a_chunk_with_nothing_open(self):
        e = self.entry(plan_pr={"number": 9, "state": "MERGED", "url": ""},
                       impl_pr={"number": 12, "state": "MERGED", "url": ""})
        self.assertEqual(W.decide("merge", e, []), ("skip", "no open PR"))

    def test_review_skips_a_plan_whose_pr_is_open(self):
        plan = {"main_path": None, "origin_main_path": None, "worktree_path": "/wt/p.md",
                "status": None, "authoring_mode": "ship"}
        a, _ = W.decide("review", self.entry(plan=plan, plan_pr={"number": 9, "state": "OPEN", "url": ""}), [])
        self.assertEqual(a, "skip")

    def test_review_pr_runs_an_open_implementation_pr(self):
        e = self.entry(plan_pr={"number": 9, "state": "MERGED", "url": ""},
                       impl_pr={"number": 12, "state": "OPEN", "url": ""})
        self.assertEqual(W.decide("review-pr", e, []), ("run", "implementation PR 12 open"))

    def test_review_pr_sends_an_open_plan_pr_to_plan_review(self):
        e = self.entry(plan_pr={"number": 9, "state": "OPEN", "url": ""})
        a, r = W.decide("review-pr", e, [])
        self.assertEqual(a, "skip")
        self.assertIn("/parallel-plan-review", r)

    def test_review_pr_skips_a_merged_or_closed_implementation_pr(self):
        for state in ("MERGED", "CLOSED"):
            e = self.entry(impl_pr={"number": 12, "state": state, "url": ""})
            self.assertEqual(W.decide("review-pr", e, []),
                             ("skip", f"implementation PR 12 {state.lower()}"))

    def test_review_pr_skips_a_chunk_with_no_implementation_pr(self):
        self.assertEqual(W.decide("review-pr", self.entry(), []), ("skip", "no implementation PR yet"))


class Fixes(RepoCase):
    def run_fixes(self, items, mode):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = W.main(["fixes/", *items, "--mode", mode, "--repo", self.r.root, "--no-gh",
                           "--state-home", self.r.state])
        return code, json.loads(buf.getvalue())

    def test_an_issue_with_no_plan_needs_a_name_and_runs_in_author(self):
        self.r.commit_as_origin_main()
        code, out = self.run_fixes(["#413"], "author")
        self.assertEqual(code, 0)
        self.assertEqual(out["kind"], "fixes")
        [c] = out["chunks"]
        self.assertEqual((c["issue"], c["slug"], c["needs_name"], c["action"]), (413, None, True, "run"))

    def test_a_plan_is_found_by_issue_number(self):
        self.r.write("fixes/issue413-uniform-genres.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.run_fixes(["#413"], "author")
        [c] = out["chunks"]
        self.assertEqual(c["slug"], "issue413-uniform-genres")
        self.assertEqual(c["state_slug"], "fixes__issue413-uniform-genres")
        self.assertEqual(c["plan"]["origin_main_path"], "fixes/issue413-uniform-genres.md")
        self.assertEqual(c["action"], "skip")

    def test_a_longer_issue_number_does_not_match(self):
        self.r.write("fixes/issue4130-other.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.run_fixes(["413"], "author")
        self.assertTrue(out["chunks"][0]["needs_name"])

    def test_a_provisioned_plan_worktree_names_the_issue_before_its_plan_exists(self):
        self.r.commit_as_origin_main()
        os.makedirs(os.path.join(self.r.root, ".worktrees", "issue413-uniform-genres-plan"))
        _, out = self.run_fixes(["413"], "author")
        [c] = out["chunks"]
        self.assertEqual((c["slug"], c["needs_name"], c["action"]), ("issue413-uniform-genres", False, "skip"))
        self.assertIn("worktree", c["reason"])

    def test_a_leftover_plan_branch_names_the_issue_and_still_authors(self):
        self.r.commit_as_origin_main()
        git(self.r.root, "branch", "issue413-uniform-genres-plan")
        _, out = self.run_fixes(["413"], "author")
        [c] = out["chunks"]
        self.assertEqual((c["slug"], c["needs_name"], c["action"]), ("issue413-uniform-genres", False, "run"))

    def test_a_plan_branch_for_a_longer_issue_number_does_not_name_it(self):
        self.r.commit_as_origin_main()
        git(self.r.root, "branch", "issue4130-other-plan")
        _, out = self.run_fixes(["413"], "author")
        self.assertTrue(out["chunks"][0]["needs_name"])

    def test_bare_numbers_plan_names_and_paths_all_resolve(self):
        self.r.write("fixes/issue413-uniform-genres.md", "# x\n")
        self.r.write("fixes/issue444-language-genre.md", "# x\n")
        self.r.write("fixes/cohort-credit-fix.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.run_fixes(["413", "issue444-language-genre", "fixes/cohort-credit-fix.md", "#413"], "execute")
        self.assertEqual([c["slug"] for c in out["chunks"]],
                         ["issue413-uniform-genres", "issue444-language-genre", "cohort-credit-fix"])
        self.assertEqual([c["issue"] for c in out["chunks"]], [413, 444, None])

    def test_an_issue_directory_holds_its_plan(self):
        self.r.write("fixes/issue520/README.md", "# r\n")
        self.r.write("fixes/issue520/creditless-cleanup.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.run_fixes(["520"], "execute")
        [c] = out["chunks"]
        self.assertEqual(c["slug"], "creditless-cleanup")
        self.assertEqual(c["plan"]["origin_main_path"], "fixes/issue520/creditless-cleanup.md")

    def test_two_plans_for_one_issue_is_a_problem(self):
        self.r.write("fixes/issue413-a-fix.md", "# x\n")
        self.r.write("fixes/issue413-b-fix.md", "# x\n")
        self.r.commit_as_origin_main()
        _, out = self.run_fixes(["413"], "execute")
        self.assertEqual(out["chunks"][0]["action"], "skip")
        self.assertIn("issue413-a-fix, issue413-b-fix", out["problems"][0])

    def test_review_runs_a_plan_in_its_worktree(self):
        self.r.commit_as_origin_main()
        self.r.write(".worktrees/issue413-uniform-genres-plan/fixes/issue413-uniform-genres.md", "# x\n")
        _, out = self.run_fixes(["413"], "review")
        [c] = out["chunks"]
        self.assertEqual(c["slug"], "issue413-uniform-genres")
        self.assertEqual(c["action"], "run")
        self.assertTrue(c["plan"]["worktree_path"].endswith("fixes/issue413-uniform-genres.md"))

    def test_execute_runs_a_merged_plan_and_skips_an_existing_worktree(self):
        self.r.write("fixes/issue413-uniform-genres.md", "# x\n")
        self.r.write("fixes/issue444-language-genre.md", "# x\n")
        self.r.commit_as_origin_main()
        os.makedirs(os.path.join(self.r.root, ".worktrees", "issue444-language-genre"))
        _, out = self.run_fixes(["413", "444"], "execute")
        c = self.by(out)
        self.assertEqual(c["issue413-uniform-genres"]["action"], "run")
        self.assertEqual(c["issue444-language-genre"]["action"], "skip")

    def test_a_needs_input_plan_does_not_execute(self):
        self.r.write("fixes/issue413-uniform-genres.md", "---\nStatus: needs-user-input\n---\n# x\n")
        self.r.commit_as_origin_main()
        _, out = self.run_fixes(["413"], "execute")
        self.assertEqual(out["chunks"][0]["action"], "skip")

    def test_fixes_needs_at_least_one_issue(self):
        code, out = self.run_fixes([], "author")
        self.assertEqual(code, 2)
        self.assertIn("at least one", out["error"])

    def test_fixes_alone_is_refused_outside_execute_and_merge(self):
        code, out = self.run_fixes([], "review")
        self.assertEqual(code, 2)
        self.assertIn("execute", out["error"])

    def test_fixes_alone_needs_github(self):
        code, out = self.run_fixes([], "execute")
        self.assertEqual(code, 2)
        self.assertIn("GitHub", out["error"])


class FixesScan(RepoCase):
    """`fixes/` alone in execute mode: every plan the pipeline merged that still needs code."""

    def scan(self, prs, mode="execute"):
        def pr(branch, state, number):
            return {"number": number, "state": state, "headRefName": branch, "url": f"u/{number}"}
        by = {}
        for branch, state, number in prs:
            by.setdefault(branch, []).append(pr(branch, state, number))
        real = W.gh_prs
        W.gh_prs = lambda repo: by
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = W.main(["fixes/", "--mode", mode, "--repo", self.r.root,
                               "--state-home", self.r.state])
        finally:
            W.gh_prs = real
        self.assertEqual(code, 0)
        return json.loads(buf.getvalue())

    def test_a_merged_plan_with_no_implementation_runs(self):
        self.r.write("fixes/issue275-aliased-cost.md", "# x\n")
        self.r.commit_as_origin_main()
        out = self.scan([("issue275-aliased-cost-plan", "MERGED", 1)])
        [c] = out["chunks"]
        self.assertEqual((c["slug"], c["action"]), ("issue275-aliased-cost", "run"))

    def test_implemented_and_in_flight_plans_are_left_out(self):
        self.r.write("fixes/issue137-done.md", "# x\n")
        self.r.write("fixes/issue269-in-review.md", "# x\n")
        self.r.write("fixes/issue301-executing.md", "# x\n")
        self.r.commit_as_origin_main()
        os.makedirs(os.path.join(self.r.root, ".worktrees", "issue301-executing"))
        out = self.scan([("issue137-done-plan", "MERGED", 1), ("issue137-done", "MERGED", 2),
                         ("issue269-in-review-plan", "MERGED", 3), ("issue269-in-review", "OPEN", 4),
                         ("issue301-executing-plan", "MERGED", 5)])
        self.assertEqual(out["chunks"], [])

    def test_a_plan_merged_without_a_plan_pr_is_left_out(self):
        self.r.write("fixes/issue151-old-plan.md", "# x\n")
        self.r.commit_as_origin_main()
        self.assertEqual(self.scan([])["chunks"], [])

    def test_unmerged_plans_hold(self):
        self.r.commit_as_origin_main()
        self.r.write(".worktrees/issue299-errors-plan/fixes/issue299-errors.md", "# x\n")
        self.r.write(".worktrees/issue713-type-plan/fixes/issue713-type.md", "# x\n")
        out = self.scan([("issue299-errors-plan", "OPEN", 9)])
        c = self.by(out)
        self.assertEqual(c["issue299-errors"]["action"], "hold")
        self.assertIn("plan PR 9", c["issue299-errors"]["reason"])
        self.assertEqual(c["issue713-type"]["action"], "hold")
        self.assertIn("review", c["issue713-type"]["reason"])

    def test_an_open_plan_pr_holds_even_without_its_worktree(self):
        self.r.commit_as_origin_main()
        out = self.scan([("issue651-category-plan", "OPEN", 11)])
        [c] = out["chunks"]
        self.assertEqual((c["slug"], c["issue"], c["action"]), ("issue651-category", 651, "hold"))

    def test_a_closed_implementation_pr_is_listed_but_not_run(self):
        self.r.write("fixes/issue520-abandoned.md", "# x\n")
        self.r.commit_as_origin_main()
        out = self.scan([("issue520-abandoned-plan", "MERGED", 1), ("issue520-abandoned", "CLOSED", 2)])
        [c] = out["chunks"]
        self.assertEqual(c["action"], "skip")
        self.assertIn("closed", c["reason"])

    def test_merge_scan_finds_open_plan_and_implementation_prs(self):
        self.r.write("fixes/issue275-aliased-cost.md", "# x\n")
        self.r.write("fixes/issue137-done.md", "# x\n")
        self.r.commit_as_origin_main()
        out = self.scan([("issue275-aliased-cost-plan", "MERGED", 1), ("issue275-aliased-cost", "OPEN", 5),
                         ("issue137-done-plan", "MERGED", 2), ("issue137-done", "MERGED", 3),
                         ("issue713-type-plan", "OPEN", 820)], mode="merge")
        c = self.by(out)
        self.assertEqual(sorted(c), ["issue275-aliased-cost", "issue713-type"])
        self.assertEqual((c["issue275-aliased-cost"]["merge_pr"]["number"], c["issue713-type"]["merge_pr"]["number"]),
                         (5, 820))

    def test_review_pr_scan_finds_only_open_implementation_prs(self):
        self.r.write("fixes/issue275-aliased-cost.md", "# x\n")
        self.r.write("fixes/issue137-done.md", "# x\n")
        self.r.write("fixes/issue520-abandoned.md", "# x\n")
        self.r.commit_as_origin_main()
        out = self.scan([("issue275-aliased-cost-plan", "MERGED", 1), ("issue275-aliased-cost", "OPEN", 5),
                         ("issue137-done-plan", "MERGED", 2), ("issue137-done", "MERGED", 3),
                         ("issue520-abandoned-plan", "MERGED", 4), ("issue520-abandoned", "CLOSED", 6),
                         ("issue713-type-plan", "OPEN", 820)], mode="review-pr")
        [c] = out["chunks"]
        self.assertEqual((c["slug"], c["action"], c["impl_pr"]["number"]), ("issue275-aliased-cost", "run", 5))

    def test_a_plan_whose_depends_on_pr_is_open_holds(self):
        self.r.write("fixes/issue963-write-guard.md",
                     "# x\n\n**Depends on:** PR 935 (`screen-credits-backfill`) merged.\n")
        self.r.commit_as_origin_main()
        out = self.scan([("issue963-write-guard-plan", "MERGED", 970), ("screen-credits-backfill", "OPEN", 935)])
        [c] = out["chunks"]
        self.assertEqual(c["action"], "hold")
        self.assertIn("PR 935", c["reason"])

    def test_a_plan_runs_once_its_depends_on_pr_merged(self):
        self.r.write("fixes/issue963-write-guard.md",
                     "# x\n\n**Depends on:** PR 935 (`screen-credits-backfill`) merged.\n")
        self.r.commit_as_origin_main()
        out = self.scan([("issue963-write-guard-plan", "MERGED", 970), ("screen-credits-backfill", "MERGED", 935)])
        [c] = out["chunks"]
        self.assertEqual(c["action"], "run")

    def test_rows_sort_by_issue_number(self):
        self.r.write("fixes/issue1000-big.md", "# x\n")
        self.r.write("fixes/issue99-small.md", "# x\n")
        self.r.commit_as_origin_main()
        out = self.scan([("issue1000-big-plan", "MERGED", 1), ("issue99-small-plan", "MERGED", 2)])
        self.assertEqual([c["slug"] for c in out["chunks"]], ["issue99-small", "issue1000-big"])


class FixesDependsOn(unittest.TestCase):
    def test_reads_pr_numbers_and_branch_slugs(self):
        text = "# x\n\n**Depends on:** PR 935 (`screen-credits-backfill`) merged. Edits `prismaWriteScan.ts`.\n"
        self.assertEqual(W.fixes_depends_on(text), ([935], ["screen-credits-backfill"]))

    def test_none_and_a_missing_line_name_nothing(self):
        for text in ("# x\n\n**Depends on:** none\n", "# x\n", "# x\n\n**Depends on:** —\n",
                     "# x\n\n**Depends on:** — (PR 630 and `item-share-payload` are merged on `main`)\n"):
            with self.subTest(text=text):
                self.assertEqual(W.fixes_depends_on(text), ([], []))


class Errors(RepoCase):
    def test_a_feature_ref_takes_exactly_one_wave(self):
        self.r.write("features/f/engineering-plan.md", EP)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = W.main(["f", "1", "2", "--mode", "author", "--repo", self.r.root, "--no-gh",
                           "--state-home", self.r.state])
        self.assertEqual(code, 2)
        self.assertIn("one wave", json.loads(buf.getvalue())["error"])


class CommitMentions(RepoCase):
    def commit(self, msg):
        git(self.r.root, "commit", "-q", "--allow-empty", "-m", msg)
        git(self.r.root, "update-ref", "refs/remotes/origin/main", "HEAD")

    def test_a_plan_commit_is_not_the_chunk_merging(self):
        self.commit("docs(f): alpha chunk plan (#1)")
        self.assertFalse(W.commit_mentions(self.r.root, "alpha"))

    def test_a_longer_slug_does_not_match(self):
        self.commit("feat(f): alpha-beta lands (#2)")
        self.assertFalse(W.commit_mentions(self.r.root, "alpha"))

    def test_a_code_commit_naming_the_slug_counts(self):
        self.commit("feat(f): something (alpha) (#3)")
        self.assertTrue(W.commit_mentions(self.r.root, "alpha"))


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    unittest.main(verbosity=1)
