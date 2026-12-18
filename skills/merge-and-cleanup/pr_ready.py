#!/usr/bin/env python3
"""Can each PR merge now? Deterministic readiness for /merge-and-cleanup.

Usage: pr_ready.py [--repo <main_root>] <pr> [<pr> ...]

Prints one JSON object per PR, in the order given:
  status        merged | closed | ready | pending | conflict | behind | blocked
  kind          plan (a docs-only `-plan` branch) | docs (any other docs-only PR) | impl
  reason        one line, for any status but ready
  at_bar        whether the PR meets the review half of the merge bar, CI and conflicts aside
  feature_ref   the plan the PR ships or implements, in /execute-plan form: <feature>/<chunk>,
                <feature>/<track>/<chunk>, or fixes/<path>.md; null when the PR names no plan
  branch, head, url, reviewed_head, streak

The merge bar:
- A docs-only PR (markdown, /ep-viz pages and features/lint-config.json) is ready once it is open, on main, mergeable and its CI is green. The plan
  and brief review skills open a docs PR only after their own consecutive-approval gate.
- Any other PR also needs its last two Tribunal verdicts APPROVED, no commit authored after the
  first of the two, and the last one's reviewed HEAD at the PR's current code. A fix round
  pushes before it posts, so its APPROVED can be the first of the pair. A rebase keeps author
  dates, and one that changed only the shared append-only logs keeps the reviewed code. A later
  commit that only adds to the shared logs (decisions.md, residuals.md) needs no new review.
- A merge of main on top of the reviewed HEAD needs no new review when its hand resolution
  (git's remerge-diff) edits files in place and writes nothing new in code: docs (markdown, or
  an /ep-viz page, or features/lint-config.json) may be rewritten freely, and in any other file
  each conflict is resolved to the branch side, the main side, or both in order, with nothing
  changed outside the conflicts. CI on the merge still has to pass. Any other resolution, or
  one that adds or deletes a file, is unreviewed and needs /review-pr-v2.
- A non-docs PR's head must already contain origin/main's tip, so its green CI tested the code
  that would land. One that doesn't is `behind`: merge main in, and it is ready once CI passes.
"""
import argparse
import json
import re
import subprocess
import sys
import time

VERDICT_RE = re.compile(r"^## Tribunal v2 — (?:Verdict: )?(.+?)\s*$", re.M)
HEAD_RE = re.compile(r"^\*\*HEAD reviewed:\*\*\s*([0-9a-f]{7,40})", re.M)
SHARED_LOGS = (":(exclude,glob)**/decisions.md", ":(exclude,glob)**/residuals.md")
MERGE_BAR = 2
# Anyone who can comment can paste a verdict header, so only accounts with write access count.
TRUSTED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}


