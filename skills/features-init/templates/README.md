# Features

This is the canonical home for all feature planning in this project. Every new feature follows the process below. Claude reads this on every feature task — keep it current.

## Folder layout

```
features/
  README.md                          # this file
  _template/                         # copy these when starting a new feature
    brief.md
    engineering-plan.md
    chunk.md
    decisions.md
  <feature-name>/                    # one folder per feature, kebab-case
    brief.md                         # product brief (the "why")
    engineering-plan.md              # chunk index + dependencies (the "what")
    decisions.md                     # decision log (append-only)
    implementation/
      01-<chunk-slug>.md             # one file per chunk; NN- = creation-order index
      02-<other-chunk-slug>.md       # (auto-assigned by /plan-author; slug stays prefix-free)
      ...
  archive/
    <feature-name>/                  # shipped features move here once fully merged + verified
```

**This flat layout is the default and covers almost every feature.** A feature whose delivery
splits into independently-sequenced tracks may instead carry one engineering plan per track:

```
  <feature-name>/
    brief.md                         # still ONE brief — feature-level
    decisions.md                     # still ONE decision log — shared by every track
    plans/
      <track>/
        engineering-plan.md
        implementation/<NN>-<chunk-slug>.md
      <other-track>/
        engineering-plan.md
        implementation/<NN>-<chunk-slug>.md
```

Splitting is a **director-level call**, made when one plan has grown past the point where a
review round can converge — not something to reach for up front. The brief does **not** split
with it: splitting delivery is a sequencing decision, splitting scope is a product decision,
and conflating them re-litigates settled scope every time a plan gets large. Because two plans
now trace to one brief, each plan carries a `## Goal scope` section declaring, clause by
clause, which parts of which Goals it owns and which it leaves to a sibling — that declaration
is what lets a reviewer tell a deliberate hand-off from a dropped clause.

The skill suite resolves both layouts automatically; the normative rules (plan-root
resolution, reference syntax, state-slug derivation) live in
`~/.claude/skills/_plan-common/layout.md`.

### Naming

- **Feature folder:** `kebab-case`, no number prefix (e.g. `streak-recovery`, not `042-streak-recovery`).
- **Chunk slug:** `kebab-case`, 2–4 words, descriptive of the chunk's **concern** — what it does, not where it sits in the graph. Good: `schema-migration`, `wikidata-qid-backfill`, `cascade-direction-neutral`. Bad: `phase-2-cascade`, `step-3`, `chunk-01`, `01a-cascade`, `wave-2-llm`. Slugs are immutable once the engineering plan is approved — renaming breaks PR links, decision-log references, and chunk-plan filenames.
- **Chunk file:** `<NN>-<slug>.md` — the slug, prefixed on disk with a two-digit **creation-index** (`01-`, `02-`, …) that `/plan-author` assigns in authoring order so a directory listing sorts by when each plan was written. The prefix is a glance-ordering affordance only; the **slug stays the stable identifier** across the engineering plan, decisions log, sidecars, and PR branch. `/plan-author` assigns the index once and reuses it (stable for the life of the chunk); `/plan-lint` strips it before deriving the slug. (Plans authored before this convention may still be bare `<slug>.md`.)
- **Why the slug carries no position (no `phase-N`/`step-N`/`wave-N`/`27a`):** these encode **position-in-graph** rather than concern. A chunk that grows mid-plan becomes `27a/27b/27c`; reordering forces a renumber that invalidates every external reference. `phase-2-cascade` is the same anti-pattern in disguise — once `phase-1` splits into two, the suffix is wrong. Slugs are stable: a chunk that grows splits into two new concern-named slugs (`cascade-rewrite` + `callsite-migration`), each stable on its own. If you reach for a position-encoding *slug*, rename it after the work it does. **The `<NN>-` filename prefix is different** — it records *creation order* (a historical fact that never reorders), lives only on the filename, and is stripped before the slug is derived, so it never becomes an external reference.

## The process

Every feature moves through three stages, in order. Do not start the next stage until the prior stage is approved.

