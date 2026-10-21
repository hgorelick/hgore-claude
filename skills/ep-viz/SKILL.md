---
name: ep-viz
description: Turns a feature's engineering plan into an HTML page beside the plan, git tracked, that the director can click through — the chunk graph with each chunk's Goal trace, the user journey the plan builds, how the pieces talk, the rules the tests enforce, and every place the plan's picture of the app differs from the code as it is today. Use it whenever the director wants to see a plan rather than read it — right after `/engineering-plan-author`, between `/engineering-plan-review-v2` rounds, before chunk plans are written, or any time they say "show me", "draw it", "visualize the plan", "what does this build", or asks whether a plan's idea of the app is right. Re-running on the same plan updates the same page.
user-invocable: true
---

# EP Viz

Draws an engineering plan (EP) as a page the director can see and click, so a wrong premise about the real app is visible at a glance. The page is a picture of what the plan will build, drawn only from the plan's text and the code as it stands. Where the two disagree, the page says so out loud. That disagreement is the page's most valuable output: the first hand-built page of this kind showed "tapping a search result starts ranking", and the director saw at once that the real app opens the detail page instead. Catching that before chunk plans exist is the job.

The page is a file, `<plan-root>/engineering-plan.html`, committed next to the plan it draws. It travels with the plan through branches and PRs, opens from any checkout, and does not depend on which account a session runs under.

Load `~/.claude/skills/_plan-common/layout.md` for plan resolution and `artifact-design` before writing the page. Take the design guidance from `artifact-design`, not its publish skeleton: this page is a standalone file, so the template carries its own doctype, head, and base reset. Read `references/recipe.md` in this skill for the page recipe and `assets/page-template.html` for the starting file.

## Usage

```
/ep-viz <feature>                # flat layout; tracked → lists tracks, asks
/ep-viz <feature>/<track>        # one specific plan of a tracked feature
/ep-viz <plan-path>              # features/<f>/engineering-plan.md or a tracked path
/ep-viz                          # list every engineering plan, ask which
```

## Argument parsing

Split `$ARGUMENTS` on whitespace. Classify each token, in this order:

- `<feature>/<track>` where `features/<feature>/plans/<track>/engineering-plan.md` exists → that plan root. Test this before the path rule; a track reference contains a `/` but is not a filesystem path.
- Token ends with `.md`, or starts with `./`, `/`, or `features/` → plan path.
- Token matches a directory name under `features/` → resolve its plan roots per `_plan-common/layout.md` § Resolution. Exactly one → use it. Two or more → list the tracks with each plan's `Status:` field and ask which. Do not pick one.
- Otherwise → treated as a feature name; if it resolves to no plan root, stop and report.

No arguments → enumerate `features/*/engineering-plan.md` and `features/*/plans/*/engineering-plan.md`, list each with feature name (plus track, where tracked) and the brief's `Status:` field, and ask which.

Throughout, `<plan-root>` is the directory holding the resolved `engineering-plan.md`. `brief.md` and `decisions.md` live at `features/<feature>/`, never in the plan root. The state slug follows `_plan-common/layout.md` § State-slug derivation: `<feature>__engineering-plan` or `<feature>__<track>__engineering-plan`.

A closed plan (`<!-- Status: closed … -->` marker) still renders. Say in the hero that the plan is closed and shipped.

## The one rule: nothing on the page is invented

Every user-facing behavior the page shows — a screen, a tab, a button, what a tap does, where a flow lands, which text appears — has one of two sources: the plan's text (plan, brief, or decisions) or the code read in this run. A behavior with neither source does not go on the page. "Plausible" UI is the failure mode this skill exists to prevent, because a plausible invention looks exactly like a plan error and hides the real ones.

Where the plan and the code disagree, draw the plan's intended behavior and mark the spot. The marker is visible in place (a flag on the diagram box or table cell) and repeated in the page's "Plan vs app today" section with the plan's words, the code's behavior, and the file that shows it. Never resolve the disagreement yourself and never soften it. The director decides whether the plan or the app is wrong.

Keep a fact ledger while building (recipe § Fact ledger). It is what makes the rule checkable: every behavior on the page has a row, every row has a source, and every `disagree` row has a card on the page.

## Workflow

### Resolve and look for an earlier page

