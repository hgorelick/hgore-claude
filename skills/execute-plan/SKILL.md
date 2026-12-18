---
name: execute-plan
description: Implements a reviewed chunk plan end-to-end — TDD-first, contract-respecting, PR-ready — treating the plan as binding and surfacing would-be amendments as blockers instead of editing them. When the project provides a worktree bootstrap script (a root worktree.sh), runs inside an isolated worktree. Use after `/plan-review-v2` approves; it auto-opens the chunk's PR once the local gates are green, then gets the full suites from CI.
user-invocable: true
---

# Execute Plan — TDD-First Chunk Implementation

Once a chunk plan has been authored by `/plan-author` and reviewed by `/plan-review-v2` (both APPROVED), the contract is set and the on-disk file has no `Status:` frontmatter (the author skill removes it on a successful APPROVED emission). This skill drives the implementation through TDD with the Factoring Contract enforced at every gate, then auto-opens the chunk's PR into `main` and waits for green CI on it; the user runs `/review-pr-v2` next in a fresh context. Never edits the plan; never edits decisions.md without surfacing as `OPEN_QUESTION`; never weakens tests to pass.

This is the implementer-side analog of `/plan-author` — chunk plans are written for an implementer with no context, and Claude is that implementer.

**Model policy.** Per `~/.claude/skills/_review-common/principles.md` § Station model policy, this is a `sonnet`-tier station: the passed chunk plan is precisely the contract that makes execution not need the frontier model. The skill runs inline, so the tier is set at invocation — the factory invokes `claude -p --model sonnet --effort medium "/execute-plan …"` (effort per § Station model policy); interactive runs ride the session model (running an expensive session model here spends judgment-tier tokens on work the pipeline already de-skilled). This is guidance for the invoker, not a gate — the skill proceeds on whatever model it finds itself on.

## Shared scaffolding

- `~/.claude/skills/_review-common/principles.md` — repo reality is law, banned rationalizations (the same stance applies at execution time)
- `personas/ai-development.md` — chunk discipline, plan-quality rules, Factoring Contract semantics
- The project's `CLAUDE.md` — TDD discipline, zero-tolerance for pre-existing failures, package-management rules, schema-first / operations-first conventions, source-of-truth files
- The project's `features/README.md` — plan-lifecycle process

## Inputs

`$ARGUMENTS` (one of):

- `<chunk-slug>` — kebab-case slug; resolved by globbing `features/*/implementation/{<slug>,[0-9]*-<slug>}.md` AND `features/*/plans/*/implementation/{<slug>,[0-9]*-<slug>}.md` (the `NN-` creation-index prefix `/plan-author` assigns) if exactly one combined match exists. Ambiguous → ask which feature, naming the track where the feature is tracked.
- `<plan-root>/implementation/<NN>-<slug>.md` — explicit path (legacy unprefixed `<slug>.md` also accepted).
- `<path>.md` — any chunk plan path; freestanding `.scratch/*.md` and git-tracked `fixes/*.md` one-off plans are accepted (they have no decisions.md / engineering-plan.md authority sources).
- (no argument) — list `features/*/implementation/*.md` and `features/*/plans/*/implementation/*.md` whose frontmatter does not have `Status: needs-user-input` (i.e., not mid-cycle), ask which to execute.

**Plan-root resolution.** Per `~/.claude/skills/_plan-common/layout.md`, a feature is **flat** (`implementation/` under `features/<feature>/`) or **tracked** (`features/<feature>/plans/<track>/implementation/`). **`<plan-root>`** below is whichever directory holds the engineering plan indexing this chunk. `brief.md` and `decisions.md` are always at the feature root, shared by every track.

Optional flags:

- `--no-pr` — skip the auto-open; leave the working tree dirty for the user to inspect (they open the PR manually with `/open-pr`).
- `--no-review` — no-op, retained for back-compat: `/execute-plan` never auto-runs `/review-pr-v2` regardless.
- `--no-worktree` — (when your project provides a worktree bootstrap script) skip **Worktree provisioning** and run implementation in the current checkout. Use when you deliberately want to work in place — e.g. a trivial fix, or you are already set up in the tree you want to build in.
- `--resume` — explicit signal that implementation was previously started (e.g., a prior `/execute-plan` was interrupted). Skip re-running already-completed acceptance criteria; pick up where the chunk plan's checklist last marked done.

## Workflow

```
State load                   (deterministic, hard short-circuit)
  ↓ Status frontmatter check; Status: needs-user-input → refuse
Authority-stack read          (deterministic; reads decisions.md, engineering-plan.md, brief.md)
  ↓
Context-pack ingest           (deterministic; Reads every file the plan names)
  ↓
Worktree provisioning         (when a bootstrap script exists; creates an isolated worktree off origin/main — own dev stack/deps/data)
  ↓ every stage below re-anchors to .worktrees/<slug>; skipped with --no-worktree or when already in a linked worktree
HEAD record                   (deterministic; instant)
  ↓ git rev-parse HEAD recorded (re-checked at AC sweep + pre-/open-pr)
  ↓ (plan-readiness re-lint + baseline suite intentionally skipped — trusted-plan fast path)
Test-first authoring          (LLM judgment, applies edits)
  ↓ writes tests proving every "Tests to add" obligation from the plan; runs the suite; expects new tests to FAIL (RED)
Minimal implementation        (LLM judgment, applies edits)
  ↓ smallest delta to flip new tests to GREEN; honors Factoring Contract Owns (writes) / Reads (no writes) / Forbidden
Acceptance-criteria sweep     (LLM judgment + deterministic verification)
  ↓ every AC item observed; commands run, behaviors checked, files created
  ↓ HEAD re-check on entry
Pre-PR verification           (deterministic gates)
  ↓ local set: typecheck = 0 errors; lint = clean; affected tests = green; /plan-lint = clean
  ↓ HEAD re-check before hand-off
Auto-open the PR (inline)     (git + gh directly, not the /open-pr skill; only with the local set green)
  ↓ unless --no-pr; skipped on a BLOCKED verdict — the blocker is surfaced instead
CI verification               (full suites on CI; COMPLETE needs them green)
Stop                          (user starts /review-pr-v2 in a fresh context — never auto-run)
```

