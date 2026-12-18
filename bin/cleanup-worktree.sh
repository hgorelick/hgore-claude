#!/usr/bin/env bash
# Tear down a merged git worktree, then sweep orphans. Project-agnostic:
#   - If <main>/worktree.sh exists, delegate the teardown to it.
#   - Otherwise use plain `git worktree remove` + local-branch delete.
# Extras (<prefix>-wt-* Docker stacks, features/ + fixes/ /execute-plan hint)
# self-disable in repos that lack them.
#
# Usage:  cleanup-worktree.sh [<name>]
#   run INSIDE a worktree, no arg -> removes that worktree (the common case).
#   <name> given                  -> removes the worktree with that basename.
#   from main, exactly one worktree, no arg -> removes that one.
#   from main, several worktrees,  no arg    -> lists them and exits.
#
# Bash 3.2 safe (macOS system bash). Best-effort: never aborts mid-sweep.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Anchor on the caller's repo. Prefer $PWD's repo; fall back to this script's dir.
GIT_REF="$PWD"
git -C "$GIT_REF" rev-parse --git-common-dir >/dev/null 2>&1 || GIT_REF="$SCRIPT_DIR"
common="$(git -C "$GIT_REF" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
if [ -z "$common" ]; then
    echo "Error: not inside a git repository (cwd: $PWD)." >&2
    exit 1
fi
MAIN="$(dirname "$common")"

# Re-exec from a stable copy so the running file is never the one we delete.
# Running a worktree's own checked-out copy and then removing that worktree would
# pull the script out from under bash mid-run. Only matters when we ARE a copy
# inside the repo (a worktree's checkout); a copy outside the repo (a global
# install) is already safe. Prefer the main checkout's copy, then a global one.
# $PWD survives exec, so name auto-detection still sees the caller's worktree.
if [ -z "${_CWT_STABLE:-}" ] \
   && case "$SCRIPT_DIR/" in "$MAIN/"*) [ "$SCRIPT_DIR" != "$MAIN" ] ;; *) false ;; esac; then
    self="${BASH_SOURCE[0]##*/}"
    for stable in "$MAIN/$self" "$HOME/.local/bin/$self"; do
        if [ -x "$stable" ] && [ "$stable" != "$SCRIPT_DIR/$self" ]; then
            export _CWT_STABLE=1
            exec "$stable" "$@"
        fi
    done
fi

WORKTREES_DIR="$MAIN/.worktrees"
STACK_PREFIX="${WT_STACK_PREFIX:-$(basename "$MAIN" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9' '-' | sed -E 's/-+/-/g; s/^-//; s/-$//')}"

# The name a worktree.sh gives a worktree's Docker stack: <prefix>-wt-<slug>.
# The prefix defaults to the main checkout's directory name; set WT_STACK_PREFIX
# to match a worktree.sh that names its stacks differently.
project_name() {
    local raw
    raw="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9' '-' | sed -E 's/-+/-/g; s/^-//; s/-$//')"
    printf '%s-wt-%s' "$STACK_PREFIX" "$raw"
}

# All registered worktree paths (main included).
registered_paths() {
    git -C "$MAIN" worktree list --porcelain 2>/dev/null | awk '/^worktree /{print $2}'
}
# Non-main registered worktree paths.
nonmain_paths() {
    registered_paths | while IFS= read -r p; do [ "$p" != "$MAIN" ] && printf '%s\n' "$p"; done
}
path_for_name() {
    local want="$1" p
    while IFS= read -r p; do
        [ -z "$p" ] && continue
        [ "$(basename "$p")" = "$want" ] && { printf '%s' "$p"; return 0; }
    done < <(nonmain_paths)
    [ -d "$WORKTREES_DIR/$want" ] && { printf '%s' "$WORKTREES_DIR/$want"; return 0; }
    return 1
}

# ---- Resolve target -------------------------------------------------------
NAME="${1:-}"
WT_PATH=""
if [ -z "$NAME" ]; then
    cur_top="$(git -C "$PWD" rev-parse --show-toplevel 2>/dev/null || true)"
    if [ -n "$cur_top" ] && [ "$cur_top" != "$MAIN" ] && nonmain_paths | grep -qxF "$cur_top"; then
        WT_PATH="$cur_top"; NAME="$(basename "$cur_top")"
    else
        paths=()
        while IFS= read -r p; do [ -n "$p" ] && paths+=("$p"); done < <(nonmain_paths)
        if [ "${#paths[@]}" -eq 1 ]; then
            WT_PATH="${paths[0]}"; NAME="$(basename "${paths[0]}")"
        elif [ "${#paths[@]}" -gt 1 ]; then
            echo "Not inside a worktree and several exist — pass which one to remove:" >&2
            for p in "${paths[@]}"; do echo "  $(basename "$p")"; done >&2
            exit 1
        fi
        # zero -> NAME/WT_PATH stay empty; fall through to the orphan sweep.
    fi