### Stage 1 — Brief (`brief.md`)

High-altitude product doc. Answers *what problem* and *why now*. No implementation detail.

The brief's header names its parent spec on a **`Spec:`** line — `specs/<slug>/spec.md`, or `spec.md` in a
project with a single root spec. That line is what ties the brief to the spec section that cut it, and
it is how `/brief-author` resolves the same spec on every re-author without asking again. A spec whose
`## Decomposition` carries a scope stub for this brief supplies the raw material directly: the stub's
*outcomes owed* become the Goals, and its *exclusions inherited* land in the Scope buckets they arrive
sorted into.

Required sections (see `_template/brief.md`):
- **Problem** — what's broken / missing for the user, in plain language.
- **Solution** — the proposed shape of the fix, one paragraph.
- **Goals** — what success looks like, in observable terms. Each Goal names the domain it ranges over and carries a `Measured by:` clause — the check that proves it shipped whole.
- **Scope** — four buckets: *In scope*, *Intentionally deferred* (every item names a destination), *Not in scope (this release)*, *Not planned*. Kills scope creep early. One flat list would collapse three states that behave differently downstream — committed-later, not-this-release, decided-against — leaving the scope check to guess which one an omission is.
- **User-facing changes** — screens, flows, copy, or behaviors the user will notice.
- **Open questions** — things to resolve before engineering plan.

### Stage 2 — Engineering plan (`engineering-plan.md`)

**The brief is the input. The engineering plan is derived from it.** Every chunk in the plan must trace back to a goal, a user-facing change, or a constraint induced by one of the brief's Scope exclusions. If a chunk doesn't serve something in the brief, either the brief is missing a goal (update it) or the chunk shouldn't exist (drop it). The engineering plan opens with a **brief mapping** section that makes this trace explicit before any chunks are listed.

Breaks the feature into **chunks**. Each chunk = one PR. Chunks must be small enough to review in one sitting and shippable on their own (behind a flag if needed).

Required sections (see `_template/engineering-plan.md`), in order:
- **Brief mapping** — restate each Goal and User-facing change from the brief, then map it to the chunk(s) that deliver it. This is the load-bearing link between the two stages — if it's hand-wavy, re-read the brief or re-think the chunks.
- **Architecture summary** — one or two paragraphs on the approach. May introduce technical concepts the brief deliberately avoided.
- **Decisions closure** — cross-chunk decisions resolved at engineering-plan time, before any chunk starts. Prevents re-litigation and quiet divergence across chunks. Decisions affecting only one chunk belong in that chunk's plan, not here.
- **Chunk index** — list of every chunk + its intent, wave and code deps, identified by slug. Columns are exactly `Slug | Chunk | Intent | Wave | Code deps`. The Wave and Code deps columns are the machine-read graph: every in-plan dep sits in an earlier wave, and a deps cell holds only backticked refs (`slug`, `<plan>/slug`, `*`, `<plan>/*`) or `—` for none. Slugs are stable references for the dependency graph and per-chunk plans.
- **Dependency graph** — a drawing of the DAG for people (even if linear). States which chunks can run in parallel vs. must be sequential. Any `Wave <label>` heading in it uses a label from the Wave column, and every chunk drawn under it carries that label. `/plan-lint` enforces DAG acyclicity, wave order and the deps-cell format, and resolves every dep ref.
- **Goal scope** — *tracked features only.* Declares clause by clause which parts of which brief Goals this plan owns and which belong to a sibling track. Required whenever a feature has more than one engineering plan: without it, a reviewer cannot distinguish a deliberate hand-off from a dropped clause, and a clause both plans disclaim ships nowhere while each plan reviews clean.
- **Risks / unknowns** — anything that might force re-planning mid-feature. Technical unknowns live here, not in the brief.
- **Rollout plan** — flags, migration order, monitoring. Where applicable.

**Once approved, the engineering plan is frozen.** It is the contract for what gets built, not a tracker of what's been built. Don't add status columns, "merged" annotations, or "last updated" timestamps — that information lives in `git log`, the PR list, and each per-chunk plan's `Status:` field. The only reason to edit a frozen plan is when the brief changes; in that case, re-walk Brief Mapping and amend whatever's affected.

