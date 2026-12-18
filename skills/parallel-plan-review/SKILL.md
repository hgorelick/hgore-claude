---
name: parallel-plan-review
description: Runs `/plan-review-v2` on every drafted chunk plan in one wave of an engineering plan at once, one background lane per plan, a fresh lane each round, until each plan reaches two consecutive APPROVED (which auto-opens its plan PR) or needs the director. Ends with a cross-plan check of the wave's plans against each other. Arguments are `<feature-ref> <wave>`, or `fixes/` followed by issue numbers or plan names. Use after `/parallel-plan-author`.
argument-hint: "<feature-ref> <wave> | fixes/ <issue> …"
user-invocable: true
---

# /parallel-plan-review

Converges every chunk plan in one wave in parallel. Each lane runs one `/plan-review-v2` round on one plan, so each plan keeps its own state file and its own §3h auto-open. Read `~/.claude/skills/_parallel-common/wave.md` first.

## Procedure

1. **Resolve** with `--mode review`. `run` rows are plans in a `<slug>-plan` worktree (or the main checkout) that are not pending author blockers, not drafts, and have no open or merged plan PR. A plan whose PR is already open converged in an earlier run. Reopening it is a single `/plan-review-v2` call.
2. **Worktrees.** Each plan's lane works in the worktree that holds it: `plan.worktree_dir` from the resolver. A plan found only in the main checkout is an untracked file there. It gets a plan worktree first, provisioned in the main session exactly as `/parallel-plan-author` step 2 does, and the plan file moves into it, so only one copy is live.
3. **Launch round 1** for every `run` plan, all in one message, on the session model. Fill the lane prompt with:
   - `{wrapped_skill}` = `plan-review-v2`
   - `{wrapped_args}` = the plan's absolute path inside its worktree, and nothing else. One plan per invocation keeps §3h's single-plan auto-open live.
   - `{worktree}` = that plan worktree
   - `{siblings}` = each other `run` plan's absolute path
   - `{lane_extras}`:
     ```
     - Add one cross-plan check to Stage 2: compare your plan's Factoring Contract and the
       contracts it consumes or exports against each sibling plan. File as findings: a
       file both plans list under Owns (writes), an identifier or shape the two describe
       differently, and work both plans claim. Fix your own plan's side. A defect only
       on a sibling's side goes in NOTES, not in your plan.
     - If §3h opens the plan PR, report it on the PR line.
     - If §3h renders a manual-open line, start NOTES with it verbatim:
       `Manual open: COMFORTABLE` or `Manual open: RE-REVIEW`.
     ```
4. **Next round, per lane, as each returns.** Read the return block, then:
   - `APPROVED` with a PR opened → the plan is done.
   - `APPROVED` with no PR, as the first clean round → launch a fresh lane for the next round. This is the confirming round `/plan-review-v2` itself prescribes.
   - `APPROVED` with NOTES starting `Manual open: RE-REVIEW` → launch another round.
   - `APPROVED` with NOTES starting `Manual open: COMFORTABLE` → launch another round. A plan is done only when §3h auto-opens its PR.
   - `NEEDS USER INPUT` → stop this lane. Its blockers go to the roll-up.
   - `CHUNK_NONCONVERGENCE` in the blockers → launch another round. The answer to ship-or-grind is always grind.
   There is no round cap. A lane runs until §3h auto-opens its PR or it returns `NEEDS USER INPUT`. Other lanes keep going while one stops.
5. **Cross-plan gate.** When every lane has stopped, launch one fresh agent over the final plans of the whole wave. It reads every wave plan plus the engineering plan, or in a `fixes/` run every named plan plus its issue, and reports Owns overlaps, contract mismatches between plans, and duplicated work. Each defect it reports quotes the conflicting text from both plans. It edits nothing, and its prompt never mentions the lanes' NOTES, so its sweep is not anchored on their leads. Every defect it reports is confirmed.

   In the main session, check each sibling-side defect lanes put in NOTES that the agent did not also report: read the text it names in both plans. Confirmed if the text is there and does conflict. Dropped otherwise, with a one-line reason in the roll-up.

   Each confirmed defect reopens the plans it names: one more round for each, with the defect quoted in `{lane_extras}` as a finding to verify and fix. Run the gate at most twice. Defects still open after the second gate go to the roll-up as blockers.
6. **Roll up** per `wave.md`. With every plan PR open and no blockers, the successor is `/merge-and-cleanup <feature-ref> <wave>`, or `/merge-and-cleanup fixes/` in a `fixes/` run. It merges the plan PRs and prints the execute command. `/parallel-execute-plan fixes/` picks up every merged fix plan still waiting for code, including ones from earlier runs.

## Hard rules

- One plan per `/plan-review-v2` invocation, so each plan's state file, round memory and auto-open work as they do in a single run.
- Each round is a new lane. Never continue a lane across rounds.
- The plans' PRs often all append to the same `decisions.md`. Say so in the roll-up when more than one lane edited it, since later merges will need a rebase.