else
    WT_PATH="$(path_for_name "$NAME" || true)"
fi

# ---- Resolve the /execute-plan ref (before the worktree is gone) -----------
# Reads repo-relative paths on stdin, prints the qualified ref of every plan file
# for chunk $1: <feature>/<slug> (flat), <feature>/<track>/<slug> (tracked), or
# the path itself for a one-off fixes/ plan (fixes/<slug>.md, fixes/<dir>/<slug>.md).
plan_refs() {
    awk -F/ -v s="$1" '
        function hit(f) {
            if (f !~ /\.md$/) return 0
            f = substr(f, 1, length(f) - 3)
            if (f == s) return 1
            return (match(f, /^[0-9]+-/) && substr(f, RLENGTH + 1) == s)
        }
        $1 == "features" && NF == 4 && $3 == "implementation" && hit($4) { print $2 "/" s }
        $1 == "features" && NF == 6 && $3 == "plans" && $5 == "implementation" && hit($6) { print $2 "/" $4 "/" s }
        $1 == "fixes" && (NF == 2 || NF == 3) && hit($NF) { print }
    ' | sort -u
}
# The plan usually is NOT in main's checkout yet (main not pulled since the
# merge), so ask the worktree first: what its branch added, then everything it
# holds. Then main's checkout, then origin/main. First source with a hit wins.
PLAN_SLUG=""
PLAN_REFS=""
if [ -d "$MAIN/features" ] || [ -d "$MAIN/fixes" ]; then
    case "$NAME" in *-plan) PLAN_SLUG="${NAME%-plan}" ;; esac
fi
if [ -n "$PLAN_SLUG" ]; then
    if [ -n "$WT_PATH" ] && [ -d "$WT_PATH" ]; then
        for base in origin/main main; do
            [ -n "$PLAN_REFS" ] && break
            PLAN_REFS="$(git -C "$WT_PATH" diff --name-only "$base...HEAD" -- features fixes 2>/dev/null | plan_refs "$PLAN_SLUG")"
        done
        [ -z "$PLAN_REFS" ] && PLAN_REFS="$(git -C "$WT_PATH" ls-files -co --exclude-standard --full-name -- features fixes 2>/dev/null | plan_refs "$PLAN_SLUG")"
    fi
    [ -z "$PLAN_REFS" ] && PLAN_REFS="$(git -C "$MAIN" ls-files -co --exclude-standard -- features fixes 2>/dev/null | plan_refs "$PLAN_SLUG")"
    # Last: committed trees. origin/main, then the plan branch itself (still on
    # the remote when the worktree was already removed and the PR is unmerged).
    for tree in origin/main "origin/$NAME" "$NAME"; do
        [ -n "$PLAN_REFS" ] && break
        PLAN_REFS="$(git -C "$MAIN" ls-tree -r --name-only "$tree" -- features fixes 2>/dev/null | plan_refs "$PLAN_SLUG")"
    done
fi

# Was the caller standing in the worktree we're about to delete? (for the cd hint)
was_cwd=0
if [ -n "$WT_PATH" ]; then
    case "$PWD/" in "$WT_PATH/"*) was_cwd=1 ;; esac
fi

# ---- Remove the worktree --------------------------------------------------
removed=0
if [ -n "$NAME" ]; then
    if [ -x "$MAIN/worktree.sh" ]; then
        # Delegate to the project's own teardown (stops DB clients, tears down its
        # isolated stack, deletes the branch). It takes the worktree basename.
        if ( cd "$MAIN" && ./worktree.sh remove "$NAME" ); then
            removed=1
        else
            echo "worktree.sh remove '$NAME' did not complete (dirty tree, or not registered)." >&2
            echo "If it aborted on uncommitted changes, commit or discard them, then re-run." >&2
        fi
    elif [ -n "$WT_PATH" ]; then
        # Generic teardown: capture the branch, remove the worktree (aborts on a
        # dirty tree — the data-loss guard), delete the local branch, drop residue.
        branch="$(git -C "$WT_PATH" symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
        if git -C "$MAIN" worktree remove "$WT_PATH"; then
            removed=1
            [ -d "$WT_PATH" ] && rm -rf "$WT_PATH"
            if [ -n "$branch" ] && [ "$branch" != "main" ] && [ "$branch" != "master" ]; then
                if git -C "$MAIN" branch -d "$branch" 2>/dev/null; then
                    echo "Deleted local branch '$branch'"
                elif git -C "$MAIN" show-ref --verify --quiet "refs/heads/$branch"; then
                    echo "Branch '$branch' not ff-merged (normal after squash/rebase) — force-deleting:"
                    git -C "$MAIN" log --oneline "$branch" --not HEAD 2>/dev/null | sed 's/^/    dropping /' || true
                    git -C "$MAIN" branch -D "$branch" >/dev/null 2>&1 \
                        && echo "Force-deleted '$branch' (recover via 'git reflog' if it held unmerged work)" \
                        || echo "  ! could not delete branch '$branch' — remove manually: git branch -D $branch" >&2
                fi
            fi
        else
            echo "git worktree remove '$WT_PATH' aborted (dirty tree?). Commit or discard, then re-run." >&2
        fi
    else
        echo "Error: worktree '$NAME' not found and no worktree.sh to resolve it." >&2
    fi
