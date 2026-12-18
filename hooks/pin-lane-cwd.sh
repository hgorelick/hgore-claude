#!/bin/bash
# PreToolUse hook for Bash: keeps a /parallel-* lane's shell in its worktree.
#
# A subagent's Bash does not keep `cd` between calls; every call starts in the
# main checkout. A lane that forgets its `cd <worktree> &&` prefix would run
# gates against main's database and commit onto main's checked-out branch.
#
# A lane binds itself once with the command `: lane-cwd <absolute worktree>`.
# From then on, any Bash call from that subagent (keyed by agent_id) that does
# not start with `cd <worktree>`, and whose shell is not already inside the
# worktree, is denied, and the reason names the fix.
# Denying rather than rewriting: auto mode reviews the command the agent
# wrote and refuses a call a hook changed afterwards, so a rewrite never runs.
# Calls from the main session, and from any subagent that never bound, pass.
#
# See ~/.claude/skills/_parallel-common/wave.md § Lane prompt.

set -e

input=$(cat)
agent=$(printf '%s' "$input" | jq -r '.agent_id // ""')
[ -n "$agent" ] || exit 0

dir="$HOME/.claude/cache/lane-cwd"
file="$dir/$agent"
cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // ""')

deny() {
  jq -nc --arg r "$1" \
    '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
  exit 0
}

bind_re='^: lane-cwd (/[^[:space:]]+)[[:space:]]*$'
if [[ "$cmd" =~ $bind_re ]]; then
  wt="${BASH_REMATCH[1]}"
  { [ -d "$wt" ] && [ -e "$wt/.git" ]; } || deny "lane-cwd: $wt is not a git worktree on disk"
  mkdir -p "$dir"
  find "$dir" -type f -mtime +3 -delete 2>/dev/null || true
  printf '%s' "$wt" > "$file"
  exit 0
fi

[ -f "$file" ] || exit 0
wt=$(cat "$file")

# When the shell already sits in the worktree, the harness drops an unquoted
# `cd <wt> &&` as redundant before this hook runs, so the command arrives bare.
# The hook input's cwd is the harness's own record of where the shell is, so a
# bare command from inside the worktree runs there and is safe.
shell_cwd=$(printf '%s' "$input" | jq -r '.cwd // ""')
shell_cwd="${shell_cwd%/}"
if [ -n "$shell_cwd" ] && { [ "$shell_cwd" = "$wt" ] || [[ "$shell_cwd" == "$wt"/* ]]; }; then
  exit 0
fi

# Accept `cd <wt>`, `cd '<wt>'` or `cd "<wt>"`, optionally into a subdirectory,
# followed by `&&`, `;`, any whitespace, or the end of the command. The target is
# read as the first word after `cd` and compared as a string, so no glob or regex
# metacharacter in the path can change the match.
trimmed="${cmd#"${cmd%%[![:space:]]*}"}"
if [[ "$trimmed" == cd[[:space:]]* ]]; then
  rest="${trimmed#cd}"
  rest="${rest#"${rest%%[![:space:]]*}"}"
  target="${rest%%[[:space:];&|]*}"
  target="${target#[\'\"]}"
  target="${target%[\'\"]}"
  target="${target%/}"
  if [ "$target" = "$wt" ] || [[ "$target" == "$wt"/* ]]; then
    exit 0
  fi
fi

printf '%s\t%s\t%q\n' "$(date -u +%FT%TZ)" "$agent" "$cmd" >> "$dir/denials.log" 2>/dev/null || true
deny "lane-cwd: this lane is bound to $wt. Start the command with \`cd $wt && \` and reissue it."