There is no inner loop within a single skill invocation. If the user discovers an issue mid-implementation that requires re-planning, the skill stops, surfaces the finding as `OPEN_QUESTION` (or `PLAN_AMENDMENT_NEEDED` when the chunk plan itself is wrong), and the user re-invokes `/plan-author` or escalates to `/engineering-plan-author` per the standard re-planning path.

---

## State load (short-circuits)

`Read` the chunk plan. Extract the YAML frontmatter `Status:` value.

`Status:` is a binary mid-cycle signal: `needs-user-input` (mid-cycle) or absent (ready). Lifecycle signals (in-progress, merged, verified) come from branch / PR / merge state, not frontmatter.

- **`Status: needs-user-input`** → stop. The plan is mid-cycle authoring state (the partial draft was written by `/plan-author` with a `## Pending blockers` section; the user is between resolving blockers and re-invoking the author skill). Emit:

  ```
  PLAN: <plan-path>
  STATUS: REFUSED (artifact in mid-cycle authoring state)

  This chunk plan has frontmatter `Status: needs-user-input`. The author skill
  (`/plan-author`) wrote it as a partial draft with unresolved blockers listed in
  the `## Pending blockers` section. Implementing a partial draft would lock in
  product/architecture decisions the user is still arbitrating.

  Resolve the blockers in `## Pending blockers`, then re-invoke `/plan-author
  <feature>/<chunk-slug>`. The author skill removes the `Status:` frontmatter on a
  successful APPROVED emission; re-invoke `/execute-plan` once the plan is back to
  no-Status-field state.
  ```

- **No `Status:` field, OR any other value** → proceed conditionally on the sidecar check below.

**Sidecar check (draft mode):** `Read` `~/.claude/cache/author-state/<feature>__<chunk-slug>.json`. If `authoring_mode: "draft"` is set, refuse — the plan was written via `/plan-author --draft`, which skipped Plan-lint, Ground-truth audit, and the Prose-Density gate. Implementing a draft plan ships hallucinations. Emit:

  ```
  PLAN: <plan-path>
  STATUS: REFUSED (plan is unhardened — author sidecar reports authoring_mode: "draft")

  The plan-author sidecar at <path> reports authoring_mode: "draft", meaning
  `/plan-author --draft` was invoked. Plan-lint, Ground-truth audit, and the Prose-Density
  gate were all skipped. Implementing a draft plan would ship hallucinations.

  Re-invoke `/plan-author <feature>/<chunk-slug>` without `--draft`, then
  `/plan-review-v2`, then `/execute-plan`.
  ```

If sidecar is absent or `authoring_mode != "draft"`, proceed.

**Branch/PR state check (lifecycle):** Before proceeding, check whether the chunk has already shipped: `gh pr list --search "head:<branch> is:merged" --json number,state` (or equivalent). If a merged PR exists for the current branch AND the chunk plan slug appears in the PR title/body, surface a warning in the verdict ("this chunk appears already-merged in PR #N; proceeding only if --resume was explicitly passed"). The git history is the canonical lifecycle truth; the chunk plan does not carry it.

The Status check is deterministic and runs first.

**On `--resume` semantics.** The `--resume` flag tells `/execute-plan` to skip already-passing acceptance criteria and not re-write tests that already exist with the right assertions — useful when an earlier run was interrupted between the test-first phase and the implementation phase. It is independent of the Status check; pass `--resume` whenever you want the skill to pick up partial progress, regardless of frontmatter.

---

## Authority-stack read (deterministic)

The plan has explicit upstream authority sources. The implementer must Read them in order, top to bottom:

1. **`features/<feature>/decisions.md`** (if the chunk plan is under `features/`) — durable arbitration record. Bound entries CANNOT be contradicted by the implementation. Only Active-section `Status: bound` entries are authoritative — a `superseded`/`obsolete` entry in the `## Archived` tail does not bind, so read the `## Active (bound)` section (per `~/.claude/skills/_review-common/principles.md` § What counts as a bound entry). If the chunk plan asserts something contradicting a bound decision, this is a chunk-plan defect surfaced via `PLAN_AMENDMENT_NEEDED`; stop and ask the user to re-invoke `/plan-author`. Skip if the file does not exist (freestanding plans).
2. **`<plan-root>/engineering-plan.md`** (if the chunk plan is under `features/`) — chunk DAG, cross-chunk invariants, decisions closure. Verify:
   - The chunk's slug appears in the chunk index.
   - The chunk's `Code deps` are either already shipped on `main` (check git log) OR present in the working directory's prior chunks already merged. A `<plan>/slug` ref names a chunk in another plan; `*` means every other chunk in this plan. Unmet deps → stop and surface.
   - Cross-chunk invariants in the engineering plan's Invariants section apply to this chunk's implementation.
3. **`features/<feature>/brief.md`** (if the chunk plan is under `features/`) — Goals, Non-goals, User-facing changes. The chunk plan's Brief link section names the brief Goals this chunk serves; the implementation must deliver them.
4. **The chunk plan itself** — the contract.

