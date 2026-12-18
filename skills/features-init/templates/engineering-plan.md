# <Feature Name> — Engineering Plan

**Brief:** [`brief.md`](./brief.md) · **Decisions:** [`decisions.md`](./decisions.md)

<!--
==========================================================================
HOW TO WRITE THIS DOC — read before editing.
==========================================================================

This is a contract, not a narrative. Frozen on approval. Edits only when
the brief changes. Tracker state (which chunks are merged, in flight, blocked)
lives in `git log`, the PR list, and the per-chunk plans. Never add it here.

ARCHITECTURE LEVEL only. The engineering plan describes the architecture and
the chunk graph. It does not specify chunk-internal implementation. Per-chunk
plans (`features/<feature>/implementation/<NN>-<slug>.md`) are written just before
each chunk starts, because earlier chunks change the codebase and invalidate
later assumptions. Baking implementation detail into the engineering plan
makes the plan stale by the time the implementer reads it.

  Same forbidden/allowed split as `features/README.md` § "The architecture-level
  rule": test names, action keys, e2e flow IDs, internal phase splits, function-
  by-function file lists, acceptance criteria, SQL/regex/log-line detail all stay
  out — allowed here is only the chunk's name and one-line scope, architecture-
  level contracts (invariants, field precedence, rate-limit budgets, rollback
  paths), and explicit cross-chunk dependencies.

SECTION ORDER IS FIXED. Do not reorder, rename, or merge sections. Skip the
optional sections only when truly inapplicable; do not invent new sections
without first amending `features/README.md`.

  1. Brief mapping
  2. Architecture summary
  3. Decisions closure             (cross-chunk decisions resolved before chunks start)
  4. Invariants                    (required; may carry the no-invariants disclaimer)
  5. Threat model                  (required; may carry the no-surface disclaimer)
  6. <Other domain contracts>      (optional, e.g. Field Precedence, Cost & Capacity)
  7. Chunk index
  8. Manual gates                  (optional)
  9. Dependency graph
 10. Risks / unknowns
 11. Rollout plan                  (optional)
 12. Out of scope

File-level ownership is not declared at the engineering-plan layer. Each
per-chunk plan declares its own Owns / Reads / Forbidden Factoring Contract
at the moment it is written (just-in-time). Pinning filenames at engineering-
plan time forces premature naming; chunk-plan authors discover them from the
repo when they actually have context.

CHUNK IDENTIFIERS — slugs, not numbers. Same slug rules as `features/README.md`
§ Naming (kebab-case, 2–4 words, concern-named, immutable once approved; the
`<NN>-` filename prefix on `features/<feature>/implementation/<NN>-<slug>.md`
is an ordering affordance only and never appears in the slug or chunk index).
  - Forbidden slug shapes (numbered identifiers in disguise): `phase-N-*`,
    `step-N-*`, `wave-N-*`, `chunk-NN`, `NN-*`, `*-Na`/`*-Nb`. Reaching for any
    of these means the slug is encoding position-in-graph instead of concern.
  - If a chunk grows, split it into two new concern-named slugs
    (`cascade-rewrite` + `callsite-migration`) — never a sub-letter
    (`cascade-rewrite-a/b/c`) or a phase suffix.

