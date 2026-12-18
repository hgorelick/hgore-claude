# Round Memory — cross-invocation convergence state

Loaded by `/brief-review-v2`, `/plan-review-v2`, `/engineering-plan-review-v2`, `/review-pr-v2`, `/spec-review`, `/vision-review`. This file defines the mechanism: where state lives, what it holds, how it loads, and how it persists. The hosting skill names its slug shape, its extra schema fields, and any extra sub-passes it runs on top.

Nothing here uses LLM judgment except checking a finding against the Settled-section bar's two clauses. The rest is bookkeeping that makes the *next* invocation cheaper and stops the reviewer from re-prosecuting settled ground.

## What this breaks

Three thrash patterns, all of which look like "the reviewer is churning" from the outside:

1. **Re-prosecution of resolved findings** — the user addresses prior-round blockers, re-invokes, and personas file the same finding under new framing.
2. **Prosecution of remediation artifacts** — the artifact grows each round as the user binds flagged decisions, and the next round files findings against the newly-added text.
3. **Orchestrator-introduced premise inversions** — the prior round's fixes rewrote prose in a way that flipped a claim, and the next round prosecutes the new, false text.

The durable arbitration record is the layer's decisions log, committed to the repo — `features/<feature>/decisions.md` for feature-scoped artifacts, the spec's own log and `specs/decisions.md` above them. The state file supplements it with recently-resolved-blocker context that decays after `carry_forward_until_round`. Neither is a substitute for the other: `decisions.md` records what the user decided and why; the state file records what the machinery did.

## State file location

`~/.claude/cache/review-state/<slug>.json` — never in the project, survives worktrees, never committed. Create the parent with `mkdir -p ~/.claude/cache/review-state` if missing.

For artifacts under `features/`, slug derivation follows `_plan-common/layout.md` § State-slug derivation — the path relative to `features/`, minus the `plans/` and `implementation/` segments, `/` replaced by `__`. The PR, spec, and vision layers are keyed differently, since none of those artifacts lives under `features/`:

| Layer | Slug |
|---|---|
| Brief | `<feature>__brief` |
| Engineering plan | `<feature>__engineering-plan`, or `<feature>__<track>__engineering-plan` when tracked |
| Chunk plan | `<feature>__<chunk-slug>`, or `<feature>__<track>__<chunk-slug>` when tracked |
| `.scratch/<name>.md` | `scratch__<name>` |
| `fixes/<name>.md` | `fixes__<name>` |
| PR | `<owner>__<name>__pr-<N>` — repo-keyed, not feature-keyed |
| Spec | `<project>__<spec-slug>__spec` where `vision.md` exists at the repo root and specs live under `specs/<slug>/`; `<project>__spec` in a project whose root artifact is a single `spec.md`. `<project>` is the repo-root basename |
| Vision | `<project>__vision` |
| Anything else | basename without `.md`, `/` → `__` |

**Strip any leading `NN-` creation-index prefix** from a chunk-plan filename before forming the slug. The prefix orders files on disk; it is not identity, and the slug must match `/plan-author`'s sidecar key or author and reviewer state diverge silently.

## State file schema

```json
{
  "slug": "<slug>",
  "artifact_path": "<path passed at invocation, or PR reference>",
  "last_review_at": "<ISO 8601 UTC>",
  "last_verdict": "CLOSED | APPROVED | NEEDS_USER_INPUT",
  "last_artifact_sha256": "<hex>",
  "round_number": 1,
  "reset_streak": 0,
  "last_clean_round": null,
  "round_ceiling": null,
  "clean_section_hashes": { "<H2 heading text>": "<sha256 of the section body>" },
  "ceiling_residuals": [
    { "path_or_section": "<section or file:line>", "summary": "<one-line>", "severity": "<as filed>", "raised_in_round": 9 }
  ],
  "prior_blockers": [
    {
      "blocker_class": "<see blocker-classes.md>",
      "path_or_section": "<section heading, chunk slug, or file:line>",
      "summary": "<one-line>",
      "raised_in_round": 1,
      "current_reclassification_justification": "<one sentence; present only when re-raised after a prior resolution>"
    }
  ],
  "recently_resolved_blockers": [
    {
      "blocker_class_when_resolved": "<class | RESOLVED>",
      "path_or_section": "<same shape as above>",
      "summary": "<one-line>",
      "resolved_in_round": 1,
      "user_decision": "<one-sentence rationale; see capture priority>",
      "carry_forward_until_round": 3
    }
  ],
  "open_blocker_history": [
    { "round": 1, "open_blocker_count": 0, "open_question_count": 0 }
  ],
  "per_round_metrics": {
    "round_1": {
      "fixes_applied": 0,
      "cross_file_edits": [{ "file": "<repo-relative path>", "summary": "<one-line>" }],
      "class_sweep": { },
      "re_pass_ran": false,
      "re_pass_diff_hunks_reviewed": 0,
      "re_pass_additional_fixes_applied": 0,
      "re_pass_findings_persisted_to_blockers": 0,
      "decisions_md_consultation": { "entries_matched": 0, "findings_dropped": 0 }
    }
  }
}
```