def run(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return p.returncode, p.stdout


def verdicts(v):
    """Tribunal verdicts on the PR, oldest first, from reviews and plain comments by trusted authors."""
    found = []
    for item in v.get("reviews", []) + v.get("comments", []):
        body = item.get("body") or ""
        m = VERDICT_RE.search(body)
        if not body.startswith("## Tribunal") or not m:
            continue
        if item.get("authorAssociation") not in TRUSTED_ASSOCIATIONS:
            continue
        h = HEAD_RE.search(body)
        found.append({"at": item.get("submittedAt") or item.get("createdAt") or "",
                      "word": m.group(1).strip(), "head": h.group(1) if h else None})
    return sorted(found, key=lambda x: x["at"])


def streak(vs):
    n = 0
    for x in reversed(vs):
        if not x["word"].startswith("APPROVED"):
            break
        n += 1
    return n


def review_gap(v, vs, current, exempt=frozenset()):
    """Why the PR misses the review half of the merge bar, or None when it meets it."""
    n = streak(vs)
    if n < MERGE_BAR:
        return f"{n} consecutive APPROVED verdicts; the merge bar is {MERGE_BAR}"
    first = vs[-MERGE_BAR]["at"]
    if any((c.get("authoredDate") or "") > first and c.get("oid") not in exempt
           for c in v.get("commits", [])):
        return "a commit is newer than the first of the last two approvals, so it has had one review at most"
    if not current(vs[-1]["head"]):
        return "the PR's code differs from the last verdict's reviewed HEAD"
    return None


def is_doc(path):
    """Markdown, an /ep-viz page (the engineering plan's HTML twin beside it under features/), or
    features/lint-config.json, the planning lint's config, which a plan PR edits to record a
    director's budget exception."""
    return (path.endswith(".md") or path == "features/lint-config.json"
            or (path.startswith("features/") and path.endswith("/engineering-plan.html")))


PLAN_RE = re.compile(
    r"features/(?P<feature>[\w.-]+)/(?:plans/(?P<track>[\w.-]+)/)?implementation/(?:\d+-)?(?P<chunk>[\w.-]+?)\.md"
    r"|(?P<fix>fixes/[\w./-]+?\.md)")


def plan_refs(text):
    refs = []
    for m in PLAN_RE.finditer(text):
        if m.group("fix"):
            ref = m.group("fix")
            if ref.rsplit("/", 1)[-1] == "README.md":
                continue
        else:
            ref = "/".join(p for p in (m.group("feature"), m.group("track"), m.group("chunk")) if p)
        if ref not in refs:
            refs.append(ref)
    return refs


def feature_ref(v, files):
    """The body's first plan, else the diff's first, else the one feature dir the diff touches.

    The body leads with the plan the PR implements; the diff may also edit other plans."""
    refs = plan_refs(v.get("body") or "") or plan_refs("\n".join(sorted(files)))
    if refs:
        return refs[0]
    features = {p.split("/")[1] for p in files if p.startswith("features/") and p.count("/") >= 2}
    return features.pop() if len(features) == 1 else None


def behind_main(repo, head):
    """True unless the PR head already contains origin/main's tip. Green CI on a head without
    main's tip proves nothing about the merged code, and two PRs that pass alone can break main
    together; once main is red, every branch that merges it goes red too. An unknown head counts
    as behind, so a missing commit never passes the bar."""
    if not has_commit(repo, head):
        return True
    return run(["git", "merge-base", "--is-ancestor", "origin/main", head], repo)[0] != 0


def assess(v, buckets, equivalent, sync=None, behind=False):
    """`equivalent` holds reviewed heads whose code matches the PR head's, minus the shared logs.
    `sync` is sync_merges()' result as {"merges", "base"}: the trailing main merges that fixed
    only docs, and the commit they sit on, plus "logs": the commits that only append to the
    shared logs."""
    files = [f["path"] for f in v.get("files", [])]
    docs_only = bool(files) and all(is_doc(p) for p in files)
    branch = v["headRefName"]
    kind = ("plan" if branch.endswith("-plan") else "docs") if docs_only else "impl"
    vs = verdicts(v)
    sync = sync or {"merges": set(), "base": None}

    def current(sha):
        return bool(sha) and (v["headRefOid"].startswith(sha) or sha in equivalent
                              or bool(sync["base"] and sync["base"].startswith(sha)))

    gap = review_gap(v, vs, current, set(sync["merges"]) | set(sync.get("logs", ()))) if kind == "impl" else None
    out = {"number": v["number"], "url": v.get("url"), "branch": branch, "head": v["headRefOid"],
           "kind": kind, "feature_ref": feature_ref(v, files), "streak": streak(vs), "at_bar": gap is None,
           "reviewed_head": vs[-1]["head"] if vs else None}

    def done(status, reason=None):
        out["status"], out["reason"] = status, reason
        return out

    if v["state"] == "MERGED":
        return done("merged")
    if v["state"] == "CLOSED":
        return done("closed", "closed unmerged")
    if v.get("isDraft"):
        return done("blocked", "draft PR")
    if v["baseRefName"] != "main":
        return done("blocked", f"stacked on {v['baseRefName']}; merge that PR first")
    if gap:
        return done("blocked", gap + "; run /review-pr-v2 again")
    if any(b in ("fail", "cancel") for b in buckets):
        return done("blocked", "CI failing")
    if "pending" in buckets:
        return done("pending", "CI running")
    if v.get("mergeable") == "CONFLICTING":
        return done("conflict", "conflicts with main")
    if v.get("mergeable") != "MERGEABLE":
        return done("pending", "GitHub has not computed mergeability yet")
    if behind and kind == "impl":
        return done("behind", "main moved since this code's CI ran; merge main in and let CI rerun")
    return done("ready")


def code_patch_id(repo, sha):
    """patch-id of a commit's diff from its merge base with origin/main, minus the shared logs."""
    code, base = run(["git", "merge-base", "origin/main", sha], repo)
    if code != 0:
        return None
    diff = subprocess.run(["git", "diff", base.strip(), sha, "--", ".", *SHARED_LOGS],
                          cwd=repo, capture_output=True)
    pid = subprocess.run(["git", "patch-id", "--stable"], cwd=repo, input=diff.stdout, capture_output=True)
    return (pid.stdout.decode().split() or ["empty"])[0]


def has_commit(repo, sha):
    if run(["git", "cat-file", "-e", sha + "^{commit}"], repo)[0] == 0:
        return True
    run(["git", "fetch", "-q", "origin", sha], repo)
    return run(["git", "cat-file", "-e", sha + "^{commit}"], repo)[0] == 0


def fetch_pr(repo, v):
    # By number, not branch name: a branch can be named like a git option.
    run(["git", "fetch", "-q", "origin", "main", f"refs/pull/{v['number']}/head"], repo)


def equivalent_heads(repo, v):
    """Reviewed heads other than the PR head whose code diff matches the PR head's."""
    others = {x["head"] for x in verdicts(v) if x["head"] and not v["headRefOid"].startswith(x["head"])}
    if not others:
        return set()
    fetch_pr(repo, v)
    if not has_commit(repo, v["headRefOid"]):
        return set()
    want = code_patch_id(repo, v["headRefOid"])
    return {sha for sha in others if want and has_commit(repo, sha) and code_patch_id(repo, sha) == want}


MARKER = 50  # conflict marker width for merge-file, too long to collide with real content


def blob(repo, rev, path):
    """The file's bytes at `rev`, or None when it has no such file."""
    p = subprocess.run(["git", "cat-file", "blob", f"{rev}:{path}"], cwd=repo, capture_output=True)
    return p.stdout if p.returncode == 0 else None


def resolution_picks_sides(repo, sha, mine, theirs, path):
    """True when the hand resolution of `path` changes nothing but git's conflict regions, and
    resolves each one to the branch side, the main side, or both sides one after the other.
    Text outside the conflicts must match git's own merge byte for byte, so no line is moved,
    dropped or written new. The comparison is over whole bytes, never split lines."""
    import tempfile
    code, out = run(["git", "merge-base", "--all", mine, theirs], repo)
    bases = out.split()
    if code != 0 or len(bases) != 1:
        return False
    ours, theirs_b, resolved = blob(repo, mine, path), blob(repo, theirs, path), blob(repo, sha, path)
    if ours is None or theirs_b is None or resolved is None:
        return False
    base = blob(repo, bases[0], path) or b""
    with tempfile.TemporaryDirectory() as d:
        names = []
        for name, data in (("ours", ours), ("base", base), ("theirs", theirs_b)):
            f = f"{d}/{name}"
            with open(f, "wb") as h:
                h.write(data)
            names.append(f)
        m = subprocess.run(["git", "merge-file", "-p", "--diff-algorithm=histogram",
                            f"--marker-size={MARKER}", "-L", "ours", "-L", "base", "-L", "theirs",
                            *names], cwd=repo, capture_output=True)
    if not 0 <= m.returncode <= 127:
        return False
    start, mid, end = b"<" * MARKER + b" ours\n", b"=" * MARKER + b"\n", b">" * MARKER + b" theirs\n"
    pattern, state, a, b = [], None, b"", b""
    for line in _lines(m.stdout):
        if state is None and line == start:
            state, a, b = "a", b"", b""
        elif state == "a" and line == mid:
            state = "b"
        elif state == "b" and line == end:
            options = sorted({a + b, b + a, a, b}, key=len, reverse=True)
            pattern.append(b"(?:" + b"|".join(re.escape(o) for o in options) + b")")
            state = None
        elif state == "a":
            a += line
        elif state == "b":
            b += line
        else:
            pattern.append(re.escape(line))
    if state is not None:
        return False
    return re.fullmatch(b"".join(pattern), resolved, re.S) is not None


def _lines(data):
    """Split on b"\\n" only, keeping it, so a CR or Unicode separator never starts a line."""
    parts = data.split(b"\n")
    out = [x + b"\n" for x in parts[:-1]]
    return out + ([parts[-1]] if parts[-1] else [])


def resolution_reuses_parents(repo, sha, mine, theirs, name_status_z):
    """True when the hand resolution edits files in place only: docs freely, and any other file
    only by picking sides in git's conflicts (resolution_picks_sides). NUL records keep a path
    with spaces whole."""
    fields = name_status_z.split("\0")
    if fields and fields[-1] == "":
        fields.pop()
    if len(fields) % 2:
        return False
    records = list(zip(fields[::2], fields[1::2]))
    if any(status != "M" for status, _ in records):
        return False
    return all(is_doc(path) or resolution_picks_sides(repo, sha, mine, theirs, path)
               for _, path in records)


def sync_merges(repo, head):
    """Trailing merges of origin/main into the branch whose hand resolution wrote nothing new
    in code (see resolution_reuses_parents), and the commit below the last of them:
    (oids, base), or (set(), None)."""
    oids, sha = set(), head
    while True:
        code, out = run(["git", "rev-list", "--parents", "-n", "1", sha], repo)
        parts = out.split()
        if code != 0 or len(parts) != 3:
            break
        _, mine, theirs = parts
        if run(["git", "merge-base", "--is-ancestor", theirs, "origin/main"], repo)[0] != 0:
            break
        code, changed = run(["git", "show", "--remerge-diff", "--no-renames", "--format=",
                             "--name-status", "-z", sha], repo)
        if code != 0 or not resolution_reuses_parents(repo, sha, mine, theirs, changed):
            break
        oids.add(sha)
        sha = mine
    return oids, (sha if oids else None)


def is_shared_log(path):
    return path.rsplit("/", 1)[-1] in ("decisions.md", "residuals.md")


def log_only_commits(repo, oids):
    """Non-merge commits that only add lines to the shared append-only logs. They change no
    reviewed code and rewrite no past entry, so they never cost an approval."""
    out = set()
    for oid in oids:
        code, parents = run(["git", "rev-list", "--parents", "-n", "1", oid], repo)
        if code != 0 or len(parents.split()) != 2:
            continue
        code, changed = run(["git", "diff-tree", "--no-commit-id", "--no-renames", "-r",
                             "--name-status", "-z", oid], repo)
        fields = changed.split("\0")
        if fields and fields[-1] == "":
            fields.pop()
        if code != 0 or not fields or len(fields) % 2:
            continue
        records = list(zip(fields[::2], fields[1::2]))
        if not all(status in ("A", "M") and is_shared_log(path) for status, path in records):
            continue
        code, numstat = run(["git", "diff-tree", "--no-commit-id", "--no-renames", "-r",
                             "--numstat", "-z", oid], repo)
        counts = [r.split("\t") for r in numstat.split("\0") if r]
        if code == 0 and counts and all(len(c) == 3 and c[1] == "0" for c in counts):
            out.add(oid)
    return out


def sync_info(repo, v):
    fetch_pr(repo, v)
    if not has_commit(repo, v["headRefOid"]):
        return None
    oids, base = sync_merges(repo, v["headRefOid"])
    logs = log_only_commits(repo, [c["oid"] for c in v.get("commits", []) if c.get("oid")])
    return {"merges": oids, "base": base, "logs": logs}


FIELDS = "number,state,headRefName,headRefOid,baseRefName,mergeable,isDraft,url,body,files,reviews,comments,commits"


def fetch(repo, n):
    for _ in range(5):
        code, out = run(["gh", "pr", "view", str(n), "--json", FIELDS], repo)
        if code != 0:
            raise SystemExit(f"gh pr view {n} failed")
        v = json.loads(out)
        if v.get("mergeable") != "UNKNOWN" or v["state"] != "OPEN":
            return v
        time.sleep(3)
    return v


def checks(repo, n):
    # gh exits non-zero when checks fail or are pending; the JSON is still on stdout.
    _, out = run(["gh", "pr", "checks", str(n), "--json", "bucket"], repo)
    try:
        return [c["bucket"] for c in json.loads(out or "[]")]
    except json.JSONDecodeError:
        return []


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("prs", nargs="+", type=int)
    a = ap.parse_args(argv)
    for n in a.prs:
        v = fetch(a.repo, n)
        sync = sync_info(a.repo, v) if v["state"] == "OPEN" else None
        behind = v["state"] == "OPEN" and behind_main(a.repo, v["headRefOid"])
        print(json.dumps(assess(v, checks(a.repo, n), equivalent_heads(a.repo, v), sync, behind)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
