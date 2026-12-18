#!/usr/bin/env python3
"""Tests for the Chunk index Wave column and Code deps rules.

Run: python3 ~/.claude/skills/plan-lint/test_lint_waves.py
"""
import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lint as L  # noqa: E402


def plan_text(rows, graph="", closed=False):
    head = "<!-- Status: closed — done -->\n" if closed else ""
    return head + textwrap.dedent("""\
        # Engineering plan

        ## Chunk index

        | Slug | Chunk | Intent | Wave | Code deps |
        |---|---|---|---|---|
        """) + "\n".join(rows) + "\n\n## Dependency graph\n\n" + graph + "\n"


ROWS = [
    "| `schema-layer` | a | Foundation | 1 | — |",
    "| `read-path` | b | Behavior | 2 | `schema-layer` |",
    "| `write-path` | c | Behavior | 2 | `schema-layer` (imports its types) |",
    "| `brief-acceptance-suite` | d | Hardening | 3 | `*` |",
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.features = Path(self.tmp.name) / "features"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.features / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def lint(self, rel, text):
        p = self.write(rel, text)
        plan = L.parse_engineering_plan(p, text)
        report = L.LintReport()
        L.lint_engineering_plan(plan, report)
        return plan, {(f.severity, f.rule) for f in report.findings}, report


class WaveColumn(Base):
    def test_a_conforming_plan_has_no_wave_or_deps_findings(self):
        plan, rules, _ = self.lint("f/engineering-plan.md", plan_text(ROWS))
        new_rules = {"wave-column-missing", "wave-label-shape", "wave-order",
                     "deps-cell-prose", "dep-ref-unresolved", "graph-wave-label-unknown"}
        self.assertEqual({r for _, r in rules} & new_rules, set())
        self.assertEqual(plan.waves["read-path"], "2")

    def test_star_expands_to_every_other_chunk(self):
        plan, _, _ = self.lint("f/engineering-plan.md", plan_text(ROWS))
        deps = {s: d for s, _, d in plan.chunk_index}
        self.assertEqual(sorted(deps["brief-acceptance-suite"]),
                         ["read-path", "schema-layer", "write-path"])

    def test_missing_wave_column_fails(self):
        text = plan_text([r.replace("| 1 |", "|").replace("| 2 |", "|").replace("| 3 |", "|")
                          for r in ROWS]).replace("| Wave |", "|").replace("|---|---|---|---|---|", "|---|---|---|---|")
        _, rules, _ = self.lint("f/engineering-plan.md", text)
        self.assertIn(("FAIL", "wave-column-missing"), rules)

    def test_a_closed_plan_is_exempt(self):
        text = plan_text([r.replace("| 1 |", "|").replace("| 2 |", "|").replace("| 3 |", "|")
                          for r in ROWS], closed=True).replace("| Wave |", "|").replace("|---|---|---|---|---|", "|---|---|---|---|")
        _, rules, _ = self.lint("f/engineering-plan.md", text)
        self.assertNotIn(("FAIL", "wave-column-missing"), rules)

    def test_a_feature_in_the_closed_list_is_exempt_without_a_marker(self):
        self.write("lint-config.json", '{"closed_features": ["f"]}')
        text = plan_text([r.replace("| 1 |", "|").replace("| 2 |", "|").replace("| 3 |", "|")
                          for r in ROWS]).replace("| Wave |", "|").replace("|---|---|---|---|---|", "|---|---|---|---|")
        plan, rules, _ = self.lint("f/plans/core/engineering-plan.md", text)
        self.assertTrue(plan.closed)
        self.assertNotIn(("FAIL", "wave-column-missing"), rules)

    def test_the_closed_list_names_features_not_prefixes(self):
        self.write("lint-config.json", '{"closed_features": ["f"]}')
        plan, _, _ = self.lint("f-other/engineering-plan.md", plan_text(ROWS))
        self.assertFalse(plan.closed)

    def test_wave_label_shape(self):
        rows = [ROWS[0].replace("| 1 |", "| A |")] + ROWS[1:]
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(rows))
        self.assertIn(("FAIL", "wave-label-shape"), rules)

    def test_an_inserted_wave_label_is_allowed(self):
        rows = [ROWS[0], ROWS[1].replace("| 2 |", "| 1b |")] + ROWS[2:]
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(rows))
        self.assertNotIn(("FAIL", "wave-label-shape"), rules)
        self.assertNotIn(("FAIL", "wave-order"), rules)

    def test_a_dep_in_the_same_wave_fails(self):
        rows = ROWS[:2] + ["| `write-path` | c | Behavior | 2 | `read-path` |", ROWS[3]]
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(rows))
        self.assertIn(("FAIL", "wave-order"), rules)

    def test_a_dep_in_a_later_wave_fails(self):
        rows = [ROWS[0], ROWS[1].replace("| 2 |", "| 1 |").replace("`schema-layer`", "`write-path`")] + ROWS[2:]
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(rows))
        self.assertIn(("FAIL", "wave-order"), rules)

    def test_inserted_label_orders_between_its_neighbours(self):
        self.assertLess(L.wave_key("1"), L.wave_key("1b"))
        self.assertLess(L.wave_key("1b"), L.wave_key("2"))
        self.assertLess(L.wave_key("9"), L.wave_key("10"))


