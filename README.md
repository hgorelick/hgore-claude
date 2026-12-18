# hgore-claude

An opinionated set of Claude Code skills, hooks, and shell helpers for a **spec-driven, review-heavy software development lifecycle**. Drop them into `~/.claude/` and they work in any repo that adopts the `features/` convention.

The pack turns a feature from an idea into merged code through a chain of small, verifiable artifacts — each one **authored** by a skill and then **prosecuted** by an adversarial review skill before the next layer descends from it. Plans are cheap; bad plans are expensive, so the review happens at every layer, not just at the code.

> This repo is a snapshot of the parts of my `~/.claude/` that are generic enough to share — no personal memory, no project transcripts, no machine-specific paths. Examples use a neutral placeholder domain; swap in your own.

## The lifecycle

```
vision.md ──/vision-author──▶ /vision-review      root source of truth + spec map (multi-spec projects only)
   │
   ▼
spec.md ──/spec-author──▶ /spec-review            source of truth + its decomposition into briefs
   │
   ▼
brief.md ──/brief-author──▶ /brief-review-v2      "what & why" for one feature
   │
   ├──/plan-alignment──▶ pick an architecture direction (recorded as a bound decision)
   ▼
engineering-plan.md ──/engineering-plan-author──▶ /engineering-plan-review-v2
   │                                               the chunk DAG between brief and code
   ▼
implementation/<chunk>.md ──/plan-author──▶ /plan-review-v2      one chunk = one PR
   │
   ▼
/execute-plan ──▶ (auto-opens the PR) ──▶ /review-pr-v2 ──▶ merge
   │
   ▼ (when every chunk of a plan has shipped)
/ep-close ──▶ seals the engineering plan; later scope routes to a new track or feature

/ep-viz (any time after the EP exists) ──▶ draws the plan as a clickable HTML page beside it,
                                            flagging where the plan's picture of the app differs from the code
```

Each **author** skill writes the artifact, grounding every claim against the repo and running scope checks and an imagined-reader dry run before it emits. Each **review** skill convenes an adversarial tribunal of persona agents (correctness, security, architecture, testing, …) that attack the artifact, file findings with evidence, apply fixes, and return a verdict. `/plan-lint` is the deterministic structural floor the review skills assume has already passed.

**[SDLC.md](./SDLC.md)** explains the methodology behind this — why every layer is authored then adversarially prosecuted, how verdicts converge, and the context-hygiene practice that keeps the reviews honest.

## What's in here

```
skills/
  # Project vision (multi-spec projects)
  vision-author/  vision-review/              vision.md and its spec map — the root the specs descend from

  # Root spec
  spec-author/  spec-review/                  the project's source-of-truth spec.md + its brief decomposition

  # Feature brief — the "what & why"
  brief-author/  brief-review-v2/
  plan-alignment/                             choose an architecture direction, record the pick

  # Engineering plan — the chunk DAG
  engineering-plan-author/  engineering-plan-review-v2/

  # Per-chunk implementation plans
  plan-author/  plan-review-v2/
  plan-lint/                                  deterministic structural lint (briefs, EPs, chunk plans)

  # Execution & shipping
  execute-plan/                               TDD implementation of one chunk; auto-opens its PR
  open-pr/                                    commit in logical chunks, push, open a PR
  review-pr-v2/                               adversarial tribunal on the branch's PR
  merge-and-cleanup/                          merge PRs that clear the merge bar, then tear down
                                              their worktrees (pr_ready.py defines the bar)

  # Running a whole wave at once
  parallel-plan-author/  parallel-plan-review/   one background lane per chunk in a wave,
  parallel-execute-plan/ parallel-review-pr/     each in its own worktree
  resume-orchestrator/                        pick the orchestrator role back up after a /clear
  ep-viz/                                     draw an engineering plan as a clickable HTML page; flags
                                              where the plan's picture of the app differs from the code
  ep-close/                                   seal an engineering plan once every chunk has shipped

  # Blocker handling & scope
  explain-blockers/                           triage a review's blockers into decisions for you
  solve-blockers/                             research each blocker to a recommended fix
  scope-check/                                does the plan deliver each brief Goal in full?

  # Setup & shared internals
  features-init/                              scaffold the features/ folder in a new project
  _author-common/ _plan-common/               shared protocols the skills load
  _review-common/ _spec-common/
  _vision-common/ _decompose-common/
  _parallel-common/                           wave resolution + the lane / orchestrator procedure
  _orchestrator/                              board, lane runner, and localhost dashboard
hooks/
  block-self-scheduling.sh                    ask before Claude self-invokes /open-pr, /execute-plan,
                                              /review-pr-v2, or a scheduler
  pin-lane-cwd.sh                             keeps each parallel lane's shell inside its own worktree
bin/
  cleanup-worktree.sh                         worktree + branch + Docker-stack teardown, orphan sweep
statusline.sh                                 ctx-usage | dir | branch | model
settings.example.json                         wires up the hooks + statusline
```

