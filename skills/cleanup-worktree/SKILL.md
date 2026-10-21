---
name: cleanup-worktree
description: Fully tear down a git worktree after its work is merged — remove the worktree, its isolated dev-stack Docker containers, and its local branch, then sweep for orphaned worktree dirs and <project>-wt-* Docker stacks so nothing residual is left behind. For a plan-authoring worktree (`<slug>-plan`), also print the ready-to-paste `/execute-plan` command for the next session. Use after a PR from a worktree branch is merged and the user wants the worktree cleaned up (e.g. "pr merged, clean up the worktree").
user-invocable: true
---

# Cleanup Worktree

Full teardown of a git worktree and everything it owns, plus an orphan sweep. Built for a project's worktree setup (`worktree.sh` + per-worktree `<project>-wt-<name>` Docker stacks); degrades gracefully when `worktree.sh` is absent.

## Inputs

- `[<name>]` — the worktree to remove (its `.worktrees/<name>` directory name / branch). Optional:
  - **Given** → use it.
  - **Omitted, shell is inside a worktree** → target that worktree.
  - **Omitted, ambiguous** (in the main checkout with multiple worktrees) → `git worktree list` and ask which one via `AskUserQuestion`.

## Trust the invocation — never verify the merge

Invoking `/cleanup-worktree` (with or without `<name>`) asserts the PR has merged. Act on it: do not run `gh pr view`, `git fetch`, `git merge-base`, or any status poll to confirm, and do not let earlier session knowledge (PR was open, CI running) override it. A squash merge makes `git merge-base --is-ancestor` return a false negative — that is not a reason to escalate to GitHub. The only guard is the dirty-tree abort built into `git worktree remove` (below). Go straight to removal.

## Procedure

**`cd` to the repo root (main checkout) FIRST.** A worktree can't be removed cleanly while cwd is inside it — the shell gets stranded, and `git worktree remove` can abort. Every command below runs from `<main>`, prefixed `cd <main> && …`.

If cwd is the target worktree, resolve `<main>` first: `git worktree list` → the row tagged `[main]` (or the parent of `git rev-parse --path-format=absolute --git-common-dir`). Use that absolute path as `<main>` everywhere.

### Resolve target and main checkout

- `git worktree list` — capture the `<main>` checkout path; confirm `<name>` is a registered worktree.
- Record the target's on-disk path (`<main>/.worktrees/<name>`) and its branch.

### Remove the worktree

**When your project provides a worktree bootstrap script** — when `<main>/worktree.sh` exists:

```bash
cd <main> && ./worktree.sh remove <name>
```

This stops processes bound to the worktree's DB, runs `git worktree remove` (no `--force` — it **aborts on a dirty tree**, the intended data-loss guard), tears down the `<project>-wt-<name>` Docker stack with `down -v` (container + volume + network, scoped to that project only), and deletes the local branch.

- **If it aborts on a dirty tree:** surface the uncommitted changes and STOP. Do not add `--force` without an explicit ask — uncommitted work would be lost.

**Generic path** — when `worktree.sh` is absent:

```bash
cd <main> && git worktree remove <name>     # aborts on a dirty tree
git -C <main> branch -D <branch>            # -D: the user has confirmed the work is merged
```

Then tear down any per-worktree Docker stack the project spins up (`docker compose -p <project> down -v`).

### Verify the target is gone

- `test -e <main>/.worktrees/<name>` → must be **GONE**.
- `git worktree list` → `<name>` no longer listed.
- (when your project provides a worktree bootstrap script) `docker compose ls -a | grep <project>-wt-<name>` and `docker ps -a --filter name=<project>-wt-<name>` → both empty.

### Sweep orphans (the whole class, not just the target)

Past removes have left residual empty dirs and stray stacks — always sweep, even when the target removed cleanly.

- **Directory orphans:** diff `ls <main>/.worktrees/` against `git worktree list`. Any dir not registered is an orphan. Run `git -C <main> worktree prune`, then `rm -rf` any residual `.worktrees/*` dir that is unregistered AND empty (verify both before removing).
- **Docker-stack orphans:** list `<project>-wt-*` compose projects (`docker compose ls -a`) and containers (`docker ps -a --filter name=<project>-wt-`). Any `<project>-wt-<x>` whose `<x>` is not a currently-registered worktree → `docker compose -p <project>-wt-<x> down -v`. Leave stacks backing active worktrees untouched. Only touch `<project>-wt-*` projects under THIS repo's tree — never the project's main stack, never compose projects living under other directory trees.
  - A registered worktree that predates the isolated-DB change has NO `<project>-wt-*` stack (it rides the shared DB) — that is expected, not an orphan.

### Report

State what was removed (worktree dir, Docker stack, branch) and the orphan-sweep result (orphans found + cleared, or "none"). Keep it to a few lines.

**Never hedge about the merge.** Don't append caveats implying otherwise — no "the PR is still open," "CI is still running," "the remote branch still lives on GitHub," or "this only removed your local copy." Report only what was torn down and the sweep result, and stop.

### Print the `/execute-plan` command (plan-authoring worktrees only)

When the worktree you just removed was a **plan-authoring worktree** — a plain worktree (no `<project>-wt-<name>` Docker stack) whose name ends in `-plan`, where `/plan-author` wrote one chunk's plan on the `<slug>-plan` branch — print the ready-to-paste `/execute-plan` command as the **last thing** in your report. Print it only; do **not** invoke `/execute-plan` — the user runs it themselves in a fresh session (they always clear context first).

1. **Chunk slug** = the worktree name with the trailing `-plan` stripped (`detail-panel-state-plan` → `detail-panel-state`). If the removed worktree did not end in `-plan`, or it had a `<project>-wt-<name>` Docker stack (an implementation worktree, or any other worktree), print nothing extra — skip this step.
2. **Qualify the ref BEFORE removing the worktree** — `<main>`'s checkout usually lacks the plan (main is not pulled since the merge), so the worktree is the reliable source. Match `features/<feature>/implementation/{<slug>,<digits>-<slug>}.md` and `features/<feature>/plans/<track>/implementation/{<slug>,<digits>-<slug>}.md` against these sources in order, first hit wins: the worktree branch's diff (`git diff --name-only origin/main...HEAD -- features`), the worktree's files (`git ls-files -co --exclude-standard -- features`), `<main>`'s files, `git ls-tree -r --name-only origin/main -- features`. Also match one-off plans at `fixes/{<slug>,<digits>-<slug>}.md` and `fixes/<dir>/{<slug>,<digits>-<slug>}.md`. A match yields `<feature>/<chunk-slug>` (flat), `<feature>/<track>/<chunk-slug>` (tracked), or the full `fixes/…/<slug>.md` path (one-off). Several matches → print one command per match. **Never print the bare `<chunk-slug>`** — no match anywhere → say no plan file was found and print no command.
3. **Print the command on its own line** so it copies cleanly:

   ```
   /execute-plan <feature>/<chunk-slug>
   /execute-plan fixes/<slug>.md
   ```

## Notes

- The removal (worktree + `down -v` + branch delete) is destructive and hard to reverse — that's the explicit purpose of this skill once the work is merged.
- Full worktree docs and the `<project>-wt-<name>` stack model live in the project `CLAUDE.md` (§Git Worktrees / §Database Protection).
