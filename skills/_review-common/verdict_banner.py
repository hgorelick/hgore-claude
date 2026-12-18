#!/usr/bin/env python3
"""Deterministic reviewer verdict banner.

Single source of truth for the verdict/round banner every review skill
(`/brief-review-v2`, `/engineering-plan-review-v2`, `/plan-review-v2`,
`/review-pr-v2`, `/spec-review`, `/vision-review`) and the triage pair
(`/explain-blockers`, `/solve-blockers`) prints as the last thing in its
response.
Same inputs -> byte-identical output, for every skill and every run.

Usage:
    python3 verdict_banner.py <STATUS> <ROUND> [<BLOCKERS>] --skill /<skill> [--next "<text>"]

    STATUS    reviewer statuses: APPROVED | CLOSED | NEEDS USER INPUT
              (quote it; it has spaces). CLOSED comes from the three-state
              reviewers: /engineering-plan-review-v2 and /vision-review.
              Triage statuses: RESOLVED | DECISIONS PENDING
              (RESOLVED = fixes applied, source skill must revalidate;
              DECISIONS PENDING = the calls are rendered and sit with the user).
    ROUND     round number for this verdict (1 on a cold start). Triage skills
              pass the SOURCE verdict's round; "?" when the source carried none.
    BLOCKERS  count: open blockers (NEEDS USER INPUT), blockers covered by the
              applied fixes (RESOLVED), or decisions awaiting the user
              (DECISIONS PENDING); omit/0 when clean
    --skill   for reviewer statuses: the invoking reviewer, e.g. /plan-review-v2.
              For triage statuses: the SOURCE skill whose verdict was triaged,
              e.g. /spec-review or /plan-author. An author source renders its
              paired reviewer as the next step, since authors run once per cycle.
              Used by the canned Next lines.
    --rerun   triage statuses only: name --skill itself as the next step even
              when it is an author skill. Used by the DRAFT_EMITTED refusal,
              whose next step really is re-running the author without --draft.
    --parallel  triage statuses only: the /parallel-* review skill still running in
              this session that owns the source lane (/parallel-review-pr or
              /parallel-plan-review). That session relaunches the lane itself, so
              the Next line says the running run starts the next review instead
              of telling the user to invoke one. Omit for a single-PR or
              single-plan review, and for a parallel run that has ended.
    --next    one-line next-action text; honored ONLY on APPROVED / CLOSED.
              NEEDS USER INPUT, RESOLVED, and DECISIONS PENDING render a canned
              Next line from --skill and ignore --next, so their wording never
              varies. An APPROVED /review-pr-v2 banner ignores it too.
    --pr      required on an APPROVED /review-pr-v2 banner: the PR number. The
              script runs merge-and-cleanup/pr_ready.py on it and words the Next
              line from that readiness, so a banner never claims a merge the
              merge bar refuses. A failed readiness check says so, never "ready".

Output is a fenced markdown code block, fences included. Emit stdout verbatim;
do not reformat, and never add or strip a fence around it.
"""
import argparse
import json
import os
import subprocess

BAR = "═" * 44
FENCE = "```"
VALID = {"APPROVED", "CLOSED", "NEEDS USER INPUT", "RESOLVED", "DECISIONS PENDING"}

# Each author skill runs once per cycle; its resolved blockers are validated by
# its paired reviewer, never by re-running the author.
AUTHOR_TO_REVIEWER = {
    "/vision-author": "/vision-review",
    "/spec-author": "/spec-review",
    "/brief-author": "/brief-review-v2",
    "/engineering-plan-author": "/engineering-plan-review-v2",
    "/plan-author": "/plan-review-v2",
}


PR_REVIEWERS = {"/review-pr-v2", "/review-pr-v2-auto"}
PR_READY = os.path.expanduser("~/.claude/skills/merge-and-cleanup/pr_ready.py")


def pr_readiness(pr: int):
    """pr_ready.py's JSON for one PR, run from the main checkout; None when it cannot be read."""
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, check=True).stdout.strip()
        out = subprocess.run(["python3", PR_READY, "--repo", os.path.dirname(common), str(pr)],
                             capture_output=True, text=True, check=True, timeout=120).stdout
        return json.loads(out.strip().splitlines()[-1])
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return None


