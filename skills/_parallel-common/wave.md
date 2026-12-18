# Wave lanes — shared procedure

Loaded by `/parallel-plan-author`, `/parallel-plan-review`, `/parallel-execute-plan` and `/parallel-review-pr`. `/merge-and-cleanup` uses only Arguments and Resolve the wave. `/parallel-review-pr` also takes bare PR numbers, and then it uses only the Lanes and Roll-up sections. The others each run one existing skill over every chunk in one wave of an engineering plan, one background subagent ("lane") per chunk. The wrapped skill's rules, gates, verdicts and templates apply unchanged inside each lane. This file adds only what running several at once needs.

## Arguments

`<feature-ref> <wave>`, or `fixes/ <issue-or-plan> …`

- `<feature-ref>` is `<feature>`, `<feature>/<track>`, or a bare track name such as `chat-core`. Resolution follows `~/.claude/skills/_plan-common/layout.md`. A feature with several tracks and no track named is refused with the track list.
- `<wave>` is a label from the Chunk index's `Wave` column: `1`, `2b`. The resolver reads waves and deps from that column and the Code deps column only, through `/plan-lint`'s parser. A plan with no Wave column, or one `/ep-close` closed, is refused. A `<plan>/slug` or `<plan>/*` dep into a closed plan counts as merged, since `/ep-close` closes a plan only once every chunk has shipped.
- `fixes/` takes one or more one-off plans instead of a wave: GitHub issue numbers (`413` or `#413`), plan names (`issue413-uniform-catalog-genres`), or plan paths. An issue number finds its plan at `fixes/issue<N>-….md` or inside `fixes/issue<N>/`. These plans have no Wave column, so every named plan is one lane. Their only deps are the PRs and branch slugs their `**Depends on:**` line names. A line that opens with `—` or `none` names nothing. Their slug is the plan's basename, their state slug `fixes__<name>`, and they have no creation index.
- `fixes/` alone, with no names, works only in execute, merge and review-pr modes. It finds the plans itself, so no one has to remember a wave's list. In merge mode it returns every fix plan with an open plan or implementation PR. In review-pr mode it returns every fix plan with an open implementation PR. In execute mode it returns every plan whose plan PR merged and that has no open or merged implementation PR and no implementation worktree, as `run`. It also returns every plan still in review, in a plan worktree or an open plan PR, as `hold`. A plan whose implementation PR closed unmerged is `skip`. Naming it runs it again. Plans already implemented, and plans merged before plan PRs existed, are left out.

Missing an argument → stop and ask for it in one plain line.

## Resolve the wave