1. Resolve the plan root and slug. Read `<plan-root>/engineering-plan.md`, `features/<feature>/brief.md`, and `features/<feature>/decisions.md` in full.
2. Look for `<plan-root>/engineering-plan.html`. Present → this is a re-run: Read it to its last line, in `offset`/`limit` chunks when it is long. Keep its palette and type tokens for the rebuild, so the director's page keeps its look between runs, and keep its `CONFLICTS` array as the previous run's findings, so the report can say which are new and which cleared. Absent → first run.

### Build the fact ledger

3. Walk the plan and brief once and list every user-facing behavior they state: each screen, tab, control, tap, landing, mode, line of copy, and state. The sources are the brief's Goals and User-facing changes, the plan's Architecture summary, Decisions closure, Invariants, any lifecycle table, and the Chunk index. Each becomes a ledger row with its plan source named by section.
4. For every screen, tab, and control the ledger names, read the real code: the app's navigation layout for the tab bar and route tree, the screen file for each named screen, and the handler behind each tap the page will depict. The plan's Architecture summary and Chunk index name the files that change; start there, then follow the imports to the screens they touch. Record what the code does today beside what the plan says. Mark each row `plan` (new behavior, code has nothing yet), `agree` (plan and code say the same), or `disagree` (the plan describes the current app in a way the code contradicts, or assumes a screen, control, or route that does not exist).
5. A `disagree` row is a finding, not a blocker. Keep building. Every `disagree` row becomes a card in the page's "Plan vs app today" section and a flag at the spot where the page draws it.

### Compose the page

6. Load `artifact-design` for its design guidance. Read `references/recipe.md` and start from a copy of `assets/page-template.html` written to `<plan-root>/engineering-plan.html`. On a re-run, rebuild that file in place. The template carries the token system, the shared diagram vocabulary, the data-driven chunk graph, coverage matrix, detail panel, and disagreement cards. Fill its data arrays from the plan and write the plan-specific sections by hand per the recipe.
7. The always-on sections ship on every run. The content-dependent sections ship only when the recipe's trigger holds for this plan. Drop a section rather than pad it.
8. On a first run for a project, adapt the template's palette and type to the project's own design tokens when it has them, and keep that identity on every later run for the project.
9. Look at the rendered page once, fix what that look shows, and move on. No render loop. A browser tool refuses `file://` URLs, so serve the plan root on `127.0.0.1` for the look and stop the server after. With no browser tool, at least syntax-check and run the page's script with `node`.

### Commit and open

10. The `<title>` is the feature's name as a product name: two to four words, no colon or dash explainer.
11. Commit the page alone on the current branch: `docs(<feature>): draw the engineering plan`, or `docs(<feature>): redraw the engineering plan` on a re-run. On `main`, first create `docs/<feature>-ep-viz` from it. Do not push; the page rides along with whatever PR carries the plan.
12. Run `open <plan-root>/engineering-plan.html` so the page comes up in the director's browser.

## Report

Lead with the page's path. Then one line saying whether the page is new or updated and which plan it reads. Then one line per plan-vs-code disagreement, each naming the spot on the page, the plan's claim, and the app's behavior. No disagreements → one line saying the plan and the app agree everywhere the page checked, and name how many behaviors it checked. Close with one line each for anything incomplete, assumed, or left out, when there is any.

```
features/onboarding-flow/engineering-plan.html (committed, opened in your browser)
Updated page for onboarding-flow, built from the plan as of 2026-10-12.
Plan vs app today:
- Guided search, tapping a result: the plan sends it into ranking; the app opens the item's detail page (app/(tabs)/search/index.tsx).
```

## Voice

Everything the page and the report say to the director is plain and short. Lead with the answer. One idea per sentence. Spell an abbreviation out on first use, "engineering plan (EP)", then use the short form. No internal machinery words on the page (no persona, gate, round, or state-file names). The page names things as a user would see them: "the Search tab", "the invite screen", "Skip", never a component or hook name, except in a code-source citation.

## Never

- Draw a screen, control, or tap outcome that neither the plan nor the code gives.
- Smooth over a disagreement, pick a side, or leave it off the page.
- Put line numbers in the page or the report; cite a file and, when needed, a symbol or a short quoted snippet.
- Publish the page as an Artifact, or write it anywhere but `<plan-root>/engineering-plan.html`.
- Edit the plan, brief, decisions, or any project file other than the page itself.
