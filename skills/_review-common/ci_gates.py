#!/usr/bin/env python3
"""Wait for a PR's CI on one exact commit, then say whether it passed.

Usage: ci_gates.py <pr> [--sha <head>] [--repo <dir>] [--timeout <s>] [--appear <s>]

Run it with run_in_background from the PR's checkout. It blocks until every pull_request run of
this PR on the commit has finished, then prints one JSON object: status, sha, reason, jobs, failed.

  exit 0  green     the PR merges cleanly, every run and job passed or was skipped, and one passed
  exit 1  red       a run or job did not pass; `failed` names each with its log command
  exit 3  no_ci     no run of this PR appeared: the workflows skip this diff, or none exist for PRs
  exit 4  conflict  the PR conflicts with its base, so GitHub starts no new run on it
  exit 5  timeout   runs were still going, or GitHub had not computed mergeability, at --timeout
  exit 6  drift     the PR's head is not --sha
  exit 7  error     gh kept failing, its answer was incomplete, or the PR is not open

`jobs` lists every job by workflow, since a run can be green without the job a gate needs. The
caller maps its gates to jobs.
"""
import argparse
import json
import subprocess
import sys
import time

POLL_SECONDS = 30
EXIT = {"green": 0, "red": 1, "no_ci": 3, "conflict": 4, "timeout": 5, "drift": 6, "error": 7}
PASSED = {"success", "skipped", "neutral"}
# A workflow can register seconds after its siblings finish, so one finished read proves nothing.
SETTLED_READS = 2
MAX_GH_FAILURES = 5


class GhError(Exception):
    pass


def gh(args, cwd):
    p = subprocess.run(["gh", *args], cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise GhError(p.stderr.strip() or f"gh exited {p.returncode}")
    try:
        return json.loads(p.stdout)
    except ValueError as e:
        raise GhError(f"gh printed no JSON: {e}")


def join_pages(pages, key):
    """Every item of a paginated REST list. A list that shifted or came up short between pages
    could hide a failed run, so it is an error, never a partial answer."""
    if not pages:
        raise GhError(f"no {key} page came back")
    items = {item["id"]: item for page in pages for item in page[key]}
    total = pages[-1]["total_count"]
    if len(items) != total:
        raise GhError(f"read {len(items)} of {total} {key}")
    return list(items.values())


def gh_list(path, key, cwd):
    return join_pages(gh(["api", "--paginate", "--slurp", path], cwd), key)


def belongs(run, pr_number):
    """Two PRs can share a head commit, and each gets its own runs, merged into its own base."""
    return run["event"] == "pull_request" and any(p["number"] == pr_number for p in run["pull_requests"])


def finished(runs):
    return bool(runs) and all(r["status"] == "completed" for r in runs)


def judge(runs, read_jobs):
    """(status, jobs, failed) for finished runs. A run can fail with no failed job, as a workflow
    that never started does, so the run's own conclusion counts too."""
    jobs, failed = [], []
    for r in runs:
        mine = [dict(j, workflow=r["name"], run=r["id"]) for j in read_jobs(r["id"])]
        bad = [j for j in mine if j["conclusion"] not in PASSED]
        empty = not mine and r["conclusion"] != "skipped"
        if not bad and (r["conclusion"] not in PASSED or empty):
            bad = [{"name": "(the run itself)", "conclusion": r["conclusion"], "workflow": r["name"],
                    "run": r["id"], "log": f"gh run view {r['id']}"}]
        jobs += mine
        failed += bad
    if failed:
        return "red", jobs, failed
    if any(j["conclusion"] == "success" for j in jobs):
        return "green", jobs, []
    return "no_ci", jobs, []


def wait(pr, sha, read_pr, read_runs, read_jobs, timeout, appear, clock=time.monotonic, sleep=time.sleep):
    start = clock()
    settled = failures = 0
    while True:
        elapsed = clock() - start
        pending = "runs were still going"
        try:
            view = read_pr(pr)
            sha = sha or view["headRefOid"]
            if view["state"] != "OPEN":
                return {"status": "error", "sha": sha, "reason": f"the PR is {view['state'].lower()}"}
            if not view["headRefOid"].startswith(sha):
                return {"status": "drift", "sha": sha, "reason": f"the PR's head is {view['headRefOid']}"}
            sha = view["headRefOid"]
            if view["mergeable"] == "CONFLICTING":
                return {"status": "conflict", "sha": sha, "reason": "the PR conflicts with its base"}
            runs = [r for r in read_runs(sha) if belongs(r, view["number"])]
            settled = settled + 1 if finished(runs) else 0
            if settled >= SETTLED_READS:
                status, jobs, failed = judge(runs, read_jobs)
                if status != "green" or view["mergeable"] == "MERGEABLE":
                    return {"status": status, "sha": sha, "jobs": jobs, "failed": failed,
                            "reason": None if status != "no_ci" else "every job was skipped"}
                pending = "GitHub had not said whether the PR merges"
            if not runs and elapsed >= appear:
                return {"status": "no_ci", "sha": sha, "reason": f"no run of this PR appeared in {appear}s"}
            failures = 0
        except GhError as e:
            failures += 1
            settled = 0
            if failures >= MAX_GH_FAILURES:
                return {"status": "error", "sha": sha, "reason": str(e)}
        if elapsed >= timeout:
            return {"status": "timeout", "sha": sha, "reason": f"{pending} after {timeout}s"}
        sleep(POLL_SECONDS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pr")
    ap.add_argument("--sha")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--timeout", type=int, default=5400)
    ap.add_argument("--appear", type=int, default=180)
    a = ap.parse_args()
    actions = "repos/{owner}/{repo}/actions/runs"

    def read_jobs(run_id):
        return [{"name": j["name"], "conclusion": j["conclusion"],
                 "log": f"gh run view {run_id} --job {j['id']} --log-failed"}
                for j in gh_list(f"{actions}/{run_id}/jobs?per_page=100", "jobs", a.repo)]

    out = wait(
        a.pr, a.sha,
        lambda pr: gh(["pr", "view", pr, "--json", "number,state,headRefOid,mergeable"], a.repo),
        lambda sha: gh_list(f"{actions}?head_sha={sha}&event=pull_request&per_page=100", "workflow_runs", a.repo),
        read_jobs, a.timeout, a.appear)
    for j in out.get("jobs", []):
        if j["conclusion"] in PASSED:
            j.pop("log", None)
    print(json.dumps(out, indent=1))
    return EXIT[out["status"]]


if __name__ == "__main__":
    sys.exit(main())
