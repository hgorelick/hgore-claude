---
name: merge-and-cleanup
description: Merges ready PRs and tears down their worktrees — one PR, or every open plan or implementation PR in a wave. Checks each PR against the merge bar first, merges in ascending order, merges main in and resolves its conflicts by hand, then removes each merged PR's worktree, Docker stack, local branch and remote branch, sweeps orphans, and updates the launch DAG when a merge changed an item on it. After plan PRs merge, prints the `/execute-plan` or `/parallel-execute-plan` command. Arguments are none (the current worktree), a worktree name, one or more PR numbers, `<feature-ref> <wave>`, or `fixes/` with or without plan names.
argument-hint: "[<worktree> | <pr> … | <feature-ref> <wave> | fixes/ [<issue> …]]"
user-invocable: true
disable-model-invocation: true
---

# /merge-and-cleanup

Typing this skill is the director's explicit ask to merge every PR it resolves, and only those. The orchestrator session also follows it inline, under the merge conditions in `~/.claude/skills/_parallel-common/wave.md` § Orchestrator session. It never merges a PR that misses the merge bar, and never one outside its targets.

## Targets

From the main checkout (`git rev-parse --git-common-dir`'s parent, `<main>`):

- **No argument, inside a worktree** → that worktree's branch.
- **No argument, in the main checkout** → list the worktrees that have an open PR, one line each, and stop. Ask which one in plain text.
- **A worktree name** → that branch. **One or more PR numbers** → those PRs, each with its branch's worktree if one exists.
- **`<feature-ref> <wave>`, or `fixes/` with or without names** → run `python3 ~/.claude/skills/_parallel-common/resolve_wave.py <args> --mode merge`, and follow `~/.claude/skills/_parallel-common/wave.md` § Arguments and its exit-2 rule. Each `run` row's `merge_pr` is a target: the chunk's open plan PR, or else its open implementation PR. `fixes/` alone finds every fix plan with an open PR.

A single branch's PR is `gh pr list --head <branch> --state all --json number,state`, open first, then merged. No PR → say so and stop.

## Readiness

```bash
cd <main> && python3 ~/.claude/skills/merge-and-cleanup/pr_ready.py <pr> …
```

It prints one JSON line per PR. Its docstring defines the merge bar. In short:

- A docs-only PR needs to be open, based on main, mergeable, with green CI.
- Any other PR also needs its last two Tribunal verdicts APPROVED, with no commit newer than the first of them, and the last one at the PR's current code. A PR short of that needs another `/review-pr-v2`. A later commit that only adds to `decisions.md` or `residuals.md` doesn't count against the approvals. `/parallel-review-pr` reads the same bar from the same script.
- One exception: a merge of main on top of the reviewed code needs no new review when its hand resolution writes nothing new in code. Docs (markdown files and an engineering plan's `/ep-viz` page) may be rewritten freely. In any other file, each conflict must be resolved to the branch side, the main side, or both sides one after the other, with nothing changed outside the conflicts. It still needs green CI. Any other resolution, or one that adds or deletes a file, needs `/review-pr-v2`.

Render the table before merging: PR, feature ref, kind, status, reason. The feature ref is the script's `feature_ref`, shown as `—` when it is null. Statuses:

- `ready` → merge.
- `merged` → already merged. Clean up only.
- `pending` → CI is still running, or GitHub has not computed mergeability yet.
- `conflict` → conflicts with main.
- `behind` → a code PR whose head lacks main's tip, so its green CI never tested the code that would land.
- `blocked` / `closed` → skip, with the reason. Never tear down a closed PR's worktree. Its work may still be wanted.

## Merge

One PR at a time, in ascending PR number. Before each merge, rerun `pr_ready.py` for that PR alone, since earlier merges change main.

- `ready` → `cd <main> && gh pr merge <N> --squash`. Never `--admin`, never `--delete-branch`: the branch is checked out in its worktree, so cleanup deletes it, locally and on the remote.
- `pending` → run `gh pr checks <N> --watch` with `run_in_background`, end the turn, and resume when it notifies. Rerun readiness. Never poll.
- `behind` → `git -C <wt> fetch origin main && git -C <wt> merge --no-edit origin/main && git -C <wt> push origin <branch>`. A clean merge writes nothing by hand, so the approvals stand. Rerun readiness: `pending` while CI reruns, then `ready`. Merge at most one `behind` PR per CI cycle: the merge moves main, so every other code PR goes `behind` again. A merge that conflicts follows `conflict` below.
- `conflict` → merge main into the branch in its worktree. Don't rebase: a rebase replays every branch commit, so a branch that merged main before hits conflicts in files main and the PR resolved long ago. `git -C <wt> fetch origin main && git -C <wt> merge --no-edit origin/main`.
  - Conflicts only in docs → resolve each one by hand, keeping both sides' intent:
    - Shared append-only logs (`decisions.md`, `residuals.md`): main's entries first, then the branch's, each entry unedited.
    - Any other doc: keep main's edit and the branch's edit. When they touch neighboring lines or rows, keep both unchanged. When they rewrite the same passage, write one version that states both changes, and name it in the report.

    Check that no conflict markers remain. Change nothing outside the conflicted docs in the merge commit. `git -C <wt> add` them, `git -C <wt> commit --no-edit`, then `git -C <wt> push origin <branch>`. Rerun readiness, which reads `pending` while CI reruns on the merge. `pr_ready.py` still counts the approvals, because the merge's only hand-written changes are doc edits.
  - Any code conflict → resolve it by hand too. Doc conflicts in the same merge follow the rules above.
    - Learn both sides first. The branch side: the PR body and its chunk or fix plan. The main side: `git -C <wt> log origin/main --oneline -- <file>` since the merge base, and those commits' diffs.
    - Keep both behaviors: main's settled change plus the branch's change, rewritten onto main's version where they touch the same code. Never drop either side's test or assertion to make the merge compile.
    - Prefer a resolution that resolves each conflict to one side's text or both sides' text in order, and changes nothing outside the conflicts. Write or edit any other code only when the merged code can't work without it.
    - Check that no conflict markers remain, then run the local set from `~/.claude/skills/_review-common/ci-gates.md` in the worktree, over the files the merge changed on both sides. CI runs the full suites after the push. Fix whatever the merge broke in the same merge commit, or in a follow-up commit when CI finds it. Pre-existing failures follow the project's own fix-what-you-find rule.
    - `git -C <wt> add` the resolved files, `git -C <wt> commit --no-edit`, then `git -C <wt> push origin <branch>`.
    - Rerun readiness. A resolution that only picks sides in each conflict keeps the approvals, so the PR reads `pending` while CI reruns and then `ready`, and merges this run. Any other resolution reads `blocked`. Don't merge that one. Its report row is "conflict resolved, needs review", with the files named and each resolution in one line, and its next step is `/review-pr-v2`.
    - Only when the two sides truly can't both hold, `git -C <wt> merge --abort`, mark it `blocked`, and name the clash as a director call.
  - No worktree for the branch → create one with `cd <main> && ./worktree.sh create <branch>` in a background Bash call (`run_in_background`), wait for the call's notification, read its exit status, then resolve as above.
- `blocked` → skip it and go on to the next PR.

## Clean up

After the merges, for each PR that is merged and has a worktree at `<main>/.worktrees/<branch>`, one at a time:

```bash
cd <main> && cleanup-worktree.sh <branch>
```

It removes the worktree, its `<project>-wt-<name>` Docker stack (when the project has one) and the local branch, then sweeps orphaned worktree dirs and stacks. It aborts on a dirty tree. Report the uncommitted files and leave that worktree in place. Never force it.

Then delete the remote branch of every merged PR this run resolved, whether it merged in this run or before it, with or without a worktree, and even when a dirty tree kept its worktree:

```bash
git -C <main> ls-remote --heads origin <branch>                     # remote head sha, or nothing
gh pr view <N> --json state,headRefOid                              # must be MERGED
gh pr list --base <branch> --state open --json number               # PRs stacked on it
git -C <main> push origin --delete <branch>
```

Delete it only when all of these hold. Otherwise skip it and give the reason in the report.

- The PR's state is `MERGED`.
- The remote head equals the PR's `headRefOid`, so no commit pushed after the merge is lost.
- No open PR uses the branch as its base. Deleting a base branch can close the PRs stacked on it.
- The branch is not `main`.

No remote branch left → nothing to do. Report it as already gone.

Then `git -C <main> fetch origin main`, so the next resolver run sees the merges.

## Launch DAG

Skip this when the repo has no `docs/v1-launch-dag.html`. Otherwise run it once, after the clean up, for every merged PR this run resolved.

Find each PR's item: the issue in its branch or plan name (`issue<N>-…`), the issue its body says it closes, or its feature's tracking issue. An issue with no node in `nodes[]` needs nothing here. Then compare the node with what is true after the merge:

- **The merge finished the issue**: a fix plan's implementation PR, or the feature's last chunk, with no step left → done. `num` becomes `"✓ #N · done"`, add `done: true`, and `note` starts `Done <date> (merged PR #M):` and says what now holds.
- **Code merged, a step still open** (a production migration, a manual gate, a device check) → stays `◐`. `note` says the code merged, with the PR, and names what is open.
- **A plan PR merged and the node isn't started** → `num` becomes `"◐ #N · in progress"`.
- **One chunk of a feature, with more to come** → no edit, unless the merge made the node's `note` or an edge's `tip` false. Then correct that text.

Make the same change to the issue's `<li>` in the waves list: `✓ #N` or `◐ #N`, and `<strong>Done</strong> <date> (merged PR #M):` for a finished one. Leave `wave`, `y` and the edges alone.

```bash
git -C <main> branch --show-current                                  # must be main
git -C <main> pull --ff-only origin main                             # before editing
python3 ~/.claude/skills/_orchestrator/dashboard.py --check-plan --repo <main>   # after editing
git -C <main> commit --only docs/v1-launch-dag.html -m "docs: <what changed> in the v1 launch DAG"
git -C <main> push origin main
```

This file goes straight to `main`, never through a PR, and needs no extra ask. The check names every item that disagrees with GitHub. Fix the ones this run's merges caused, and any other whose answer is plain from the issue. The rest go in the report. Nothing to change → no commit. If `main` isn't checked out there, or the pull or push is refused, stop this step and say so in the report. Never force it.

## Report

1. Table: PR, feature ref, kind, result (merged, already merged, conflict resolved and needs review, skipped and why), worktree removed, remote branch (deleted, already gone, or kept and why).
2. Each skipped PR's next step, one line each. An impl PR below the merge bar → `/review-pr-v2` on it, from a fresh context.
3. The launch DAG: what changed, or "no change needed", and each disagreement the check left, one line each.
4. The next command, on its own line, only when this run merged a plan PR:
   - One plan PR, named by worktree or PR number → `/execute-plan <ref>`. `<ref>` is `<feature>/<chunk>`, `<feature>/<track>/<chunk>`, or `fixes/<path>.md`. Read it off the hint `cleanup-worktree.sh` prints, or else the plan's path on `origin/main`. Never print a bare chunk slug.
   - Several plan PRs named by number → `/parallel-execute-plan fixes/` when all are fix plans, else one `/execute-plan <ref>` line each.
   - A wave → `/parallel-execute-plan <feature-ref> <wave>`.
   - `fixes/` → `/parallel-execute-plan fixes/`.

   Print it only. Never invoke it: the director clears context first. The orchestrator session goes on to it instead.

## Hard rules

- Merge only PRs this run resolved and `pr_ready.py` reports `ready` at the moment of merge.
- Never bypass a check: no `--admin`, no merge of a `blocked` or `pending` PR, no forced worktree removal.
- Delete a remote branch only for a merged PR this run resolved, and only when the § Clean up checks pass.
- The only thing this skill commits to `main` directly is `docs/v1-launch-dag.html`.
- Never force-push. A conflict is fixed with a merge commit and a plain push, and only on the branch of a PR this run is merging.
- No AI attribution in any commit, merge commit or PR text.