#### The architecture-level rule (engineering plan vs chunk plan boundary)

The engineering plan describes the **architecture and the chunk graph**. The per-chunk plans describe the **implementation**. Mixing layers is the most common drift mode in this process — and the most damaging, because chunk-internal commitments baked into the engineering plan are stale by the time the implementer reaches them.

Forbidden in the engineering plan, allowed in the per-chunk plan:
- Specific test names, action keys, e2e flow IDs.
- Internal phase splits inside one chunk ("Phase 1 does X, Phase 2 does Y").
- Function-by-function file lists.
- Acceptance criteria, review checklists, files-to-create/touch lists.
- SQL queries, regex patterns, exact log lines.

Allowed in the engineering plan:
- The chunk's slug, name, and one-line scope (the chunk index row).
- Architecture-level contracts the chunk must honor (invariants, field precedence rules, rate-limit budgets, rollback paths).
- Explicit cross-chunk dependencies (code deps, manual gates).

**Smell test:** if you can't write the engineering-plan section without referencing the chunk's internal steps, the section belongs in the chunk plan instead — write it there, then come back and reduce the engineering-plan reference to the contract the chunk owes its neighbors.

### Stage 3 — Implementation plans (`implementation/<NN>-<slug>.md`)

**The engineering plan is the input. The chunk plan is derived from it.** Each chunk plan opens with a back-reference to its row in the engineering plan's chunk index and to the brief items it serves. If you can't restate the chunk's purpose in terms of a brief Goal or User-facing change, stop and re-read both the brief and the engineering plan.

One file per chunk, named `implementation/<NN>-<slug>.md` — the slug carries the chunk's identity; the `<NN>-` creation-index prefix (auto-assigned by `/plan-author`, see Naming above) just makes the directory sort by authoring order. Written *just before* starting that chunk, not all upfront — early chunks change the codebase and invalidate later assumptions.