## Conventions the pack assumes

The skills operate on a `features/<feature>/` layout at your repo root:

```
features/<feature>/
  brief.md                 what the feature delivers and why
  engineering-plan.md      the chunk DAG (or plans/<track>/engineering-plan.md when large)
  decisions.md             the durable arbitration log
  implementation/<NN>-<chunk-slug>.md   one per-chunk plan; one chunk = one PR
```

Plus a project root that carries:

- `spec.md` — the product source of truth (business rules, formulas). A project large enough to carry several specs puts `vision.md` at the root instead, with per-system specs under `specs/<slug>/spec.md` — the vision's spec map decides where each spec's boundary falls.
- `personas/*.md` — the reviewer lenses (`architecture.md`, `security.md`, `testing.md`, …). The review skills load these; **they must exist at your repo root** or the review stops rather than run under-calibrated.
- `CLAUDE.md` — your global rules (the skills read it for project conventions and business rules).

Run `/features-init` to scaffold the `features/` folder and its templates in a new project.

## Install

Symlinking is recommended — `git pull` then updates your live setup with no extra step.

### Option 1: Symlink (recommended)

```bash
git clone https://github.com/hgorelick/hgore-claude.git ~/src/hgore-claude
cd ~/.claude

# Skills — link the whole directory
mkdir -p skills
for d in ~/src/hgore-claude/skills/*/; do ln -s "$d" "skills/$(basename "$d")"; done

# Hooks
mkdir -p hooks
for f in ~/src/hgore-claude/hooks/*.sh; do ln -s "$f" "hooks/$(basename "$f")"; done

# Worktree teardown script (/merge-and-cleanup calls it by name, so it must be on PATH)
mkdir -p ~/.local/bin
ln -s ~/src/hgore-claude/bin/cleanup-worktree.sh ~/.local/bin/cleanup-worktree.sh

# Statusline
ln -s ~/src/hgore-claude/statusline.sh statusline.sh
```

### Option 2: Copy

```bash
git clone https://github.com/hgorelick/hgore-claude.git ~/src/hgore-claude
cp -R ~/src/hgore-claude/skills/*    ~/.claude/skills/
cp ~/src/hgore-claude/hooks/*        ~/.claude/hooks/
cp ~/src/hgore-claude/statusline.sh  ~/.claude/statusline.sh
cp ~/src/hgore-claude/bin/cleanup-worktree.sh ~/.local/bin/   # must be on PATH
chmod +x ~/.claude/hooks/*.sh ~/.claude/statusline.sh ~/.local/bin/cleanup-worktree.sh
```

### Wire up `settings.json`

If you don't have a `~/.claude/settings.json`, copy the example. If you do, merge the `statusLine` and `hooks` blocks from `settings.example.json` into it. The hook `command` paths resolve `~` at execution time, so they're portable across machines.

```bash
cp ~/src/hgore-claude/settings.example.json ~/.claude/settings.json   # only if you have none
```

### Verify

```bash
claude --version
# Then in any repo:
#   - statusline shows: ctx-usage | dir | branch | model
#   - /<skill-name> lists brief-author, plan-review-v2, execute-plan, …
#   - Claude self-invoking /open-pr surfaces a permission prompt (block-self-scheduling)
#   - the Python helpers' tests pass:
#       cd ~/.claude/skills/_orchestrator && python3 -m unittest discover -p 'test_*.py'
```

## How the flow runs in practice

1. `/brief-author <feature>` then `/brief-review-v2 <feature>` until the brief is APPROVED.
2. `/plan-alignment <feature>` to pick an architecture direction (bound in `decisions.md`).
3. `/engineering-plan-author <feature>` then `/engineering-plan-review-v2` until CLOSED. `/ep-viz <feature>` draws the plan as a page you can click through, so a wrong premise about the app shows up before chunk plans exist.
4. Per chunk: `/plan-author <feature>/<chunk>` then `/plan-review-v2`. A second consecutive APPROVED auto-opens the plan's docs PR.
5. `/execute-plan <feature>/<chunk>` — TDD implementation inside an isolated worktree; on a clean (COMPLETE) verdict it auto-opens the chunk's PR into `main`.
6. `/review-pr-v2` on the PR (started fresh so the review is independent of the code-writing session) until two consecutive APPROVED verdicts, then `/merge-and-cleanup` merges it and tears down the worktree.
7. When the plan's last chunk has merged: `/ep-close` seals the plan. A closed plan accepts no new chunks — later scope routes to an open sibling track, a new track, or a new feature.