class DepsCell(Base):
    def test_prose_in_the_deps_cell_fails(self):
        rows = ROWS[:3] + ["| `brief-acceptance-suite` | d | Hardening | 3 | every delivering chunk above |"]
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(rows))
        self.assertIn(("FAIL", "deps-cell-prose"), rules)

    def test_prose_after_a_slug_fails(self):
        rows = ROWS[:2] + ["| `write-path` | c | Behavior | 2 | `schema-layer`; operational: a Slack channel |", ROWS[3]]
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(rows))
        self.assertIn(("FAIL", "deps-cell-prose"), rules)

    def test_a_parenthetical_note_is_allowed(self):
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(ROWS))
        self.assertNotIn(("FAIL", "deps-cell-prose"), rules)

    def test_a_cross_plan_ref_resolves_to_a_sibling_track(self):
        self.write("f/plans/core/engineering-plan.md", plan_text(ROWS))
        rows = ["| `group-read` | a | Behavior | 1 | `core/read-path` |",
                "| `group-acceptance` | b | Hardening | 2 | `*`, `core/*` |"]
        plan, rules, _ = self.lint("f/plans/group/engineering-plan.md", plan_text(rows))
        self.assertNotIn(("FAIL", "dep-ref-unresolved"), rules)
        self.assertNotIn(("FAIL", "dep-unknown"), rules)
        self.assertEqual(plan.cross_refs["group-read"], ["core/read-path"])

    def test_a_cross_plan_ref_to_a_missing_chunk_fails(self):
        self.write("f/plans/core/engineering-plan.md", plan_text(ROWS))
        rows = ["| `group-read` | a | Behavior | 1 | `core/no-such-chunk` |",
                "| `group-acceptance` | b | Hardening | 2 | `*` |"]
        _, rules, _ = self.lint("f/plans/group/engineering-plan.md", plan_text(rows))
        self.assertIn(("FAIL", "dep-ref-unresolved"), rules)

    def test_a_cross_plan_ref_to_a_missing_plan_fails(self):
        rows = ["| `group-read` | a | Behavior | 1 | `nowhere/read-path` |",
                "| `group-acceptance` | b | Hardening | 2 | `*` |"]
        _, rules, _ = self.lint("f/plans/group/engineering-plan.md", plan_text(rows))
        self.assertIn(("FAIL", "dep-ref-unresolved"), rules)


class GraphLabels(Base):
    def test_a_graph_wave_label_missing_from_the_column_warns(self):
        graph = "```\nWave 1: schema-layer\nWave 4: read-path\n```"
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(ROWS, graph))
        self.assertIn(("WARN", "graph-wave-label-unknown"), rules)

    def test_matching_graph_labels_pass(self):
        graph = "```\nWave 1: schema-layer\nWave 2: read-path ‖ write-path\n```"
        _, rules, _ = self.lint("f/engineering-plan.md", plan_text(ROWS, graph))
        self.assertNotIn(("WARN", "graph-wave-label-unknown"), rules)


class ResolvePlanRef(Base):
    def test_forms(self):
        self.write("flat/engineering-plan.md", plan_text(ROWS))
        self.write("tracked/plans/core/engineering-plan.md", plan_text(ROWS))
        self.write("tracked/plans/other/engineering-plan.md", plan_text(ROWS))
        self.assertEqual(L.resolve_plan_ref(self.features, "flat")[0], self.features / "flat")
        self.assertEqual(L.resolve_plan_ref(self.features, "tracked/core")[0],
                         self.features / "tracked/plans/core")
        self.assertEqual(L.resolve_plan_ref(self.features, "core")[0],
                         self.features / "tracked/plans/core")
        root, err = L.resolve_plan_ref(self.features, "tracked")
        self.assertIsNone(root)
        self.assertIn("core, other", err)


if __name__ == "__main__":
    unittest.main(verbosity=1)
