---
name: parallel-review-pr
description: Runs `/review-pr-v2` on several open implementation PRs at once, one background lane per PR in its branch's worktree, a fresh lane each round, until each PR has two consecutive APPROVED verdicts or needs the director. Never merges. Arguments are PR numbers, `<feature-ref> <wave>`, or `fixes/` with or without issue numbers or plan names. Use after `/parallel-execute-plan`, from a fresh context.
argument-hint: "<PR> <PR> … | <feature-ref> <wave> | fixes/ [<issue-or-plan> …]"
user-invocable: true
---

# /parallel-review-pr

Converges the named implementation PRs in parallel. Each lane runs one `/review-pr-v2` invocation on one PR. Read `~/.claude/skills/_parallel-common/wave.md` first for the arguments, resolve, lane prompt and roll-up.

## Procedure

1. **Resolve the PRs.** Arguments take one of three forms. None → ask for them in one plain line.
   - **PR numbers**, `812` or `#812`. For each, read `gh pr view <N> --json number,state,headRefName,url`:
     - not `OPEN` → `skip`, reason `PR merged` or `PR closed`.
     - head branch ends in `-plan` → `skip`, reason `plan PR: review it with /parallel-plan-review`.
     - otherwise `run`. The head branch name is its slug.
   - **`<feature-ref> <wave>`**, or **`fixes/`** with or without names. Resolve per `wave.md` with `--mode review-pr`. Each `run` row's `impl_pr.number` is its PR, and its `slug` is the branch. `skip` rows carry the resolver's reason. `fixes/` alone returns only plans with an open implementation PR.
   Render the lane table before launching anything: PR, branch, action, reason. No `run` rows → print the table and stop.
2. **Read each PR's streak** with `python3 ~/.claude/skills/merge-and-cleanup/pr_ready.py <N> …` from the main checkout. A PR is at the bar when its `at_bar` is true. The script's docstring defines the bar, the same one `/merge-and-cleanup` merges on. A PR already at the bar is done before any lane runs: report it as merge on ask.
3. **Worktrees.** Each lane works in the worktree that has its branch checked out, found in `git -C <main_root> worktree list --porcelain`. It carries the chunk's database for the gates. When no worktree has the branch, provision it in the main session, one at a time: `git -C <main_root> fetch origin <slug>`, then `<main_root>/worktree.sh create <slug>` in a background Bash call (`run_in_background`), which checks out the existing branch. The next step waits for the call's notification and reads its exit status. Never run two creates at once.
4. **Launch round 1** for every PR below the bar, all in one message, on the session model. The orchestrator session runs `lane.py review` instead, which does this step and the next one (`wave.md` § Orchestrator session). Fill the lane prompt with:
   - `{wrapped_skill}` = `review-pr-v2`
   - `{wrapped_args}` = none. The skill finds the PR from the current branch, which is why every command runs from `{worktree}`.
   - `{worktree}` = the worktree from the step above
   - `{feature_ref}` and `{wave}` = the typed feature-ref and wave, or `fixes/` and the `run` rows' issue numbers. With PR numbers, `{feature_ref}` = `PRs` and `{wave}` = the typed numbers, such as `812 815`.
   - `{siblings}` = each other lane's PR number and worktree
   - `{lane_extras}`:
     ```
     - Run every `gh pr …` command from {worktree} so it resolves to your branch's PR.
     - The simulator and the app's dev servers are shared by every lane. Put
       all the steps for one device or simulator test-plan item (boot, start the
       dev servers, the end-to-end flow, screenshots, shutdown) into one script under
       {worktree}/.scratch/, and run it as
       `lockf -t 3600 ~/.claude/cache/device.lock bash <script>` so only one lane
       drives the simulator at a time.
     - Full test suites run on CI, never here (_review-common/ci-gates.md). Your local
       gates may queue behind other worktrees. Waiting is normal.
     - A note for later work that a sibling PR in this run owns cannot go in
       residuals.md: that chunk's plan has merged, so no plan review will read the row.
       Post it as a plain `gh pr comment` on the sibling's PR, and record that link as its
       home in the state file's `notes_routed`.
     ```
5. **Next round, per lane, as each returns.**
   - `APPROVED`, `PUSHED: no`, at the same `HEAD` as the previous APPROVED → the streak reaches two. The PR is done: merge on ask.
   - Any other `APPROVED` → launch a fresh lane for the next invocation.
   - `NEEDS USER INPUT` → stop this lane. Its blockers go to the roll-up. When the director's resolutions land, post the dispositions as a plain `gh pr comment` before the next run, one line per blocker: class, span, resolution, commit sha, evidence. Name any commit made after the last verdict as unreviewed, so the next run prosecutes it in full.
   - A lane at its tenth invocation in this run without reaching the bar → stop it and report each round's MEDIUM-and-above count.
   Other lanes keep going while one stops.
6. **Roll up** per `wave.md`. List merge-on-ask PRs in ascending PR number. Never merge any of them. The successor is `/merge-and-cleanup` followed by those PR numbers.

## Hard rules

- Merge bar: two consecutive APPROVED verdicts, the second pushing nothing, on one unchanged head. A round that pushed fixes can be the first of the pair, never the second.
- Each invocation is a new lane in a clean context, independent of the session that wrote the code. Never continue a lane across rounds, and never run this from the session that ran `/parallel-execute-plan`, unless it is the orchestrator session (`wave.md` § Orchestrator session).
- The PR set is the typed numbers, or the resolver's `run` rows. Never widen it from a PR search or by reading the plan yourself.
- This skill never merges, and never closes a PR. The orchestrator session merges afterwards, by `wave.md` § Orchestrator session.