**Authority order when artifacts disagree** is class-aware, per `~/.claude/skills/_review-common/principles.md` § Cross-artifact authority order. Classify the conflict first:

- **Product contract** — a brief Goal, Non-goal or User-facing change: `brief.md > decisions.md > engineering-plan.md > chunk plan`. A bound decision or plan text that contradicts the brief is not protected by being bound. Never build it. Stop and surface `PLAN_AMENDMENT_NEEDED` naming the brief entry it breaks. The fix is a brief amendment or dropping the contradicting entry, and the user picks.
- **Cross-chunk wiring** — identifiers, file paths, schema columns, module ownership, transaction boundaries: `decisions.md > engineering-plan.md > chunk plan`. The brief is silent on these by design.
- **Chunk-internal detail** — test names, helper signatures, internal phase splits inside this chunk: the chunk plan is authoritative.

Read order isn't authority order: read in the order above, then arbitrate by class. Consistent across `/brief-review-v2`, `/engineering-plan-review-v2`, `/plan-review-v2`, and this skill.

If the chunk plan asserts something contradicting an upstream source, this is a chunk-plan defect. Surface as `PLAN_AMENDMENT_NEEDED`; do not auto-fix. The user re-invokes `/plan-author` to land the corrected plan.

If two upstream sources contradict each other (e.g., decisions.md says X, engineering-plan.md says Y), surface as `OPEN_QUESTION` — implementation cannot proceed without arbitration.

---

## Context-pack ingest (deterministic)

The chunk plan's "Context pack" section names every file the implementer must Read before starting. This is the section that exists to skip the rediscovery phase. Read each file in full.

If the Context pack names files that do not exist:

- **Single typo / casing mismatch** → look for a near-match file; if exactly one exists, proceed and surface in the verdict ("plan cited `<wrong-path>`; used `<correct-path>` based on case-insensitive match").
- **Multiple matches or no near-match** → stop and surface as `PLAN_AMENDMENT_NEEDED` ("Context pack cites `<path>` which does not exist; user arbitrates").

If the Context pack omits files the implementation will obviously need (e.g., the chunk modifies `backend/src/foo.ts` but the Context pack does not include it), Read them anyway but flag as a SOFT plan-quality finding for the post-implementation summary — the chunk plan should be amended to include them on the next round.

---

## Worktree provisioning (when your project provides a worktree bootstrap script, when applicable)

When your project provides a worktree bootstrap script (a root `worktree.sh`), `/execute-plan` never runs implementation in the primary checkout. Everything from HEAD record onward runs inside a dedicated, isolated worktree created off `origin/main` via that script, which provisions whatever the repo needs — typically its own dev-services stack (isolated database container / volume / port), its own dependencies, and a fresh copy of any seed data. This keeps `main` clean and lets parallel `/execute-plan` sessions run without colliding on shared state.

State-load, Authority-stack read, and Context-pack ingest (above) run in the **invocation checkout** — they only Read inputs. Provisioning happens here; every stage below re-anchors to the worktree.

### When it runs

All three conditions must hold; otherwise this stage is a no-op and execution proceeds in place:

- **Project provides a worktree bootstrap script** — an executable bootstrap script exists at the repo root (`git rev-parse --show-toplevel`). In any project without one, this whole stage is skipped (the skill is global).
- **Not already inside a linked worktree** — `git rev-parse --git-dir` equals `git rev-parse --git-common-dir` (i.e., the primary working tree). If they differ, the session is already in a `.worktrees/<name>` worktree; it is already isolated, so proceed in place without nesting.
- **`--no-worktree` was not passed.**

### Steps

Let `SLUG` = the chunk's prefix-free slug (the same slug used for the H1 / branch, not the `NN-` filename prefix; for `.scratch/` / `fixes/` plans use the plan's basename slug); `MAIN_ROOT` = `git rev-parse --show-toplevel`; `WT_SCRIPT` = `$MAIN_ROOT/worktree.sh`; `WT_PATH` = `$MAIN_ROOT/.worktrees/$SLUG`.

