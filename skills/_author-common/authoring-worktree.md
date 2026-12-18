# Authoring-worktree provisioning — shared procedure

Loaded by `/brief-author`, `/engineering-plan-author`, `/plan-author`. When your project provides a worktree bootstrap script (a root `worktree.sh`), each artifact is authored inside a lightweight, per-artifact worktree off `origin/main`, not the primary checkout — this keeps the primary checkout clean and lets parallel authoring sessions run without racing on the shared tree.

The worktree is a plain `git worktree add`, never `worktree.sh` itself, since authoring only ever writes markdown. It provisions no dev-services stack, dependencies, or seed data — that heavy path is `/execute-plan`'s, for code that runs tests.

Provisioning runs after State load (which only touches the global `~/.claude/cache` sidecars) and before Source ingest, because Source ingest reads repo files that must resolve inside the worktree once provisioning re-anchors there.

## When it runs

A no-op — author in place, reason recorded in the sidecar and verdict — when ANY universal condition holds:

- `--no-worktree` was passed.
- Already inside a linked worktree — `git rev-parse --git-dir` differs from `git rev-parse --git-common-dir`. Write the artifact there rather than nesting a worktree in a worktree.
- No worktree script — no executable `worktree.sh` at `git rev-parse --show-toplevel`. The script is a repo's opt-in to the worktree convention; this skill is global, and the whole stage is a no-op elsewhere.

The hosting skill may add its own no-op conditions — see its own section for that layer.

## Worktree identity

`MAIN_ROOT` = `git rev-parse --show-toplevel`. `WT_PATH` = `$MAIN_ROOT/.worktrees/$WT_NAME`. Each hosting skill names its own `WT_NAME` / `BRANCH` formula and the suffix that keeps it distinct from the other layers' worktrees — see its own section.

## Steps

1. **Reuse guard.** If `$WT_PATH` already exists:
   - its checked-out branch is `$BRANCH` → **adopt it**: re-anchor to `$WT_PATH`, skip creation. This is a re-author of the same artifact.
   - any other branch → refuse (the hosting skill's collision class; the user resolves it, e.g. `/merge-and-cleanup <WT_NAME>`).
2. **Sync + pin the base (fresh create only).** `git -C "$MAIN_ROOT" fetch origin main`. Pin the branch to `origin/main` explicitly rather than forking off the shared checkout's current HEAD — the shared-tree branch-creation race: `git -C "$MAIN_ROOT" branch --no-track "$BRANCH" origin/main`. If `$BRANCH` already exists with no worktree (a leftover from an aborted run), reuse it; otherwise the branch is live elsewhere → refuse (the hosting skill's branch-exists class).
3. **Create the worktree.** `git -C "$MAIN_ROOT" worktree add "$WT_PATH" "$BRANCH"`. Plain and fast — no `worktree.sh`, no DB/deps.
4. **Re-anchor.** Set the working directory to `$WT_PATH` for Source ingest and every stage below. The hosting skill names what re-anchors there (its authority-stack reads and its own artifact write); the sidecar(s) and project-memory reads keep their absolute paths, since they live outside the repo.

## Upstream presence (cold-create fallback)

A per-artifact worktree is a fresh branch off `origin/main`, so it carries the artifact's authority stack only when those upstream files are already merged to `main`. When they are not, do not treat the source as missing: read it from the **invocation checkout** by absolute path, still write the new draft into the worktree, and surface a SOFT note in the verdict that the upstream should land on `main` so downstream skills review against the real thing. The hosting skill names the sidecar field this is recorded in.