When a review returns **NEEDS USER INPUT**, `/explain-blockers` triages the blockers into plain-language decisions, then `/solve-blockers` can research each to a recommended fix.

## Running waves in parallel: the orchestrator

An engineering plan groups its chunks into waves: chunks in the same wave don't depend on each other. The `/parallel-*` skills run one step of the flow on a whole wave at once, one background lane per chunk, each lane in its own worktree:

```
/parallel-plan-author <feature> <wave>     draft every chunk plan in the wave
/parallel-plan-review <feature> <wave>     review each until two consecutive APPROVED (auto-opens the plan PRs)
/merge-and-cleanup    <feature> <wave>     merge the plan PRs that clear the bar
/parallel-execute-plan <feature> <wave>    implement every ready chunk; each lane opens its PR
/parallel-review-pr   <feature> <wave>     review each PR until two consecutive APPROVED
/merge-and-cleanup    <feature> <wave>     merge, tear down, and on to the next wave
```

Each lane is a fresh context, so a review lane never saw the code being written. Chunks whose dependencies haven't merged are held, not run. `fixes/` plus GitHub issue numbers works in place of `<feature> <wave>` for one-off fix plans.

**The orchestrator** is one session you name to chain those steps without asking each time: author → review → merge → execute → review → merge → next wave. It only brings you decisions: open blockers (always triaged with `/explain-blockers` first), a review that hit its round limit, a conflict it can't resolve. The full procedure is `skills/_parallel-common/wave.md` § Orchestrator session. The pieces:

- **Lanes are separate `claude -p` processes** (`_orchestrator/lane.py`), not subagents. You can `/clear` the orchestrator session while lanes keep working.
- **The board** (`_orchestrator/board.py`) is the orchestrator's memory on disk: your standing rules, open decisions, work in flight, next steps. A `SessionStart` hook reloads it after a clear or compaction. `/resume-orchestrator` picks the role back up in a cleared or new session.
- **The dashboard** (`python3 ~/.claude/skills/_orchestrator/dashboard.py`, run from your repo) serves `http://localhost:4747`: the board, live sessions, open PRs with CI and review rounds, and buttons to answer a decision that has options. It sends a Mac notification when something new needs you. Set `ORCH_MILESTONE` to the GitHub milestone it should track. If the repo has a `docs/v1-launch-dag.html` launch plan (a page holding `nodes` and `edges` arrays), it also draws what can start next.
- **Merging** uses `merge-and-cleanup/pr_ready.py`'s bar: a code PR needs green CI and its last two review verdicts APPROVED at its current code. The orchestrator also checks that every review note has a durable home before it merges.

To start: in a fresh session in your repo, tell Claude it is the orchestrator and point it at a feature and wave, or run `/resume-orchestrator`.

The orchestrator assumes macOS (notifications, `lockf`), `jq`, the `gh` CLI signed in, and Claude Code's `claude` on PATH.

## What the hooks do

**`block-self-scheduling.sh`** — a `PreToolUse` matcher on `Skill` and the scheduler tools that returns `ask` when Claude tries to **self-invoke** a hard-to-reverse workflow skill (`/open-pr`, `/execute-plan`, `/review-pr-v2`) or a scheduler. A slash command you type yourself doesn't route through the `Skill` tool, so it only fires on Claude's own programmatic chaining — the thing you want a human in the loop for. A `/parallel-*` lane you started is exempt, so lanes can run unattended.

**`pin-lane-cwd.sh`** — a `PreToolUse` matcher on `Bash`. A lane binds itself to its worktree once; after that, any shell command from that lane that doesn't run inside its worktree is denied. Without it, a lane that forgets its `cd` runs gates against the main checkout and commits onto the wrong branch.

Both hooks are guardrails against Claude's honest mistakes (chaining a skill on its own, forgetting a `cd`). They are not a sandbox. The model can write the lane binding itself, and a command like `cd <worktree>/.. && …` passes the cwd check. Don't rely on them to contain a hostile prompt.

The `SessionStart` entry in `settings.example.json` (`board.py hook`) prints the orchestrator's board, and only in the orchestrator session.

## What the statusline does

`statusline.sh` reads the JSON Claude Code passes on stdin and prints:

```
<ctx-tokens>/<max> (PCT%) | <dir> | (<branch>*) | [<model>]
```

Context usage (color-shifting green→yellow→red toward the cap), working-dir basename, git branch (`*` + tint when dirty), and the short model name. Empty sections are skipped.

## Updating

```bash
cd ~/src/hgore-claude && git pull
```

Symlinked: that's it. Copied: re-run the relevant `cp` commands.

## License

MIT — do whatever you want with these. Attribution appreciated but not required.
