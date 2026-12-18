---
name: resume-orchestrator
description: Picks the orchestrator role back up after a clear, or takes it over in a new session. Loads the board, checks it against live state, and carries on with the next steps.
user-invocable: true
disable-model-invocation: true
---

# /resume-orchestrator

1. Run `python3 ~/.claude/skills/_orchestrator/board.py resume`. It makes this session the orchestrator and prints the board. If it says another live session holds the role, stop and ask the director which one to keep.
2. Read `~/.claude/skills/_parallel-common/wave.md` § Orchestrator session. It is the procedure.
3. Check the board against what is true now, and fix the board where it is wrong:
   - `gh pr list` and `pr_ready.py` for the PRs on it, `ListAgents` for who is live.
   - `python3 ~/.claude/skills/_orchestrator/lane.py list`. Lanes are separate processes, so they kept running. Start `lane.py wait` in the background if any is running or finished untold. A `failed` lane is started again, after checking its worktree for work it left.
   - CI watches and the dashboard (`curl -s localhost:4747/data.json`). Restart any that stopped.
4. Tell the director in a few lines what changed since the board was written, what is waiting on them, and what you are starting. Then start on the board's Next list. Text typed after the command is their answer or a new instruction, and it comes first.
