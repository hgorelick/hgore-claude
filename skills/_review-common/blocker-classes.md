# Blocker classes — shared registry

Used by all six reviewers — `/review-pr-v2`, `/plan-review-v2`, `/engineering-plan-review-v2`, `/brief-review-v2`, `/spec-review`, `/vision-review` — to label remaining unresolved findings (see the per-layer sections below). Hosting skill names which subset is active. The verdict gate logic at the bottom is also shared.

Throughout this file, "a bound `decisions.md` entry / row" means an entry whose `Status:` is `bound`, per `~/.claude/skills/_review-common/principles.md` § What counts as a bound entry — a `superseded`/`obsolete` entry never arbitrates, retracts a finding, or confers carry-forward exemption.

---

## Universal blocker classes

| Class | Meaning | Resolution |
|---|---|---|
| `STABLE_DISAGREEMENT` | Two personas filed contradictory fixes on the same span. | User picks one option; orchestrator applies. |
| `OPEN_QUESTION` | Persona filed a question rather than a fix; OR a fix would weaken tests/types/intent. | User answers / decides; orchestrator does not auto-fix. |
| `FIX_INTRODUCED_PREMISE_INVERSION` | Orchestrator's applied fix rewrote prose (comment, docstring, schema directive, plan body, brief, decisions log) that asserts a claim about behavior, but the claim does not survive verification against the actual repo. The fix itself introduced the lie. Working tree left dirty. | User inspects, corrects the prose to match reality OR amends the underlying code/structure to match the claim. |
| `POLISH_PLATEAU` | Tier-2 weight non-zero but ≤ floor (4). | **Non-blocking** — surfaced for visibility only; ship is acceptable. |
| `REPO_STATE_DRIFT` | `git rev-parse HEAD` changed mid-review. | User re-runs the skill from scratch. |

## PR-only

| Class | Meaning | Resolution |
|---|---|---|
| `BASELINE_RED` | Stage 1 detected pre-existing gate failures on branch HEAD before review. Stage 2/3 were skipped. | User fixes failing gates (or carves them out with stable rationale) and re-invokes. |
| `FIX_INTRODUCED_REGRESSION` | Applied fix broke a gate. Working tree left dirty for inspection. | User inspects, fixes, re-invokes. |

## Artifact-gate classes (brief, chunk, engineering, spec, and vision layers)

Filed by the layers whose artifact runs `/plan-lint` as its deterministic floor. `STRUCTURAL_LINT_FAILED` fires at all five. `AUTHOR_GATE_DRIFT` fires wherever the reviewer recomputes a gate the author sidecar recorded, which is every one of them except the brief.

| Class | Meaning | Resolution |
|---|---|---|
| `STRUCTURAL_LINT_FAILED` | `/plan-lint` short-circuited the review at Stage 0, or the author skill's lint gate refused a draft it could not fix locally. | User fixes structural defects per `/plan-lint` output and re-invokes. |
| `AUTHOR_GATE_DRIFT` | Reviewer's recomputation of an author-side gate disagrees with the author state's recorded values, OR the author state lacks the expected gate field (the author skill was bypassed by a hand-edit, or the sidecar was written by a run that did not compute the field). Engineering-plan layer: applies to `chunk_surface_estimator`. Chunk-plan layer: applies to `prose_density`. Spec layer: applies to `decomposition_gate`. Vision layer: applies to `coverage` and `imagined_spec_author_report`, both of which `/vision-review` recomputes from `vision.md` rather than reading forward from the sidecar. Surfaces the bypass to the user; does not by itself indicate the underlying breach (`CHUNK_SURFACE_EXCESS` or `PROSE_DENSITY_EXCESS` fires separately when thresholds are breached). | The agent reconciles the author state to the reviewer's recomputed values — refresh the recorded gate field and any changed chunk metadata (`chunk_surface_estimator` / `chunk_count` / `chunk_dag` / `introduced_identifiers` at the EP layer, `prose_density` at the chunk layer, `decomposition_gate` at the spec layer, `coverage` / `imagined_spec_author_report` / `map_entries` at the vision layer) so the sidecar matches the on-disk artifact the agent edited. Do not re-run the author skill to clear this: re-authoring re-emits sections wholesale and overwrites the author sidecar, desyncing the in-flight review state (`section_hashes`, `round_number`, blocker carry-forward) — and it is unnecessary, since the reviewer has already recomputed the gate (the source of truth) and any genuine threshold breach fires separately as `CHUNK_SURFACE_EXCESS` / `PROSE_DENSITY_EXCESS`. |

## Brief-only (`/brief-review-v2`)

| Class | Meaning | Resolution |
|---|---|---|
| `STRUCTURAL_SHAPE_FAILED` | `/brief-review-v2`'s Stage 0 Structural Shape Check short-circuited the review because required sections are missing, banned content patterns appeared, frontmatter is malformed, or implementation creep (path:line, schema columns, SQL fragments) leaked into brief prose. A `/plan-lint --type brief` failure at the same stage files `STRUCTURAL_LINT_FAILED` instead — lint is the deterministic floor, this class is the format check on top of it. | User fixes the structural defects (typically: add missing sections, strip addendum / review-attribution / historical-comparison content, hoist implementation creep into the engineering plan) and re-invokes. |

## Spec-only (`/spec-review`)

| Class | Meaning | Resolution |
|---|---|---|
| `SPEC_SHAPE_FAILED` | `/spec-review`'s Stage 0 Structural Shape Check short-circuited the review because required sections (per `~/.claude/skills/_spec-common/spec-format.md`) are missing, banned content patterns appeared, frontmatter is malformed, or implementation creep (path:line, schema columns, SQL fragments) leaked into spec prose. Filed by `/spec-review`'s Stage 0 and by `/spec-author`'s pre-emission Shape gate. A `/plan-lint` failure at the same stage files `STRUCTURAL_LINT_FAILED` instead — lint is the deterministic floor, this class is the format check on top of it. | User fixes the structural defects (add missing sections, strip addendum / review-attribution / historical-comparison content, hoist implementation creep into the engineering plan) and re-invokes. |

## Vision-layer (`/vision-author` + `/vision-review`)

Filed against `vision.md`'s spec map — the decomposition of vision into per-system specs, which is required format of `vision.md` rather than a separate artifact (see `~/.claude/skills/_decompose-common/decomposition-principles.md`). Each class is the vision-layer analog of a class one layer down, named distinctly so the user-facing resolution is precise. Two of them also fire at the spec layer, on different evidence: `MAP_CONFORMANCE_GAP` reads the same map from below, checking the spec under work against the entry that assigns it; `HOIST_INCOMPLETE` reads `features/README.md`'s deferred-surface list and needs no map at all, which is why it fires in projects that have no vision layer.