From the main checkout (`git rev-parse --git-common-dir`'s parent), run:

```bash
python3 ~/.claude/skills/_parallel-common/resolve_wave.py <feature-ref> <wave> --mode <mode>
python3 ~/.claude/skills/_parallel-common/resolve_wave.py fixes/ <issue-or-plan> … --mode <mode>
```

`<mode>` is `author`, `review`, `execute`, `merge` or `review-pr`, named by the hosting skill. The JSON it prints is the only source for which chunks run. Never re-derive the wave by reading the graph yourself.

- **Exit 2** → print its `error` verbatim and stop.
- **`problems` non-empty in a feature run** → these name a chunk in this wave that depends on a chunk in the same or a later wave (`/plan-lint`'s `wave-order`). Stop and list them. Each is an engineering-plan defect, so the fix is a targeted edit to the plan's Wave or Code deps cells, then rerun. A Code deps cell with prose, or a ref to another plan that does not resolve, is not a problem here. It holds that one chunk in execute mode, with the cause as its reason.
- **`problems` in a `fixes/` run** → an issue with more than one plan. One issue takes one plan, so its row is `skip`. List the problem and continue with the rest.
- **`other_problems`** → defects elsewhere in the plan. One line in the opening table's footer, then continue.

Render the lane table before launching anything: chunk, action (`run` / `hold` / `skip`), reason. No `run` rows → print the table and stop.

## Lanes

- **Before launching**, record `git -C <main_root> rev-parse HEAD` for the roll-up's check.
- **One lane per `run` chunk**, each a background `general-purpose` Agent. Launch every ready lane in a single message so they run at once. The hosting skill names the model.
- **No fixed lane count.** The work that is ready sets the number. Full suites run on CI (`~/.claude/skills/_review-common/ci-gates.md`), and local gates queue by themselves. The one brake is memory: read `sysctl -n kern.memorystatus_vm_pressure_level` before starting a lane or a worktree. At `4` (critical), hold the new ones, say so in one line, and start them as running lanes return. Off macOS, skip the check.
- **A fresh lane per round.** Review loops never continue a lane with SendMessage. Each round is a new Agent, so every round runs in a clean context, as the wrapped skills expect.
- **Never poll.** Lanes notify on completion. After launching, end the turn with the lane table. Handle each completion as its notification arrives: read the lane's return block, record it, and start that chunk's next step.
- **Shared-tree setup runs in the main session, one chunk at a time.** Creating branches and worktrees from parallel lanes races on git's lock files and on `worktree.sh`'s port pick. The hosting skill provisions each lane's worktree before launching it.

### Lane prompt

Build each lane's prompt from this template. Substitute every `{…}`. Do not add the words "persona file" anywhere in it: `~/.claude/hooks/check-review-pr-v2-agent-prompt.sh` reads that phrase as a reviewer-agent prompt.

```
You are one lane of {parallel_skill} for {feature_ref}, wave {wave}. Your chunk: {slug}.

Read ~/.claude/skills/{wrapped_skill}/SKILL.md in full and follow it inline for:
  {wrapped_args}
Every stage, gate, verdict and template in it applies. Do not call the Skill tool for
{wrapped_skill}: the director authorized this {parallel_skill} run, and the Skill call
would stop on an approval prompt no one can answer from a background lane.

Working directory: {worktree}
- Your first tool call is Bash with exactly this command, and nothing else:
    : lane-cwd {worktree}
  ~/.claude/hooks/pin-lane-cwd.sh reads it, then refuses any later Bash call of yours
  that does not start with `cd {worktree}`. A refusal names the fix: reissue the
  command with the prefix.
- It is already provisioned. Treat it as the wrapped skill's "already inside a linked
  worktree" case: do not create, adopt or tear down any worktree.
- Your shell does not keep `cd` between calls, and a call that forgets starts in
  {main_root}, on its database and its branch. So start every Bash command with
  `cd {worktree} && …` (a subdirectory of it is fine), use `git -C {worktree}` for git, and give Read/Edit/Write absolute
  paths under {worktree}. Never write to {main_root} itself.

Sibling lanes running now (other chunks in this wave), read-only for you:
{siblings}
Never edit a sibling's files. They may change under you while you read them.

Rules for lanes:
- Never use AskUserQuestion. A call that needs the director goes in your verdict as
  NEEDS USER INPUT (or BLOCKED for execution), with the options and your pick.
- No AI attribution in any commit, PR text or PR comment.
- Never merge a PR.
{lane_extras}

End your final message with exactly this block, and nothing after it:

LANE: {slug}
VERDICT: <the wrapped skill's verdict word, or REFUSED>
ROUND: <round or invocation number the skill recorded, or ->
PR: <url, or none>
STATE: <absolute path of the state file the skill wrote, or none>
HEAD: <git -C {worktree} rev-parse HEAD>
PUSHED: <yes if this run pushed commits, else no>
BLOCKERS:
- [<CLASS>] <one-line summary>
NOTES: <one line, or ->
```

In a `fixes/` run, `{feature_ref}` is `fixes/` and `{wave}` is the typed list, such as `413 444`, or the `run` rows' issue numbers when `fixes/` came alone.

`{siblings}` lists each other `run` chunk as `- <slug>: <its worktree or plan path>`, or `- none`.

## Roll-up

When every lane in the run has reached a stopping point, render one wave report:

1. A table: chunk, final verdict, rounds run, PR, open blockers.
2. Held and skipped chunks, one line each, with the reason from the resolver.
3. Every open blocker, grouped by chunk, one line each.
4. The next step, as one command. With blockers open, that is `/explain-blockers` with no arguments: it reads this roll-up from scrollback and pools every blocked lane's `STATE` path, so the decisions come back as one list. With none, it is the hosting skill's named successor.

Also state, one line each: any commit on `<main_root>`'s checked-out branch made during the run (compare its HEAD with the one recorded before launch), any lane that ended `REFUSED` and why, any lane whose return block was missing or malformed (treat that lane as unfinished, never as passed), and any file two or more lanes' commits edit, since their PRs will conflict at merge. Expect this for the feature's shared logs: `decisions.md`, and `residuals.md`, which `/review-pr-v2` appends to for later chunks. Two branches that each create `residuals.md` conflict on the whole file. The later PRs in merge order need a rebase.

A lane that returns without its `LANE:` block has not finished. Report it as such, with its last message's final lines. Never infer a verdict.

## Orchestrator session

The director can name one session the orchestrator. It runs the `/parallel-*` skills back to back without being asked each time: author → review → merge → execute → review → merge → the next wave. Only the session the director named does this. Any other session stops at its roll-up.

- **Its lanes are separate processes, never subagents.** A subagent dies with the session's context, so the director could never clear it. The orchestrator starts every lane with `~/.claude/skills/_orchestrator/lane.py` (its docstring has the commands), which runs each one as its own `claude -p` process and keeps its prompt, events and report on disk. This replaces the background Agent in § Lanes and in each hosting skill's launch step. Everything else in them still applies.
  - **Reviews:** `lane.py review <pr> …` takes the place of `/parallel-review-pr`'s launch and next-round steps. It fills the same templates, runs a fresh process per round, and stops at the merge bar, at a blocker, at the round limit or on a failure. Nothing comes back between rounds. `--note` passes on a fact the reviewer should check. After a blocker's fix lands, start it again with `--rounds-done`.
  - **Any other skill:** write the lane prompt from § Lane prompt to a file, then `lane.py run <id> --skill <skill> --worktree <dir> --prompt-file <file>`, with `--model` when the hosting skill names one.
  - **Hearing back:** keep one `lane.py wait` running in the background (`run_in_background`) while any lane runs or a decision with options is waiting. It returns when a lane finishes or the director presses an answer on the dashboard, with a few lines on it. Act on those, then start `wait` again. `lane.py show <id>` has the full report. Read it only when the summary isn't enough, since the point is to keep this context small.
  - A lane marked `failed` has no verdict. Read its reason, check its worktree for work it left, then start it again.
- **It never does a lane's work itself.** Authoring, execution and review always run in lanes. A review lane is a fresh process that never saw the code being written, so `/parallel-review-pr` can follow `/parallel-execute-plan` in this session.
- **Don't wait for a whole run to end.** A chunk moves to its next skill as soon as its own lane returns.
- **Merged plans go straight to execution.** Once it has merged a wave's plan PRs and cleaned up their worktrees, it runs `/parallel-execute-plan` on those plans without asking. Each chunk gets a fresh lane that never saw the plan being written or reviewed. The skill's own holds still apply, so a chunk with an unmerged dep waits.
- **One owner per worktree.** Before starting a lane on a branch or PR, check that no other live session is on it (`ListAgents`, then ask that session). If one is, leave it there until it reports done.
- **It merges a PR once all of these hold**, following `~/.claude/skills/merge-and-cleanup/SKILL.md` inline, one PR at a time:
  - `pr_ready.py` reports `ready` at that moment.
  - Every residual is tracked. Each `notes_routed` entry in the PR's review state, in every round, names a home that exists: a row in `residuals.md` on the PR's branch, an issue comment, or a resolved blocker. A missing state file, a round with no `notes_routed`, or a note with no home is not tracked. Find its home first, then merge.
  - No blocker is open on it, and it waits on no director call.
- **It never pushes straight to `main` without asking.** The one exception is an update to the launch DAG (`docs/v1-launch-dag.html`). Any other direct push needs the director's yes for that push. Merging a PR under the conditions above is not a direct push.
- **It brings the director only decisions**: open blockers, a lane at its round ceiling, a conflict that can't keep both sides. Other lanes keep going meanwhile.
- **Blockers start with `/explain-blockers`, every time.** When one of its lanes returns blockers, the orchestrator runs `/explain-blockers` without being asked, before anyone researches or edits anything. Lanes blocked at the same moment share one list. Put each decision on the board as `waiting`. The director then does one of three things, per decision or for the whole list:
  - **Picks.** A lane applies the picks in the PR's or plan's worktree.
  - **Goes deeper.** Run `/solve-blockers`. Its fixes wait for the director's yes.
  - **Talks it through.** Mark the decision `talking` on the board and stay on it. Don't apply anything, don't start `/solve-blockers`, and don't bring up other lanes' news until the conversation lands, unless something is breaking. Keep the board's `notes` current with what has been agreed and what is still open, so a cleared context can pick the conversation up. When it lands, say the decision back in one line. It then goes the way of a pick, or to `/solve-blockers` if the director wants that. A new rule or scope change that came out of it is recorded where that kind of decision lives (`decisions.md`, the brief, `spec.md`, a skill), not only on the board.
  After the fix lands, post the dispositions as the wrapping skill says, take the decision off the board, and launch the next round.
- **The board is its memory.** `~/.claude/skills/_orchestrator/board.py` (its docstring has the shape) keeps the standing rules, decisions, lanes, work and next steps on disk. Update it in the same turn anything on it changes: a lane returns, a PR moves, the director decides or adds a rule. A `SessionStart` hook loads it after a clear or a compaction, so anything not on the board or in a durable file is lost. A clear is safe whenever the board is current, even with lanes running. Subagents are the exception: never leave one running across a clear, and use them only for short lookups.
- **The director watches `http://localhost:4747`.** It shows the board, the live sessions and the open PRs, and sends a Mac notification when something new needs the director. A `waiting` decision with `options` gets one button per option. Give `options` as a list of short texts, repeat one of them word for word as `pick`, and set `pr` when it is about a PR. A press settles the decision and `lane.py wait` reports it, so it counts as a pick between those options and nothing more. Anything that needs the director's explicit yes is asked in chat and carries no `options`: a merge, a push to `main`, a deletion, a message sent for them, or going past a blocked or denied action. Start it in the background with `python3 ~/.claude/skills/_orchestrator/dashboard.py` when it isn't running.