Treat absent `prior_blockers`, `recently_resolved_blockers`, `open_blocker_history`, and `per_round_metrics` as `[]` / `{}` when reading.

The `class_sweep` block's shape is owned by `class-sweep.md` § State recording, not by this file — write exactly what that file specifies, including `sweep_agents_spawned`, which the compliance self-check asserts on. `per_round_metrics` and `open_blocker_history` are **append-only** across invocations — older rounds stay visible so convergence trends are readable: `re_pass_findings_persisted_to_blockers` should trend to zero as the artifact stabilizes, and `decisions_md_consultation.findings_dropped` should rise once the user starts recording negative decisions.

`carry_forward_until_round` **defaults to `resolved_in_round + 2`** when an entry is created. That window is what downgrades a re-raised finding on a resolved span; it is a threshold that gates verdicts, not a formatting detail.

`reset_streak` (chunk-plan layer, `/plan-review-v2`) counts consecutive most-recent rounds that rendered **APPROVED-with-material-fixes** — 0 open blockers, but fixes that materially changed the plan and reset the two-consecutive-clean convergence per that skill's §3h. It **increments** on each such round and **resets to 0** on a clean APPROVED with no material fixes (true convergence) or on a NEEDS-USER-INPUT round. At `reset_streak >= 3` the reviewer files `CHUNK_NONCONVERGENCE` (see `blocker-classes.md`) and surfaces the ship-or-grind decision instead of presenting another silent reset. It is a threshold that steers the verdict's next-step, not a formatting detail.

**Legacy field names — read both, write canonical.** State files on disk carry either name. On read, accept both; on write, emit only the canonical one and drop the legacy key.

| Canonical | Legacy names still on disk |
|---|---|
| `slug` | `brief_slug`, `plan_slug`, `spec_slug`, `feature_slug`, `repo_slug` |
| `artifact_path` | `brief_path`, `plan_path`, `spec_path` |
| `last_artifact_sha256` | `last_brief_sha256`, `last_plan_sha256`, `last_spec_sha256` |
| `per_round_metrics.*.fixes_applied` | `stage_3_fixes_applied`, `stage_3d_fixes_applied` |

Skipping this is not cosmetic: § Load prior state case 2 compares the stored sha, so a loader reading only the canonical name sees no match on an existing file and silently treats every re-invocation as a fresh edit, discarding convergence. The PR layer additionally keys on `last_head_sha`, not a content sha; see its own section.

**Host-specific fields.** A host may add fields its sub-passes need — `section_hashes` and `last_artifact_word_count` for the engineering-plan growth and section-diff passes, `gates_baseline` for the PR reviewer, `author_sidecar_consulted` for layers with an author sidecar. Hosts document their own additions; unknown fields are preserved on read/write, never dropped.

**Legacy slugs.** Where a host's state file on disk carries a different slug, the host reads the canonical slug first, falls back to that name, and on persist writes canonical and deletes the other file. Report the migration on the verdict's `State source` line.

## Load prior state

`Read` the state file:

1. **Missing** → cold start. `round_number = 1`, empty blocker arrays, skip every diff-based sub-pass, proceed.
2. **Present, artifact sha matches `last_artifact_sha256`** → re-invoked without edits. `round_number = stored + 1`. Carry blockers forward, dropping entries whose `carry_forward_until_round < round_number`.
3. **Present, artifact sha differs** → the user edited between rounds. `round_number = stored + 1`, same carry-forward. **The diff is the user's response to prior blockers** — expect fewer findings against modified spans, and treat findings against them with the scrutiny the host's diff-based gates prescribe.

## Settled-section bar

A clean verdict (`APPROVED` or `CLOSED`) settles every section it saw. Each reviewing pass is thorough and high-recall, so a later fresh-context pass over the same unchanged text will almost always surface *something* new — a refinement, a second-order guard, a hypothetical. That is how an artifact reaches round 30 clean and round 31 with seven blockers while the design never changed. A settled section is re-opened only by a finding that shows the clean round was wrong, not by one that finds more to say.

**What is settled.** On every clean verdict, record `last_clean_round` and `clean_section_hashes`: the sha256 of each H2 section body (`## ` heading line to the next `## `) of the post-fix artifact. At the PR layer the unit is the file, and the existing `file_diff_report` `unchanged` list plays this role. A section is **settled** this round when its current hash equals its `clean_section_hashes` entry. A section added or edited since the clean round is not settled and is prosecuted normally.

**The bar.** A finding whose `path_or_section` falls in a settled section survives only when its body gives both:

- **(a) A concrete failure** — named inputs or state and the broken result they produce when the artifact is executed as written. "Could be clearer", "should also guard against", and "a stricter reading would" do not meet it.
- **(b) Why the clean round missed it** — new evidence since then: a repo change, a bound decision added upstream, an edit to another section this one interacts with, or a fact this round's audit uncovered.

A finding missing either is retracted with `RETRACTED: settled section, no (a)+(b)` and listed in the verdict's retractions. Never retracted by the bar: Class A findings (brief Goal / Non-goal contradictions, per `principles.md` § Cross-artifact authority order), `HALLUCINATION` findings with a verbatim repo quote contradicting the artifact, and security findings — those re-open a settled section on the evidence alone.