FORBIDDEN PATTERNS — do not do any of these:
  - Status / PR / Mode / Owner / Last-updated columns or fields. Frozen plans
    do not track. Your only columns in the chunk index are:
    Slug | Chunk | Intent | Wave | Code deps.
    (One exception: the /ep-close closure marker — a `Status: closed` frontmatter
    comment plus one header line, written only by that skill when implementation
    completes. See ~/.claude/skills/_plan-common/layout.md § Closed engineering plans.)
  - Numbered chunk identifiers (`01`, `27a`, `Phase 2.b`) in the chunk index. Use
    slugs. Neither a Wave cell value such as `2b` nor the on-disk plan filename's
    `NN-` prefix is a chunk identifier. The first is a wave label, and the second is an
    auto-assigned ordering affordance that never appears in the index or a slug.
  - Implementation detail (test names, file artifacts, internal phases,
    function names beyond architecture-level contracts). See "ARCHITECTURE
    LEVEL only" above.
  - Meta-commentary about the doc itself ("this is the first place implementation
    detail enters the feature docs", "the section above…", "below we'll cover…").
    Delete it. Just write the content.
  - Hedging future tense ("we will likely", "this plan aims to", "we plan to",
    "the team should consider"). The plan IS the contract. Use declarative
    present tense.
  - Restating the brief or the README. Reference; do not repeat.
  - "Open questions" sections. Open questions belong in the brief and must be
    resolved before this plan is approved.
  - Trailing summary paragraphs that restate the section.
  - Tribunal/round-N findings or change-log notes inside the plan body. Decisions
    go in `decisions.md`. Lineage from older plans does not belong here.
  - Vague nouns ("the new system", "a helper", "some scripts") when the concrete
    name exists. Use the function name, table name, file path.

CROSS-REFERENCE FORMAT:
  - Chunks: `chunk schema-migration`, `chunks cascade-rewrite + callsite-migration`.
    Never "chunk 05", "Ch5", "Phase 2.b".
  - Other features: "features/<name>/engineering-plan.md"
    (tracked feature: "features/<name>/plans/<track>/engineering-plan.md").
  - Source files: backticked path, e.g. `src/lib/runId.ts`.
  - This plan's other sections: by section title, not "above" / "below".

TONE:
  - Declarative present tense.
  - Short paragraphs, ≤4 lines each. One idea per paragraph.
  - Concrete names, not generic descriptors.
  - No emojis. No exclamation marks.
==========================================================================
-->

> The brief is the input to this plan. Every chunk traces to a Goal, User-facing change, or Scope entry in the brief — see Brief Mapping below. If the brief changes, re-walk the mapping before amending the plan.

## Brief mapping

<!--
The load-bearing link between brief and plan. Tables only.
- One row per Goal / Change verbatim from the brief (left cell).
- "Delivered by chunks": chunk slugs that deliver it. Empty = planning gap; fix
  the brief or fix the chunks.
- "Verified by" (Goals AND User-facing changes): the chunk that owns the EXECUTABLE
  PROOF the outcome holds. For Goals this is the dedicated acceptance chunk (see
  Chunk index) — a contract-level acceptance test, distinct from the delivering
  chunk's own TDD, so a durable regression guard proves the brief contract in one
  place. "Manual review" is allowed only for a Goal whose outcome is genuinely not
  observably automatable — and then the row carries a one-line reason. A Goal that
  COULD be asserted but is left to manual check is a GOAL_VERIFICATION_GAP.
- "Supporting infrastructure" subsection only if some chunks don't directly deliver
  a brief Goal/Change but exist to unblock ones that do. Each bullet names the
  chunk(s) and which goal-bearing chunk(s) they unblock.
- "Scope enforcement": one row per item in the brief's Scope buckets OTHER than
  "In scope", carrying the item's Bucket and CLASSIFIED by Kind:
  - "testable-absence" — the exclusion is an observable behavior that can be asserted
    absent (an endpoint 404s, a flag-off path is inert, dismissed items never surface).
    The How cell names the acceptance chunk's assert-absence test.
  - "scope-boundary" — a capability simply not built ("no admin UI"); no test can
    assert it. The How cell states "not test-assertable — <reason>" plus how
    the plan keeps it out ("no chunk introduces capability X").
  - "deferred-tracked" — the brief bucket is "Intentionally deferred"; not enforced
    as absent, tracked at the named destination. Repeat the destination (issue
    number or feature slug) in the How cell.
  A scope item marked "scope-boundary" whose exclusion is in fact observably assertable
  is a GOAL_VERIFICATION_GAP (a missing test hiding behind a mis-classification).
-->

### Goals

| Brief Goal | Delivered by chunks | Verified by |
|---|---|---|
| <verbatim from brief> | <chunk slugs> | <acceptance chunk slug, or "Manual review — <reason>"> |
| <verbatim from brief> | <chunk slugs> | <acceptance chunk slug, or "Manual review — <reason>"> |

### User-facing changes

| Brief change | Delivered by chunks | Verified by |
|---|---|---|
| <verbatim from brief> | <chunk slugs> | <chunk slug or "Manual review"> |
| <verbatim from brief> | <chunk slugs> | <chunk slug or "Manual review"> |

### Supporting infrastructure

<!-- Drop this subsection entirely if every chunk maps to a Goal or Change above. -->

- **<chunk slug(s)>** — <what they do, in one line>. <Which goal-bearing chunk(s) they unblock.>

### Scope enforcement

| Brief scope item | Bucket | Kind | How |
|---|---|---|---|
| <verbatim from brief> | Not planned | testable-absence | <acceptance chunk's assert-absence test, one line> |
| <verbatim from brief> | Not in scope (this release) | scope-boundary | not test-assertable — <reason>; <how the plan keeps it out> |
| <verbatim from brief> | Intentionally deferred | deferred-tracked | tracked at <destination: #NNN or feature slug> |

## Architecture summary

<!--
One to two short paragraphs. Declarative, concrete.
- Name the technical core (function, table, library) in the first sentence.
- Around it: the systems and chunks that ring the core.
- No meta-commentary. No "this section". Just describe the architecture.
- If a foundation chunk delivers schema or infrastructure that the rest depends
  on, name it explicitly with the artifact (column, table, helper, flag).
-->

<Paragraph 1: the core. Concrete names. What replaces what, what flows where.>

<Paragraph 2 (optional): the supporting systems. Same style.>

## Decisions closure

<!--
Cross-chunk decisions resolved at the engineering-plan level, before any chunk
starts. This section exists to prevent decisions from being deferred into
chunks where they get re-litigated or quietly diverge across chunks.

A decision is "cross-chunk" if more than one chunk depends on a consistent
answer to it. Examples:
  - Naming convention for new tables, columns, or types.
  - Error-handling style (throw vs return Result, error code vocabulary).
  - Transaction boundary (per-row vs per-batch).
  - Logging shape (structured vs unstructured, which fields).
  - Idempotency / retry semantics.
  - Field precedence rules (which source wins on conflict).
  - Auth pattern (which middleware, which guard).

Each row: the decision, its resolution, and the chunks that must honor it.
A bound resolution is concrete and unambiguous — no "TBD", no "we'll figure
out later", no "depends on chunk X". If you can't bind it now, the chunk that
introduces it must own it (note that in the row's "Owned by" column instead).

If a decision affects exactly ONE chunk, drop it from this section — it belongs
in that chunk's per-chunk plan, not here.

Rows with status "deferred to <slug>" are ALLOWED only when that chunk is
genuinely the right place to decide; `/plan-lint` flags any row whose
resolution is "TBD" or hand-wavy.
-->

| Decision | Resolution | Chunks bound by it |
|---|---|---|
| <e.g. "Error code for already-blocked"> | <e.g. "Throw `CONFLICT` with message `'already_blocked'`"> | `block-mutation`, `block-profile-action` |
| <e.g. "Transaction boundary for cascade"> | <e.g. "One transaction per source row; failures isolate"> | `cascade-rewrite`, `callsite-migration` |

If any decision is genuinely owned by a single chunk and not yet decided, list it instead under that chunk's per-chunk plan — not here. This section is for **closure**, not deferral.

## Invariants

<!--
REQUIRED SECTION. Cross-chunk rules that any chunk touching the affected tables,
resolvers, or screens MUST preserve. Violating one is a correctness bug, not a
tradeoff.

The section is required; CONTENT is not. A feature with genuinely no cross-chunk
rule (a CI-gating change, a dashboard) writes the disclaimer instead:

    No cross-chunk invariants — <reason>.

Do not manufacture filler invariants to fill the section. A fake invariant with a
fake Falsifier passes the lint and teaches the next reader the section is noise.
The reviewer prosecutes an unjustified disclaimer — that is the check, not volume.

Each invariant gets one ### subsection with four parts:
- One-paragraph rule statement, declarative, no hedging.
- **Form:** the mechanism that enforces it — test | assert | gate | doc.
  `doc` on an invariant in a high-risk class (auth, score math, data integrity) is
  an unenforced invariant; expect the lint to say so.
- **Falsifier:** the SINGLE check that would disprove it. A query, a named test, a
  gate. If you can't write one, the invariant is prose, not a rule.
- **Enforced by:** bullet list naming the chunks and what they do to enforce.
Hard SQL gates / test assertions go inline in fenced blocks where they're
load-bearing for the contract.
-->

### <Invariant name>

<One-paragraph rule statement, declarative, no hedging.>

**Form:** test | assert | gate | doc
**Falsifier:** <the one check that would disprove this — a query, a test name, a gate>

Enforced by:
- `<chunk-slug>` — <how it enforces>.
- `<chunk-slug>` — <how it enforces>.

## Threat model

<!--
REQUIRED SECTION. Populate it when the feature touches ANY of:
  - authentication, session lifetime, or token handling
  - relationships between users (follow, block, sharing)
  - writes to user-owned data
  - a boundary between public and restricted data
  - external-data ingestion
  - an LLM-mediated path

Otherwise write the disclaimer on one line:

    No threat-model surface — <reason>.

An articulated decision beats a silent omission; that is the whole point of the
section being required. Rows are specific to THIS feature — do not paraphrase a
generic threat list.

The Falsifiable-detection cell ties back to an Invariants entry wherever one
exists. If a threat has no falsifiable detection, that is itself a residual risk
and belongs in the Residual risks line, not hidden in an empty cell.
-->

| Asset | Trust boundary | Threat | Mitigation | Falsifiable detection |
|---|---|---|---|---|
| <what is protected> | <who must trust whom> | <specific to this feature> | <what stops it> | <test / query / gate; cite the Invariants entry> |

**Residual risks:** <what remains uncovered after the mitigations land, or "None.">

## <Other domain contracts>

<!--
Optional. Include separate ## sections only when the feature has cross-chunk
contracts beyond invariants. Examples: "Field Precedence", "Cost & Capacity",
"SLA targets", "Quality gates". Same declarative style. Same forbidden patterns.

Delete this entire block (heading + comment) if the feature doesn't need it.
Do not leave a placeholder header.
-->

## Chunk index

<!--
List of every PR-sized unit of work, identified by slug. Columns are EXACTLY:
  | Slug | Chunk | Intent | Wave | Code deps |
No status, no PR, no owner, no mode, no last-updated, no number column.

Slug rules (also enforced in the top-of-file guidance):
  - kebab-case, 2–4 words, descriptive of the chunk's concern.
  - Immutable once the plan is approved. Renames break PR links, decision-log
    references, and chunk-plan filenames.
  - The slug names the per-chunk plan file, behind an auto-assigned `<NN>-`
    creation-index prefix: `features/<feature>/implementation/<NN>-<slug>.md`.

Chunk-name rules (the prose label that appears beside the slug):
  - 6–10 words. Plain English. Imperative-noun ("Schema migration", "Cache-bust
    pubsub backend infra") or descriptive ("Backfill Wikidata Q-IDs"). Pick one
    style and stay consistent across the index.
  - No "Phase N" / "Step N" prefixes — chunks aren't sub-steps of one process,
    they're independent PRs.
  - No "(WIP)", "(stretch)", "(if time)". A chunk is in or it isn't.

Intent — one of exactly four values. It sets what a reviewer expects to see in
the diff, and it forces migration ordering to be a decision rather than a habit:
  Foundation — schema, types, scaffolding. No behavior change. A Foundation chunk
               that nothing else depends on is dead scaffolding; the lint fails it.
  Behavior   — the user-visible or wire-visible change.
  Hardening  — tests, error paths, observability. No new behavior.
  Migration  — data or schema migration plus the runtime change safety requires.
               Lands AFTER the runtime is forward-compatible (expand-then-contract).

Wave cell — the authority for the chunk's wave (the drawing may repeat it). A
wave value is a label, not a chunk identifier:
  - An integer (`1`, `2`), or an integer plus one lowercase letter for a wave
    inserted later between two others (`2b` runs after `2`, before `3`).
  - Every in-plan Code dep sits in an EARLIER wave, so a whole wave can run at
    once. A chunk that must follow a sibling goes in the next wave, never the same
    one. `/plan-lint` fails a dep in the same or a later wave (`wave-order`).
  - The `/parallel-*` skills read waves from this column alone.

Code-deps cell — machine-read, so refs only:
  - Comma-separated backticked refs, or "—" for none:
      `schema-migration`           a chunk in this plan
      `<track>/<slug>`             a chunk in a sibling track's plan
      `<feature>/<slug>`           a chunk in another feature's plan
      `<feature>/<track>/<slug>`   a chunk in another feature's tracked plan
      `*`                          every other chunk in this plan (the acceptance sink)
      `<plan>/*`                   every chunk in that plan
  - A ref may carry a parenthetical note: `schema-migration (imports its row type)`.
    Any other text fails `/plan-lint` (`deps-cell-prose`).
  - Lists code dependencies only — chunks whose code this chunk imports or
    extends, or whose merge it must follow. Manual-gate and operational
    prerequisites (an operator `--apply`, a provisioned account) live in the
    Manual gates section, not here.

DEDICATED ACCEPTANCE CHUNK (required — the DAG sink):
  - Every engineering plan ends with ONE chunk whose concern is the contract-level
    acceptance suite: executable tests proving each brief Goal is honored on the
    ASSEMBLED feature and each testable scope exclusion stays excluded. Slug names the
    concern (`brief-acceptance-suite`, `goal-conformance-tests`) — never positional.
  - It is a DAG sink: its Code deps cell is `*`, so the suite runs against the whole
    feature and stays current as chunks are added. When a bound cut line keeps some
    chunks out of the suite, the cell lists every delivering chunk instead, and the
    Dependency graph names the exclusions. NO chunk depends on it.
  - It is what the Goals `Verified by` and the testable scope items' `How`
    cells point at. This chunk is ONE concern ("prove the brief contract") no
    matter how many Goals it covers — it is exempt from the multi-concern heuristic.
  - It is contract-level only: it does not re-test what per-chunk TDD already covers
    locally; it proves the brief-level outcomes end-to-end.
-->

| Slug | Chunk | Intent | Wave | Code deps |
|------|-------|--------|------|-----------|
| `<slug-a>` | <chunk name> | Foundation | 1 | — |
| `<slug-b>` | <chunk name> | Behavior | 2 | `<slug-a>` |
| `<slug-c>` | <chunk name> | Behavior | 2 | `<slug-a>` (imports its types) |
| `<slug-d>` | <chunk name> | Hardening | 3 | `<slug-b>`, `<slug-c>` |
| `<acceptance-suite-slug>` | Acceptance suite: prove brief Goals honored, testable scope exclusions excluded | Hardening | 4 | `*` |

## Manual gates

<!--
Optional. Include only when the plan has non-PR steps (operator dry-runs,
`--apply` invocations, snapshot captures) that block downstream chunks.
Each row: a gate name, what blocks it, and an optional "Requires" clause for
prerequisites that aren't simple chunk-merge dependencies.

Drop the section entirely if all blocking is chunk-to-chunk.
-->

| Gate | Blocks on |
|---|---|
| <gate name> | <chunk slugs and/or prior gate> |

Each `--apply` requires:
- <prerequisite, e.g. calibration evidence reviewed>
- <prerequisite, e.g. budget ballpark from --dry-run>
- <prerequisite, e.g. database snapshot captured>

## Dependency graph

<!--
A drawing for people, always included, even when linear. It shows the edges and
the parallelism at a glance. The Wave and Code deps columns are the authority, and
nothing machine-reads this drawing.

It may group chunks under `Wave <label>` headings. Each heading must be a label
the Wave column uses (`/plan-lint` warns on one it does not), and the chunks drawn
under it must carry that label. Or draw a plain arrow chain with no headings.

Add the cross-wave gating rule.
-->

```
Wave 1:    schema-migration ‖ llm-tier-and-runid ‖ orphan-cleanup-hardening
Wave 2:    cascade-rewrite (← llm-tier-and-runid, schema-migration)
Wave 3:    brief-acceptance-suite (← every chunk) — the DAG sink
```

**Cross-wave rule:** don't start wave N+1 until wave N's PRs are all merged (or `--apply`s complete, for manual waves). The acceptance suite is always the final wave — it runs against the assembled feature.

Or, with no wave headings:
```
schema-migration → wikidata-qid-backfill → cascade-rewrite → callsite-migration → brief-acceptance-suite
```

## Risks / unknowns

<!--
Bullet form. One bullet per risk. Each bullet:
  **<short risk title>.** <Impact in one sentence.> <Mitigation, owner, or
  explicit acceptance.>

No vague hedges. If a risk has no mitigation, say so and accept it.
-->

- **<risk title>.** <impact>. <mitigation or owner>.
- **<risk title>.** <impact>. <mitigation or owner>.

## Rollout plan

<!--
Optional. Skip the entire section if no flag, no migration, no monitoring.
Bulleted; only include lines that apply.
-->

- **Feature flag:** <name, default state, who flips it and when>
- **Schema migrations:** <which chunk, ordering relative to others>
- **Production data writes:** <which gates control them>
- **Monitoring:** <log paths, dashboards, alerts>
- **Rollback:** <strategy per chunk; last-resort recovery>

## Out of scope

<!--
Bullets. Mirror the brief's Scope buckets other than "In scope", plus any
technical deferrals this plan introduces. Brief scope bullets are verbatim and
need no reason — the brief already explained. Technical deferrals get a one-line
reason and, when they are genuinely committed-later, a destination (issue or
feature slug) exactly as the brief's Intentionally-deferred bucket requires.
-->

- <brief scope exclusion verbatim>
- <technical deferral> — <one-line reason>

---

Per-chunk implementation plans live in [`implementation/`](./implementation/) and are written just before each chunk starts (see `features/README.md`).