fi

# ---- Orphan sweep (always, even on a clean remove) ------------------------
git -C "$MAIN" worktree prune 2>/dev/null || true

reg_paths="$(registered_paths)"
active_projects=""
while IFS= read -r p; do
    [ -z "$p" ] && continue
    [ "$p" = "$MAIN" ] && continue
    active_projects="$active_projects
$(project_name "$(basename "$p")")"
done < <(printf '%s\n' "$reg_paths")

# Directory orphans under .worktrees/ (present only in projects that use it).
dir_orphans=""
if [ -d "$WORKTREES_DIR" ]; then
    for d in "$WORKTREES_DIR"/*; do
        [ -d "$d" ] || continue
        printf '%s\n' "$reg_paths" | grep -qxF "$d" && continue
        if [ -z "$(ls -A "$d" 2>/dev/null)" ]; then
            rm -rf "$d" && dir_orphans="$dir_orphans $(basename "$d")(empty,removed)"
        else
            dir_orphans="$dir_orphans $(basename "$d")(non-empty,LEFT)"
        fi
    done
    [ -z "$(ls -A "$WORKTREES_DIR" 2>/dev/null)" ] && rmdir "$WORKTREES_DIR" 2>/dev/null || true
fi

# Docker-stack orphans. Only projects that own <prefix>-wt-* tooling get here, and
# only stacks whose compose working-dir lives under THIS repo are touched — the
# stack list is machine-global, so a same-named stack from another checkout must
# never be torn down from here.
stack_orphans=""
if command -v docker >/dev/null 2>&1 && [ -x "$MAIN/worktree.sh" ] && [ -f "$MAIN/docker-compose.yml" ]; then
    # A bare `docker compose up` run inside a worktree names its stack after the
    # directory, not <prefix>-wt-<name>, and fails to start on main's port. Those
    # stacks are matched by working dir instead of name, so they get swept too.
    candidates="$(
        docker ps -a --filter "label=com.docker.compose.project" \
            --format '{{.Label "com.docker.compose.project"}}' 2>/dev/null | sort -u
    )"
    while IFS= read -r proj; do
        [ -z "$proj" ] && continue
        printf '%s\n' "$active_projects" | grep -qxF "$proj" && continue
        wd="$(docker ps -a --filter "label=com.docker.compose.project=$proj" \
              --format '{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null | head -1)"
        case "$proj" in
            "$STACK_PREFIX"-wt-*) case "${wd:+$wd/}" in "$MAIN/"*) ;; *) continue ;; esac ;;
            *)
                case "${wd:+$wd/}" in "$WORKTREES_DIR/"*) ;; *) continue ;; esac
                printf '%s\n' "$reg_paths" | grep -qxF "$wd" && continue
                ;;
        esac
        echo "Tearing down orphan Docker stack: $proj"
        docker compose -f "$MAIN/docker-compose.yml" -p "$proj" down -v >/dev/null 2>&1 \
            && stack_orphans="$stack_orphans $proj"
    done < <(printf '%s\n' "$candidates")
fi

# ---- Report ---------------------------------------------------------------
echo ""
if [ "$removed" = "1" ]; then
    echo "Removed worktree '$NAME'."
elif [ -n "$NAME" ]; then
    echo "Target '$NAME' was not cleanly removed (see message above)."
fi
echo "Orphan sweep — dirs:${dir_orphans:- none}  stacks:${stack_orphans:- none}"

# ---- /execute-plan hint (projects with features/ or fixes/ plans) ---------
if [ -n "$PLAN_SLUG" ]; then
    echo ""
    if [ -z "$PLAN_REFS" ]; then
        echo "No plan file found for chunk '$PLAN_SLUG' in the worktree, main, origin/main, or the '$NAME' branch — no /execute-plan path to print."
    else
        [ "$(printf '%s\n' "$PLAN_REFS" | wc -l)" -gt 1 ] && echo "Chunk '$PLAN_SLUG' has a plan in more than one place — pick one:"
        echo "Next session (fresh context):"
        printf '%s\n' "$PLAN_REFS" | sed 's|^|/execute-plan |'
    fi
fi

if [ "$was_cwd" = "1" ] && [ "$removed" = "1" ]; then
    echo ""
    echo "You were inside the removed worktree — cd back to main:  cd $MAIN"
fi
