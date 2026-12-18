---
name: parallel-plan-author
description: Runs `/plan-author` on every not-yet-planned chunk in one wave of an engineering plan at once, one background lane per chunk, each in its own plan worktree with a pre-assigned creation index. Use when a wave's chunks have no plans yet and you want them all drafted together. Arguments are `<feature-ref> <wave>`, or `fixes/` followed by issue numbers or plan names. Next step is `/parallel-plan-review` on the same wave.
argument-hint: "<feature-ref> <wave> | fixes/ <issue> …"
user-invocable: true
---

# /parallel-plan-author

Drafts every chunk plan in one wave in parallel. Each lane runs `/plan-author` unchanged. Read `~/.claude/skills/_parallel-common/wave.md` first; it holds the arguments, wave resolution, lane prompt and roll-up this skill uses.

## Procedure

1. **Mark the DAG first**, before resolving or provisioning anything, when the repo has `docs/v1-launch-dag.html`. Each issue this run plans gets its node marked in progress: in a `fixes/` run, every typed issue number. In a feature run, the feature's issue, the one its `brief.md` names. For each node in the DAG not already showing `◐`:
   - the graph node's `num` becomes `"◐ #N · in progress"`, and its wave-list `<li>` num span becomes `◐ #N`.
   - An issue with no DAG node is not v1 work. Leave it, and say so in one line.

   Commit on the main checkout's `main` as `docs: mark #N in progress in the v1 launch DAG`, and push `main`. No branch, no PR. If the main checkout is on another branch or has staged changes, skip the commit, and name that in the opening table's footer.
2. **Resolve** with `--mode author`. `run` rows are chunks with no plan anywhere: not on `main`, not on `origin/main`, no `<slug>-plan` worktree even without a plan in it yet, and no open or merged plan PR, with every Code dep merged. A chunk with an unmerged dep is `hold`: a plan is never written against work that has not merged. In a `fixes/` run, an `issue<N>-…-plan` worktree or branch carries the name an earlier run picked, so that row is not `needs_name`. A closed engineering plan makes every row `skip`. In a `fixes/` run, a row with `needs_name: true` is an issue with no plan yet. Name it in the main session before provisioning: read `gh issue view <N> --json title,body`, and pick `issue<N>-<words>`, two to four kebab words with the number inside the first one, as `/plan-author` requires.
3. **Provision plan worktrees**, in the main session, one chunk at a time, per `~/.claude/skills/_author-common/authoring-worktree.md` with `WT_NAME` = `BRANCH` = `<slug>-plan`:
   - `git -C <main_root> fetch origin main` once, before the first chunk.
   - For each `run` chunk: apply that file's reuse guard, then `git -C <main_root> branch --no-track <slug>-plan origin/main` and `git -C <main_root> worktree add <main_root>/.worktrees/<slug>-plan <slug>-plan`.
   - A collision or live branch elsewhere turns that chunk into `skip` with the refusal class as its reason. The other lanes still run.
4. **Launch** one lane per provisioned chunk, all in one message, on the session model. Fill the lane prompt with:
   - `{wrapped_skill}` = `plan-author`
   - `{wrapped_args}` = `fixes/<name>.md` in a `fixes/` run. Otherwise `<feature>/<track>/<slug> --index <creation_index>`, or `<feature>/<slug> …` when the resolver's `track` is null. Build it from the resolver's `feature` and `track`, never from the typed `<feature-ref>`: a bare track name such as `chat-core` would read as a feature. `<creation_index>` comes from the resolver. The resolver assigns each lane a distinct index, so parallel plans never claim the same `NN-` prefix.
   - `{worktree}` = `<main_root>/.worktrees/<slug>-plan`
   - `{siblings}` = the other lanes' worktree paths
   - `{lane_extras}` = `- Author from the engineering plan's row for your chunk and the contracts it names. Do not wait on or copy from a sibling's draft; /parallel-plan-review checks the wave's plans against each other.` In a `fixes/` run, the source is the issue instead: `- Author from GitHub issue <N> (gh issue view <N>). Do not wait on or copy from a sibling's draft; /parallel-plan-review checks the plans against each other.`
5. **Collect.** One round per lane: the author runs once per cycle. Record each return block as it arrives.
6. **Roll up** per `wave.md`. The successor is `/parallel-plan-review <feature-ref> <wave>`, or `/parallel-plan-review fixes/ <names>` with the names this run picked.

## Hard rules

- Lanes never author a chunk outside the wave, and never re-author a chunk that already has a plan. Re-authoring stays a single-chunk `/plan-author` call.
- Each lane writes only inside its own plan worktree. Edits to `decisions.md` or `engineering-plan.md` that `/plan-author` makes land in that worktree's branch.
- Plans written with `Status: needs-user-input` stay as written. Their blockers go into the roll-up, not into a second author run.
