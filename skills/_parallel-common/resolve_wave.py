#!/usr/bin/env python3
"""Resolve one wave of an engineering plan into per-chunk lane decisions.

Deterministic, no LLM judgment. Shared by /parallel-plan-author, /parallel-plan-review,
/parallel-execute-plan, /parallel-review-pr and /merge-and-cleanup so they agree on which chunks a wave
holds and which of them a given mode acts on. Waves and deps come from the Chunk index's
Wave and Code deps columns, parsed by plan-lint. The drawn Dependency graph is never read.

usage: resolve_wave.py <feature-ref> <wave-label> --mode author|review|execute|merge|review-pr
               [--repo ROOT] [--no-gh] [--state-home DIR]

Exit 0 with JSON on stdout. Exit 2 with JSON {"error": ...} when the reference or the
plan is unusable; the skill stops and reports the error verbatim.
"""
import argparse
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PREFIX_RE = re.compile(r"^(\d+)-(.+)\.md$")


class Fail(Exception):
    pass


def run(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return p.returncode, p.stdout


# ---------------------------------------------------------------- the plan

def load_lint():
    """plan-lint owns the Chunk index parser, so the lint and the lanes read one format."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plan-lint", "lint.py")
    spec = importlib.util.spec_from_file_location("plan_lint", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["plan_lint"] = mod  # dataclasses resolve their module by name
    spec.loader.exec_module(mod)
    return mod


L = load_lint()


def resolve_plan_root(repo, ref):
    feats = Path(repo) / "features"
    root, err = L.resolve_plan_ref(feats, ref)
    if root is None:
        raise Fail(err)
    rel = root.relative_to(feats).parts
    feature = rel[0]
    track = rel[2] if len(rel) == 3 else None
    return feature, track, str(root)


def cross_deps(repo, refs):
    """Expand `<plan>/<slug>` and `<plan>/*` refs into slugs. Returns (slugs, unresolved refs)."""
    slugs, unresolved = [], []
    for ref in refs:
        plan_ref, _, target = ref.rpartition("/")
        root, _ = L.resolve_plan_ref(Path(repo) / "features", plan_ref)
        if root is None:
            unresolved.append(ref)
            continue
        target_plan = read_plan(root)
        index = [s for s, _, _ in target_plan.chunk_index]
        if target != "*" and target not in index:
            unresolved.append(ref)
        elif target_plan.closed:
            # /ep-close closes a plan only after every chunk has shipped. Merge state read
            # from PR branch names misses chunks shipped from differently named branches.
            continue
        elif target == "*":
            slugs.extend(index)
        else:
            slugs.append(target)
    return slugs, unresolved


def read_plan(root):
    path = Path(root) / "engineering-plan.md"
    return L.parse_engineering_plan(path, L.read_text(path))


# ---------------------------------------------------------------- repo state

def frontmatter_status(path):
    try:
        with open(path) as f:
            head = f.read(4000)
    except OSError:
        return None
    m = re.search(r"^Status:\s*(\S+)", head, re.M)
    return m.group(1) if m else None


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def plan_files(directory):
    out = {}
    for p in glob.glob(os.path.join(directory, "*.md")):
        name = os.path.basename(p)
        m = PREFIX_RE.match(name)
        out[m.group(2) if m else name[:-3]] = (int(m.group(1)) if m else None, p)
    return out


def origin_main_plans(repo, rel_impl):
    code, out = run(["git", "ls-tree", "--name-only", "origin/main", rel_impl + "/"], repo)
    found = {}
    if code != 0:
        return found
    for line in out.splitlines():
        name = os.path.basename(line)
        if not name.endswith(".md"):
            continue
        m = PREFIX_RE.match(name)
        found[m.group(2) if m else name[:-3]] = (int(m.group(1)) if m else None, line)
    return found


def gh_prs(repo):
    cmd = ["gh", "pr", "list", "--state", "all", "--limit", "2000",
           "--json", "number,state,headRefName,url"]
    code, out = 1, ""
    for _ in range(3):
        try:
            p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=60)
            code, out = p.returncode, p.stdout
        except subprocess.TimeoutExpired:
            code = 1
        if code == 0:
            break
    if code != 0:
        raise Fail("gh pr list failed three times; check gh auth and network, then rerun")
    by = {}
    for pr in json.loads(out or "[]"):
        by.setdefault(pr["headRefName"], []).append(pr)
    return by


def pr_for(prs, branch):
    """Prefer an open PR, then a merged one, then anything."""
    found = prs.get(branch, [])
    for want in ("OPEN", "MERGED"):
        for pr in found:
            if pr["state"] == want:
                return {"number": pr["number"], "state": pr["state"], "url": pr["url"]}
    if found:
        pr = found[0]
        return {"number": pr["number"], "state": pr["state"], "url": pr["url"]}
    return None


def commit_mentions(repo, slug):
    """A non-docs commit on origin/main naming the slug as a whole word.

    Plan PRs and DAG marks are docs commits that name the slug before any code ships, so they
    never count as the chunk having merged.
    """
    code, out = run(["git", "log", "origin/main", "--format=%s", "-F", "--grep", slug], repo)
    if code != 0:
        return False
    word = re.compile(r"(?<![a-z0-9-])" + re.escape(slug) + r"(?![a-z0-9-])")
    return any(word.search(s) and not s.startswith("docs") for s in out.splitlines())


# ---------------------------------------------------------------- decisions

def dep_hold(c):
    """The hold for a chunk whose deps have not all merged, or None once every one has."""
    if c["deps_prose"]:
        return "hold", "Code deps carries prose plan-lint fails (deps-cell-prose): " + c["deps_prose"]
    if c["deps_unresolved"]:
        return "hold", "Code deps names a ref that does not resolve: " + ", ".join(c["deps_unresolved"])
    unmerged = [d for d in c["dep_status"] if d["state"] != "merged"]
    held = [d["slug"] for d in unmerged if d["in_wave"]]
    if held:
        return "hold", "waits on same-wave chunk " + ", ".join(held)
    waiting = [d["slug"] for d in unmerged if d["in_index"]]
    if waiting:
        return "hold", "waits on unmerged chunk " + ", ".join(waiting)
    outside = [d["slug"] for d in unmerged]
    if outside:
        return "hold", "waits on unmerged work outside this plan: " + ", ".join(outside)
    return None


def decide(mode, c, wave_slugs):
    plan = c["plan"]
    if mode == "author":
        if plan["main_path"] or plan["origin_main_path"] or plan["worktree_path"]:
            return "skip", "plan already exists"
        if c["plan_pr"] and c["plan_pr"]["state"] in ("OPEN", "MERGED"):
            return "skip", f"plan PR {c['plan_pr']['number']} already {c['plan_pr']['state'].lower()}"
        if plan.get("worktree_dir"):
            return "skip", "plan worktree exists with no plan yet: a lane may still be running; re-author one with /plan-author"
        # A plan is written against origin/main as it stands, so it waits until its deps are there.
        return dep_hold(c) or ("run", "no plan yet")
    if mode == "review":
        path = plan["worktree_path"] or plan["main_path"]
        if plan["origin_main_path"] and not plan["worktree_path"]:
            return "skip", "plan already merged to main"
        if not path:
            return "skip", "no plan to review; author it first"
        if plan["status"] == "needs-user-input":
            return "skip", "plan has pending blockers from authoring"
        if plan["authoring_mode"] == "draft":
            return "skip", "plan is an unhardened draft"
        if c["plan_pr"] and c["plan_pr"]["state"] == "MERGED":
            return "skip", "plan PR already merged"
        if c["plan_pr"] and c["plan_pr"]["state"] == "OPEN":
            return "skip", f"plan PR {c['plan_pr']['number']} already open; rerun one plan with /plan-review-v2"
        return "run", "plan ready for review"
    if mode == "execute":
        if not plan["origin_main_path"]:
            return "skip", "plan not merged to main yet"
        if plan["status"] == "needs-user-input" or plan["authoring_mode"] == "draft":
            return "skip", "plan is not in a ready state"
        if c["impl_pr"] and c["impl_pr"]["state"] in ("OPEN", "MERGED"):
            return "skip", f"implementation PR already {c['impl_pr']['state'].lower()}"
        if c["impl_worktree"]:
            return "skip", "implementation worktree already exists"
        return dep_hold(c) or ("run", "plan merged, deps merged")
    if mode == "merge":
        pr = merge_pr_of(c)
        if pr is None:
            return "skip", "no open PR"
        kind = "plan" if pr is c["plan_pr"] else "implementation"
        return "run", f"{kind} PR {pr['number']} open"
    if mode == "review-pr":
        impl = c["impl_pr"]
        if impl and impl["state"] == "OPEN":
            return "run", f"implementation PR {impl['number']} open"
        if impl:
            return "skip", f"implementation PR {impl['number']} {impl['state'].lower()}"
        if c["plan_pr"] and c["plan_pr"]["state"] == "OPEN":
            return "skip", f"plan PR {c['plan_pr']['number']} open: review it with /parallel-plan-review"
        return "skip", "no implementation PR yet"
    raise Fail(f"unknown mode {mode}")


def merge_pr_of(c):
    """The chunk's open PR: its plan PR while that is open, else its implementation PR."""
    for pr in (c["plan_pr"], c["impl_pr"]):
        if pr and pr["state"] == "OPEN":
            return pr
    return None


# ---------------------------------------------------------------- fixes/ plans

ISSUE_ITEM_RE = re.compile(r"^#?(\d+)$")
ISSUE_NAME_RE = re.compile(r"^issue(\d+)(?![0-9])")
ISSUE_DIR_RE = re.compile(r"^issue(\d+)$")


def fixes_plan(rel):
    """(name, issue) for a plan path under fixes/, or None for anything that is not a plan.

    A plan is `fixes/<name>.md`, or `fixes/issue<N>/<name>.md` beside that issue's README.
    """
    parts = rel.split("/")
    if not rel.endswith(".md") or parts[0] != "fixes":
        return None
    name = parts[-1][:-3]
    if len(parts) == 2:
        m = ISSUE_NAME_RE.match(name)
        return name, int(m.group(1)) if m else None
    if len(parts) == 3 and parts[-1] != "README.md":
        m = ISSUE_DIR_RE.match(parts[1])
        if m:
            return name, int(m.group(1))
    return None


DEPENDS_ON_RE = re.compile(r"^\*\*Depends on:\*\*(.*)$", re.M)
DEP_PR_RE = re.compile(r"\bPR\s*#?(\d+)")
DEP_SLUG_RE = re.compile(r"`([a-z0-9]+(?:-[a-z0-9]+)+)`")


def fixes_depends_on(text):
    """(PR numbers, branch slugs) a fix plan's `**Depends on:**` line names."""
    m = DEPENDS_ON_RE.search(text or "")
    if not m:
        return [], []
    line = m.group(1).strip()
    # "—" or "none" opens a line whose remainder only cites work already on main.
    if line.startswith("—") or line.lower().startswith("none"):
        return [], []
    return [int(n) for n in DEP_PR_RE.findall(line)], DEP_SLUG_RE.findall(line)


def fixes_dep_status(text, prs, repo, no_gh):
    numbers, slugs = fixes_depends_on(text)
    by_number = {pr["number"]: pr for found in prs.values() for pr in found}
    status = []
    for n in numbers:
        state = (by_number.get(n) or {}).get("state")
        status.append({"slug": f"PR {n}", "in_index": False, "in_wave": False,
                       "state": "merged" if state == "MERGED" else (state or "unknown").lower()})
    for slug in slugs:
        pr = pr_for(prs, slug)
        if pr and pr["number"] in numbers:
            continue
        st = "unknown"
        if pr and pr["state"] == "MERGED":
            st = "merged"
        elif pr and pr["state"] == "OPEN":
            st = "open"
        elif not no_gh and commit_mentions(repo, slug):
            st = "merged"
        status.append({"slug": slug, "in_index": False, "in_wave": False, "state": st})
    return status


def plan_text(repo, wt_path, om_path, main_path):
    """The plan a lane would act on: its review worktree's copy, else origin/main's, else the checkout's."""
    if wt_path and os.path.isfile(wt_path):
        with open(wt_path) as f:
            return f.read()
    if om_path:
        code, out = run(["git", "show", f"origin/main:{om_path}"], repo)
        if code == 0:
            return out
    if main_path and os.path.isfile(main_path):
        with open(main_path) as f:
            return f.read()
    return ""


def fixes_tree(base):
    out = {}
    for p in glob.glob(os.path.join(base, "fixes", "**", "*.md"), recursive=True):
        found = fixes_plan(os.path.relpath(p, base))
        if found:
            out[found[0]] = (found[1], p)
    return out


def fixes_origin_main(repo):
    code, out = run(["git", "ls-tree", "-r", "--name-only", "origin/main", "fixes/"], repo)
    found = {}
    for line in out.splitlines() if code == 0 else []:
        hit = fixes_plan(line)
        if hit:
            found[hit[0]] = (hit[1], line)
    return found


def scan_fixes(om_plans, wt_plans, prs, mode):
    """Names `fixes/` alone resolves to.

    Execute mode: plans the pipeline merged, or is still reviewing. A plan on origin/main counts
    only if its plan PR merged. Plans merged before the plan-PR pipeline existed carry no such PR
    and are history, not pending work. Merge mode: every plan with an open plan or
    implementation PR. Review-pr mode: every plan with an open implementation PR.
    """
    if mode == "review-pr":
        return {name for name in om_plans if (pr_for(prs, name) or {}).get("state") == "OPEN"}
    names = set(wt_plans)
    for name in om_plans:
        if mode == "merge":
            if (pr_for(prs, name) or {}).get("state") == "OPEN":
                names.add(name)
        elif (pr_for(prs, name + "-plan") or {}).get("state") == "MERGED":
            names.add(name)
    for branch, found in prs.items():
        if branch.endswith("-plan") and ISSUE_NAME_RE.match(branch) and any(p["state"] == "OPEN" for p in found):
            names.add(branch[: -len("-plan")])
    return names


def scan_row(mode, entry, action, reason):
    """The scan's row for one plan, or None when the plan has nothing for this mode to do."""
    if mode in ("merge", "review-pr"):
        return None if action == "skip" else (action, reason)
    impl = entry["impl_pr"]
    if entry["impl_worktree"] or (impl and impl["state"] in ("OPEN", "MERGED")):
        return None
    if impl:
        return "skip", f"implementation PR {impl['number']} closed unmerged; name the plan to run it again"
    if not entry["plan"]["origin_main_path"]:
        plan_pr = entry["plan_pr"]
        if plan_pr and plan_pr["state"] == "OPEN":
            return "hold", f"plan PR {plan_pr['number']} not merged yet"
        return "hold", "plan still in review; no plan PR yet"
    return action, reason


def resolve_fixes(a, main_root):
    scan = not a.items
    if scan and a.mode not in ("execute", "merge", "review-pr"):
        raise Fail("fixes/ needs at least one issue number (413 or #413) or plan name; "
                   "fixes/ alone works only in execute, merge and review-pr modes")
    if scan and a.no_gh:
        raise Fail("fixes/ alone reads plan and implementation PRs from GitHub; rerun without --no-gh")
    main_plans = fixes_tree(main_root)
    om_plans = fixes_origin_main(main_root)
    wt_plans = {}
    for wt in sorted(glob.glob(os.path.join(main_root, ".worktrees", "*-plan"))):
        for name, v in fixes_tree(wt).items():
            if os.path.basename(wt) == name + "-plan":
                wt_plans[name] = v
    issues = {}
    for src in (main_plans, om_plans, wt_plans):
        for name, (issue, _) in src.items():
            issues.setdefault(name, issue)
    # A plan worktree or branch exists before its plan file does, so a rerun mid-author
    # must reuse the name already picked rather than ask for a second one.
    _, branches = run(["git", "branch", "--list", "issue*-plan", "--format=%(refname:short)"], main_root)
    provisioned = [os.path.basename(w) for w in glob.glob(os.path.join(main_root, ".worktrees", "issue*-plan"))]
    for ref in provisioned + branches.split():
        hit = ISSUE_NAME_RE.match(ref)
        if hit:
            issues.setdefault(ref[: -len("-plan")], int(hit.group(1)))
    prs = {} if a.no_gh else gh_prs(main_root)
    items = a.items
    if scan:
        found = scan_fixes(om_plans, wt_plans, prs, a.mode)
        for name in found:
            hit = ISSUE_NAME_RE.match(name)
            issues.setdefault(name, int(hit.group(1)) if hit else None)
        items = sorted(found, key=lambda n: (issues[n] is None, issues[n] or 0, n))

    seen, out_chunks, problems = set(), [], []
    for item in items:
        m = ISSUE_ITEM_RE.match(item)
        several = []
        if m:
            issue = int(m.group(1))
            names = sorted(n for n, i in issues.items() if i == issue)
            name = names[0] if len(names) == 1 else None
            if len(names) > 1:
                several = names
        else:
            name = os.path.basename(item)
            name = name[:-3] if name.endswith(".md") else name
            hit = ISSUE_NAME_RE.match(name)
            issue = issues[name] if name in issues else (int(hit.group(1)) if hit else None)
        key = name or ("issue", issue)
        if key in seen:
            continue
        seen.add(key)
        author = load_json(os.path.join(a.state_home, "author-state", "fixes__" + name + ".json")) if name else None
        author = author or {}
        wt_path = wt_plans.get(name, (None, None))[1]
        main_path = main_plans.get(name, (None, None))[1]
        status_src = wt_path or main_path
        wt_dir = os.path.join(main_root, ".worktrees", name + "-plan") if name else None
        om_path = om_plans.get(name, (None, None))[1]
        text = plan_text(main_root, wt_path, om_path, main_path) if name else ""
        entry = {
            "slug": name,
            "issue": issue,
            "needs_name": name is None and not several,
            "state_slug": "fixes__" + name if name else None,
            "creation_index": None,
            "deps": [],
            "deps_prose": None,
            "deps_unresolved": [],
            "dep_status": fixes_dep_status(text, prs, main_root, a.no_gh),
            "plan": {
                "main_path": main_path,
                "origin_main_path": om_path,
                "worktree_path": wt_path,
                "worktree_dir": wt_dir if wt_dir and os.path.isdir(wt_dir) else None,
                "status": frontmatter_status(status_src) if status_src else None,
                "authoring_mode": author.get("authoring_mode"),
                "author_verdict": author.get("verdict"),
            },
            "plan_pr": pr_for(prs, name + "-plan") if name else None,
            "impl_pr": pr_for(prs, name) if name else None,
            "impl_worktree": bool(name) and os.path.isdir(os.path.join(main_root, ".worktrees", name)),
        }
        if several:
            problems.append(f"issue {issue} has more than one plan: {', '.join(several)}. One issue takes one plan.")
            action, reason = "skip", "issue has more than one plan"
        else:
            action, reason = decide(a.mode, entry, [])
        if scan:
            row = scan_row(a.mode, entry, action, reason)
            if row is None:
                continue
            action, reason = row
        entry["action"], entry["reason"] = action, reason
        if a.mode == "merge":
            entry["merge_pr"] = merge_pr_of(entry) if action == "run" else None
        out_chunks.append(entry)
    return {
        "kind": "fixes", "scan": scan, "feature": None, "track": None,
        "plan_root": "fixes", "engineering_plan": None, "main_root": main_root,
        "wave": None, "waves": [], "mode": a.mode,
        "chunks": out_chunks, "problems": problems, "other_problems": [],
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("ref")
    ap.add_argument("items", nargs="*", help="one wave label, or for fixes/ the issue numbers and plan names")
    ap.add_argument("--mode", required=True, choices=["author", "review", "execute", "merge", "review-pr"])
    ap.add_argument("--repo", default=None)
    ap.add_argument("--no-gh", action="store_true")
    ap.add_argument("--state-home", default=os.path.expanduser("~/.claude/cache"))
    a = ap.parse_args(argv)
    try:
        repo = a.repo or run(["git", "rev-parse", "--show-toplevel"], os.getcwd())[1].strip()
        if not repo:
            raise Fail("not inside a git repository")
        common = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], repo)[1].strip()
        main_root = os.path.dirname(common) if common.endswith("/.git") else repo
        if a.ref.rstrip("/") == "fixes":
            print(json.dumps(resolve_fixes(a, main_root), indent=2))
            return 0
        if len(a.items) != 1:
            raise Fail("a feature ref takes exactly one wave label")
        a.wave = a.items[0]
        feature, track, root = resolve_plan_root(main_root, a.ref)
        plan = read_plan(root)
        if plan.closed:
            raise Fail("the engineering plan is closed; it takes no new chunks")
        if not plan.chunk_index:
            raise Fail("engineering plan has no Chunk index table")
        if not plan.wave_column_present:
            raise Fail("the Chunk index has no Wave column; plan-lint's wave-column-missing rule names the fix")
        chunks = [{"slug": s_, "deps": d} for s_, _, d in plan.chunk_index]
        slugs = {c["slug"] for c in chunks}
        placed = dict(plan.waves)
        bad = sorted(s_ for s_, w in placed.items() if not L.WAVE_LABEL_RE.match(w))
        if bad:
            raise Fail("Wave cells that are not wave labels: " + ", ".join(f"{s_}={placed[s_]!r}" for s_ in bad))
        labels = sorted(set(placed.values()), key=L.wave_key)
        if a.wave not in labels:
            raise Fail(f"wave {a.wave} not found; waves are: " + ", ".join(labels))
        problems = []
        for c in chunks:
            w = placed.get(c["slug"])
            for dep in c["deps"]:
                dw = placed.get(dep)
                if w and dw and L.wave_key(dw) >= L.wave_key(w):
                    problems.append(f"{c['slug']} (wave {w}) depends on {dep} in wave {dw}")

        rel_root = os.path.relpath(root, main_root)
        rel_impl = os.path.join(rel_root, "implementation")
        main_plans = plan_files(os.path.join(main_root, rel_impl))
        om_plans = origin_main_plans(main_root, rel_impl)
        prs = {} if a.no_gh else gh_prs(main_root)

        wt_plans = {}
        for wt in sorted(glob.glob(os.path.join(main_root, ".worktrees", "*-plan"))):
            for s, v in plan_files(os.path.join(wt, rel_impl)).items():
                if os.path.basename(wt) == s + "-plan":
                    wt_plans[s] = v
        # Next creation index over every place a plan of this root can live.
        known = {}
        for src in (main_plans, om_plans, wt_plans):
            for s, (idx, _) in src.items():
                if idx is not None:
                    known[s] = max(known.get(s, 0), idx)
                else:
                    known.setdefault(s, 0)
        next_index = max(max(known.values(), default=0), len(known)) + 1

        state_prefix = feature + "__" + (track + "__" if track else "")
        wave_slugs = [c["slug"] for c in chunks if placed.get(c["slug"]) == a.wave]
        out_chunks = []
        for c in chunks:
            s = c["slug"]
            if s not in wave_slugs:
                continue
            author = load_json(os.path.join(a.state_home, "author-state", state_prefix + s + ".json")) or {}
            review = load_json(os.path.join(a.state_home, "review-state", state_prefix + s + ".json")) or {}
            wt_dir = os.path.join(main_root, ".worktrees", s + "-plan")
            wt_path = wt_plans.get(s, (None, None))[1]
            main_path = main_plans.get(s, (None, None))[1]
            status_src = wt_path or main_path
            existing_idx = known.get(s) or None
            if existing_idx is None and not (wt_path or main_path or s in om_plans):
                existing_idx = next_index
                next_index += 1
            outside, unresolved = cross_deps(main_root, plan.cross_refs.get(s, []))
            dep_status = []
            for dep in c["deps"] + outside:
                st = "unknown"
                pr = pr_for(prs, dep)
                if pr and pr["state"] == "MERGED":
                    st = "merged"
                elif pr and pr["state"] == "OPEN":
                    st = "open"
                elif not a.no_gh and commit_mentions(main_root, dep):
                    st = "merged"
                dep_status.append({"slug": dep, "in_index": dep in slugs,
                                   "in_wave": dep in wave_slugs, "state": st})
            entry = {
                "slug": s,
                "state_slug": state_prefix + s,
                "creation_index": existing_idx,
                "deps": c["deps"],
                "deps_prose": plan.deps_prose.get(s),
                "deps_unresolved": unresolved,
                "dep_status": dep_status,
                "plan": {
                    "main_path": main_path,
                    "origin_main_path": om_plans.get(s, (None, None))[1],
                    "worktree_path": wt_path,
                    "worktree_dir": wt_dir if os.path.isdir(wt_dir) else None,
                    "status": frontmatter_status(status_src) if status_src else None,
                    "authoring_mode": author.get("authoring_mode"),
                    "author_verdict": author.get("verdict"),
                    "review_last_verdict": review.get("last_verdict"),
                    "review_round": review.get("round_number"),
                },
                "plan_pr": pr_for(prs, s + "-plan"),
                "impl_pr": pr_for(prs, s),
                "impl_worktree": os.path.isdir(os.path.join(main_root, ".worktrees", s)),
            }
            action, reason = decide(a.mode, entry, wave_slugs)
            entry["action"], entry["reason"] = action, reason
            if a.mode == "merge":
                entry["merge_pr"] = merge_pr_of(entry) if action == "run" else None
            out_chunks.append(entry)

        # A problem blocks this wave only when it names one of the wave's chunks.
        def names_wave_chunk(p):
            return any(re.search(r"(?<![a-z0-9-])" + re.escape(s) + r"(?![a-z0-9-])", p) for s in wave_slugs)

        blocking = [p for p in problems if names_wave_chunk(p)]
        notes = [p for p in problems if not names_wave_chunk(p)]
        print(json.dumps({
            "kind": "feature", "feature": feature, "track": track,
            "plan_root": rel_root, "engineering_plan": os.path.join(rel_root, "engineering-plan.md"),
            "main_root": main_root,
            "wave": a.wave, "waves": labels, "mode": a.mode,
            "chunks": out_chunks, "problems": blocking, "other_problems": notes,
        }, indent=2))
        return 0
    except Fail as e:
        print(json.dumps({"error": str(e)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