Required sections (see `_template/chunk.md`):
- **Goal** — one sentence: what this chunk delivers. Must not contain " and ".
- **Brief link** — which Goal(s) and User-facing change(s) from the brief this chunk serves. One or two bullets.
- **Context pack** — exact files, prior PRs, design docs Claude must read before starting. The point is to skip the rediscovery phase next session.
- **Factoring Contract** — machine-checkable structural contract: Owns (writes), Reads (no writes), Forbidden, Single concern, No scaffolding, Abstraction earns its place. Subsumes the older "Files to touch" + "Files to create" sections — Owns carries those file-level annotations now. `/plan-lint` rejects the chunk if any field is missing or violates a structural rule.
- **Contracts / types changed** — API shapes, DB schema, prop signatures. Anything other code depends on.
- **Tests to add** — unit, integration, e2e proof obligations: what must be proven and what fails on a wrong implementation. Not a list of test cases, and not "test the thing."
- **Acceptance criteria** — observable, testable conditions for "done." Each item must name a command, test, file+symbol, gate, or user-visible behavior — not a vague verb like "implement", "complete", or "ensure". `/plan-lint` rejects vague items.
- **Review checklist** — what the human will eyeball before approving. Screenshots, flows to click, perf numbers, etc.
- **Out of scope** — what this chunk will *not* touch (deferred to later chunks, or excluded by the brief's Scope buckets).

After authoring or editing any plan (engineering or chunk), run `/plan-lint <path>` before handoff. The lint is deterministic — pure parsing — and catches DAG cycles, "and"-chunks, vague exit criteria, abstraction-before-consumers, and missing Factoring Contract fields in seconds. Lint failures block handoff.

## Decision log (`decisions.md`)

Append-only. Each entry: date, decision, **status**, why, alternatives rejected. Keeps us from re-litigating the same tradeoffs three weeks later. Downstream review/author/execute skills scan this file for `Status: bound` entries and treat them as authoritative — so every entry must carry a `Status:` line.

Format:
```
## YYYY-MM-DD — <short title>
**Decision:** <what we're doing>
**Status:** bound | superseded by "<title>" (<date>) | obsolete
**Why:** <reason>
**Rejected:** <alternatives considered and why not>
```

`bound` entries live under a `## Active (bound)` heading; when a later decision replaces one, flip the old entry to `superseded by "<new title>" (<date>)` and move it under `## Archived (superseded / obsolete)`. Only `## Active` entries bind — a stale entry left reading `bound` would silently override the wider decision that replaced it. See `_template/decisions.md` for the full two-section layout and the supersede-in-two-steps rule.

## Carried residuals (`residuals.md`)

A long engineering-plan review stops promoting minor findings to blockers past its round ceiling. It carries them instead, and they land here, one checkbox row each, under a heading per chunk slug plus `Manual gates` and `Plan-wide`. A PR review writes here too: every note it leaves for a later chunk becomes a row under that chunk, committed in the same PR. Nothing else writes the file, and a feature whose reviews carry nothing has none.

Each chunk plan disposes every row under its own heading, and every `Plan-wide` row naming it, in a `## Carried residuals` section: fixed in the plan (cite the section), already settled (cite the engineering-plan section or `decisions.md` entry), or moved to the owner a bound decision names. The plan's PR ticks those rows. The chunk whose PR first exercises a manual gate disposes that gate's rows. `/plan-review-v2` fails a chunk plan that leaves a row of its own unticked and undisposed. A ticked row is never unticked or deleted. Under the tracked layout the file sits beside each track's engineering plan.

## Lifecycle

- **Not started** → the spec's decomposition names the brief; no folder exists yet.
- **Proposed** → brief drafted, not yet approved.
- **Active** → engineering plan approved; chunks in flight.
- **Shipped** → all chunks merged, feature verified end-to-end in the live app.
- **Archived** → folder moved to `features/archive/<feature-name>/`. Do this once shipped and stable for ~2 weeks; keeps `features/` scannable.

## Brief roster

**This file is where brief state lives, and the spec is where brief truth lives.** A spec's
`## Decomposition` says which briefs exist, what each owes, and where the boundaries between them sit —
all end-state facts that do not change the day a brief ships. Everything that *does* change as briefs
get authored and shipped is tracked here. The split is what keeps a status word out of a truth
document; the two read together cleanly, and neither is complete alone.

Every brief the decomposition names gets a row, whether or not its folder exists yet. The parent spec
is the one the brief's `Spec:` header names.

| Brief | Parent spec | Status |
|---|---|---|
| `<brief-slug>` | `specs/<slug>/spec.md` | Not started \| Proposed \| Active \| Shipped \| Archived |

Keep the roster to those three columns. Dates, owners, chunk counts, and PR links belong to `git log`,
the PR list, and each per-chunk plan's `Status:` field — a roster that grows a fourth column stops
being scannable and starts being a tracker nobody trusts.

### Deferred spec surface

Spec units a director acknowledged as **not decomposed this pass**. Each names its destination — the
spec that will own it, or the brief that will claim it later.

- `<spec unit>` — <destination: a spec slug, a brief slug, or a named follow-on pass>

A spec's Coverage table admits exactly two dispositions, claimed by a brief or excluded by a named
seam, and this list adds no third one. It is the record of a director-acknowledged deferral — the
resolution path of a coverage gap. Each entry pairs with a `Status: bound` entry in the spec's
decisions log naming the same destination, and it is the **pair** that resolves the gap: the list
entry alone is a note nothing bound, the bound entry alone leaves the surface unlisted.
Leaving a unit undestined here is the same defect as an undestined deferral in a brief's Scope — it
becomes indistinguishable from a unit everyone forgot. An entry is removed only when the destination
absorbs it, and only after its substance is verified present there.

## Rules of thumb

- Briefs are for humans. Engineering plans and chunk plans are for Claude. Write them accordingly: briefs prose-y, plans structured and explicit.
- If a chunk plan can't be written without ambiguity, the engineering plan probably has the chunk wrong. Re-chunk before implementing.