| Class | Meaning | Resolution |
|---|---|---|
| `VISION_SHAPE_FAILED` | `/vision-review`'s Stage 0 Structural Shape Check short-circuited the review because required sections (per `~/.claude/skills/_vision-common/vision-format.md`) are missing, a spec map entry is malformed, banned content patterns appeared, or frontmatter is malformed. The vision-layer equivalent of `SPEC_SHAPE_FAILED`. A `/plan-lint` failure at the same stage files `STRUCTURAL_LINT_FAILED` instead — lint is the deterministic floor, this class is the format check on top of it. | User fixes the structural defects (add the missing section, repair the map entry, strip addendum / review-attribution / historical-comparison content) and re-invokes. |
| `VISION_COVERAGE_GAP` | A vision section, vocabulary-table term, decision-ledger item, or cut-list item that no spec map entry owns and no unowned line names. The Coverage audit enumerates from `vision.md` itself, never from the map, so an omitted unit is falsifiable rather than invisible. The vision-layer analog of `BRIEF_GOAL_UNDELIVERED`, and the vision-layer name for the defect `DECOMPOSITION_COVERAGE_GAP` names at the spec layer — one unit files one class, never both. | One of: (a) assign the unit to a spec map entry; (b) name it in the map's unowned block; (c) drop the vision material the unit came from. |
| `SPEC_BOUNDARY_UNBOUND` | Two spec map entries claim one surface, or the Imagined-spec-author dry run could not answer a question from the target spec's map entry plus its `specs/README.md` entry alone. The vision-layer analog of `IMPLEMENTABILITY_GAP` with the same semantics: **gates `CLOSED` only; does not gate `APPROVED`.** Authoring is blocked for every spec a pending call touches; the rest of the roster stays authorable. Distinct from `SEAM_PREDICATE_MISSING`, which fires when the seam cannot classify the next rule rather than when a unit cannot be authored. | Director binds the boundary at Seam alignment; the pick lands as a `Status: bound` entry in `specs/decisions.md` and the map entry is rewritten against it. Not auto-fixable — which placement is right is a design-ownership call. |
| `MAP_CONFORMANCE_GAP` | A shipped `specs/<slug>/spec.md` defines a surface its map entry does not claim, or omits one the entry claims it owns. A map entry is a claim about a real file, so this is falsifiable rather than a matter of judgment. Fires at both layers: `/vision-review`'s map-conformance stage checks every shipped spec against its entry; `/spec-review`'s Vision trace checks the spec under work against the entry that assigns it. The layer-above analog of `BRIEF_NONGOAL_TRESPASS`. | One of: (a) rewrite the map entry to match what the spec defines; (b) move the surface into the spec the map assigns it to; (c) re-cut the boundary as a director call and rewrite both sides. |
| `VISION_AMENDMENT_NEEDED` | A spec or a map entry needs a rule `vision.md` does not carry, or contradicts one it does, and vision refused to grow. The vision-layer analog of `BRIEF_AMENDMENT_NEEDED`. A spec that contradicts vision is amending it, and the amendment lands in the contradicted vision section explicitly — never silently. `/spec-author` and `/spec-review` do not edit `vision.md`, so the amendment escalates as a director call rather than resolving in place. | User amends the contradicted section of `vision.md`, or drops the spec surface that needs the rule. The decomposition re-derives against the amended section in the same `/vision-author` run. |
| `HOIST_INCOMPLETE` | A parked item left the layer's state sidecar but its substance is not present in the artifact that was to absorb it, or a surface a shipped spec carried on loan was never released to the spec that owns it. State sidecar is `specs/README.md` at the vision layer, `features/README.md`'s deferred-surface list at the spec layer. The decomposition-layer analog of `REMEDIATION_INCOMPLETE`; severity inherited from the parked item. | User completes the hoist — carry the parked substance into the authored artifact, or restore the sidecar entry until it lands. A parked item is dropped only in the reconcile pass following its owner's authoring, and only after its substance is verified present there. |

## Decomposition (vision + spec layers)

Filed by the decomposition machinery both layers share (`~/.claude/skills/_decompose-common/decomposition-principles.md`): `/spec-author`'s Decomposition-conformance gate and `/spec-review`'s Stage 1 decomposition checks, and the same checks run by `/vision-author` and `/vision-review` against the spec map. The first three are layer-agnostic and fire verbatim at both layers, except that a coverage gap at the vision layer files `VISION_COVERAGE_GAP` instead. The last three are spec-layer classes; `DECOMPOSITION_SURFACE_EXCESS`'s numeric thresholds fire only at the spec layer, and its structural condition fires at both.