def pr_next(state, skill: str, parallel: str) -> str:
    if not state:
        return "merge readiness unknown (pr_ready.py failed); run /merge-and-cleanup to check"
    reason = (state.get("reason") or "").strip()
    reason = reason.removesuffix("; run /review-pr-v2 again").strip()
    if state.get("status") in ("merged", "closed"):
        return f"PR is already {state['status']}"
    if not state.get("at_bar"):
        rerun = (f"the running {parallel} starts the next {skill} run" if parallel
                 else f"run {skill} again from a fresh context")
        return f"below the merge bar ({reason}); {rerun}"
    if state.get("status") == "ready":
        return "merge bar met; merge on ask with /merge-and-cleanup"
    return f"review bar met, but {reason}; then /merge-and-cleanup"


def _slash(name: str) -> str:
    name = name.strip()
    return "/" + name if name and not name.startswith("/") else name


_UNSET = object()


def render(status: str, round_: str, blockers: int, skill: str, nxt: str, rerun: bool = False,
           parallel: str = "", pr_state=_UNSET) -> str:
    status = " ".join(status.strip().upper().split())
    skill = _slash(skill)
    parallel = _slash(parallel)
    unit = "decision" if status == "DECISIONS PENDING" else "blocker"
    verdict = f"VERDICT: {status}"
    if blockers > 0:
        verdict += f" — {blockers} {unit}{'' if blockers == 1 else 's'}"
    target = skill.strip() if skill.strip() else "the source skill"
    reviewer = None if rerun else AUTHOR_TO_REVIEWER.get(target)
    if status == "NEEDS USER INPUT":
        target = skill.strip() if skill.strip() else "the reviewer"
        nxt = f"resolve the blockers above (or /explain-blockers), then re-invoke {target}"
    elif status == "APPROVED" and target in PR_REVIEWERS:
        nxt = pr_next(None if pr_state is _UNSET else pr_state, target, parallel)
    elif status == "RESOLVED" and parallel:
        nxt = f"nothing to invoke; the running {parallel} starts the next {reviewer or target} run"
    elif status == "RESOLVED":
        nxt = f"run {reviewer} to validate the resolutions" if reviewer else f"re-invoke {target} to validate the resolutions"
    elif status == "DECISIONS PENDING" and parallel:
        nxt = f"make the calls above; the running {parallel} then starts the next {reviewer or target} run"
    elif status == "DECISIONS PENDING":
        nxt = f"make the calls above, then run {reviewer}" if reviewer else f"make the calls above, then re-invoke {target}"
    lines = [FENCE + "text", BAR, verdict, f"Round: {round_}"]
    if nxt.strip():
        lines.append(f"Next: {nxt.strip()}")
    lines.append(BAR)
    lines.append(FENCE)
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(add_help=True)
    p.add_argument("status")
    p.add_argument("round")
    p.add_argument("blockers", nargs="?", default="0")
    p.add_argument("--skill", dest="skill", default="")
    p.add_argument("--next", dest="nxt", default="")
    p.add_argument("--rerun", action="store_true")
    p.add_argument("--parallel", dest="parallel", default="")
    p.add_argument("--pr", dest="pr", type=int, default=None)
    a = p.parse_args()

    status = " ".join(a.status.strip().upper().split())
    if status not in VALID:
        p.error(f"STATUS must be one of {sorted(VALID)}; got {a.status!r}")
    try:
        blockers = max(0, int(a.blockers))
    except ValueError:
        p.error(f"BLOCKERS must be an integer; got {a.blockers!r}")

    pr_state = None
    if status == "APPROVED" and _slash(a.skill) in PR_REVIEWERS:
        if a.pr is None:
            p.error("an APPROVED /review-pr-v2 banner needs --pr <number>; its Next line comes from pr_ready.py")
        pr_state = pr_readiness(a.pr)
    print(render(status, a.round, blockers, a.skill, a.nxt, a.rerun, a.parallel, pr_state))


if __name__ == "__main__":
    main()