The host passes the settled-section list into every persona prompt (`agent-prompt.md` § Settled sections) so personas spend their budget on unsettled text, and applies the bar in its orchestrator filter before critical-pair filtering.

## Round ceiling

A review is re-invoked by hand, one round per invocation, so it has no natural stop. `ROUND_CEILING = 8`, or the state file's `round_ceiling` when it is a number (the director's per-artifact override): from that round on, the orchestrator admits a **new** blocker only when it is `HARD`, `CRITICAL` or `HIGH`, and meets the Settled-section bar's clause (a) whether or not its section is settled. Every other new finding goes to `ceiling_residuals` rather than to `prior_blockers`, and it does not affect the verdict.

Blockers already open when the ceiling is reached stay open until resolved. The verdict at or past the ceiling renders one extra director decision in `/explain-blockers` shape: ship with the listed `ceiling_residuals` (each becomes a tracked issue or a `decisions.md` acceptance row), or keep reviewing. The ceiling filters what the orchestrator admits, never what personas report — personas still report everything they find, so the residual list is complete.

**Engineering-plan layer: residuals land in `residuals.md`.** The state file is a local cache no authoring skill reads, so at this layer every ceiling-diverted finding is also appended, in the same round, to the feature's tracked residuals file (`features/<feature>/residuals.md`; `<plan-root>/residuals.md` under the tracked layout). That file is the only channel by which a residual reaches a chunk plan. It has one ``## `<chunk-slug>` `` heading per chunk-index row in index order, then `## Manual gates`, then `## Plan-wide`. Each row is `- [ ] <one-line finding, plain words, no line numbers> (<severity>, round <N>)` under the chunk that owns the fix. A finding two chunks own is a row under each, a Manual gates row names its gate, and a Plan-wide row names the chunks it touches. Before appending, drop a finding an open row already states. On the first diverted finding, create the file with the header `features/README.md` § Carried residuals describes. A ticked row is closed: never untick or delete one. `/plan-author` reads the file and `/plan-review-v2` enforces it (`RESIDUAL_UNDISPOSED`). At this layer the ship-or-keep question's "ship" branch is these rows, not issues or acceptance rows. The PR layer appends to the same file, in the same row format, for every note it leaves a later chunk (`/review-pr-v2` § Notes for later chunks); its parenthesis reads `(<severity>, PR <N> review, invocation <M>)`.

## Capture priority for `user_decision`

When a prior blocker no longer appears in the current verdict, it becomes a `recently_resolved_blockers` entry. Populate `user_decision` from these sources in order, stopping at the first that yields a non-empty rationale:

1. User text in the current invocation's `$ARGUMENTS` — e.g. "round 2, I tightened the assertions"
2. The artifact diff since `last_artifact_sha256`, when the change is small (≤200 chars added) — the diff *is* the rationale; record it verbatim
3. A decisions-log entry added since `last_review_at` whose subject matches the blocker's `path_or_section` — use its `Why:` paragraph. Which logs are read is layer-specific, nearest first: `features/<feature>/decisions.md` at the brief and chunk-plan layers; that log **and** the parent spec's (`specs/<slug>/decisions.md`, then `specs/decisions.md`) at the engineering-plan layer; the spec's own log and `specs/decisions.md` at the spec layer; `specs/decisions.md` at the vision layer
4. Commit message body since `last_review_at` (`git log <last_review_sha>..HEAD --format=%B`)
5. Commit message subject
6. `"No rationale recorded"`

Cap at ~200 chars, truncating with `…`.

## Persist on exit

After the verdict renders, write:

- `last_review_at` ← now (UTC)
- `last_verdict` ← the rendered verdict
- `last_artifact_sha256` ← sha of the **post-fix** artifact
- `round_number` ← incremented
- `reset_streak` ← incremented when this round was APPROVED-with-material-fixes, else 0 (chunk-plan layer)
- `last_clean_round` + `clean_section_hashes` ← on a clean verdict only, from the post-fix artifact; a NEEDS_USER_INPUT round leaves both unchanged
- `round_ceiling` ← carried over unchanged when present; never written otherwise (only the director sets it)
- `ceiling_residuals` ← appended with this round's ceiling-diverted findings (never cleared automatically); at the engineering-plan layer the same findings are appended to `residuals.md` per § Round ceiling
- `prior_blockers` ← rebuilt from this round's open blockers
- `recently_resolved_blockers` ← extended per the capture priority; entries past their `carry_forward_until_round` dropped
- `open_blocker_history` ← append `{round, open_blocker_count, open_question_count}`, every round without exception (the non-convergence tripwire reads this array)
- `per_round_metrics["round_<N>"]` ← append this round's counts

Leave the file in place on `APPROVED` / `CLOSED`. A later invocation against the same artifact — after partial implementation, or a brief amendment — needs the history.

## Manual reset

The user deletes the state file to discard round memory. The skill never auto-detects "this was rewritten, forget the past": that judgment is wrong often enough that explicit deletion is the only safe lever.