| Class | Meaning | Resolution |
|---|---|---|
| `DECOMPOSITION_COVERAGE_GAP` | A spec unit is neither claimed by a named brief nor excluded by a named seam, OR a claimed invariant carries no proof owner. Units are enumerated mechanically from the spec — every invariant, every feature area, every non-goal, every domain-model or glossary term owing authored content — so an unclaimed unit is falsifiable rather than a judgment call. Disposition is two-state and admits no third: gaps are blockers, never a list the spec carries. At the vision layer the same defect files `VISION_COVERAGE_GAP`. | One of: (a) assign the unit to a brief; (b) exclude it by a named seam whose predicate decides it; (c) defer it — which takes both halves: the unit listed in `features/README.md`'s Deferred spec surface list **and** a `Status: bound` entry in the spec's decisions log naming its destination. A finding whose unit carries that pair is resolved by the deferral; one carrying half of it is not. For a missing proof owner, name the brief owning that invariant's falsifier, or `Director review — <reason>` where no authored artifact could carry the check. |
| `DECOMPOSITION_STATUS_LEAK` | The decomposition section carries churn language: lifecycle words (shipped, next, in flight, parked, on loan, TODO — plus `owed` at the vision layer, where it is roster vocabulary; the spec layer's mandated stub field `*Outcomes owed*` carries the word, so the spec-layer scan does not), dates, counts of what exists yet, or park/loan phrasing. The section states what is permanently true about the boundary; anything that flips as downstream units ship belongs in the layer's state sidecar. `/plan-lint`'s status-token rule is the deterministic floor and fires as `STRUCTURAL_LINT_FAILED`; this class is the review-layer backstop for leaks the token scan misses. | Move the leaked content to the state sidecar — `features/README.md` at the spec layer, `specs/README.md` at the vision layer — and rewrite the section as though the state had never been in it. |
| `SEAM_PREDICATE_MISSING` | A seam carries no split-line predicate, OR carries one that does not decide the units the coverage map assigns by it. Three failure shapes: a predicate naming examples instead of stating a test; a predicate a neighboring seam also satisfies, so neither decides; a seam needing two predicates to state, which is two seams. The bar is applicability — handed a rule the document does not contain, the predicate must return a side with no further argument. Distinct from `SPEC_BOUNDARY_UNBOUND` / `IMPLEMENTABILITY_GAP`: those fire when a unit cannot be authored, this fires when the seam cannot classify the next rule. | Write the predicate as one sentence, split the seam in two where it needed two predicates, or merge the seam away. Spec/vision-layer-only: at the engineering-plan layer an unusable predicate routes as `SPEC_AMENDMENT_NEEDED` instead. |
| `DECOMPOSITION_SURFACE_EXCESS` | The decomposition's surface estimator breached. Spec layer: numeric (`brief_count >= 9` OR `dag_depth >= 4` OR `open_seam_decisions >= 4`; `dag_depth` is the longest dependency path through the Briefs table counted in edges, with the mandated conformance sink excluded — counting the sink would tax every spec one level for its required shape) or structural. Vision layer: structural only. The structural condition at either layer is one thing: a unit carrying material on loan for more than one unwritten downstream unit. A seam needing two predicates against the same neighbor is not size — it is two seams, so it files `SEAM_PREDICATE_MISSING`, and `/plan-lint` hard-fails it first. The layer-above analog of `FEATURE_SURFACE_EXCESS`, and a **director decision** on the same terms — the orchestrator never applies a split itself. | Director splits the spec (or the map entry), or accepts size via a bound row in the layer's decisions log naming the breached sub-metric values (spec layer) or the accepted structural condition (vision layer). |
| `SPEC_NONGOAL_TRESPASS` | A brief scope stub does what the spec's `## Non-goals & scope bounds` excludes, or what the project's cut list cuts. The spec-layer analog of `BRIEF_NONGOAL_TRESPASS`, filed against the decomposition rather than against a plan. Class A per `principles.md` § Cross-artifact authority order — a bound decisions entry that itself trespasses a Non-goal does not protect the finding; the bound entry is the defect. | One of: (a) drop the trespassing scope from the stub; (b) amend the spec's Non-goal, which is a director call and re-derives the decomposition against the amended section; (c) where the stub straddles a cut line, name in the stub where the line sits. |
| `SPEC_AMENDMENT_NEEDED` | A brief in the decomposition has no spec unit to trace to, OR a stub contradicts a spec section, AND the spec refused to grow. The spec-layer analog of `BRIEF_AMENDMENT_NEEDED`. A brief contradicting its spec is amending it, so the amendment lands in the contradicted spec section explicitly, in the same `/spec-author` run, and the decomposition re-derives against it. Also filed at the engineering-plan layer by `/engineering-plan-author` and `/engineering-plan-review-v2`, when a contradiction they would otherwise file as `BRIEF_AMENDMENT_NEEDED` originates upstream of the brief — in the spec's `## Decomposition` (a seam, a Coverage assignment, a scope stub) or the spec's prose. Amendments route one layer at a time; neither EP skill escalates past the spec. | User amends the contradicted spec section, or drops the brief from the decomposition. At the EP layer: routed to `/spec-author`; the EP skills never edit the spec or its log. |

## Brief-conformance (spec, engineering-plan, chunk-plan, and PR reviews)

These three classes are filed by the Brief-conformance Prosecutor and Scope-fidelity Adversary (see `~/.claude/skills/_review-common/brief-conformance-prosecutor.md`). Per `principles.md` § Cross-artifact authority order, they are Class A — **exempt from decisions-log-first carry-forward retraction**. A bound entry in `decisions.md` that itself trespasses a brief Non-goal does not protect the finding; the bound entry is the defect.

They fire at four layers, and the spec layer runs a subset. At the **spec layer** only `SURFACE_PARITY_GAP` reaches: the same Scope-fidelity Adversary, substituted one level up, prosecutes each claimed quantifying invariant against the stub of the brief claiming it (`/spec-author`'s Decomposition conformance gate, `/spec-review`'s recomputation). The other two have spec-layer names of their own — `SPEC_NONGOAL_TRESPASS` and `DECOMPOSITION_COVERAGE_GAP` — because the artifact above a decomposition is a spec, not a brief. Engineering-plan and chunk-plan reviews judge a *plan* against the brief (Stage 1.5 of `/engineering-plan-review-v2` and `/plan-review-v2`; pre-draft gate of the authors). `/review-pr-v2` judges the *delivered diff* against the brief — its Stage 1.5 Brief-conformance gate runs only when the PR is feature-scoped, and reconstructs each at-risk Goal's domain + authoritative basis to check whether the *code the PR ships* serves the outcome across the slice of that domain the PR's chunk claims (per the engineering plan's Brief-mapping "Delivered by chunks"), on the authoritative input, before anything irreversible consumes it. At the PR layer all three axes are assessable — the diff + branch HEAD are concrete code, so which surfaces it touches, what input it computes on, and what order operations run are observable facts, not DAG-coverage inferences.

| Class | Meaning | Resolution |
|---|---|---|
| `BRIEF_NONGOAL_TRESPASS` | Engineering plan, chunk plan, delivered PR diff, or a `Status: bound` entry in `decisions.md` implements behavior the brief excludes under `## Non-goals`. Detected by the Brief-conformance audit (Stage 1.5 of the plan reviews; pre-draft gate of the authors; Stage 1.5 of `/review-pr-v2` against the delivered diff). | One of: (a) amend `brief.md` to remove the Non-goal (and re-arbitrate any bound entries against the amended brief); (b) drop the trespassing plan section / chunk; (c) un-bind the `decisions.md` entry that committed to the trespass. Resolution path is named in the verdict's blocker entry. |
| `BRIEF_GOAL_UNDELIVERED` | A brief Goal has no chunk in the engineering plan's Brief Mapping table that *non-trivially delivers it*. "Non-trivially delivers" means the chunk's stated work directly produces the Goal's outcome — a chunk whose Brief-mapping entry only routes through `Supporting infrastructure` does not count as delivering a user-facing Goal. Detected by the Brief-conformance audit. At the PR layer, fires when the PR claims (in its description or its chunk's Brief-mapping) to deliver a Goal but the delivered diff produces none of the Goal's outcome — only enabling/infrastructure code. | One of: (a) add a chunk whose stated work delivers the Goal; (b) amend `brief.md` to remove the Goal if it is no longer in scope. |
| `SURFACE_PARITY_GAP` | A brief Goal that quantifies over a domain or names an authoritative signal is delivered short of what its author intended along ANY of three axes: **(1) subset-of-domain** — the outcome holds for some surfaces / media types / call paths / cohorts / cases the Goal covers but not all (the others get a weaker proxy or nothing); **(2) weaker-substitute-basis** — the outcome is produced across the domain but computed on a degraded proxy input instead of the authoritative signal the Goal names (a title heuristic standing in for a classifier verdict; a snapshot dump's count standing in for restored DB links); **(3) premature-action-before-basis** — a consumer acts on the outcome (especially *irreversibly* — a delete, destructive merge, purge) BEFORE its authoritative basis exists at a later pipeline stage, so the action runs on a proxy while the real signal was reachable. Two arrival paths, orthogonal to the axis and both filed here: *silent* (nothing frames the shortfall as a deliberate cut) and *deferred* (a Non-goal / bound decision defers it but the residual is required-work, not a launch-acceptable cut). Weight by reversibility: an irreversible action on a proxy when the authoritative basis was reachable is the sharpest form and defaults to HIGH. Filed at the engineering-plan layer by the per-Goal **Scope-fidelity Adversary** (all three axes; spawned in isolation, one per at-risk Goal — see `_review-common/brief-conformance-prosecutor.md`), not the monolithic Brief-conformance Prosecutor. The subset-of-domain and premature-action axes are engineering-plan-layer only (they are chunk-DAG-coverage properties a single-chunk review cannot assess); the **weaker-substitute-basis axis also fires at the chunk-plan layer**, filed by `/plan-review-v2`'s Stage 1 engineering-plan-trace when a chunk computes a Goal's outcome on a weaker proxy than the authoritative signal its EP row committed — the chunk-layer backstop for an engineering-plan-layer miss (it fires only on unacknowledged drift below the row; a proxy the EP row or a bound decision already committed as launch-acceptable is the EP layer's call, not a finding). **At the PR layer all three axes fire against the delivered diff** — `/review-pr-v2`'s Stage 1.5 Scope-fidelity Adversary checks whether the code the PR ships serves the at-risk Goal's outcome across the domain slice the PR's chunk claims (per the EP Brief-mapping), on the authoritative input, before any irreversible step; a bound **Active** decision that already committed the narrower scope as launch-acceptable suppresses the finding, a `superseded`/`obsolete` one does not. Class A — exempt from decisions-log-first carry-forward retraction. Distinct from `BRIEF_GOAL_UNDELIVERED` (which fires when NO chunk delivers the Goal at all; this fires when a chunk delivers it for part of the domain, on a proxy basis, or too early). | One of: (a) extend coverage — add or widen a chunk so the authoritative basis is produced and served at every consumer the domain touches, at a stage before any irreversible action; (b) scope the Goal's domain down in `brief.md` and add a Non-goal naming the residual — only when the residual is a genuine launch-acceptable cut; (c) for the deferred path where the residual is real follow-up work, the brief must say so explicitly and a follow-up feature must own it. When the Goal is mechanism-phrased, the durable fix is also to rephrase it as an outcome upstream (brief-layer `P-BRIEF-GOAL-OUTCOME-SCOPE`), or the same literal-disjunctive reading defeats the check next round. |

## Feature-scope (brief + engineering-plan layers)

Filed by the Feature-surface gate (`~/.claude/skills/_review-common/feature-surface-gate.md`) — the layer-above analog of `CHUNK_SURFACE_EXCESS`. All three are **director decisions**: the orchestrator never auto-fixes them and never applies a split itself; it produces the split proposal defined in the gate file and surfaces the choice (split vs. explicit size acceptance). Carry-forward is size-acceptance-row-only, per the gate file's § Acceptance — a row binding an individual decision or chunk does not suppress.

| Class | Meaning | Resolution |
|---|---|---|
| `BRIEF_SCOPE_BUNDLE` | The Goal-cohesion Adversary found a partition of the brief's Goals into two sets each with independent value, delivery, and verification — the brief bundles what should be ≥ 2 features. Filed by `/brief-author` (partial-drafts) and `/brief-review-v2`. | Director either approves the attached split (session agent applies it in a later turn: two briefs, Non-goals/User-facing changes distributed per the partition) or accepts size via a bound decisions.md row with a size-acceptance keyword naming the accepted Goal set. |
| `FEATURE_SURFACE_EXCESS` | The deterministic Feature-surface estimator breached: `dag_depth >= 5` OR `cross_chunk_contract_total >= 12` OR `open_decision_count >= 6`. HIGH on ≥ 2 sub-metrics, MEDIUM on 1. Filed by `/engineering-plan-author` and `/engineering-plan-review-v2` (recomputed; disagreement with the author state's `feature_surface` field files `AUTHOR_GATE_DRIFT`). | Director approves the split proposal or accepts size via a bound row naming the sub-metric values. Residual-scope: acceptance re-fires if any accepted sub-metric grows ≥ 25% or a Goal is added. |
| `FEATURE_NONCONVERGENCE` | Round Memory tripwire: `round_number >= 5` AND (open-blocker count not strictly decreasing over 3 rounds OR `open_question_count >= 8`; cold-history fallback: `prior_blockers` length ≥ 8). The review loop is not closing — the empirical signature of a feature-level bundle. Filed by `/brief-review-v2`, `/engineering-plan-review-v2`, and `/spec-review`. Exempt from ordinary carry-forward; a size-acceptance row only re-arms the trigger at acceptance-round + 5, never silences it. | Director approves the split proposal (the usual resolution — non-convergence at this layer almost always traces to a bundle), or accepts size and commits to arbitrating the open decisions within the re-armed window. |

## Engineering-plan-only

`IMPLEMENTABILITY_GAP` is the one class here that also fires one layer up — see its row.

| Class | Meaning | Resolution |
|---|---|---|
| `BRIEF_AMENDMENT_NEEDED` | Chunk has no brief Goal AND infrastructure-subsection escape doesn't apply AND brief refused to grow. | User amends brief or drops chunk. |
| `IMPLEMENTABILITY_GAP` | **Engineering-plan layer:** Decision-Closure Audit cross-chunk-wiring deferral OR Imagined-Implementer undecided decision / missing identifier. **Spec layer:** the Imagined-brief-author dry run (`/spec-author` § Imagined-brief-author and emission, `/spec-review`'s recomputation) could not answer a question from the target brief's `## Decomposition` stub plus its `features/README.md` entry alone; the finding is keyed by brief slug. The vision-layer analog is `SPEC_BOUNDARY_UNBOUND`. | User binds the decision in the engineering plan body (engineering-plan layer) or answers the question in the contradicted spec section (spec layer). **Engineering-plan layer: gates `CLOSED` only; does not gate `APPROVED`.** Spec layer: gates neither verdict — `/spec-review` stays two-state, and the gap blocks `/brief-author` for the named slug alone while the rest of the roster stays authorable. |
| `CHUNK_SURFACE_EXCESS` | Chunk-index row's aggregate surface exceeds the chunk-discipline ceiling: `concern_count >= 5` (top-level "+"-separated noun phrases) OR `introduced_identifier_count >= 8` (distinct identifiers the chunk creates) OR `cross_chunk_contract_count >= 2` (forward-binding contracts the chunk owns). Distinct from `CONCERN_GATE_FAILED` (a single concern can stay bundled if `decisions.md` covers it; this class catches feature-sized aggregate surface even when each component is bound). Exempt from decisions-log carry-forward unless a `decisions.md` row explicitly arbitrates aggregate surface area ("surface acknowledged", "feature-sized chunk accepted", "atomic landing surface arbitrated") — a row binding component concerns does not retract. | (a) Split the row into N sibling chunks with explicit dependency edges; (b) extract a foundational sub-chunk that other siblings depend on, reducing the original row's surface to just the foundation; (c) add a `decisions.md` row whose Resolution explicitly arbitrates aggregate surface area (not just one component concern); then re-invoke. |
| `UNCORROBORATED_RESET` | Single-persona RESET reclassified to CRITICAL HARD per the corroboration rule. RESETs have two subclasses with different corroboration thresholds: `repo-state` (requires 2 personas on the same span); `brief-environment` (requires either 2 personas OR 1 persona + a verbatim contradicting citation from `CLAUDE.md` / project memory / source-of-truth). Subclass appears in the verdict label. | User reads the claim, decides whether to re-scope or dismiss. |
| `GOAL_VERIFICATION_GAP` | The engineering plan does not commit an executable proof that a brief Goal is honored or that a testable Non-goal stays excluded. Fires when ANY of: (a) the plan has no **dedicated acceptance chunk** (a final chunk, a DAG sink depending on every delivering chunk, whose concern is the contract-level acceptance suite); (b) a brief Goal's `Verified by` cell in Brief mapping → Goals is empty, or is `Manual review` for a Goal whose outcome is observably automatable (a Goal that *could* be asserted but is left to manual check is a gap, not an exemption); (c) a brief Non-goal classified `testable-absence` in Brief mapping → Non-goals enforcement has no assert-absence test owned by the acceptance chunk; (d) a Non-goal is marked `scope-boundary` (no test) when its exclusion is in fact observably assertable (mis-classification hiding a missing test). Detected by the Ground-Truth Goal-verification audit. This is about brief Goal/Non-goal honoring, so it is **Class A** per `principles.md` § Cross-artifact authority order — exempt from decisions-log-first carry-forward retraction; a bound `decisions.md` entry does not drop it. Distinct from `BRIEF_GOAL_UNDELIVERED` (no chunk *delivers* the Goal) and `SURFACE_PARITY_GAP` (the Goal is delivered short of its domain/basis): this fires when the Goal may be delivered fine but nothing *proves* it, so a future refactor can silently break the contract with no failing test. Contract-level acceptance proof is a distinct property from per-chunk TDD, which proves local behavior only. | One of: (a) add the dedicated acceptance chunk (final DAG sink) and enumerate its Goal/Non-goal acceptance proofs in Brief mapping; (b) fill the missing `Verified by` / absence-test cell, naming the acceptance chunk; (c) re-classify a mis-marked `scope-boundary` Non-goal to `testable-absence` and give it a proof; (d) for a Goal genuinely un-automatable, keep `Manual review` AND record the one-line reason it cannot be an executable assertion, which the review persona scrutinizes. |

## Repo-premise (engineering-plan + chunk-plan layers)

Filed by the Repo Reality Sweep (`~/.claude/skills/_review-common/repo-reality-sweep.md`) — the one stage whose universe is enumerated from the **repository** rather than from the artifact. Every other discovery path checks claims the plan *makes*; this class covers claims the plan *omits*, which no amount of re-reading the plan can surface because silence is not falsifiable.

| Class | Meaning | Resolution |
|---|---|---|
| `REPO_PREMISE_GAP` | The plan's premises about the code it will touch do not survive reading that code, along ANY of three axes. **(1) incumbent divergence** — the chunk replaces or extends shipped code, its design differs from what that code actually does, and the difference is not stated; the sharpest form is a *secondary* write the incumbent performs and the replacement drops (a cache timestamp, an audit row, a provenance column, a cleanup), because the plan describes the primary job and the omission is invisible on the page. **(2) caller closure** — an existing caller of a symbol / file / table / column / route the chunk changes is not accounted for, whether by update, by an unaffected-because argument, or by a named residual; a symbol already enumerated against *one* invariant the plan asserts but not the rest is the common shape, and it reads as coverage. **(3) dependency guarantee** — a primitive the chunk newly makes load-bearing guarantees less than the plan's use of it assumes, judged **at the plan's stated scale**; this fires hardest where the chunk widens a population, drops a filter, or raises a fallback to primary, since a dependency adequate at hundreds of rows can be flatly wrong at thousands. Axis 3 is reachable by neither of the others — the plan does not diverge from the dependency (it adopts it) and the dependency is not a caller (it is a callee), so from inside the plan it reads as a solved primitive. Severity by consequence, not by axis; weight by irreversibility, since these plans routinely gate one-shot or destructive steps. Report the measured blast radius wherever a cheap read-only query or grep settles it — "3,354 of 7,128" and "some" resolve differently. | One of: (a) state the divergence in the plan and, where it was unintentional, restore the dropped behavior as an explicit write-set step; (b) account for the caller — update it, argue it unaffected, or bind it as a disclosed residual; (c) for a dependency gap, either strengthen the use (add the corroborating check), narrow the population the chunk applies it to, or disclose the shortfall with the population **sized** — this is a director decision, not an auto-fix. **When applying any of these, re-run the three questions on the fix itself**: a remedy is new design against the same codebase, and the failure mode is authoring a check the repo already implements adjacent to what you read. Grep before you specify; import rather than redefine. |

## Plan-author-only (chunk-plan authoring)

These classes are filed by `/plan-author` at write time as the prevention-side mirror of `/plan-review-v2`. The reviewer-side equivalents (where they exist) usually fire as `STRUCTURAL_LINT_FAILED` because `/plan-lint` is the reviewer's deterministic floor; the author classes are stricter and named distinctly so the user-facing decomposition recommendation is precise.

| Class | Meaning | Resolution |
|---|---|---|
| `CONCERN_GATE_FAILED` | Chunk plan's H1, Goal sentence, OR engineering-plan chunk-index description matched a multi-concern refusal pattern: self-disclosure (`\bN-concern\b`, `bundle`), conjunctive AND, three+ comma-separated independent noun phrases, plus-separated bundle, OR ≥2 independent clauses in the Goal sentence. The author skill refused to proceed past the Concern gate (`/plan-author`) or Concern-lint gate (`/engineering-plan-author`) and the cross-side warm-mode carry-forward consultation found no applicable arbitration in the engineering-plan reviewer state, the engineering-plan-author state, or the engineering plan's `## Decisions closure` section. | One of (all performed by the agent as targeted plan edits, not by re-running the author): (a) decompose the chunk into one-concern siblings directly in the engineering plan (chunk index + dependency graph + brief mapping); (b) rewrite the engineering-plan chunk-index row description to single-concern phrasing citing a `decisions.md` arbitration entry; (c) add an explicit `## Decisions closure` row arbitrating the bundle (`bound` status, includes a concern-family keyword like `bundle` / `mutually load-bearing` / `transactional invariant`); then reconcile the author state's concern/surface fields to match. Re-running the author skill within a review loop desyncs the in-flight review state and is not the remedy — the author is re-run only for a user-requested wholesale re-author. |
| `BUDGET_EXCEEDED` | Chunk plan exceeded the 500-line / 40k-token hard cap. Almost always signals overscoping that the Concern Gate didn't catch via headers (a single-concern chunk rarely needs more than 300 lines). | User decomposes the chunk via engineering-plan amendment, OR overrides with `--bypass-byte-budget` (logged in the sidecar as a deliberate exception; reviewer treats with extra scrutiny). |
| `PROSE_DENSITY_EXCESS` | Chunk plan's on-disk prose density breached the Prose-Density gate. The gate fires when ANY of: `bytes_per_line_avg >= 200` across §Conventions + §Tests to add + §Acceptance criteria (excluding code-fence blocks and table rows); `bullet_word_count_max >= 400` for any single bullet; `parenthetical_nesting_depth_max >= 3` in any single sentence. Targets the artifact-bloat failure mode: per-bullet defensive accretion regardless of provenance — fix accretion in this invocation, prior-invocation bloat surviving warm-mode rewrite (the partial-draft path preserves ~80% of the plan byte-stable, so prior bloat persists if the current invocation doesn't touch it), first-Draft defensive density, or hand-edits. The on-disk artifact is the measurement target; how the bloat arrived is irrelevant. Distinct from `BUDGET_EXCEEDED` (whole-document length) and from `CONCERN_GATE_FAILED` (number-of-concerns at the row level); this class targets per-bullet structural quality regardless of total document length. Gate runs unconditionally after Ground-truth audit; the only skip path is `--draft` mode. Carry-forward applies only when a `decisions.md` row at the parent feature explicitly arbitrates *density* — Decision column substring-matching the chunk slug, `Status: bound`, AND Resolution column containing a density-acknowledgement keyword (`prose density acknowledged`, `byte-format prescription density accepted`, `procedural verification depth required`, `regex specification accepted`). A row binding the chunk's *content* without acknowledging density does not retract. | One of (all performed by the agent as targeted plan edits, not by re-running the author): (a) split each overgrown bullet into N peer bullets at the same indentation level (sub-clauses with their own citations become peers, not nested clauses); (b) promote nested parentheticals to peer bullets (three-deep nesting almost always re-flows as three sibling bullets); (c) cite a `decisions.md` row arbitrating density per the carry-forward criteria above; then reconcile the author state's `prose_density` field to match. Re-running `/plan-author` within a review loop desyncs the in-flight review state and is not the remedy. |

---

## Remediation-completeness (PR, chunk-plan, engineering-plan, brief, spec, and vision layers)

Filed by the between-round completeness check each of those six reviewers runs over the **prior** round's blockers. Post-fix premise verification and same-round focused re-prosecution both scope to the orchestrator's *own* edits inside the round that made them; these two classes cover the remediation the **user** writes *between* rounds, which no other stage sees.

| Class | Meaning | Resolution |
|---|---|---|
| `REMEDIATION_INCOMPLETE` | A prior blocker's fix landed in the section, file, or line that motivated it and did not reach the sites coupled to it — so the blocker reads as closed while its consequences are unbuilt. Coupled sites are layer-specific: other call sites and the tests covering the change (PR); the Factoring Contract and the parent EP's chunk-index row (chunk plan); gate tables, protection enumerations, and count claims over any set the fix resized (engineering plan); every downstream `engineering-plan.md` tracing to the brief (brief); both sides of a moved seam, every Coverage row the fix re-disposed, the stubs of the briefs those rows name, and `features/README.md` where the fix moved state (spec); the map entries on **both** sides of a moved seam, the `Covers` field of every entry whose section the fix touched, the unowned block where a unit changed disposition, `specs/README.md` where the fix moved state, and the `specs/decisions.md` entry the arbitration should have produced (vision). Severity is inherited from the original blocker. | User completes the sweep across the named missed sites. The surviving sites feed the Class Sweep as seeds rather than waiting for a persona to rediscover them next round. |
| `DECISIONS_PROVENANCE_GAP` | An arbitration made to close a prior blocker was never recorded in `decisions.md`, OR an artifact cites a `decisions.md` entry that does not exist (resolved by heading, not by date alone). HIGH. | User writes the missing bound entry. Until they do, the arbitration cannot be retracted by decisions-log-first carry-forward, so the same ground is re-prosecuted every round — which is the failure this class names. |

Both are **exempt from ephemeral (`recently_resolved_blockers`) carry-forward**: each is an assertion about the completeness of the carry-forward record itself, so retracting it against that record is circular. `DECISIONS_PROVENANCE_GAP` is **additionally exempt from decisions-log-first retraction** — a citation to an entry that does not exist cannot be retracted by the log it points at.

## Chunk-convergence (chunk-plan review)

Filed by `/plan-review-v2`'s Round Memory Pass — the chunk-layer analog of `FEATURE_NONCONVERGENCE`, catching the reset treadmill that runs *below* the open-blocker count. A plan can render APPROVED with zero open blockers every round and still never converge, because each round finds a real material fix, applies it, and resets the two-consecutive-clean counter. The failure is invisible to the open-blocker tripwire (the count is always 0) and to the reviewer of any single round (each round looks like clean progress); only the streak across rounds shows it.

| Class | Meaning | Resolution |
|---|---|---|
| `CHUNK_NONCONVERGENCE` | Round Memory tripwire: `reset_streak >= 3` — three or more consecutive most-recent rounds each rendered APPROVED-with-material-fixes (0 open blockers, but fixes that materially changed the plan and reset convergence per §3h). The empirical signature of a chunk whose defect surface has no natural bottom at the plan layer — typically an upstream chunk trying to prove whole-artifact completeness a sink chunk should own (see `principles.md` § Completeness lives at the sink). Calibrated selective — rare enough that it does not misfire on ordinary multi-round plans. **Does not gate the APPROVED verdict** (there are no open blockers) — it is a **surfaced director decision**, exempt from ordinary carry-forward. | The reviewer stops presenting the round as routine convergence and surfaces a **ship-or-grind** decision as the verdict headline and the banner `--next` line: proceed to `/execute-plan` now (the fixes are applied and the mechanics are sound), or authorize continued rounds. The durable fix is usually to bind the completeness/mechanics split (`principles.md` § Completeness lives at the sink) so the upstream chunk stops re-proving completeness. Each further reset re-surfaces the decision; it never silently resumes the treadmill. |

## Carried residuals (chunk-plan review)

Filed by `/plan-review-v2`'s engineering-plan trace (Stage 1a) against `residuals.md`, the tracked file the engineering-plan review fills past its round ceiling (`round-memory.md` § Round ceiling).

| Class | Meaning | Resolution |
|---|---|---|
| `RESIDUAL_UNDISPOSED` | An open `residuals.md` row this chunk owns (its heading, a Plan-wide row naming it, or a Manual gates row for a gate its PR first exercises) is missing from the plan's `## Carried residuals`, or its `settled` citation does not answer it. HARD; severity is the row's own, floored at MEDIUM. Exempt from carry-forward retraction: the row is the carry-forward record. | Add the row to `## Carried residuals` with a real disposition (fixed in a named section, settled by a citation that answers it, or moved to the owner a bound decision names), and tick it in `residuals.md`. |

## Verdict gates

### Verdict banner — always the LAST thing emitted

Every reviewer ends its response with a verdict banner, and **nothing follows it**, so the user never scrolls up to find the outcome. The banner is **byte-identical across every reviewer and every run** because a shared script renders it — do **not** hand-format it. Run this as the final action, after the state file is persisted:

```bash
python3 ~/.claude/skills/_review-common/verdict_banner.py "<STATUS>" <ROUND> [<BLOCKERS>] --skill /<this-reviewer> [--next "<one line>"]
```

- `<STATUS>` — the reviewer's chosen gate value verbatim: `APPROVED`, `NEEDS USER INPUT`, or — from the three-state reviewers, `/engineering-plan-review-v2` and `/vision-review` — `CLOSED`. Quote it; it contains spaces. Any other value is rejected.
- `<ROUND>` — this verdict's `round_number` (the same number the output block's **Round** line shows; `1` on a cold start).
- `<BLOCKERS>` — the open-blocker count. Pass it for `NEEDS USER INPUT`; omit or `0` on a clean verdict.
- `--skill` — always pass it: this reviewer's slash-command name, e.g. `--skill /plan-review-v2`. On `NEEDS USER INPUT` the script renders the canned Next line from it (`resolve the blockers above (or /explain-blockers), then re-invoke /<this-reviewer>`) and ignores any `--next` text, so blocked-verdict wording never varies.
- `--next` — one line, honored only on a clean verdict: the next step in the pipeline (for `/plan-review-v2` at a second consecutive APPROVED: `plan-doc PR auto-opened — <url>`, or the manual-open analysis line when §3h skipped the auto-open). On `NEEDS USER INPUT`, omit it.

The script's stdout is a complete fenced markdown block, fences included. Emit it **verbatim** as the last lines of your response — do not rewrap, re-space, re-order, or restyle it, and never add a second fence around it or strip its own. It prints exactly:

````
```text
════════════════════════════════════════════
VERDICT: NEEDS USER INPUT — 3 blockers
Round: 4
Next: resolve the blockers above (or /explain-blockers), then re-invoke /plan-review-v2
════════════════════════════════════════════
```
````

The `VERDICT` and `Round` lines are fixed by the script — same status and round in, same bytes out, for every reviewer; that is the deterministic contract. This banner is **in addition to** the verdict rendered inside the output block, never a replacement. In multi-plan mode, run the script once per plan (each with that plan's status / round / blockers) and emit the banners stacked, in the summary table's order.

**The tail shape is fixed.** The response ends with the hosting skill's output block, then the banner, with nothing between them: where the output block's template closes with a `### <Artifact> Status:` line, that line is the last thing before the banner. No prose, headings, or recap intervene, and nothing follows the closing fence.

**Every terminal path banners.** A response that ends the reviewer — full round, mid-cycle `Status: needs-user-input` refusal, compatibility-gate failure, or any other abort — ends with this banner. Refusal and abort paths render `NEEDS USER INPUT` with the open-item count (`1` when the refusal itself is the only item) and this reviewer's `--skill`. Only a user interrupt may leave a response bannerless.

**The triage pair banners too.** `/explain-blockers` and `/solve-blockers` end their responses with the same script, using the triage statuses. `--skill` there names the SOURCE skill to re-invoke (the reviewer or author whose verdict was triaged), and `<ROUND>` is the source verdict's round (`?` when the source carried none):

- **`RESOLVED`** — fixes were applied this response (picks applied, auto-fixes landed, or the solve apply step ran). `<BLOCKERS>` = blockers the applied fixes cover. Canned Next: `re-invoke /<source-skill> to validate the resolutions`.
- **`DECISIONS PENDING`** — the report is rendered and the calls sit with the user (apply declined, or the response ends without applying). `<BLOCKERS>` = open decision count. Canned Next: `make the calls above, then re-invoke /<source-skill>`.
- **Nothing to triage** (clean `APPROVED` / `CLOSED` source, empty blocker list): echo the source verdict — its status, round, and blocker count — so the tail restates where the pipeline stands.
- **Hand-off** (`/explain-blockers` invoking `/solve-blockers`): no banner from the invoker; the invoked skill's terminal path banners.

### PR review (`/review-pr-v2`)

- **APPROVED** when ALL of:
  - Tier-1 weight = 0
  - Tier-2 weight ≤ 4
  - All gates GREEN after fixes
  - No `BRIEF_NONGOAL_TRESPASS`, `BRIEF_GOAL_UNDELIVERED`, `SURFACE_PARITY_GAP` (feature-scoped PRs only — see `/review-pr-v2` § Stage 1.5), `STABLE_DISAGREEMENT`, `OPEN_QUESTION`, `FIX_INTRODUCED_REGRESSION`, `FIX_INTRODUCED_PREMISE_INVERSION`, `BASELINE_RED`, `REPO_STATE_DRIFT`
- **NEEDS USER INPUT** otherwise.

### Chunk plan review (`/plan-review-v2`)

- **APPROVED** when ALL of:
  - Stage 0 Structural Lint Gate exited 0
  - Tier-1 weight = 0
  - Tier-2 weight ≤ 4
  - No `BRIEF_NONGOAL_TRESPASS`, `BRIEF_GOAL_UNDELIVERED`, `SURFACE_PARITY_GAP`, `PROSE_DENSITY_EXCESS`, `AUTHOR_GATE_DRIFT`, `STABLE_DISAGREEMENT`, `OPEN_QUESTION`, `FIX_INTRODUCED_PREMISE_INVERSION`, `REPO_PREMISE_GAP`, `REPO_STATE_DRIFT`, `RESIDUAL_UNDISPOSED`
- **NEEDS USER INPUT** otherwise.

### Brief review (`/brief-review-v2`)

- **APPROVED** when ALL of:
  - Stage 0 exited clean (no `STRUCTURAL_LINT_FAILED`, no `STRUCTURAL_SHAPE_FAILED`)
  - Tier-1 weight = 0
  - Tier-2 weight ≤ 4
  - No `STABLE_DISAGREEMENT`, `OPEN_QUESTION`, `FIX_INTRODUCED_PREMISE_INVERSION`, `REPO_STATE_DRIFT`, `BRIEF_SCOPE_BUNDLE`, `FEATURE_NONCONVERGENCE`
- **NEEDS USER INPUT** otherwise.

### Spec review (`/spec-review`)

Two-state. `IMPLEMENTABILITY_GAP` gates neither verdict at this layer — it blocks `/brief-author` for the slug it names while the rest of the roster stays authorable.

- **APPROVED** when ALL of:
  - Stage 0 exited clean (no `STRUCTURAL_LINT_FAILED`, no `SPEC_SHAPE_FAILED`)
  - Tier-1 weight = 0
  - Tier-2 weight ≤ 4
  - No `STABLE_DISAGREEMENT`, `OPEN_QUESTION`, `FIX_INTRODUCED_PREMISE_INVERSION`, `REPO_STATE_DRIFT`, `SURFACE_PARITY_GAP`, `AUTHOR_GATE_DRIFT`, `REMEDIATION_INCOMPLETE`, `DECISIONS_PROVENANCE_GAP`, `FEATURE_NONCONVERGENCE`
  - No `DECOMPOSITION_COVERAGE_GAP`, `DECOMPOSITION_STATUS_LEAK`, `SEAM_PREDICATE_MISSING`, `SPEC_NONGOAL_TRESPASS`, `SPEC_AMENDMENT_NEEDED`, `DECOMPOSITION_SURFACE_EXCESS`, `MAP_CONFORMANCE_GAP`, `VISION_AMENDMENT_NEEDED`, `HOIST_INCOMPLETE`
- **NEEDS USER INPUT** otherwise.

### Vision review (`/vision-review`)

Three-state verdict. Pick exactly one. `SPEC_BOUNDARY_UNBOUND` is the only class that separates the two clean states — it gates `CLOSED` and not `APPROVED`, the same semantic `IMPLEMENTABILITY_GAP` carries one layer down.

Throughout, **the decomposition blockers** are `VISION_COVERAGE_GAP`, `MAP_CONFORMANCE_GAP`, `SEAM_PREDICATE_MISSING`, `DECOMPOSITION_STATUS_LEAK`, `DECOMPOSITION_SURFACE_EXCESS`, `VISION_AMENDMENT_NEEDED`, and `HOIST_INCOMPLETE`. A coverage gap at this layer files `VISION_COVERAGE_GAP`, never `DECOMPOSITION_COVERAGE_GAP` — one unit files one class.

- **CLOSED** — the spec map is shape-correct AND every boundary it draws is bound. `/spec-author <slug>` is unblocked for every spec in the map. Required:
  - Stage 0 exited clean (no `VISION_SHAPE_FAILED`, no `STRUCTURAL_LINT_FAILED`)
  - Tier-1 weight = 0
  - Tier-2 weight ≤ 4
  - Coverage complete — every unit enumerated from `vision.md` is claimed by exactly one entry or named in the unowned block
  - Every seam carries an applicable split-line predicate
  - The next spec is named and scoped
  - No decomposition blocker, and no `SPEC_BOUNDARY_UNBOUND`, `REMEDIATION_INCOMPLETE`, `DECISIONS_PROVENANCE_GAP`, `AUTHOR_GATE_DRIFT`, `STABLE_DISAGREEMENT`, `OPEN_QUESTION`, `FIX_INTRODUCED_PREMISE_INVERSION`, `REPO_STATE_DRIFT`
  - `imagined_spec_author_report.verdict == authorable`

- **APPROVED** — the map is shape-correct BUT one or more boundary calls remain unbound. Spec authoring is **not** unblocked for any spec a pending call touches; the rest of the roster stays authorable. Required:
  - Every CLOSED condition above except the `SPEC_BOUNDARY_UNBOUND` exclusion and the dry-run verdict
  - One or more `SPEC_BOUNDARY_UNBOUND` findings remain
  - `imagined_spec_author_report.verdict == not_authorable`

- **NEEDS USER INPUT** — anything else (Tier-1 weight > 0, OR any blocker other than `SPEC_BOUNDARY_UNBOUND` is present, OR Stage 0 short-circuited).

The semantic difference: APPROVED says "the map is a correct decomposition as far as it is decided; what remains is a director call, not a structural fix." CLOSED says "you can author the next spec and have it cohere with its neighbors."

### Engineering plan review (`/engineering-plan-review-v2`)

Three-state verdict. Pick exactly one.

- **CLOSED** — plan is shape-correct AND every cross-chunk decision is bound. Per-chunk plan writing is unblocked. Required:
  - Tier-1 weight = 0
  - Tier-2 weight ≤ 4
  - No `BRIEF_NONGOAL_TRESPASS`, `BRIEF_GOAL_UNDELIVERED`, `SURFACE_PARITY_GAP`, `GOAL_VERIFICATION_GAP`, `BRIEF_AMENDMENT_NEEDED`, `SPEC_AMENDMENT_NEEDED`, `CHUNK_SURFACE_EXCESS`, `FEATURE_SURFACE_EXCESS`, `FEATURE_NONCONVERGENCE`, `AUTHOR_GATE_DRIFT`, `STABLE_DISAGREEMENT`, `OPEN_QUESTION`, `IMPLEMENTABILITY_GAP`, `UNCORROBORATED_RESET`, `REPO_PREMISE_GAP`, `FIX_INTRODUCED_PREMISE_INVERSION`, `STRUCTURAL_LINT_FAILED`, `REPO_STATE_DRIFT`
  - `imagined_implementer_report.verdict == implementable`

- **APPROVED** — plan is shape-correct BUT cross-chunk decisions remain undecided. Per-chunk plan writing is **not** yet unblocked. Required:
  - Tier-1 weight = 0
  - Tier-2 weight ≤ 4
  - No `BRIEF_NONGOAL_TRESPASS`, `BRIEF_GOAL_UNDELIVERED`, `SURFACE_PARITY_GAP`, `GOAL_VERIFICATION_GAP`, `BRIEF_AMENDMENT_NEEDED`, `SPEC_AMENDMENT_NEEDED`, `CHUNK_SURFACE_EXCESS`, `FEATURE_SURFACE_EXCESS`, `FEATURE_NONCONVERGENCE`, `AUTHOR_GATE_DRIFT`, `STABLE_DISAGREEMENT`, `OPEN_QUESTION`, `UNCORROBORATED_RESET`, `REPO_PREMISE_GAP`, `FIX_INTRODUCED_PREMISE_INVERSION`, `STRUCTURAL_LINT_FAILED`, `REPO_STATE_DRIFT`
  - One or more `IMPLEMENTABILITY_GAP` findings remain
  - `imagined_implementer_report.verdict == not_implementable`

- **NEEDS USER INPUT** — anything else (Tier-1 weight > 0, OR a non-`IMPLEMENTABILITY_GAP` blocker is present, OR a corroborated RESET fired).

The semantic difference: APPROVED says "the *shape* is right; remaining work is decision-making, not structure-fixing." CLOSED says "you can write the next per-chunk plan and have it cohere with the others."
