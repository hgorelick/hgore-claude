# CI is the full gate

Read by `/execute-plan`, `/review-pr-v2` and `/merge-and-cleanup`. It says which gates run on this machine and which run on CI. Full test suites run on CI. This machine runs only what gives fast feedback on the diff.

## When it applies

The repo has a workflow that runs on pull requests into the base branch, and its jobs run the project's lint, typecheck and full test commands. Otherwise, and on any run that opens no PR (`--no-pr`), run every gate locally in full.

This overrides a project `CLAUDE.md` line that asks for the full gates locally before a push. Every gate still passes before a verdict. Only where it runs changes.

## Local set, before each push

Run these one after another, through the project's own scripts:

- Lint and typecheck for each workspace the diff touches. A schema or GraphQL operation change touches every workspace that consumes it.
- The affected tests: the diff's own test files, plus `npx vitest related <changed files> --run` or `npx jest --findRelatedTests <changed files>`, or the project's equivalent. When a changed file reaches most of the suite (a config, a setup file, the schema), run the test files closest to the change and leave the rest to CI.
- Every gate no CI job runs, such as `/plan-lint` or codegen.
- Device flows, when the diff adds or edits one, or changes a screen, route or fixture an existing one drives. Run each affected flow start to finish on the local simulator, against a build of the tree being pushed, using the same steps the CI job uses. Push only once every affected flow passes in full. Fix and rerun here after a failure: a device job reports one failure per run, after a long build, on the most expensive runner. One script holds the run, under the project's device lock. A flow that can't run locally is named in the verdict with the reason.

Never run a full test suite locally to get ahead of CI. A RED here is fixed before the push.

## Full set, on CI

After the push, from the PR's checkout, with `run_in_background`:

```bash
python3 ~/.claude/skills/_review-common/ci_gates.py <pr> --sha "$(git rev-parse HEAD)"
```

It returns when every run on that commit has finished. Wait for its notification and never poll. Work that doesn't edit the tree, such as the PR's test plan, can go on meanwhile.

- **green** → map each gate to a job in `jobs`. A gate whose job is there and passed is `PASS (CI @ <short-sha>)`. A gate with no job, or a skipped one, runs locally.
- **red** → read each failed job's log with its `log` command. Reproduce with that test file alone, fix the cause, rerun the local set, push, and wait on the new commit. Never rerun a job to turn it green unless the project's flake rule is met. A cancelled job with no failure in its log may be rerun once.
- **no_ci** → the workflows skip this diff, or none exist. Run every gate locally in full.
- **conflict** → GitHub starts no new run on a conflicted PR, and an older green run tested an older base. Merge the base branch in by `/merge-and-cleanup`'s conflict rules, push, and wait again. A merge that can't keep both sides is a blocker.
- **timeout** or **error** → not a pass. Start the wait once more, then report it as a blocker.
- **drift** → someone else pushed. `REPO_STATE_DRIFT`.

A green result counts only for that exact commit. Any later push needs its own.

## After a green device job

A device job costs far more than the rest of CI, so its green result carries forward past a change that can't affect it. Before any push after one, run `git diff --name-only <green-sha> HEAD` and sort the result:

- **Carries forward** → every changed file is docs, a unit test, or a workflow line that changes no step the device job runs, such as a timeout. Skip the local device pass. Turn the CI device job off for this push by the repo's own switch, such as removing its PR label, and leave it off. The other CI jobs still run on the new commit. The verdict names the green run, its commit, and the files changed since.
- **Doesn't carry forward** → any app or server code, dependency, flow, fixture, seed, schema, or a step the device job runs. Turn the switch back on if it is off, and run the affected flows locally before the push. When unsure, treat it as this case.

Two habits keep a green run from going stale:

- Collect every fix the round needs, small ones included, before the push that starts the device job. While that job runs, edit nothing. Once it is green, push again only for a defect, never for wording or a rename. Those go in the next push that has to happen anyway.
- Merge the base branch only when the PR conflicts with it, or when its new commits touch what the diff touches. Being behind is not a reason.