1. **Existing-worktree guard.** If `$WT_PATH` already exists:
   - `--resume` → adopt it: re-anchor to `$WT_PATH`, confirm its checked-out branch is `SLUG`, skip creation, continue at HEAD record.
   - otherwise → refuse `WORKTREE_EXISTS` (a prior run's worktree is still on disk; run `/merge-and-cleanup <SLUG>` first, or pass `--resume`).
2. **Sync + pin the base.** `git -C "$MAIN_ROOT" fetch origin main`. Then pin the branch to `origin/main` explicitly rather than forking off whatever the shared checkout currently has checked out — a concurrent session may have moved the primary tree's HEAD (the shared-tree branch-creation race): `git -C "$MAIN_ROOT" branch --no-track "$SLUG" origin/main`. If that branch already exists with no worktree (a leftover from an aborted create), reuse it under `--resume`; otherwise refuse `BRANCH_EXISTS`.
3. **Provision.** `"$WT_SCRIPT" create "$SLUG"` in a background Bash call (`run_in_background`), because its installs queue behind other gates and can outlast the foreground limit. The next step waits for the call's notification and reads its exit status. Because the branch already exists at `origin/main`, `worktree.sh` checks it out into `$WT_PATH` (it does not fork a new branch off HEAD), then runs the repo's provisioning (for example: an isolated database stack, dependencies, seed-data restore, pending migrations, seed — **can take a few minutes**, heavy by design). A non-zero exit means `worktree.sh` already auto-rolled-back its partial state; surface the script's stderr as `WORKTREE_PROVISION_FAILED` and stop.
4. **Verify base == origin/main.** `git -C "$WT_PATH" rev-parse HEAD` must equal `git -C "$MAIN_ROOT" rev-parse origin/main`. Mismatch → refuse `WORKTREE_BASE_DRIFT`, tear the worktree down (`cleanup-worktree.sh <SLUG>`), and stop. This is the "verify the new base == `origin/main`" gate the shared-tree race demands.
5. **Re-anchor.** Set the working directory to `$WT_PATH` for every subsequent stage. All `npm run lint|typecheck|test`, all DB access, `/plan-lint`, `/open-pr`, and `/review-pr-v2` run from inside `$WT_PATH` against its own isolated dependencies and database.

### Plan file location

Chunk plans live under `features/` on `main`, so a worktree off `origin/main` contains the plan and its full authority stack (decisions.md / engineering-plan.md / brief.md) at the same relative paths — Context-pack, `/plan-lint`, and every reference resolve inside the worktree unchanged. If the plan being executed is not yet merged to `main` (authored on a branch and not merged), the fresh worktree will lack it: reference the plan by its absolute path in the primary tree for `/plan-lint`, and surface a SOFT note that the plan should land on `main` before or with this chunk.

### Final line: the worktree name

Every exit of this skill ends with one line naming the worktree, as the last line of the response. COMPLETE, BLOCKED, `--no-pr`, and every refusal all end this way, with nothing after it. Derive the name from git, never from memory:

```bash
basename "$(git -C "$WT_PATH" rev-parse --show-toplevel)"
```

Run it from the anchored directory (`$WT_PATH` when provisioned or adopted, the current checkout when in place). The line takes exactly one of these forms:

- `Worktree: <name>` — a worktree was provisioned, adopted under `--resume`, or the run went in place inside a linked worktree.
- `Worktree: <SLUG> (exists, not adopted)` — the `WORKTREE_EXISTS` refusal.
- `Worktree: none (<reason>)` — no worktree is on disk for this run. The reason is one of `no bootstrap script`, `--no-worktree`, `refused before provisioning`, `provisioning rolled back`, `torn down after base drift`.

### After merge

`/merge-and-cleanup <SLUG>` merges the chunk's PR once it clears the merge bar, then removes the worktree, its isolated dev stack, and the local branch. `/execute-plan` does not clean up — the worktree must survive for `/open-pr` + `/review-pr-v2` + merge.

---

## HEAD record (deterministic)

`git rev-parse HEAD` once and record. When a worktree was provisioned, this runs inside it (`.worktrees/<SLUG>`), so the recorded SHA is the worktree branch's tip — which the provisioning gate proved equals `origin/main`. The HEAD SHA is re-checked at two later points:

- **Entry to Acceptance-criteria sweep** — the implementer is finished writing code; if HEAD has moved (a parallel worktree committed; the user pulled main), the implementation is now against a stale base.
- **Immediately before invoking `/open-pr`** — last chance to detect drift before the PR opens against the wrong base.

Drift at any checkpoint → surface `REPO_STATE_DRIFT` with both SHAs and stop. The skill does not auto-restart — the user re-invokes against the new HEAD after deciding whether to rebase or abort.

**Plan-readiness re-lint and baseline health are intentionally not run here.** `/execute-plan` trusts the reviewed plan: `/plan-lint` and `/plan-review-v2` already ran, and an upfront baseline suite would just duplicate Pre-PR verification, which is the real correctness gate — a pre-existing failure surfaces there (§ Hard rules § Pre-existing failures). The State-load `Status: needs-user-input` and draft-sidecar refusals still run; they're instant and catch a mis-invocation against a mid-cycle or unhardened plan.

---

## Test-first authoring (TDD discipline)

Per the project `CLAUDE.md`'s test-driven development rule and the chunk plan's "Tests to add" section, write every test case BEFORE writing implementation.

### 1. Read the "Tests to add" section verbatim

Each row is a proof obligation: a behavior that must be proven, the observable that fails on a wrong implementation, and the range or boundary to cover. You design the cases: the golden path, the error paths, and the boundaries the obligation names, each asserting that observable. A literal case the plan names is required as written. File paths come from the test layout, not the plan body (per `P-CHUNK-TEST-PATHS`).

### 2. Determine test file paths

For each test case:

- **Modifying a function** → test belongs in the existing test file for that module (find via `git ls-files | grep <module>.test.`).
- **New module** → new test file in the conventional location (`backend/src/__tests__/<module>.test.ts` or sibling `<module>.test.ts`, follow what the rest of the codebase does — Read the test layout the audit recorded).
- **Integration / e2e** → use the project's existing integration test directory (`backend/test/integration/`, `mobile/.maestro/`, etc.).

If the right test file location is genuinely ambiguous, ask the user before writing.

### 3. Write the test bodies

Per the chunk plan's "Tests to add" specification. Make each test:

- Name the behavior under test in the description (`it('returns null when the user is not authenticated', ...)`)
- Assert the exact expected output / state / side effect.
- Cover the golden path, the error paths, and every range or boundary the obligation names.
- Use existing test conventions (mocking patterns, fixture loading, setup/teardown) — Do not invent new patterns. Read sibling test files first.

### 4. Run the new tests; expect RED

```bash
cd backend && npm test -- <new-test-file>
# OR
cd mobile && npm test -- <new-test-file>
```

- **All new tests RED** → expected; the implementation has not been written yet. Proceed.
- **Any new test GREEN** → distinguish three cases:
  - **(i) The behavior already exists in the codebase** — the chunk plan is wrong; the test is testing existing behavior. Surface as `PLAN_AMENDMENT_NEEDED`; the chunk plan claims behavior that the codebase already provides.
  - **(ii) The test assertion is too weak** — the test passes against undefined or partially-implemented behavior. Strengthen the assertion before proceeding (a test that passes against unimplemented code is a test that won't catch regressions).
  - **(iii) The new test's name collides with an existing test** — the test name matches an existing one but the assertion is genuinely additive (more specific shape, narrower predicate, or covers an edge case the existing test missed). Rename the new test to disambiguate (`it('returns null when X AND Y', ...)` rather than `it('returns null', ...)`), then re-run. If the renamed test still passes, that's case (i) or (ii); diagnose and handle accordingly.

Do not proceed to implementation until every new test is RED for the right reason (the assertion is correct AND the implementation does not yet exist).

---

## Minimal implementation (green discipline)

Write the smallest code change that flips every new test from RED to GREEN, while honoring the chunk plan's Factoring Contract.

### Factoring Contract enforcement

The chunk plan's Factoring Contract section enumerates:

- **Owns (writes)** — exact paths this chunk creates or modifies. Edits outside Owns are forbidden. The label matches the chunk template (`features/_template/chunk.md`) verbatim.
- **Reads (no writes)** — files this chunk depends on but does not modify. If implementation requires modifying a file in Reads, that's a Factoring Contract violation; surface as `PLAN_AMENDMENT_NEEDED`. The label matches the chunk template verbatim.
- **Forbidden** — files / patterns / abstractions explicitly out of bounds.
- **Single concern** — the chunk does ONE thing. If implementation requires doing two things, decompose at chunk-plan level (re-invoke `/engineering-plan-author` to split the chunk).
- **No scaffolding** — don't create premature abstractions; the chunk has < 2 already-merged consumers means the abstraction is invalid (per `/plan-lint`).
- **Abstraction earns its place** — extract only when there's a concrete second consumer.

The Factoring Contract is machine-checked at `/plan-lint` time and re-checked at `/review-pr-v2` time. Violating it during implementation is a forbidden operation; if the implementation truly requires it, the chunk plan is wrong and the user re-invokes `/plan-author`.

### TDD cycle

For each test case (or related cluster):

1. **RED**: confirm the new test fails for the right reason (assertion correct, implementation absent).
2. **GREEN**: write the minimum code to flip RED → GREEN. Don't add unrelated features. Don't pre-emptively handle edge cases the test doesn't enumerate.
3. **REFACTOR**: if the GREEN code introduces duplication or violates project style, refactor — but only where tests still pass. Refactoring that requires test changes is forbidden (TESTS ARE SPEC per CLAUDE.md).

### Forbidden during implementation

- Modifying tests to make them pass. Tests are the spec; if a test is wrong, it's a chunk-plan defect → `PLAN_AMENDMENT_NEEDED`.
- Adding `.skip()` / `.todo()` to silence a failing test (per CLAUDE.md "Forbidden Test Modifications").
- Editing files outside the Factoring Contract's Owns set.
- Editing `decisions.md` (only `/plan-author`, `/engineering-plan-author`, or manual user action edits decisions.md).
- Editing `engineering-plan.md` (frozen once approved per `features/README.md`).
- Editing the chunk plan itself (the implementer never edits the contract; the user re-invokes `/plan-author` if the plan is wrong).
- Bypassing dependency conflicts with `--legacy-peer-deps` or `--force` (per the project `CLAUDE.md` dependency rule).
- Running a destructive or interactive schema-migration command directly (per the project's database-protection rules; use its safe migration wrapper).

### Allowed during implementation

- Auto-fixing pre-existing lint warnings — in files you're editing, or in untouched files the Pre-PR lint run surfaces — per CLAUDE.md zero-tolerance ("every session should leave the codebase strictly better than you found it"). Surface every such fix in the verdict's "ancillary fixes" line so the reviewer can see exactly what changed beyond the chunk's Owns set.
- Renaming variables, adding types, extracting helpers WITHIN the Owns set when it improves readability and tests still pass.
- Updating snapshots when behavior intentionally changed AND the new snapshot matches the new test assertions.
- **Trivial out-of-scope fixes (narrow carve-out):** typo / comment / dead-code fixes in files outside the Owns set — capped at ≤3 lines, no behavior change, no new test coverage need — MAY be applied as ancillary fixes when encountered. Anything beyond 3 lines, OR any behavior change, OR any new test coverage gap surfaces as `PLAN_AMENDMENT_NEEDED` (the chunk plan should grow to absorb the work, OR a separate chunk should land first). The carve-out exists because re-invoking the full plan-author + plan-review pipeline for a one-character correction is disproportionate; it does not exist to launder scope creep. The Pre-PR review (`/review-pr-v2`) catches misuse: any "trivial" fix that exceeds the cap is flagged as a Factoring Contract violation.

---

## Acceptance-criteria sweep

The chunk plan's "Acceptance criteria" section enumerates observable, testable conditions for "done." Each item names a command, test, file+symbol, gate, or user-visible behavior — never a vague verb (`/plan-lint` rejects vague items at plan time).

For each item:

1. **Identify the verification mechanism.** Is it a command (run it)? A test (does the test pass)? A file existence check (does it exist)? A behavior in the running app (test it)?
2. **Run the verification.** Capture the output.
3. **Compare to expected.** The plan states what "passing" looks like.
4. **Record.**

Output a per-item table:

```
### Acceptance criteria sweep

| Item | Mechanism | Result | Notes |
|---|---|---|---|
| 1. `npm run typecheck` reports 0 errors in `backend/` | typecheck | PASS | — |
| 2. New `searchContacts` query returns ≥1 hit for "Jane Doe" | integration test | PASS | `__tests__/searchContacts.test.ts` |
| 3. Existing checkout test still passes | regression | PASS | full suite green |
| ... | ... | ... | ... |
```

Any FAIL → diagnose. If implementation gap → fix. If the AC is genuinely unverifiable as written → surface as `PLAN_AMENDMENT_NEEDED` (the AC was vague enough to slip past `/plan-lint`).

Do not mark the chunk implemented until every AC observably passes. An AC that names a full test suite is observed on CI after the PR opens (§ CI verification). Mark it `CI` in the table until then.

---

## Pre-PR verification

`~/.claude/skills/_review-common/ci-gates.md` says which gates run here and which run on CI. Read it. Before opening the PR, run its **local set**, plus:

```bash
python3 ~/.claude/skills/plan-lint/lint.py <chunk-plan-path>
```

With `--no-pr`, or in a repo its § When it applies rules out, run every gate locally in full instead.

- **All green** → proceed to the auto-open.
- **Any RED** → fix it and re-run the local set on the final tree. Do not push code you know will fail CI.

`/execute-plan` runs no upfront baseline, so a pre-existing failure first surfaces here or on CI. Distinguish it from a regression per § Hard rules § Pre-existing failures before treating a RED as caused by this chunk.

If a regression appears that the new tests don't cover (the implementation broke a pre-existing test):

1. Read the failing test.
2. Determine whether the new behavior is actually correct (the test was wrong) or wrong (the implementation broke an invariant).
3. **The test was wrong** → this is a TDD discipline failure. The new chunk's behavior change should have been captured in a NEW test, not by modifying an existing one. Surface as `PLAN_AMENDMENT_NEEDED`: the chunk plan's "Tests to add" section was incomplete.
4. **The implementation was wrong** → fix the implementation; the existing test was guarding the right invariant.

Never weaken or skip a failing pre-existing test to make implementation pass.

---

## Auto-open the PR (inline)

Once Pre-PR verification is green, `/execute-plan` opens the chunk's PR into `main` **automatically and inline** — it runs the `git` / `gh` steps directly and does **not** invoke the `/open-pr` skill. Going through Bash keeps this out of `~/.claude/hooks/block-self-scheduling.sh` (which guards only the `Skill` tool), so no confirm prompt fires. This is a sanctioned auto-open: the hook exists to stop Claude chaining into `/open-pr` on its own, and a green `/execute-plan` run is the one place that chain is wanted.

**Opening requires all of:** every Acceptance criterion observed PASS, except those marked `CI`; Pre-PR verification green (the local set and `/plan-lint`); the working tree contains only the chunk's intended changes plus recorded ancillary fixes (no stray files, debug prints, or staged `.scratch/` artifacts).

**Gate — do not open on a BLOCKED verdict.** If the run surfaced any blocker (`OPEN_QUESTION`, `PLAN_AMENDMENT_NEEDED`, `REPO_STATE_DRIFT`, a RED local gate, or an unobserved AC not marked `CI`), the verdict is **BLOCKED** — the NEEDS-USER-INPUT equivalent. Skip the auto-open, surface the blocker + its resolution path, and stop. Also skip when `--no-pr` was passed: leave the tree ready and emit the `--no-pr` template below.

Steps (follow the project's commit/PR conventions — `type: description` commits, no AI-attribution trailer):

1. `BRANCH = git rev-parse --abbrev-ref HEAD`; confirm `BRANCH != main` and not detached (normally the `<slug>` worktree branch). On `main` / detached, skip the auto-open and surface why.
2. **Already-open guard.** `gh pr list --head "$BRANCH" --state open --json number` — if a PR exists, `git push` the new commits to it and report that PR; do not open a second.
3. **Commit** the working tree in logical, atomic chunks (one commit per concern — the chunk's implementation, plus any recorded ancillary fixes).
4. **Push:** `git push -u origin "$BRANCH"`.
5. **Open the PR:** `gh pr create --base main --head "$BRANCH" --title "<type>(<scope>): <chunk summary>" --body "<structured body: brief Goals served, acceptance criteria, ancillary fixes; reference the spec.md sections per the brief>"`.
6. Report the PR URL on the verdict's `**PR opened:**` line.

### CI verification

After the PR is open, get the full gates from CI per `~/.claude/skills/_review-common/ci-gates.md` § Full set, on CI. Then set every AC marked `CI` to PASS or FAIL.

- **Green** → the verdict is **COMPLETE**.
- **Red** → fix the cause in this run, commit, push to the same PR and wait on the new commit. The test-first and Factoring Contract rules still bind those fixes. A failure that can't be fixed inside them is **BLOCKED**, with the PR left open and its URL in the verdict.

Then **stop**: the next section covers why `/execute-plan` never runs `/review-pr-v2` itself.

`--no-pr` verdict template (when `/execute-plan` was invoked with `--no-pr`):

```
## Implementation complete: <chunk-slug>

All gates green. Working tree dirty with implementation changes.

Files modified: <count>
Tests added: <count>
Acceptance criteria observed: <count>/<total>

Next step: run `/open-pr` to commit and open the PR, or inspect the working tree
first. /execute-plan skipped the auto-open per the --no-pr flag.

Worktree: <name per § Final line: the worktree name>
```

---

## After the PR: /review-pr-v2 (user-initiated)

Once the PR is open, the next step is `/review-pr-v2` — the post-execution review gate that catches premise inversions in the diff, Factoring-Contract violations the implementer missed, test-coverage gaps, and cross-cutting impact the chunk plan didn't anticipate. `/execute-plan` does **not** run it: the review must be independent of the session that wrote the code, so the user clears context and starts `/review-pr-v2` themselves (per your project's conventions; `block-self-scheduling.sh` guards the skill). It reads the current branch's PR via `gh pr view` and takes no arguments.

---

## Output (verdict template)

```
## Execute Plan Complete: <chunk-slug>

**Plan path:** <path>
**Authority sources read:**
  - decisions.md: <SHA at gate; entries consulted: N>
  - engineering-plan.md: <verified chunk slug + deps + invariants>
  - brief.md: <Goals served: N>
  - chunk plan: <ACs: N>

**HEAD record:** <sha at start>; checkpoints (AC-sweep entry, pre-/open-pr): <unchanged | DRIFT detected → REPO_STATE_DRIFT>

**Test-first:** <N tests added>; all RED before implementation
**Implementation:** <files modified: N>; Factoring Contract honored: <Owns-only edits: bool>
**Acceptance criteria:** <N/N items observed>

**Local gates before the push:**
  - typecheck: PASS  - lint: PASS  - affected tests: PASS  - /plan-lint: PASS
**Full gates on CI:** <green @ short-sha | red: failed jobs | run locally in full: reason>

**Ancillary fixes (pre-existing issues fixed in passing):** <N>
  - <one-line per fix>

**PR opened:** <PR URL | "skipped (--no-pr)" | "not opened — BLOCKED">

### Status: COMPLETE / BLOCKED

(if BLOCKED, the blocker class + actionable resolution path)

Worktree: <name per § Final line: the worktree name>
```

---

## Hard rules

- **Status check is mandatory and runs first.** `Status:` is a binary mid-cycle signal: `needs-user-input` → refuse; absent or anything else → proceed (subject to the sidecar draft check). The plan-author sidecar's `authoring_mode: "draft"` field is the unhardened-plan signal that also REFUSES. Lifecycle states (in-progress, merged, verified) are derived from branch / PR / merge state, not frontmatter.
- **Authority-stack read is mandatory.** Read decisions.md, engineering-plan.md, brief.md, and the chunk plan in that order. Arbitrate conflicts by class, per § Authority-stack read: the brief wins on product contract, `decisions.md > engineering-plan.md > chunk plan` on cross-chunk wiring. The chunk plan is the contract; the upstream artifacts are the constraints.
- **Worktree provisioning is mandatory when your project provides a worktree bootstrap script.** Implementation never runs in the primary checkout: the skill creates an isolated worktree off `origin/main` via `worktree.sh` and re-anchors every write/verify stage (HEAD record through `/open-pr` + `/review-pr-v2`) there. Skipped only with `--no-worktree` or when already inside a linked worktree. The base is pinned to `origin/main` and verified after creation; a mismatch is `WORKTREE_BASE_DRIFT` and stops. Without a root `worktree.sh` the stage is a no-op.
- **The worktree name is always the last line.** Every exit, including refusals, ends with the `Worktree:` line from § Final line: the worktree name, derived from `git rev-parse --show-toplevel`. Nothing follows it.
- **HEAD record is mandatory, with drift checkpoints; plan-readiness re-lint and baseline health are intentionally skipped** (§ HEAD record above for why). HEAD is captured once and re-checked at the entry to Acceptance-criteria sweep and immediately before the auto-open; any drift is `REPO_STATE_DRIFT` and the skill does not auto-restart.
- **TDD is non-negotiable.** Tests proving every "Tests to add" obligation are written and confirmed RED before the corresponding implementation code is written. Tests are never modified to fit the implementation — if a test is wrong, the chunk plan is wrong and the user re-invokes `/plan-author`.
- **Tests-as-spec is non-negotiable.** Per the project `CLAUDE.md` test-driven development rules (tests are the executable spec; removal criteria), tests are not removable or weakenable to make implementation pass. Removing or weakening a test surfaces as `PLAN_AMENDMENT_NEEDED` and stops; the user must justify the removal against spec.md before any test change lands.
- **Factoring Contract is binding.** Edits outside the chunk plan's `Owns (writes)` set, additions to `Forbidden`, or expansion beyond `Single concern` are forbidden operations; surface as `PLAN_AMENDMENT_NEEDED`. The narrow trivial-fix carve-out (≤3 lines, no behavior change, no test gap) is the only exception.
- **Out of scope is binding.** The chunk plan's "Out of scope" section names work that explicitly does not happen in this chunk; pulling adjacent fixes in is a Factoring Contract violation (modulo the trivial-fix carve-out).
- **Decisions.md is read-only at execution time.** The implementer never edits `decisions.md`; if a finding requires amending it, surface as `OPEN_QUESTION`.
- **Engineering-plan.md is read-only at execution time.** Frozen once approved per `features/README.md`. If a finding requires amending it, surface as `OPEN_QUESTION` and the user re-invokes `/engineering-plan-author`.
- **Pre-existing failures are zero-tolerance.** Per CLAUDE.md, "every session should leave the codebase strictly better than you found it." Because the upfront baseline check is skipped, pre-existing typecheck / lint / test failures surface at Pre-PR verification or on CI; fix them in this run — in touched OR untouched files — and surface them in the verdict's ancillary-fixes line. A failure clearly unrelated to the chunk's diff is a pre-existing failure to fix, not a regression from this chunk.
- **Both gate runs are mandatory.** The local set is green before the auto-open, and CI is green on the PR's final commit before COMPLETE (`~/.claude/skills/_review-common/ci-gates.md`).
- **Package management discipline.** Per the project `CLAUDE.md`, never use `--legacy-peer-deps` or `--force` to bypass dependency conflicts; resolve them properly. Where the project has database-protection rules (for example, a safe migration wrapper in place of the raw migration command), follow them.
- **PR is auto-opened inline; review is not.** Once Pre-PR verification is green (unless `--no-pr`), `/execute-plan` opens the chunk's PR into `main` itself — inline `git commit` + `git push` + `gh pr create`, **not** via the `/open-pr` skill, so `block-self-scheduling.sh` never fires. A BLOCKED verdict skips the auto-open and surfaces the blocker instead. `/execute-plan` does **not** run `/review-pr-v2` — that runs in a fresh context the user starts (`--no-review` is now a no-op).
- **Always** prefer `Read` / `Edit` / `Write` over Bash for file I/O (per global CLAUDE.md tool-selection rule).
- **Never** mark the chunk implemented while any gate is RED, any AC is unobserved, or any blocker is unresolved.

## Compliance self-check (before the auto-open)

Before opening the PR, confirm every Hard rule above holds — Status/sidecar refusals honored, full authority-stack and Context-pack read, worktree provisioning correct, HEAD checkpoints clean, TDD and Tests-as-spec upheld, Factoring Contract respected, every AC observed PASS or marked `CI`, Pre-PR verification green, decisions.md/engineering-plan.md/chunk plan untouched, no bypassed package/migration guards. Any gap blocks the auto-open.

---

## Edge cases

- **Chunk plan path resolution ambiguous** (the slug matches in more than one feature, or in more than one track of one feature): stop and ask which, naming feature and track.
- **Chunk plan exists with no `Status:` frontmatter**: this is the canonical APPROVED state since the Status-binary cleanup. Proceed normally.
- **Engineering plan declares `Code deps` not yet shipped**: stop. Surface: "this chunk depends on `<other-slug>`, which is not yet on `main`. Implement `<other-slug>` first, OR re-invoke `/engineering-plan-author` if the dep is incorrect."
- **Cross-chunk file conflict** (this chunk's Owns set overlaps another in-flight chunk's Owns set): stop. Surface as `OPEN_QUESTION` — the engineering plan claimed parallelism that doesn't hold.
- **Plan claims tests that already exist with the same name**: this is the "test passes immediately because behavior already exists" case under Test-first authoring step 4. Surface as `PLAN_AMENDMENT_NEEDED`.
- **TDD cycle reveals the chunk plan's "Tests to add" is incomplete** (implementation passes the listed tests but other tests fail): surface as `PLAN_AMENDMENT_NEEDED`. The chunk plan should have stated an obligation for that behavior too.
- **Mid-implementation discovery of a needed cross-cutting change** (e.g., implementing the chunk reveals a missing helper that other code paths also need): stop. Surface as `OPEN_QUESTION`. The right move is either (a) extract to a separate chunk via engineering-plan amendment, or (b) include the helper in this chunk's Owns set via plan amendment. Either way, the user re-plans, not the implementer.
- **HEAD changes mid-execution**: emit `REPO_STATE_DRIFT`. User re-runs.
- **Worktrees**: When the project provides a worktree bootstrap script, `/execute-plan` provisions its own isolated worktree off `origin/main` (see **Worktree provisioning**) unless `--no-worktree` is passed or it is already running inside a linked worktree. Per CLAUDE.md "Git Worktrees", each worktree has independent dependencies and its own dev-services stack; HEAD record, Pre-PR verification, `/open-pr`, and `/review-pr-v2` all run in that worktree, and the PR opens against its branch. If invoked from inside an existing linked worktree, the skill proceeds in place without nesting.
- **Database migrations in the chunk's Owns set**: per CLAUDE.md "Database Protection (Non-Negotiable)", use the project's safe migration wrapper — never the interactive/destructive migration command directly. Always snapshot before applying. The chunk plan should have named these in the AC; if not, the chunk plan is incomplete.
- **`--no-pr` and the working tree contains existing uncommitted changes** (the user had work in progress before invoking `/execute-plan`): stop. Refuse. The skill's working-tree contract is "clean before, modifications-from-this-chunk after"; mixed-state working trees produce ambiguous diffs at PR review time.

---

## Relationship to sister skills

- **`/plan-author`** writes the chunk plan this skill consumes; its ground-truth pass is why the Status check is the only frontmatter gate needed here.
- **`/plan-review-v2`** prosecutes the plan before this skill runs, but no skill writes a "reviewed" marker, so a user could invoke `/execute-plan` against an unreviewed plan. This skill warns in the verdict by checking whether the chunk's review-state file (slug per `_plan-common/layout.md`) exists with a recent APPROVED verdict.
- **`/open-pr`** is the manual path under `--no-pr`; on a clean completion `/execute-plan` opens the PR inline instead of calling it.
- **`/review-pr-v2`** is the post-execution gate `/execute-plan` never runs — the user starts it in a fresh context so the review is independent of the session that wrote the code.
- **`/engineering-plan-author`** / **`/brief-author`** — re-invoked upstream when the chunk plan reveals a defect at that layer; this skill never edits either artifact itself.
- **`/merge-and-cleanup`** merges the chunk's PR and tears down the worktree this skill provisions; `/execute-plan` itself never cleans up.

The five-skill chain — `/brief-author` → `/engineering-plan-author` → `/plan-author` → `/execute-plan` → `/review-pr-v2` — is the canonical feature-delivery pipeline for this project, making hallucinated work, weakened tests, and Factoring Contract violations at-author-time defects rather than at-review-time ones.
