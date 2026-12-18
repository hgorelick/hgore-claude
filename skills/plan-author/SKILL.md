---
name: plan-author
description: Writes or rewrites one per-chunk implementation plan under `features/<feature>/implementation/` (or `.scratch/`), applying structural lint, brief-conformance, and ground-truth verification at write time rather than review time. Run once per cycle, then `/plan-review-v2`. Sister to `/brief-author` and `/engineering-plan-author`.
user-invocable: true
---

# Chunk plan author

Produces or rewrites a per-chunk implementation plan. This is the layer where `/plan-review-v2` thrash concentrates most. Front-loading verification at write time is supposed to land the plan at `/plan-review-v2` with single-digit findings, not five rounds of arbitration.

## Inputs

- `$ARGUMENTS`:
  - `<feature>/<chunk-slug>` — the chunk plan to author. Resolves to `<plan-root>/implementation/<NN>-<chunk-slug>.md` (the `<NN>-` creation-index prefix is auto-assigned — see [Creation index](#creation-index)); a bare `<chunk-slug>` matches an existing file by globbing `<chunk-slug>.md` or `[0-9]*-<chunk-slug>.md`. Required (unless free-standing path is given).
  - `<feature>/<track>/<chunk-slug>` — a chunk of a **tracked** feature (one whose engineering plans live under `features/<feature>/plans/<track>/`). See below.
  - OR `<absolute-or-relative-path>.md` — for `.scratch/` plans or other locations.
  - `--draft` — quick-exploration mode; skip Plan-lint, Ground-truth audit, and the Prose-Density gate. The Concern gate STILL runs in `--draft` mode (self-disclosed multi-concern bundling is a fatal scope error).
  - `--no-worktree` — (worktree.sh repos only) skip **Plan-worktree provisioning** and author in the current checkout. Use when you deliberately want the plan written in place — e.g. you are already set up in the tree you want it to land in, or you are consciously not using a per-plan branch.
  - `--index <NN>` — the creation index for a new plan, used in place of the computed one. `/parallel-plan-author` passes it, because plans authored at once in separate worktrees would otherwise all compute the same next index. Ignored when the plan already has an index (see [Creation index](#creation-index) § Reuse).

**The author runs once per cycle.** It produces the first draft; the next step in the cycle is to run `/plan-review-v2`, and the session agent then applies its findings — plus your blocker resolutions — directly to the chunk plan. The author is not re-invoked to apply changes. There is no `--rewrite` flag. When the target chunk plan already exists on disk or its author sidecar is present, invoke `/plan-author <feature>/<chunk-slug>` again only for an explicit clean-slate re-author (ask in plain language); that fresh run treats the existing file as a carry-forward constraint (see Source ingest), reuses the creation index, and does not re-introduce a defect class the user already closed.

## Plan-root resolution

Read `~/.claude/skills/_plan-common/layout.md` before resolving the argument. A feature is **flat** (engineering plan and `implementation/` directly under `features/<feature>/`) or **tracked** (one of each per track under `features/<feature>/plans/<track>/`). If the engineering plan that indexes this chunk carries the `/ep-close` closure marker (`Status: closed` frontmatter), refuse: a closed plan is implementation complete and accepts no new chunks — the scope routes to an open sibling track, a new track, or a new feature (layout.md § Closed engineering plans). Throughout this skill, **`<plan-root>`** is the directory holding the engineering plan that indexes this chunk — `features/<feature>/` when flat, `features/<feature>/plans/<track>/` when tracked. `brief.md` and `decisions.md` always live at the feature root and are shared by every track.

A two-token `<feature>/<x>` argument is a chunk reference unless `features/<feature>/plans/<x>/engineering-plan.md` exists. A bare `<chunk-slug>` globs both layouts; ambiguity across tracks is reported with the track names, never silently resolved.

**`<ep-slug>`** names the state files of the engineering plan that indexes this chunk: `<feature>__engineering-plan` when flat, `<feature>__<track>__engineering-plan` when tracked. It is the plan root's slug, not the chunk's. When reading engineering-plan **review** state, fall back to the legacy bare `<feature>.json` if the canonical name is absent (see `_plan-common/layout.md` § Migration note).

## Sidecar location

`~/.claude/cache/author-state/<slug>.json` for chunks under `features/`. Slug derivation follows `_plan-common/layout.md` § State-slug derivation — the artifact path relative to `features/`, minus the `plans/` and `implementation/` segments, `/` → `__`: `<feature>__<chunk-slug>` when flat (e.g., `user-profile-sync/orphan-cleanup-hardening` → `user-profile-sync__orphan-cleanup-hardening.json`), `<feature>__<track>__<chunk-slug>` when tracked (e.g., `team-chat/chat-core/chat-vocabulary` → `team-chat__chat-core__chat-vocabulary.json`).

For free-standing `.scratch/<name>.md` plans, slug is `scratch__<name>` where `<name>` is the path basename without the `.md` extension (e.g., `.scratch/orphan-bug.md` → `scratch__orphan-bug.json`). For git-tracked `fixes/<name>.md` one-off bug-fix plans, slug is `fixes__<name>` (e.g., `fixes/issue151-silent-refresh.md` → `fixes__issue151-silent-refresh.json`); `fixes/` plans are treated as brief-less exactly like `.scratch/` (no parent feature/brief). For other free-standing paths, slug is `scratch__<sanitized-name>` where `<sanitized-name>` replaces path separators with `__` and strips the `.md` extension.

Same derivation rule as `/plan-review-v2`'s state file, by design — both skills read/write the same slug for the same artifact.

The reviewer skill `/plan-review-v2` consults this sidecar to skip re-prosecuting verified claims and to read `introduced_identifiers`.

---

## Creation index

Implementation plans are written to disk with a **creation-index filename prefix** so a directory listing shows the order they were authored in at a glance:

```
<plan-root>/implementation/
  01-schema-migration.md
  02-wikidata-qid-backfill.md
  03-cascade-direction-neutral.md
```

- **The prefix is a glance-ordering affordance, not identity.** The slug stays prefix-free *everywhere else*: the H1 (`# Chunk: \`cascade-direction-neutral\``), the `**Slug:**` line, the sidecar key (`<feature>__<chunk-slug>.json`), the engineering-plan chunk-index row, every `decisions.md` citation, and the PR branch. Only the on-disk filename carries `<NN>-`. `/plan-lint` strips the prefix before deriving the slug, so the position-encoded-slug rule still rejects a number that leaks into the *identity*.
- **Format:** two-digit zero-padded, monotonically increasing per feature in authoring order — `01`, `02`, … `99`. Zero-padding keeps the lexical `ls` sort aligned with numeric order. (A feature that exceeds 99 chunks pads to three digits from the point of overflow.)
- **Assignment (new plan):** glob `<plan-root>/implementation/*.md`; the next index is `max(highest existing prefix, plan-file count) + 1`, zero-padded. The count term keeps the number sensible even when some plans in the folder are still bare (un-backfilled). Indices are **per plan root**, not per feature: two tracks of the same feature each start at `01`, because the prefix orders a directory listing and each track has its own. When `--index <NN>` was passed, use it instead of computing one. Record it in the sidecar's `creation_index`.
- **Reuse (re-authoring an existing plan):** the index is assigned once, at first creation, and is **stable for the life of the chunk** — never renumbered. When a plan file for this slug already exists, write back to its *current* filename (read `creation_index` from the sidecar, or take the prefix already on the file). A re-authoring run that lands NEEDS_USER_INPUT writes the partial draft back to that same filename.
- **Legacy / unprefixed files:** a plan authored before this convention keeps its bare `<chunk-slug>.md` name — re-authoring writes back to the existing filename and never renames it. Migrating old plans to the `<NN>-` convention is a separate, wholesale one-off (a backfill ordered by git history), not something this skill does lazily.
- **Scratch plans are not indexed.** `.scratch/<name>.md` plans are free-standing exploration with no feature ordering; they keep their bare `<name>.md` filename, and the sidecar omits `creation_index`.

---

## Workflow

```
State load (deterministic; ~5 seconds)
  ├─ mkdir -p ~/.claude/cache/author-state (Write does not auto-create parents;
  │   the reviewer-side machinery only creates ~/.claude/cache/review-state)
  ├─ Read author sidecar at ~/.claude/cache/author-state/<slug>.json
  ├─ Read review state at ~/.claude/cache/review-state/<slug>.json (warm carry-forward)
  ├─ Read engineering-plan-author sidecar at ~/.claude/cache/author-state/<ep-slug>.json
  │   (must exist — engineering plan must be CLOSED before chunk authoring; see Hard rules)
  ├─ Read engineering-plan reviewer state at ~/.claude/cache/review-state/<ep-slug>.json
  │   (consulted by the Concern gate's carry-forward consultation if a refusal pattern matches)
  └─ Determine cold vs warm mode

Plan-worktree provisioning (when a bootstrap script exists; deterministic; plain `git worktree add` off origin/main — the script itself is NOT used)
  ├─ No-op (author in place) when: --no-worktree, .scratch/ plan, already inside a linked worktree, or no worktree bootstrap script
  ├─ SLUG = the chunk's prefix-free slug; reuse .worktrees/<SLUG>-plan if it exists on branch <SLUG>-plan; else create off origin/main
  │   (git fetch origin main; git branch --no-track <SLUG>-plan origin/main; git worktree add .worktrees/<SLUG>-plan <SLUG>-plan)
  ├─ Re-anchor cwd to the worktree — every read below (authority stack, read-set, sibling plans)
  │   AND the final plan write happen there; the sidecar + temp drafts stay at their ~/.claude/cache + /tmp paths
  └─ Cold-create fallback: if the fresh worktree lacks the authority stack (brief/EP unmerged), read it from the
      invocation checkout and SOFT-note that brief/EP/decisions must land on main (or ride along in this plan's PR)

Source ingest (deterministic; ~60 seconds — runs inside the plan worktree when provisioned)
  ├─ Read brief.md (HARD-blocking)
  ├─ Read engineering-plan.md TARGETED (HARD-blocking, AND must be at CLOSED status — author skill refuses
  │   to run if engineering-plan-author sidecar shows last verdict was APPROVED or NEEDS_USER_INPUT);
  │   large EP → heading-map grep + section-range Reads of the authority sections, not a full-file Read
  ├─ Locate THIS chunk's row in the chunk index; extract description and row index
  ├─ Read decisions.md (every entry; chunk plans cite decisions, never inline rationale)
  ├─ Read residuals.md beside the engineering plan, when present: the open rows under this chunk's
  │   heading, the Plan-wide rows naming it, and the Manual gates rows of any gate this chunk's PR
  │   is the first to exercise — each one is disposed in §Carried residuals
  ├─ Read existing chunk plan (warm mode)
  ├─ Read every file the chunk's "Read first" list cites (the chunk's read-set)
  ├─ Read CLAUDE.md, MEMORY.md, project memory
  ├─ Read schema.prisma, operations.graphql, sibling chunk plans for shape consistency
  └─ Build invariants ledger, identifier ledger, decisions ledger

Dependency gate (deterministic; HARD-blocking)
  └─ Any dep not merged on origin/main → refuse DEPS_UNMERGED; no plan file written

Concern gate (deterministic — HARD-blocking unless carry-forward applies)
  ├─ Extract chunk description from the engineering-plan chunk index row located in Source ingest
  ├─ Apply ONE structural check against the description:
  │     - Self-disclosure: /\b\d+-concern\b|\bN-concern\b|\bbundle\b|\bbundling\b/i
  ├─ No match → concern_gate_status = "passed"; proceed to Draft. Semantic concern judgment
  │   happens in /plan-review-v2 (the halved-work test); the deterministic gate intentionally does not pattern-match conjunctions, comma lists, or
  │   multi-clause descriptions, which fire false-positives on legitimate prose
  │   (e.g., "extract helper used in 12 sites and migrate callsites" is one concern but
  │   contains " and "; "add fieldA, fieldB, fieldC to User model" is one schema change).
  ├─ Match → consult carry-forward (see "Concern-gate carry-forward consultation" below)
  │   BEFORE refusing. If carry-forward applies, set concern_gate_status = "carried_forward",
  │   log the source, and proceed.
  └─ Match AND no carry-forward applies → refuse with class CONCERN_GATE_FAILED + the
      three actionable resolution paths (chunk-index rewrite preferred, decisions-closure row,
      reviewer re-run). The verdict surfaces them; the user picks one.

Draft (LLM judgment; main thread)
  ├─ Mirror Factoring Contract template (sections: Goal, Brief link, Context pack, Conventions,
  │   Factoring Contract — Owns / Contracts changed / Tests to add / Invariant classes touched
  │   / Acceptance criteria, Kill criteria, Review checklist, Out of scope)
  ├─ Size §Owns against the review-complexity budget BEFORE writing the rest
  ├─ §Kill criteria states ≥1 falsifiable stop condition
  ├─ §Owns enumerates files the chunk owns; every owned file has a one-line description
  ├─ §Contracts changed lists new types/functions/schema-fields/operations the chunk introduces
  ├─ §Tests to add states proof obligations, not test cases: each row is one behavior that must be
  │   proven, the observable that fails on a wrong implementation, and the input range or boundary
  │   the proof must cover. The implementer writes the cases under TDD. Name a literal case only when
  │   the value itself is the contract (a measured threshold, a past-regression input, a fixed set).
  │   Never pre-commit to test paths per `P-CHUNK-TEST-PATHS`
  ├─ §Acceptance criteria is verifiable (npm test passes, npm run typecheck passes, specific commands)
  ├─ §Review checklist is short — calls out the load-bearing things a reviewer must verify
  ├─ §Out of scope cites decisions.md entries that defer adjacent work
  └─ Emit first draft to in-memory buffer (not yet written to disk)

Brief-conformance gate (mandatory when parent feature exists; HARD-blocking; runs BEFORE Plan-lint;
  │   SKIPPED for .scratch/ plans)
  ├─ Materialize in-memory draft to ~/.claude/cache/author-state/<slug>-DRAFT.md
  ├─ Spawn Brief-conformance Prosecutor (see _review-common/brief-conformance-prosecutor.md)
  ├─ HIGH HARD finding → hard refusal; partial-draft written with `Status: needs-user-input`
  ├─ MEDIUM HARD findings → partial-draft written; user adjudicates
  └─ `brief_conformance_check: passed` → proceed to Plan-lint

Plan-lint gate (deterministic, HARD-blocking)
  ├─ Write in-memory draft to /tmp/<slug>-draft-<timestamp>.md
  ├─ Bash: `python3 ~/.claude/skills/plan-lint/lint.py /tmp/<slug>-draft-<timestamp>.md`
  ├─ Capture stdout + exit code into sidecar
  ├─ Failures HARD-blocking — fix locally and re-lint up to 2x; structural failures surface
  │   as STRUCTURAL_LINT_FAILED
  └─ Delete temp file

Ground-truth audit (`_author-common/ground-truth-protocol.md`)
  ├─ Tokenize draft for V1-V5 claims (V1 anchors are heavy at chunk-plan layer)
  ├─ V1 — every path:line, every §heading anchor, every line range
  ├─ V2 — every helper, type, constant, schema field, GraphQL operation, test pattern reference;
  │   classify each as carve-out (introduced by THIS chunk) or anchor (must verify)
  ├─ V3 — counts, ordering, presence of constraints
  ├─ V4 — brief Goal quotes, decisions.md citations, engineering-plan §heading citations,
  │   CLAUDE.md / project-memory rule citations
  ├─ V5 — external API shape claims (rare at chunk-plan layer; usually project-wrapper level)
  └─ Apply outcomes; write sidecar audit log

Prose-Density gate (deterministic — runs unconditionally after Ground-truth audit; skipped only in --draft)
  ├─ Compute three sub-metrics over the draft AS IT WILL BE WRITTEN TO DISK:
  │     - bytes_per_line_avg across §Conventions + §Tests to add + §Acceptance criteria
  │     - bullet_word_count_max anywhere in the document
  │     - parenthetical_nesting_depth_max anywhere in the document
  ├─ Any threshold breach → file PROSE_DENSITY_EXCESS (single class, sub-metric named in payload)
  ├─ Consult carry-forward (decisions.md row arbitrating density for this chunk)
  └─ Refuse with PROSE_DENSITY_EXCESS OR proceed to verdict emission

Verdict emission (two-state; the plan write lands inside the plan worktree when provisioned)
  ├─ Resolve the on-disk filename (see Creation index): if a plan file for this slug already exists,
  │   write back to its current name (prefixed or bare — never rename); else it is new — assign the
  │   next per-plan-root index → <plan-root>/implementation/<NN>-<chunk-slug>.md (scratch plans: <name>.md, no index)
  ├─ APPROVED: write chunk plan with NO `Status:` frontmatter (the binary mid-cycle convention) + persist sidecar (incl. creation_index) + render verdict
  └─ NEEDS_USER_INPUT: write partial draft with `Status: needs-user-input` and inline `## Pending blockers` + persist sidecar (incl. creation_index) + render verdict
```

In `--draft` mode the Plan-lint, Ground-truth audit, and Prose-Density gate stages are skipped. The Concern gate STILL runs even in `--draft` (self-disclosed multi-concern bundling is a fatal scope error that does not get to defer behind the flag).

---

## State load

Read the author sidecar. Schema:

```json
{
  "feature": "<feature>",
  "chunk_slug": "<slug>",
  "creation_index": <int>,
  "artifact_path": "<plan-root>/implementation/<NN>-<chunk-slug>.md",
  "plan_worktree": {
    "action": "created | reused | in-place",
    "path": "<.worktrees/<SLUG>-plan or null when in-place>",
    "branch": "<<SLUG>-plan or null when in-place>",
    "in_place_reason": "--no-worktree | already-in-linked-worktree | scratch-plan | no-bootstrap-script | null",
    "authority_stack_from": "worktree | invocation-checkout (cold-create fallback)"
  },
  "authoring_mode": "ship | draft",
  "ground_truth_at": "<ISO 8601 UTC>",
  "invocation_number": <int>,
  "last_plan_sha256": "<hex>",
  "concern_gate_status": "passed | refused | skipped | carried_forward",
  "concern_gate_carry_forward_source": {
    "source": "review_state | author_state | decisions_closure",
    "source_path": "<verbatim path or `## Decisions closure` row>",
    "source_blocker_id": "<id or null when source is decisions_closure>",
    "carry_forward_until_round": <int>,
    "user_decision": "<verbatim>"
  },
  "plan_lint_status": "PASS | FAIL",
  "plan_lint_log": "<verbatim>",
  "claims_total": <int>,
  "claims_verified": <int>,
  "claims_verified_softened": <int>,
  "claims_corrected": <int>,
  "claims_dropped": <int>,
  "claims_restructured": <int>,
  "claims_skipped_carveout": <int>,
  "introduced_identifiers": [...],
  "ground_truth_model": "<model the verification batches ran on — haiku unless inline>",
  "ground_truth_log": [...],
  "prose_density": {
    "ran": true | false,
    "bytes_per_line_avg": <float>,
    "bullet_word_count_max": <int>,
    "parenthetical_nesting_depth_max": <int>,
    "overgrown_bullets": [
      {"section": "<Conventions|Tests to add|Acceptance criteria|...>", "bullet_anchor": "<first 8 words verbatim>", "word_count": <int>, "byte_count": <int>}
    ],
    "deeply_nested_sentences": [
      {"section": "<...>", "bullet_anchor": "<first 8 words verbatim>", "depth": <int>}
    ],
    "threshold_breached": ["bytes_per_line" | "bullet_word_count" | "nesting_depth" | ...],
    "carry_forward_source": {
      "decisions_md_row_decision_column": "<verbatim or null>",
      "resolution_column": "<verbatim or null>"
    } | null,
    "verdict": "passed" | "excess" | "carried_forward" | "skipped",
    "skipped_reason": "--draft" | null
  },
  "conformance_gate_model": "<model pinned for the Brief-conformance gate, or null if the gate did not run>",
  "authoring_residual": [...],
  "prior_blockers": [
    {
      "blocker_class": "<class>",
      "path_or_section": "<verbatim>",
      "summary": "<verbatim>",
      "raised_in_round": <int>,
      "current_reclassification_justification": "<optional>"
    }
  ],
  "recently_resolved_blockers": [
    {
      "blocker_class_when_resolved": "<class>",
      "path_or_section": "<verbatim>",
      "summary": "<verbatim>",
      "resolved_in_round": <int>,
      "user_decision": "<verbatim>",
      "carry_forward_until_round": <int>
    }
  ],
  "verdict": "APPROVED | NEEDS_USER_INPUT | DRAFT_EMITTED"
}
```

`prior_blockers` / `recently_resolved_blockers` mirror the reviewer state schema in `~/.claude/cache/review-state/` so `/explain-blockers` parses author-state with the same parser. `CONCERN_GATE_FAILED` blockers land in `prior_blockers` alongside the universal classes (`OPEN_QUESTION`, `FIX_INTRODUCED_PREMISE_INVERSION`, `STRUCTURAL_LINT_FAILED`, `REPO_STATE_DRIFT`). Only HIGH+ findings land here; LOW findings under the polish floor stay in `authoring_residual`. `DRAFT_EMITTED` is set when `--draft` is passed; Plan-lint, Ground-truth audit, and the Prose-Density gate are skipped, the chunk plan IS written to disk with NO `Status:` frontmatter, the sidecar's `authoring_mode: "draft"` carries the load-bearing draft signal that downstream skills consult (authoring without `--draft` produces a hardened plan; the author is not re-run to harden). `NEEDS_USER_INPUT` is set when one or more HIGH+ blockers remain; the partially-improved chunk plan IS written to disk with frontmatter `Status: needs-user-input` AND an inline `## Pending blockers` section listing each unresolved finding verbatim (so the user knows what to resolve; the session agent then applies the resolutions directly to the plan and clears the `Status:` line — the author is not re-invoked).

Also read the review-state at `~/.claude/cache/review-state/<slug>.json`. Its `recently_resolved_blockers` list is warm-mode carry-forward — re-introducing a defect class the user closed is `FIX_INTRODUCED_PREMISE_INVERSION`.

Also read the engineering-plan-author sidecar `~/.claude/cache/author-state/<ep-slug>.json`. **The chunk-plan author refuses to run if the engineering-plan-author's last `verdict` is not `CLOSED`.** Per the engineering-plan-review-v2 verdict semantics, `APPROVED` means the engineering plan is shape-correct but cross-chunk decisions remain undecided — authoring chunk plans against an APPROVED engineering plan re-introduces every IMPLEMENTABILITY_GAP into the chunk, which is exactly the thrash this skill exists to prevent. Load its `introduced_identifiers` — the EP's distilled cross-chunk contract surface (the type, table, flag, enum, and shared-module-file names the engineering plan introduces). This list is authoritative for cross-chunk contracts and is what makes the targeted engineering-plan read in Source ingest safe: the chunk plan honors every contract without ingesting sibling-chunk prose. A contract this list names that the sections you read do not cover is the one trigger for widening the read.

---

## Plan-worktree provisioning (when your project provides a worktree bootstrap script; runs after State load, before Source ingest)

Follows `~/.claude/skills/_author-common/authoring-worktree.md` — the same convention `/brief-author` and `/engineering-plan-author` apply at their layers.

- **Extra no-op condition beyond that file's universal three.** The plan is a `.scratch/<name>.md` plan — `.scratch/` is gitignored, so it has no git home to put on a branch. (`fixes/<name>.md` plans ARE git-tracked, so they DO get a plan worktree.)
- **Worktree identity.** Deterministic, per-plan (one worktree per chunk plan, named for the plan's prefix-free slug — the same slug `/execute-plan` uses for its branch — plus a `-plan` suffix). Let `SLUG` = the chunk's prefix-free slug (the H1 / `**Slug:**` slug, not the `NN-` filename prefix).
  - **`features/<feature>/…` plan (flat or tracked):** `WT_NAME` = `BRANCH` = `<SLUG>-plan`.
  - **`fixes/<name>.md` plan:** `WT_NAME` = `BRANCH` = `<name>-plan` (the plan's basename slug).
  The `-plan` suffix keeps this worktree and branch distinct from `/execute-plan`'s implementation `<SLUG>` worktree/branch, so authoring a plan and implementing it never collide.
- **Refusal classes.** Step 1 collision → `PLAN_WORKTREE_COLLISION`. Step 2 branch-exists → `PLAN_BRANCH_EXISTS`.
- **What re-anchors.** All authority-stack reads, read-set reads, sibling-plan reads, the Brief-conformance gate's `{brief_path}`/`{decisions_path}` substitutions, and the final plan write. The sidecar (`~/.claude/cache/author-state/<slug>.json`), the DRAFT materialization (`~/.claude/cache/author-state/<slug>-DRAFT.md`), and the Plan-lint temp (`/tmp/<slug>-draft-<timestamp>.md`) keep their absolute paths.
- **Cold-create fallback.** Authority stack is `brief.md` / `engineering-plan.md` / `decisions.md`. Record `plan_worktree.authority_stack_from: "invocation-checkout (cold-create fallback)"`. Sibling chunk plans authored on their own `-plan` branches are visible here only once merged to `main`; an unmerged sibling this plan references is read from the invocation checkout the same way, or surfaced as a SOFT note if absent (mirror of `/execute-plan`'s not-yet-merged plan-file handling).

### Sidecar `artifact_path`

`artifact_path` stays the logical, repo-relative path (`<plan-root>/implementation/<NN>-<chunk-slug>.md`) that downstream skills resolve by slug; the physical worktree location is recorded separately in `plan_worktree`.

### After authoring

`/plan-author` does not commit, push, or open a PR — the plan file simply lands on the `<SLUG>-plan` branch in the worktree. Run `/plan-review-v2` from inside the plan worktree (the plan and its authority stack resolve there), then commit + `/open-pr` when clean. Merge the plan PR and tear the worktree down with `/merge-and-cleanup <WT_NAME>`. The plain worktree has no dev stack, so its stack teardown is a guarded no-op.

---

## Source ingest

Hard requirements:
- `features/<feature>/brief.md` exists.
- `<plan-root>/engineering-plan.md` exists, and its chunk index contains this chunk's slug. Under the tracked layout, a slug indexed by a *different* track means the argument named the wrong track — stop and report, rather than authoring the chunk into a plan that does not sequence it.
- Engineering-plan-author sidecar `verdict == "CLOSED"` (or sidecar absent — cold mode is acceptable in early development; warn in verdict).
- The chunk's row in the engineering-plan chunk index exists, with a one-concern description.

Read in this order:

1. `features/<feature>/brief.md` — Goals/Non-goals.
2. `<plan-root>/engineering-plan.md` — **read it targeted, not full-file.** These EPs run 100–290KB; a full-file Read loads ~30–75k tokens to use a fraction. First `grep -nE '^## ' <plan-root>/engineering-plan.md` for the H2 heading-line map and `wc -l` for its length. If it is ≤ ~800 lines, Read it whole — targeting overhead isn't worth it at that size. Otherwise Read only these sections by their `[heading-line, next-H2-line)` ranges — the authority the chunk is written against: `## Goal scope`, `## Brief mapping`, `## Architecture summary`, `## Chunk index`, `## Dependency graph`, `## Decisions closure`, `## Invariants`, `## Enumerations (inherited)`, `## Out of scope`. From them extract this chunk's index row, the dependency graph (which sibling chunks ship before this one), the decisions-closure entries the chunk relies on, and the invariants it enforces. Widen the read to another section only when this chunk's index-row description, an invariant it enforces, or an `introduced_identifiers` entry (loaded at State load) names that section or a contract it defines — a field-precedence rule, a manual gate, a threat. The `introduced_identifiers` list is the authoritative cross-chunk contract surface; a contract it names that the sections above do not cover is the trigger for a wider read, not a blanket full-file fallback.
3. `features/<feature>/decisions.md` — every entry the chunk plan will cite.
3a. `<plan-root>/residuals.md`, when present — the carried review findings this chunk owns (`features/README.md` § Carried residuals). Every open row under this chunk's heading, every Plan-wide row naming it, and every Manual gates row for a gate this chunk's PR first exercises gets a row in §Carried residuals.
4. Existing chunk plan (when re-authoring) — current §Owns, §Contracts, etc. are a carry-forward constraint. A mid-cycle `Status: needs-user-input` plan is resolved by the session agent applying blocker resolutions directly, not by re-running this skill.
5. Every file in the chunk's planned "Read first" list — the implementer's read-set is the chunk's anchor surface; the author must have read all of it.
6. `CLAUDE.md` (project conventions, business rules); `MEMORY.md` + relevant project memory.
7. `backend/prisma/schema.prisma` (if backend chunk) or `mobile/src/graphql/operations.graphql` (if frontend chunk).
8. Sibling chunk plans in `features/*/implementation/*.md` and `features/*/plans/*/implementation/*.md` — for shape, tone, density, depth-of-prescription consistency.

Build:
- **Invariants ledger** — every brief Goal + every engineering-plan invariant the chunk enforces.
- **Identifier ledger** — every existing identifier the chunk references (functions, types, schema fields, helpers, test patterns from sibling tests). Each gets a verification source.
- **Decisions ledger** — every decisions.md entry the chunk cites.

---

## Dependency gate

A plan is written against `origin/main` as it stands. Work that has not merged has no settled shape to plan against, so a plan never depends on it. This gate runs after Source ingest and before the Concern gate. It refuses `DEPS_UNMERGED` and writes no plan file. The sidecar still records the refusal. A plan worktree and branch this run created are removed with `git worktree remove` and `git branch -D`, so the next run starts clean. A reused one stays.

- **Feature chunk.** Run `python3 ~/.claude/skills/_parallel-common/resolve_wave.py <feature-ref> <wave> --mode author` from the main checkout, with the chunk's `Wave` cell as `<wave>`. Read this chunk's row. `hold` → refuse with its `reason`. A plan with no Wave column gets the same check by hand: each Code deps slug, and each `<plan>/slug` ref, counts as merged only when its branch has a merged PR or a non-docs commit on `origin/main` names it. A plan PR never counts.
- **`fixes/` plan.** Before Draft, decide what the fix builds on. If it needs any unmerged work, refuse and name it. That covers an open PR's changes, a file only an open PR adds, a file an open PR rewrites that the fix also edits, and an unmerged chunk. Check each candidate with `gh pr view <N> --json state`. The drafted `**Depends on:**` line reads `—` or `none`, optionally followed by a parenthetical citing work already merged on `main`.
- **The refusal names the way forward.** List each unmerged dep with its PR. The plan is authored once they merge.

---

## Concern gate

Deterministic check against the chunk's description, extracted from the engineering-plan chunk-index row matching this slug (located in the Source-ingest stage). The gate runs before Draft. Only ONE pattern triggers refusal — self-disclosure. Concern judgment otherwise is semantic: `/plan-review-v2` applies the halved-work test to the drafted Goal sentence and §Owns set.

### Refusal pattern (match invokes carry-forward consultation; absent carry-forward, the gate refuses)

**Self-disclosure of bundling.** Description matches `/\b\d+-concern\b|\bN-concern\b|\bbundle\b|\bbundling\b/i`. Example: "Orphan-cleanup hardening (4-concern bundle)". This is the author actively admitting the chunk is multi-concern; no false-positive case exists for an author writing "this is a 4-concern bundle" while meaning a single chunk.

### Patterns not enforced by this gate

` AND ` conjunctions, comma-separated noun phrases, `+`-separators, and multi-clause descriptions do not auto-refuse — each has a high false-positive rate on legitimate prose:

- "Extract helper used in 12 sites and migrate callsites" is one concern (the migration is incomplete without the extraction).
- "Add fieldA, fieldB, fieldC to the User model" is one schema change with three named columns.
- "Schema migration: drop column X; backfill column Y; add index Z" describes one mechanical change with three named ripples.

Concern judgment for these cases is semantic, not syntactic. Apply the **halved-work test** while drafting (see Drafting rules). `/plan-review-v2` runs it independently on every chunk.

### Carry-forward consultation

Run only on a self-disclosure match. The decision is deterministic: carry-forward applies, or it does not. Three sources are checked, in order; the first match wins.

1. **Engineering-plan reviewer state.** Read `~/.claude/cache/review-state/<ep-slug>.json`. In `recently_resolved_blockers`, find an entry where ALL of:
   - `path_or_section` substring-matches one of: the chunk slug; the chunk-index row's verbatim description; or `chunk-index row N` where N is the row's index position.
   - `blocker_class_when_resolved` is one of `CONCERN_GATE_FAILED`, `CHUNK_BUNDLE`, `MULTI_CONCERN`, `CONCERN_FACTORING` — OR `summary` contains both a concern-family keyword (`bundle`, `concern`, `factoring`) and a resolution-direction keyword (`accept`, `bound`, `keep`, `retain`, `reaffirm`).
   - `carry_forward_until_round >= current_invocation_number` (cross-side number-line mapping per `_author-common/principles.md` § Author invocation vs reviewer round).

2. **Engineering-plan-author state.** Read `~/.claude/cache/author-state/<ep-slug>.json`. Apply the same three-condition match against ITS `recently_resolved_blockers`.

3. **Engineering-plan decisions-closure scan.** Read the engineering plan's `## Decisions closure` section (already in memory from Source ingest). A row carries forward when ALL of:
   - The `Decision` column substring-matches the chunk slug or the row's verbatim description.
   - The `Resolution` column starts with `bound` (case-insensitive), AND if the row cites a `decisions.md` entry, that entry is still Active-bound — not `superseded`/`obsolete` (a stale EP row citing a since-retired decision does not carry forward; per `~/.claude/skills/_review-common/principles.md` § What counts as a bound entry).
   - The `Resolution` column contains a concern-family keyword (`bundle`, `multi-concern`, `mutually load-bearing`, `transactional invariant`, `theme-unified`).

If any source matches, set `concern_gate_status: "carried_forward"`, populate `concern_gate_carry_forward_source` with the source kind, path/citation, blocker id (when applicable), `carry_forward_until_round`, and the user's decision verbatim. Proceed to Draft.

If no source matches, refuse. Emit `CONCERN_GATE_FAILED` with:
- The exact phrase that triggered the refusal.
- The three actionable resolution paths, in preference order:
  1. Rewrite the engineering-plan chunk-index row description to single-concern phrasing citing the decision (preferred — most durable).
  2. Add an explicit `## Decisions closure` row arbitrating the bundle, with `bound` status and a concern-family keyword in the resolution.
  3. Re-run `/engineering-plan-review-v2` to record the arbitration in the reviewer state's `recently_resolved_blockers`.

---

## Draft

Mirror this section template:

```markdown
# Chunk: `<chunk-slug>` — <one-concern description>

**Slug:** `<chunk-slug>`
**Feature:** <feature>
<!-- Status frontmatter is OPTIONAL and binary. Set to `needs-user-input` only when the chunk plan is mid-cycle (auto-managed by /plan-author NEEDS_USER_INPUT path). Otherwise omit entirely. Lifecycle states (in-progress, merged, verified) are derived from branch / PR / merge state, not frontmatter. -->
<!-- Status: needs-user-input -->  <!-- only when mid-cycle -->

**PR:** —
**Depends on:** `<sibling-chunk-slug>` (if applicable, from engineering-plan dependency graph)
**Brief:** [`../brief.md`](../brief.md) · **Engineering plan:** [`../engineering-plan.md`](../engineering-plan.md)
<!-- Tracked layout: the engineering-plan link is unchanged (still one level up), but the
     brief sits two levels higher — use [`../../../brief.md`](../../../brief.md). -->


> This plan is derived from the engineering plan, which is derived from the brief. If you can't restate this chunk's purpose in terms of a brief Goal or User-facing change, stop and re-read both before continuing.

## Goal

<One-sentence statement of what this chunk ships. ONE concern. Verifiable.>

## Brief link

- **Goal:** <verbatim brief Goal quote> — <how this chunk advances it>
- **Scope exclusion honored:** <verbatim quote from the brief's Scope buckets, with its bucket named> — <how this chunk respects it>

## Context pack

**Read first:**
- <every file the implementer must read; each entry has a one-line WHY>

**Reference:**
- <less-critical files the implementer may consult>

**Conventions / patterns to follow:**
- <byte-format pinned conventions; ground-truthed against existing code or explicitly chunk-introduced>

## Factoring Contract

### Owns
- `<file-path>` — <what this file does post-chunk; one line>
- ...

### Contracts changed
- <new type / new function / new schema field / new GraphQL operation / new exported constant>
- ...

### Tests to add
<Proof obligations, not test cases. One row per behavior the chunk changes: what must be
proven, the observable that fails on a wrong implementation, and the input range or
boundary the proof covers ("every value in X", "at and past the limit"). The implementer
writes the cases, fixtures and helpers under TDD. A literal case belongs here only when the
value is the contract.>
- <behavior that must hold> — fails if <observable on a wrong implementation>; covers <range or boundary>
- ...

### Invariant classes touched
<From the project's `features/lint-config.json`. `none` is valid and common; an absent
field is not — silence and `none` are different claims, and the cap is uncheckable
without one. A class counts only when this chunk adds, removes, weakens, or
strengthens an invariant in it; editing code that happens to sit in that domain
does not.>
- `none`   <!-- OR: `<class>` — <what changes about the invariant> -->

### Acceptance criteria
- [ ] <verifiable criterion>; verify with `<command>`
- ...

## Kill criteria

<Pre-stated conditions under which this chunk STOPS and returns to planning. At
least one, falsifiable, checkable before the chunk is half-built. Acceptance
criteria say when it is done; these say when it was wrong. A risk you intend to
mitigate is not a kill criterion — that belongs in the engineering plan's Risks
section, as does any condition that would abandon the whole feature.>

- [ ] <condition with a threshold, named test, gate, or command>
- ...

## Review checklist

- [ ] <load-bearing thing the reviewer must hand-verify>
- ...

## Carried residuals

<Only when residuals.md has open rows for this chunk; omit the section otherwise.>

| Residual | Disposition |
|---|---|
| <row text, verbatim> | <fixed — §<section> \| settled — <EP §heading or decisions.md entry> \| moved — <owner, per decisions.md entry>> |

## Out of scope

| Item | Where instead |
|---|---|
| <adjacent concern> | <sibling chunk slug \| decisions.md date entry \| explicit out-of-scope> |
```

### Drafting rules — chunk-plan layer

- **Goal sentence is ONE concern.** Apply the halved-work test: if you halved the work in §Owns, would the other half still be a coherent shippable thing? If yes, the chunk is multi-concern; split it. Conjunctions in the Goal sentence are not a refusal trigger — "extract helper used in 12 sites and migrate callsites" is one concern (the migration is incomplete without the extraction); "add field X and the test that proves X" is one concern (the test is not separate work). The halved-work test is what matters, not the surface syntax.
- **Context pack "Read first" is honest.** Every file listed is one the implementer truly must read; gratuitous additions just dilute attention.
- **Conventions are byte-format pinned OR cite an existing pattern.** Conventions like "stderr regex format `^abort: ...`" or "audit-row write inside `prisma.$transaction(async (tx) => { ... })`" are byte-pinned and testable. Conventions like "use good error handling" are useless.
- **§Owns describes file purpose, not implementation steps.** "X.ts owns the orphan-deletion script" is good. "X.ts step 1: parse args; step 2: query orphans; step 3: ..." is implementation prose that drifts as code is written. Steps go in the implementer's head, not the plan body.
- **Compute the outcome on its authoritative signal, not a proxy (basis fidelity).** When your §Goal — or the brief Goal / engineering-plan chunk-index row it delivers — names a distinguished *authoritative signal* the outcome must be judged on ("the classifier verdict", "the restored author links", "judged on the work itself"), your §Owns / §Contracts / §Acceptance must compute it on that signal, not a degraded proxy (a title-pattern heuristic for a classifier verdict; a snapshot count for restored links). This is the write-side mirror of `/plan-review-v2`'s Stage 1 basis-fidelity check and the chunk-layer half of the engineering-plan-layer Scope-fidelity Adversary (the other two parity axes — domain coverage and pipeline timing — live at the engineering-plan layer). The one legitimate exception: the EP row, a bound `decisions.md` entry, or your §Out of scope already committed the proxy and framed it as launch-acceptable — then it is the engineering-plan layer's call, already made, and you implement it as bound. Silently resolving an authoritative-but-underspecified EP row *toward* the proxy is a `SURFACE_PARITY_GAP` the reviewer will file; catch it here instead.
- **§Contracts changed enumerates exports + schema diffs only.** New non-exported helpers don't go here.
- **§Tests describes assertion shape, not test paths.** Per `P-CHUNK-TEST-PATHS`. The test harness layout is the implementer's call.
- **§Acceptance criteria is verifiable by command.** Every box has a `verify with <command>`. The command must exist (`npm test`, `npm run typecheck`, etc.) — verified at ground-truth time.

- **Size §Owns against the review-complexity budget while drafting it, not after.** The project's `features/lint-config.json` sets three axes: weighted file count, subsystems crossed, and invariant classes changed (docs weigh 0, tests weigh 0.5 and never add a subsystem). Two of them — subsystems and invariant classes — have **no exemption path**: over the cap, the chunk splits, and no rationale changes that. Their overflow is a correctness signal rather than a capacity one. Crossing four subsystems says the chunk carries a cross-layer contract the engineering plan never wrote down, and the right response is to find that contract and make it the seam between two chunks. Carrying three invariant classes says a cross-domain interaction is about to be introduced that nobody enumerated.
  Discovering this at lint time means rewriting the plan you just wrote, so run the count while §Owns is still a list. If it overflows, the split usually already exists in the file list — group the paths by subsystem and see which group serves a different concern than §Single concern names. When the project has no `lint-config.json`, this rule does not apply; do not invent thresholds.

- **§Invariant classes touched is a claim, and `none` is the common one.** Declare a class only when this chunk changes an invariant in it — adds, removes, weakens, or strengthens. A chunk that reads an auth-guarded resolver without touching the guard declares `none`. Over-declaring is not a safe default: it burns the two-class cap on chunks that do not need it, and it trains the reader to skim the field. Under-declaring is worse, because the no-exemption cap is what stops a cross-domain interaction from shipping unreviewed. When genuinely unsure whether a change weakens an invariant, declare it and say what changes.

- **§Kill criteria is written before the work, or it is worthless.** Ask what you could learn mid-chunk that would mean this plan is wrong — not "this might be slow" but the threshold past which slow means re-planning. Each criterion is falsifiable and checkable early: a threshold, a named test, a gate, a command. The value is entirely in having pre-committed, because the moment the condition actually fires is the moment sunk cost makes it hardest to call.
  Do not restate risks here. A risk has a mitigation you intend to apply; a kill criterion has none, because it means the plan needs rewriting. A condition that would abandon the whole feature rather than this chunk belongs in the engineering plan's Risks section instead.
- **§Review checklist is short.** 5-15 items. The list calls out load-bearing things; the implementer's full diff has many other lines that don't need surfacing.
- **§Out of scope cites decisions.** If the chunk explicitly does not do something the brief allows, cite the decisions.md entry that bound the deferral.
- **§Carried residuals disposes every row it owns.** Each open residuals.md row for this chunk is fixed in the plan (cite the section that now does it), already settled (cite the engineering-plan section or decisions.md entry, and check the citation really answers the row), or moved to the owner a bound decision names. A row is never dropped. Tick each disposed row in residuals.md in the plan worktree, so the ticks ride in the plan's PR.
- **No archaeological prose.** No "the original plan said X but actually Y", no "round-3 review changed this", no "see addendum E". Per `_review-common/principles.md` plan style.
- **No persona-attribution headers.** One document, one voice.
- **No invented test infrastructure.** If the chunk's tests need a helper, either (a) the helper exists in a sibling test file (verify and cite), (b) the helper is introduced by THIS chunk (add to §Contracts changed), or (c) the test bullet describes the inline pattern verbatim (e.g., the `vi.spyOn(console, 'error')` template).
- **Diagnostic byte-formats live in §Conventions.** If the chunk's tests assert byte-exact regex on stderr, the regex template is pinned in §Conventions once, not duplicated per test bullet.
- **Proactive convention extraction (≥3 same-shape rule).** When drafting §Tests, §Owns, or §Acceptance criteria, if you find yourself writing the **same structural pattern across 3+ bullets**, extract the pattern to §Conventions before continuing. Examples of structural patterns that must be extracted at the third recurrence:
  - The same test setup invariant (e.g., `vi.spyOn(console, 'error').mockImplementation(...)` in 3+ test bullets) → extract as `Convention: stderr-suppression in tests using <pattern>`.
  - The same trap-row idiom in 3+ test setups (e.g., "insert a row whose deletion would violate FK constraint to assert the cleanup script aborts") → extract as `Convention: trap-row idiom for <invariant under test>`.
  - The same byte-exact diagnostic format in 3+ assertions (e.g., `expect(stderr).toMatch(/^abort: cannot proceed: <reason>/)` with shared prefix) → extract as `Convention: abort-stderr regex template`.
  - The same cleanup ordering across 3+ §Owns descriptions → extract as `Convention: cleanup ordering for <resource class>`.
  Without proactive extraction, the same pattern is restated 3+ times in the plan body — exactly the duplication that drives the "≥3 same-shape fix bullets" pattern at review time. The reviewer's convention-extraction sub-step will fold the duplications back into §Conventions as a fix; doing it at write time saves the round.
- **Drafted prose must not contradict bound decisions — class-aware.** Before emitting the in-memory draft to Plan-lint, scan §Goal, §Brief link, §Conventions, §Owns, §Contracts changed, §Tests to add, §Acceptance criteria, and §Out of scope for prose that contradicts an entry in `features/<feature>/decisions.md` whose `Status:` is `bound` (only Active-section `bound` entries — a `superseded`/`obsolete` entry in the `## Archived` tail no longer forces a rewrite; per `~/.claude/skills/_review-common/principles.md` § What counts as a bound entry). Per `_review-common/principles.md` § Cross-artifact authority order, the rule is class-aware. **Class B contradictions** (the chunk plan contradicts a bound *wiring* decision — e.g., a bound entry says "use approach X for cross-author dedupe" and the chunk plan's §Tests describes a test that only passes under approach Y): bound decision wins; rewrite to match, OR surface as `OPEN_QUESTION` if the contradiction is a discovery. **Class A contradictions** (the chunk plan's §Owns / §Acceptance / §Tests implements behavior a parent-feature brief Non-goal forbids, even if a bound decision separately committed to it): the **brief wins**. Refuse to emit; surface as `BRIEF_NONGOAL_TRESPASS`. The bound decision is itself the defect. The Brief-conformance gate (which spawns the Brief-conformance Prosecutor against the in-memory draft) is the proactive write-side pair for Class A.

---

## Brief-conformance gate (mandatory when parent feature exists; runs BEFORE Plan-lint)

Authoring-side equivalent of `/plan-review-v2`'s Stage 1.5 Brief-conformance audit. **Skipped for `.scratch/` and `fixes/` plans** (no parent feature).

### Procedure

1. **Draft the chunk plan in memory.** Build §Goal, §Brief link, §Owns, §Contracts changed, §Tests to add, §Acceptance criteria, §Out of scope. Hold in memory.

2. **Materialize to temp file** under `~/.claude/cache/author-state/<slug>-DRAFT.md` (or `~/.claude/cache/author-state/scratch__<name>-DRAFT.md` for scratch plans — though scratch plans skip this gate entirely, the path convention is consistent).

3. **Spawn the Brief-conformance Prosecutor.** Launch one `general-purpose` subagent (Agent tool, default subagent type) with the prompt from `~/.claude/skills/_review-common/brief-conformance-prosecutor.md`. Pass an explicit off-model `model` override per that file's § Model pin (default `sonnet`; `opus` if the session is already Sonnet) and record `conformance_gate_model` in the sidecar — never inherit the session model here. Substitutions:
   - `{brief_path}` = `features/<feature>/brief.md`
   - `{plan_path}` = the temp chunk plan draft
   - `{decisions_path}` = `features/<feature>/decisions.md`
   - `{sibling_plan_paths}` = every OTHER track's `engineering-plan.md` when the feature is tracked, else "none"
   - `{plan_layer}` = `chunk-plan`
   - `{additional_examples}` = chunk-plan-specific worked examples (same two examples as `/plan-review-v2`'s Stage 1.5 — orchestrator appends them inline) plus this chunk's accumulated calibration examples from the sidecar's `brief_conformance_calibration_examples`

4. **Process findings.** Same flow as `/engineering-plan-author`'s gate:
   - `brief_conformance_check: passed` → proceed to Plan-lint and Ground-truth audit.
   - `findings_filed` with only MEDIUM HARD → partial-draft-to-disk with `Status: needs-user-input`, blockers listed verbatim in `## Pending blockers`, user adjudicates.
   - `findings_filed` with any HIGH HARD → hard refusal, same partial-draft flow with a `BRIEF_NONGOAL_TRESPASS` or `BRIEF_GOAL_UNDELIVERED` verdict label.

5. **§Out of scope auto-population from brief Non-goals — runs BEFORE the prosecutor as a courtesy step.** Before the prosecutor runs, the author identifies parent-feature Non-goals whose surface area intersects this chunk's §Owns (the chunk touches a file/resolver/script the Non-goal scopes out) and auto-populates §Out of scope with the verbatim Non-goal text. This makes the brief's scope guard locally visible to the implementer reading the chunk plan in isolation. The prosecutor then runs against the populated draft — explicit §Out of scope entries citing Non-goals will be recognized as *honoring*, per the prosecutor's calibration discipline.

   This step uses LLM reasoning to identify surface intersections, not keyword matching. The author reads the parent feature's Non-goals and asks: "is this chunk in a position where it could plausibly trespass this Non-goal, even by accident during implementation?" If yes, cite the Non-goal in §Out of scope.

6. **Sidecar block.** Write the gate's output to the author sidecar at `~/.claude/cache/author-state/<feature>__<chunk-slug>.json`:
   ```json
   {
     "brief_conformance_gate": {
       "brief_sha": "<sha256 of brief.md at draft time>",
       "engineering_plan_sha": "<sha256 of engineering-plan.md at draft time>",
       "chunk_draft_sha": "<sha256 of the temp draft>",
       "chunk_slug": "<slug>",
       "prosecutor_verdict": "passed" | "findings_filed" | "skipped (.scratch/)",
       "findings_total": <int>,
       "findings_high_hard": <int>,
       "findings_medium_hard": <int>,
       "nongoals_auto_populated_to_out_of_scope": [<verbatim Non-goal texts>],
       "brief_conformance_calibration_examples": [<list>],
       "blockers": [<verbatim prosecutor findings>]
     }
   }
   ```

   The `brief_conformance_calibration_examples` list grows over rounds — chunk-plan-layer calibration stays scoped to chunk-plan invocations (not propagated up to engineering-plan invocations) because chunk-plan false positives reflect layer-specific phrasing.

A chunk plan implementing a brief Non-goal in §Owns or §Acceptance is structurally wrong even if Plan-lint passes — catching it here prevents the implementer from shipping the trespass into the codebase.

---

## Plan-lint gate

Write the in-memory draft to `/tmp/<slug>-draft-<timestamp>.md`, then invoke the lint script directly:

```bash
python3 ~/.claude/skills/plan-lint/lint.py /tmp/<slug>-draft-<timestamp>.md
```

Capture stdout + exit code into `sidecar.plan_lint_log`. Exit codes: `0` clean, `1` FAIL, `2` usage/IO error. Apply local fixes and re-run up to 2x; if structural defects remain after 2 retries, surface `STRUCTURAL_LINT_FAILED`. Delete the temp file regardless of outcome.

Same deterministic gate semantics as the engineering-plan-author's Plan-lint gate — the chunk-plan layer operates on a chunk plan instead of an engineering plan, but the script handles both layouts.

---

## Ground-truth audit

Apply `_author-common/ground-truth-protocol.md`. At the chunk-plan layer:

- **V1 (anchor) is heavy.** Every `path:line` reference, every `§heading` reference, every line-range reference. Substitute symbolic anchors (`<file>:<symbol>` or `§<heading>`) for numeric ones whenever possible — numeric lines drift, symbols don't.
- **V2 (identifier) is heavy and bimodal.** Every helper / type / constant / schema-field / GraphQL-op reference splits into:
  - Carve-out 1 — introduced by THIS chunk → record in `introduced_identifiers`, do not verify against existing repo (the chunk's contract is to make them exist).
  - Anchor — must already exist or come from a sibling chunk that owns it (per A-INTRODUCE-vs-RELOCATE) → verify via grep / Read.
- **V3 (constraint) catches math errors.** "N writer-fence ticks per refresh cycle", "a uniqueness constraint on X", "X happens before Y in source order". Verify by reading the cited file.
- **V4 (cross-document)** every brief/engineering-plan/decisions/CLAUDE.md citation. Verbatim quote check.
- **V5 (external API)** rare. Most chunks integrate via project wrappers (`src/lib/<api-client>.ts` per upstream API); claims about these wrappers are V2 against project code, not V5 against external docs.

Sidecar audit log records every claim, outcome, evidence.

The volume here is the largest of the three layers — chunk plans typically have 50-150 verifiable claims. Each costs one Read or grep. Front-load is roughly equivalent to one round of `/plan-review-v2` machinery.

---

## Verdict emission

Persona prosecution runs in `/plan-review-v2`'s fresh-context tribunal, not here. Classify any residual gate findings per `_review-common/blocker-classes.md`.

### Verdict template

```markdown
# Chunk plan authoring verdict — <plan-root>/implementation/<NN>-<chunk-slug>.md

**Mode:** cold | warm
**Authoring mode:** ship | draft
**Plan worktree:** <`.worktrees/<SLUG>-plan` on branch `<SLUG>-plan` (created | reused) | in-place (--no-worktree | already in linked worktree | .scratch/ | no bootstrap script)>
**Round:** <invocation_number>
**Last plan sha:** <hex>

## Concern gate
**Status:** passed | refused | carried_forward
**Refusal reason (if refused):** <triggering phrase + decomposition suggestion>
**Carry-forward source (if carried_forward):** <review_state | author_state | decisions_closure> entry <id-or-citation> until round <N>

## Plan-lint
**Status:** PASS | FAIL
**Defects:** <N>; if FAIL, list each.

## Ground-truth audit
**Claims total:** <N>
**Verified:** <V>  **Softened:** <S>  **Corrected:** <C>  **Dropped:** <D>  **Restructured:** <R>  **Skipped (carve-out):** <K>
**Introduced identifiers:** <count> (<comma-separated list, truncated>)

## Prose-Density gate
**Verdict:** passed | excess | carried_forward | skipped (--draft only)
**bytes_per_line_avg:** <float> (threshold 200)
**bullet_word_count_max:** <int> (threshold 400); offending bullet anchor (if breach): <first 8 words verbatim>
**parenthetical_nesting_depth_max:** <int> (threshold 3); offending sentence anchor (if breach): <first 8 words verbatim>
**Carry-forward (if applied):** decisions.md row "<Decision column verbatim>" — Resolution: "<Resolution column verbatim>"

## Verdict
**APPROVED** | **NEEDS_USER_INPUT** | **DRAFT_EMITTED**

### Blockers (if NEEDS_USER_INPUT)
- [CONCERN_GATE_FAILED] — <triggering phrase>; decomposition required
- [STRUCTURAL_LINT_FAILED] — <plan-lint defect>
- [PROSE_DENSITY_EXCESS] — <breached sub-metric(s) + offending bullet/sentence anchor(s)>; split overgrown bullet OR promote nested clauses to peers OR cite a `decisions.md` row arbitrating density
- [OPEN_QUESTION] <span> — <one-line>
- [FIX_INTRODUCED_PREMISE_INVERSION] <span> — <one-line>
- [REPO_STATE_DRIFT] — git rev-parse HEAD changed mid-authoring; re-invoke

### Authoring residuals (LOW, under polish floor)
- ...
```

### Verdict gates

- **APPROVED** when ALL of:
  - Concern gate passed OR carried_forward.
  - Plan-lint PASS.
  - Ground-truth complete.
  - Prose-Density gate `passed` OR `carried_forward`. (`skipped` is reachable only in `--draft` mode, which exits via `DRAFT_EMITTED`, not APPROVED; any flow that lands `skipped` at the APPROVED gate is a bug and falls through to `NEEDS_USER_INPUT`.)
  - Tier-2 weight ≤ 4 (polish floor).
  - No `OPEN_QUESTION`, `FIX_INTRODUCED_PREMISE_INVERSION`, `CONCERN_GATE_FAILED`, `STRUCTURAL_LINT_FAILED`, `PROSE_DENSITY_EXCESS`, `REPO_STATE_DRIFT`.
- **NEEDS_USER_INPUT** otherwise.

### Prose-Density gate (deterministic; runs after Ground-truth audit; HARD-blocking when triggered)

Runs unconditionally after Ground-truth audit, as the last gate before emission. The only skip path is `--draft` mode (`prose_density.verdict: "skipped"`), because a draft is unhardened by choice. The gate measures the plan in its final on-disk form, whatever put the bloat there: first-Draft defensive density, prior bloat left by the session agent's direct fix-edits or a clean-slate re-author, or user hand-edits. It targets per-bullet defensive accretion, which a length gate cannot see. A chunk plan can pass Plan-lint and Ground-truth audit while single bullets balloon into multi-paragraph defensive prose. Length follows footprint breadth (a 600-line plan for a 12-callsite refactor is legitimate); per-bullet density is a separate structural property.

### Sub-metrics

Compute three sub-metrics over the in-memory draft as it will be written to disk:

- `bytes_per_line_avg` — total bytes in the three canonical prescriptive sections divided by the line count across those three sections. The sections are identified by name regardless of heading level (the template uses `**Conventions / patterns to follow:**` as a bolded sub-label under `## Context pack`, and `### Tests to add` + `### Acceptance criteria` as h3 sub-headings under `## Factoring Contract`): match the `Conventions / patterns to follow:` bold-label, `Tests to add` heading, and `Acceptance criteria` heading wherever they sit. Exclude code-fence blocks (lines between ` ``` ` markers) and markdown table rows — these have legitimate density different from bullet prose.
- `bullet_word_count_max` — for each bullet (a top-level `- ` or `* ` line plus its continuation lines until the next top-level bullet or section heading), count whitespace-separated words; record the maximum across the document.
- `parenthetical_nesting_depth_max` — for each sentence in any bullet, compute the maximum depth of nested parentheses (or square brackets / curly braces used parenthetically — not Markdown link syntax `[text](url)` which is depth 1 by definition). Track the maximum across the document.

### Thresholds

File `PROSE_DENSITY_EXCESS` as a HARD blocker when ANY of:

- `bytes_per_line_avg >= 200`
- `bullet_word_count_max >= 400`
- `parenthetical_nesting_depth_max >= 3`

Rationale: a well-factored chunk-plan bullet is one short imperative sentence (~80-150 bytes, ~15-30 words, zero or one parenthetical aside). Two-hundred bytes/line averaged across the prescriptive sections means bullets are multi-sentence on average; 400+ words in any single bullet means a section's worth of prose stuffed under one bullet header; three levels of nested parentheticals means defensive accretion (each layer added to defend the layer above against a review finding rather than splitting or restructuring).

### Blocker contents

The `PROSE_DENSITY_EXCESS` finding names:

- All three computed sub-metric values (even those under threshold).
- Which threshold(s) breached.
- The specific bullets responsible: per overgrown bullet, the section name + first-8-words anchor + word count + byte count; per deeply-nested sentence, the section name + first-8-words anchor + depth.
- Three actionable resolutions:
  1. **Split the overgrown bullet** into N peer bullets at the same `- ` indentation level. Sub-clauses with their own citations (decisions.md anchors, sibling-chunk references) are peers, not nested clauses.
  2. **Promote nested parentheticals to peers.** A parenthetical that elaborates a sub-property, defends against a defect class, or cites a decision is a peer bullet, not a nesting layer. Three-deep nesting almost always re-flows cleanly as three sibling bullets.
  3. **Cite a `decisions.md` row arbitrating density for this chunk.** The row must be `Status: bound`, its Decision column must substring-match the chunk slug or chunk-index row description, and its Resolution column must contain a density-acknowledgement keyword (`prose density acknowledged`, `byte-format prescription density accepted`, `procedural verification depth required`, `regex specification accepted`). A row binding the chunk's *content* without acknowledging the prose density does not carry forward (the row must explicitly cover the *prescriptive depth*, not just the prescription's subject).

### Carry-forward consultation

Run only on threshold breach. Single source — the parent feature's `decisions.md` — read in Source ingest. A row carries forward when ALL of:

- Decision column substring-matches the chunk slug OR the engineering-plan chunk-index row's verbatim description.
- `Status:` column is `bound` (case-insensitive) — only an Active-section `bound` row counts; a `superseded`/`obsolete` row does not carry forward (per `~/.claude/skills/_review-common/principles.md` § What counts as a bound entry).
- Resolution column contains a density-family keyword (the four enumerated above; the keyword list is intentionally narrow because a row binding the chunk's content does not, by itself, arbitrate density — the row must explicitly cover prescriptive depth).

On match: set `prose_density.verdict: "carried_forward"`, populate `carry_forward_source` with the row's Decision + Resolution column text verbatim, proceed to verdict emission. On no-match: refuse with `PROSE_DENSITY_EXCESS`.

The carve-out is narrow on purpose. Some chunks legitimately carry dense prescriptive prose (a regex specification, a multi-step procedural acceptance criterion, a byte-equality protocol). Those chunks need decisions.md to acknowledge the density as load-bearing, not merely the prescription's content as bound.

### Pending-blockers section (NEEDS_USER_INPUT mode)

On NEEDS_USER_INPUT, the on-disk chunk plan gets two additions beyond the partial draft body:

1. **Frontmatter `Status: needs-user-input`** is added (or replaces a prior Status value if any). The APPROVED-emission convention is no `Status:` field; the NEEDS_USER_INPUT path adds the field as the only valid Status value.
2. **`## Pending blockers` section appended at the end of the file**, with verbatim bullets from the verdict's `### Blockers` block:

   ```markdown
   ## Pending blockers

   <!-- This section is auto-managed by /plan-author. Resolve each blocker below; the session agent then applies your resolutions directly to this file and removes this section along with the `Status: needs-user-input` line — the author skill is not re-run. -->

   - [<BLOCKER_CLASS>] <span / section> — <one-line summary>; <actionable resolution path>.
   - ...
   ```

Once the session agent has applied every resolution, it removes the entire `## Pending blockers` section AND its HTML comment, AND the `Status: needs-user-input` line (a resolved plan carries no `Status:` field). While any blocker remains unresolved, the `## Pending blockers` section keeps only the still-open blockers (resolved ones drop out as they land — stale blockers don't accumulate) and the `Status: needs-user-input` line stays.

---

## Hard rules

- **Stage order is fixed.** State load → Plan-worktree provisioning → Source ingest → Dependency gate → Concern gate → Draft → Brief-conformance gate → Plan-lint gate → Ground-truth audit → Prose-Density gate → Verdict emission. `--draft` skips Plan-lint, Ground-truth audit, and Prose-Density gate; the Dependency gate, Concern gate and Brief-conformance gate still run. `--draft` does not skip Plan-worktree provisioning — a draft plan is still written to the `<SLUG>-plan` branch, not the primary checkout.
- **Plan-worktree provisioning is mandatory in worktree.sh repos** (unless a no-op condition holds), per § Plan-worktree provisioning above. `/plan-author` never commits, pushes, or opens a PR from the worktree — it only writes the plan file; the user runs `/plan-review-v2` there next, then commits + `/open-pr`.
- **Engineering plan must be CLOSED.** If the engineering-plan-author sidecar's verdict is APPROVED (decisions still undecided) or NEEDS_USER_INPUT, the chunk plan author refuses to run. The session agent binds the cross-chunk decisions in `decisions.md` and marks the engineering plan CLOSED first — the engineering-plan author is not re-invoked.
- **Dependency gate is HARD-blocking, in every mode including `--draft`.** No plan is written while any of its deps is unmerged, per § Dependency gate.
- **Concern gate is HARD-blocking unless carry-forward applies.** Triggered only by self-disclosed bundling (the description literally containing `\bN-concern\b`, `\bbundle\b`, or `\bbundling\b`). A draft for a self-admitted multi-concern chunk does not reach Draft when no upstream arbitration is recorded in the engineering-plan reviewer state, the engineering-plan-author state, or the engineering plan's `## Decisions closure` section. Other concern judgments (genuine bundling that the description doesn't self-disclose) are handled semantically by `/plan-review-v2`'s halved-work test, not by this gate.
- **Plan-Lint is HARD-blocking.** Same as engineering-plan-author.
- **No length or files-touched gate**, per `_author-common/principles.md` § One concern, one chunk — "File count and plan length are not concern signals." A chunk plan that runs 500+ lines because its single concern's footprint is broad (e.g., a refactor that extracts one helper used in 12 sites) is not refused on size.
- **Prose-Density gate is the per-bullet floor — distinct from length.** A 600-line plan with 100 well-factored 80-byte bullets passes. A 200-line plan with 30 bullets averaging 370 bytes/line fails. The gate's three sub-metrics — `bytes_per_line_avg`, `bullet_word_count_max`, `parenthetical_nesting_depth_max` — target per-bullet structural quality, not document length. The gate runs unconditionally after Ground-truth audit (skipped only in `--draft`). The on-disk artifact is the measurement target regardless of how the bloat arrived — fix accretion this run, prior bloat left in place by the session agent's direct edits or a clean-slate re-author, first-Draft defensive density, or hand-edits.
- **Disk-write semantics by verdict** — per § Pending-blockers section above. Sidecar persists in all cases. `/plan-review-v2` refuses to run against `Status: needs-user-input` artifacts. **After an APPROVED first draft, the next step is to run `/plan-review-v2`.** `/execute-plan` consults the sidecar's `authoring_mode` and refuses on draft.
- **Creation-index filename prefix**, per § Creation index above. Only the filename carries the number; the slug stays prefix-free everywhere else.
- **Sidecar always written.** Every invocation, every verdict.
- **Carry-forward respect.** Re-introducing a defect class the user closed in a prior invocation is `FIX_INTRODUCED_PREMISE_INVERSION`.
- **No banned content.** Same prohibited categories as `/brief-author` and `/engineering-plan-author`.
- **Banned single-file grep at write time.** Per `~/.claude/CLAUDE.md` global rules and the agent template's tool-selection note, single-file grep is the wrong tool — use Read for symbols inside a known file.
- **Proactive convention extraction (≥3-same-shape rule) is mandatory at Draft.** Before emitting the in-memory draft to Plan-lint, scan §Tests, §Owns, and §Acceptance criteria for ≥3 bullets sharing a structural pattern (test-setup invariant, trap-row idiom, byte-exact diagnostic format, cleanup ordering). Each detected ≥3-same-shape group must be extracted into a §Conventions entry before the draft proceeds. `/plan-review-v2` will catch a Draft that skipped this step; the rule exists so the gap is closed at write time, not at the next review round. The verdict template's `Ground-truth audit` block must record `convention_extractions: <count>` (with the patterns enumerated) so a "0 extractions on a 30-bullet test list" attestation is visible as a red flag.
- **Drafted prose must not contradict bound decisions — class-aware.** Full procedure in § Draft → Drafting rules → "Drafted prose must not contradict bound decisions — class-aware" above. The verdict template's `Ground-truth audit` block records `bound_decisions_consulted: <count>; class_B_contradictions_found: <count>; class_A_contradictions_found: <count>` so missing this step is visible.

---

## Edge cases

**Engineering-plan sidecar absent (cold development):** Run with degraded checks; emit `WARNING: engineering plan not yet CLOSED — chunk plan may need rework after engineering-plan finalization`. Verdict mentions it. The chunk plan can still be useful in early exploration.

**Chunk slug not in engineering-plan chunk index:** Refuse to run; the chunk hasn't been declared. Suggest `/engineering-plan-author <feature>` to add the chunk row.

**Chunk slug exists but description is multi-concern:** Concern gate fails; surface `CONCERN_GATE_FAILED` blocker with the engineering-plan amendment recommendation.

**Plan-lint fails after 2 fix attempts:** Surface `STRUCTURAL_LINT_FAILED` blocker. Common cause: vague acceptance criteria or position-encoded slugs introduced by the LLM during drafting; the session agent fixes them directly in the plan — the author is not re-invoked.

**Sibling test patterns referenced (e.g., `vi.spyOn` from `recordSync.test.ts`):** Verify each by Read of the cited sibling file at the cited section. If the pattern actually appears, anchor the citation symbolically (`recordSync.test.ts:<test-name>`); if not, surface `INVENTED_TEST_PATTERN` finding (testing persona's class).

**Real-DB test cleanup pattern needed:** If the chunk's tests write to the real test DB AND no sibling test in the same `__tests__/` directory has a real-DB cleanup template, the chunk plan must define the template in §Conventions (BASE constants, sequence-restore, OR-predicate cleanup). Author-side: surface this as an `OPEN_QUESTION` if the user hasn't bound conventions.

**Repository state drift mid-authoring (rare):** If the SHA of files in the chunk's read-set changes between Source-ingest read and Ground-truth-audit verification, treat as `REPO_STATE_DRIFT` and require re-invocation. The deterministic detection: capture each read file's SHA at Source ingest; re-check at Ground-truth audit entry.

**`--draft` mode:** Plan-lint, Ground-truth audit, and the Prose-Density gate are skipped. The Concern gate STILL runs — self-disclosed multi-concern bundling is a fatal scope error that doesn't get to defer behind `--draft`. Sidecar records `authoring_mode: "draft"`, `verdict: "DRAFT_EMITTED"`, `concern_gate_status: "passed" | "carried_forward"` (refusal still aborts in this mode). Chunk plan IS written to disk with NO `Status:` frontmatter. The sidecar's `authoring_mode: "draft"` field is the load-bearing draft signal: `/plan-review-v2` consults it and warns in its verdict (does not refuse — `--draft` is a user-opt-in to the unhardened state, distinct from `Status: needs-user-input` where the reviewer hard-refuses); `/execute-plan` consults it and REFUSES (implementing a draft plan ships hallucinations). Authoring without `--draft` produces a hardened plan; the author is not re-run to harden an existing `--draft` artifact.

**`.scratch/<name>.md` plan (not under `features/<feature>/implementation/`):** Slug derives to `scratch__<name>`. **Plan-worktree provisioning is a no-op — `.scratch/` is gitignored, so it has no branchable git home; author in place** (sidecar `plan_worktree.action: "in-place"`, `in_place_reason: "scratch-plan"`). The brief/engineering-plan reads in Source ingest are skipped (no upstream); the Concern gate still applies (regex against the chunk's H1 / Goal sentence — no chunk-index row to consult, and carry-forward sources are unavailable); Plan-lint, Ground-truth audit, and the Prose-Density gate run normally.

**`fixes/<name>.md` plan (git-tracked one-off bug fix):** Same brief-less handling as a `.scratch/` plan above (slug `fixes__<name>`; Source-ingest brief/EP reads and the Brief-conformance gate skipped) — EXCEPT the artifact is git-tracked, so **it DOES get a plan worktree**: `.worktrees/<name>-plan` on branch `<name>-plan`. Use `fixes/` for durable one-off fix/issue plans that should live in history; use `.scratch/` for throwaway exploration.

**Plan worktree already exists for this chunk (reuse — a re-author):** `.worktrees/<SLUG>-plan` is on branch `<SLUG>-plan` → adopt it, read the authority stack and write the plan there, skip creation. This is how a re-author of the same chunk plan lands back on its own branch.

**`.worktrees/<SLUG>-plan` exists but is not on branch `<SLUG>-plan`:** refuse `PLAN_WORKTREE_COLLISION` — something else owns the path. The user clears it (`/merge-and-cleanup <SLUG>-plan`) or passes `--no-worktree` to author in place.

**`<SLUG>-plan` branch exists but is checked out elsewhere (live in another worktree/session):** refuse `PLAN_BRANCH_EXISTS`. A branch checked out in a live worktree cannot be checked out again; the user reuses that worktree, cleans it up, or passes `--no-worktree`.

**Fresh plan worktree lacks the authority stack (brief/EP unmerged):** Cold-create fallback — read `brief.md`/`engineering-plan.md`/`decisions.md` from the invocation checkout by absolute path, write the plan into the worktree anyway, and SOFT-note in the verdict that those artifacts should land on `main` (or ride along in this plan's PR) so the plan is reviewable against its real upstream. Record `plan_worktree.authority_stack_from: "invocation-checkout (cold-create fallback)"`.

**Already inside a linked worktree, or `--no-worktree`, or no worktree bootstrap script:** Plan-worktree provisioning is a no-op; author in place with the reason recorded in `plan_worktree.in_place_reason`.

---

## Relationship to sister skills

- **Upstream: `/engineering-plan-author`.** Must be at CLOSED for chunk authoring to proceed (see Hard rules).
- **Reviewer: `/plan-review-v2`.** The immediate next step after this author's first draft. When a plan worktree was provisioned, run it from **inside the plan worktree** — that is where the plan lands (the `<SLUG>-plan` branch), and where its authority stack resolves (from `main`, or the invocation checkout under the cold-create fallback). Its `recently_resolved_blockers` are warm-mode constraints. Author-side findings share blocker classes. The author's sidecar's `introduced_identifiers` and `ground_truth_log` let `/plan-review-v2` skip re-prosecuting verified claims (the sidecar is at the global `~/.claude/cache` path, so it is shared across worktrees).
- **Indirect upstream: `/brief-author`.** Brief edits cascade through `/engineering-plan-author` re-authoring; chunk plans inherit the latest brief Goals via the engineering plan's Brief Mapping table.

The chunk-plan layer is where thrash concentrates and where this skill earns its keep — the concern gate + ground-truth stack is designed to prevent that thrash at write time, not five rounds later at review time.
