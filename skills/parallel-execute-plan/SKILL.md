---
name: parallel-execute-plan
description: Runs `/execute-plan` on every ready chunk in one wave of an engineering plan at once, one background lane per chunk, each in its own isolated worktree and database. Chunks whose deps are not merged are held, not run. Each lane opens its chunk's PR and waits for green CI on it. Arguments are `<feature-ref> <wave>`, `fixes/` followed by issue numbers or plan names, or `fixes/` alone for every merged fix plan not yet implemented. Use after the wave's plan PRs merge; next step is `/parallel-review-pr`.
argument-hint: "<feature-ref> <wave> | fixes/ [<issue> …]"
user-invocable: true
---

# /parallel-execute-plan

Implements every ready chunk in one wave in parallel. Each lane runs `/execute-plan` unchanged. Read `~/.claude/skills/_parallel-common/wave.md` first.

## Procedure

1. **Resolve** with `--mode execute`. `run` rows have a plan merged to `origin/main` in a ready state, every in-plan dep merged, no implementation PR, and no implementation worktree. `hold` rows wait on a dep that has not merged: an earlier chunk, or a chunk in another plan named by a `<plan>/slug` ref. They run in a later invocation, once that dep merges. A dep counts as merged when its `<slug>` branch has a merged PR or a non-docs commit on `origin/main` names it. A plan PR never counts. A `fixes/` plan holds while a PR or branch its `**Depends on:**` line names has not merged. With `fixes/` alone, `hold` rows are also plans still in review. They run in a later invocation, once their plan PR merges.
2. **Provision worktrees one at a time, launching each lane as soon as its worktree is ready.** Run `/execute-plan`'s Worktree provisioning steps from `~/.claude/skills/execute-plan/SKILL.md` in the main session, per chunk. `SLUG` is the chunk slug, which for a `fixes/` plan is its basename.
   - `git -C <main_root> fetch origin main` once, before the first chunk.
   - Per chunk: `git -C <main_root> branch --no-track <slug> origin/main`, then `<main_root>/worktree.sh create <slug>` with `run_in_background`. Provisioning takes a few minutes. When its notification arrives, verify `git -C <main_root>/.worktrees/<slug> rev-parse HEAD` equals `origin/main`, launch that chunk's lane, and start the next chunk's `worktree.sh create`.
   - Never run two `worktree.sh create` at once. A typical bootstrap script picks a free database port without a lock, so two concurrent creates can take the same port.
   - A refusal (`WORKTREE_EXISTS`, `BRANCH_EXISTS`, `WORKTREE_PROVISION_FAILED`, `WORKTREE_BASE_DRIFT`) turns that chunk into `skip` with the class as its reason. Tear down only what this run created. The rest continue.
3. **Lane prompt**, on `model: "sonnet"`, which is `/execute-plan`'s station tier:
   - `{wrapped_skill}` = `execute-plan`
   - `{wrapped_args}` = the chunk's plan path relative to the worktree
   - `{worktree}` = `<main_root>/.worktrees/<slug>`
   - `{siblings}` = each other `run` chunk's worktree
   - `{lane_extras}`:
     ```
     - Full test suites run on CI, never here (_review-common/ci-gates.md). Your local
       gates may queue behind lanes in other worktrees (if the project serializes them). A "waiting for
       the gate" or "waiting in the gate queue" line is a queue, not a hang. Run your
       own gates one after another.
     - Your HEAD checkpoints compare your own worktree's HEAD only. Sibling lanes commit
       to their own branches and never move yours.
     - If your work needs to edit a file a sibling's plan lists under Owns (writes), that
       is the edge case "Cross-file conflict": stop and report it as OPEN_QUESTION.
     ```
4. **Collect.** One run per lane. The lane opens its PR inline, as `/execute-plan` does, and returns `COMPLETE` once CI is green on it. `BLOCKED` stops that lane with its blocker, with or without an open PR.
5. **Roll up** per `wave.md`. Add each lane's `Worktree:` name. The successor is `/parallel-review-pr` followed by the `COMPLETE` lanes' PR numbers, in ascending order, run in a fresh context or by the orchestrator session.

## Hard rules

- Never execute a `hold` chunk, and never execute a chunk outside the wave.
- Never start `/review-pr-v2` or `/parallel-review-pr` from this run. Review starts from a fresh context the director opens. The one exception is the orchestrator session (`wave.md` § Orchestrator session), which goes on to `/parallel-review-pr` itself.
- Worktrees stay after the run. `/merge-and-cleanup <feature-ref> <wave>`, or `fixes/`, merges the ready PRs and tears their worktrees down.
