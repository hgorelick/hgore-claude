#!/usr/bin/env python3
"""The director's live view of the board, the Claude sessions on this Mac, and the open PRs.

  dashboard.py [--repo <main checkout>] [--port 4747]
  dashboard.py --check-plan [--repo <main checkout>]   print where the launch plan and GitHub disagree, then exit

Served on this machine only. The page can do one thing besides show: record the director's pick on a board decision that
offers options. lane.py wait passes the pick to the orchestrator. A Mac notification says when something new needs the director.

The launch plan comes from docs/v1-launch-dag.html. The page refreshes itself. PR data comes from gh and pr_ready.py on a
background thread, so a slow GitHub never blocks the page.
"""
import argparse
import datetime
import glob
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time

import board
import lane
import progress
from progress import stamp

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "merge-and-cleanup"))
import pr_ready  # noqa: E402

PR_READY = os.path.join(HERE, "..", "merge-and-cleanup", "pr_ready.py")
REVIEW_STATE = os.path.expanduser("~/.claude/cache/review-state")
PR_FIELDS = "createdAt,number,title,headRefName,url,isDraft,mergeable,statusCheckRollup,updatedAt,headRefOid,files"
PR_EVERY = 60
NOTIFY_EVERY = 15  # seconds between checks for something new that needs the director
BODY_LIMIT = 10_000
MILESTONE = os.environ.get("ORCH_MILESTONE", "v1 Launch")
OTHER = "Fixes and tooling"
JUST_MERGED = 30  # minutes a merged PR stays on the map
QUIET = 15  # minutes with no sign of life before a lane is called quiet
SKIPPED = {"SKIPPED", "NEUTRAL"}
BAD = {"FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED", "ERROR"}


def run(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=180)
    if p.returncode != 0:
        raise RuntimeError((p.stderr.strip() or f"{cmd[0]} failed").splitlines()[-1][:200])
    return p.stdout


def ci(rollup):
    """failed | running | green | none, from GitHub's check list for the head commit."""
    if not rollup:
        return "none"
    states = [(c.get("status"), c.get("conclusion") or c.get("state")) for c in rollup]
    if any(done in BAD for _, done in states):
        return "failed"
    if any((status and status != "COMPLETED") or done in ("PENDING", "EXPECTED") for status, done in states):
        return "running"
    return "green"


def jobs(rollup):
    """How far CI has got on the head commit. A skipped job never runs, so it is not counted."""
    ran = [c for c in rollup or [] if (c.get("conclusion") or c.get("state")) not in SKIPPED]
    result = {id(c): c.get("conclusion") or c.get("state") for c in ran}
    over = [c for c in ran if c.get("status") == "COMPLETED" or (not c.get("status") and result[id(c)] not in ("PENDING", "EXPECTED"))]
    def state(c):
        if any(c is x for x in over):
            return "failed" if result[id(c)] in BAD else "passed"
        return "running" if c.get("status") == "IN_PROGRESS" else "queued"

    each = [{"name": c.get("name") or c.get("context") or "a check", "state": state(c), "url": c.get("detailsUrl") or c.get("targetUrl")} for c in ran]
    return {"done": len(over), "total": len(ran), "failed": sorted({j["name"] for j in each if j["state"] == "failed"}),
            "each": sorted(each, key=lambda j: (("failed", "running", "queued", "passed").index(j["state"]), j["name"]))}


def rounds(v):
    """Every review verdict on a PR, oldest first, with the commits pushed since the one before it, or since the PR opened."""
    out, before, n = [], v.get("createdAt") or "", 0
    # The verdict states its own round. Counting them would drift, since a round can end without posting one.
    stated = {i.get("submittedAt") or i.get("createdAt"): m.group(1) for i in v.get("reviews", []) + v.get("comments", [])
              for m in [re.search(r"^\*\*Invocation:\*\*\s*(\d+)", i.get("body") or "", re.M)] if m}
    for x in pr_ready.verdicts(v):
        n = int(stated.get(x["at"], n + 1))
        new = [c["messageHeadline"] for c in v.get("commits", []) if before < (c.get("authoredDate") or "") <= x["at"]]
        out.append({"round": n, "verdict": x["word"], "at": stamp(x["at"]), "commits": new if before else []})
        before = x["at"]
    return out


def review(number, name):
    """Round, verdict and open blockers from the PR's review state file."""
    try:
        with open(os.path.join(REVIEW_STATE, f"{name.replace('/', '__')}__pr-{number}.json"), encoding="utf8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        return None
    blockers = s.get("prior_blockers") or []
    return {"round": s.get("round_number") or s.get("invocation_number"), "verdict": s.get("last_verdict"),
            "blockers": len(blockers), "summaries": [str(b.get("summary") or "")[:400] for b in blockers if isinstance(b, dict)],
            "head": s.get("last_head_sha"), "at": stamp(s.get("last_review_at"))}


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def sessions(repo):
    """Interactive Claude sessions working in the repo or one of its worktrees. A lane's own session shows as its lane."""
    found = []
    for path in glob.glob(os.path.join(board.SESSIONS, "*.json")):
        try:
            with open(path, encoding="utf8") as f:
                s = json.load(f)
            inside = (s.get("cwd", "") + os.sep).startswith(repo.rstrip(os.sep) + os.sep)
            if s.get("kind") == "interactive" and inside and not (s.get("name") or "").startswith("lane ") and alive(s["pid"]):
                found.append({"name": s.get("name") or "unnamed", "status": s.get("status"), "since": s.get("statusUpdatedAt"), "id": s.get("sessionId")})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(found, key=lambda s: s["name"])


class PRs(threading.Thread):
    def __init__(self, repo):
        super().__init__(daemon=True)
        self.repo, self.ready = repo, {}
        self.data = {"prs": [], "merged": [], "issues": {}, "at": None, "error": None}

    def refresh(self):
        name = json.loads(run(["gh", "repo", "view", "--json", "nameWithOwner"], self.repo))["nameWithOwner"]
        prs = json.loads(run(["gh", "pr", "list", "--state", "open", "--limit", "100", "--json", PR_FIELDS], self.repo))
        midnight = datetime.datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        merged = json.loads(run(["gh", "pr", "list", "--state", "merged", "--limit", "100", "--search",
                                 f"merged:>={midnight.isoformat()}", "--json", "number,title,headRefName,url,mergedAt,files"], self.repo))
        issues = json.loads(run(["gh", "issue", "list", "--milestone", MILESTONE, "--state", "all", "--limit", "500",
                                 "--json", "number,state,title"], self.repo))
        out, keys = [], {}
        for p in sorted(prs, key=lambda p: p["number"]):
            state = ci(p["statusCheckRollup"])
            key = keys[p["number"]] = (p["headRefOid"], p["updatedAt"], p["mergeable"], state)
            # pr_ready.py costs several GitHub calls, so it reruns only when the PR moved.
            if self.ready.get(p["number"], (None,))[0] != key:
                line = run(["python3", PR_READY, str(p["number"])], self.repo).strip()
                past = rounds(json.loads(run(["gh", "pr", "view", str(p["number"]), "--json", "reviews,comments,commits,createdAt"], self.repo)))
                self.ready[p["number"]] = (key, json.loads(line), past)
            _, r, past = self.ready[p["number"]]
            out.append({"number": p["number"], "title": p["title"], "branch": p["headRefName"], "url": p["url"], "head": p["headRefOid"],
                        "draft": p["isDraft"], "conflict": "CONFLICTING" == p["mergeable"] or r["status"] == "conflict", "ci": state,
                        "status": r["status"], "at_bar": r["at_bar"], "streak": r["streak"], "kind": r["kind"],
                        "reviewed_head": r.get("reviewed_head"), "reason": r.get("reason"), "files": paths(p),
                        "opened": stamp(p["createdAt"]), "review": review(p["number"], name), "jobs": jobs(p["statusCheckRollup"]), "rounds": past})
        self.ready = {n: v for n, v in self.ready.items() if n in keys}
        self.data = {"prs": out, "repo": name, "at": time.time() * 1000, "error": None,
                     "issues": {i["number"]: {"open": i["state"] == "OPEN", "title": i["title"]} for i in issues},
                     "merged": [{"number": m["number"], "title": m["title"], "branch": m["headRefName"], "url": m["url"],
                                 "at": m["mergedAt"], "files": paths(m)} for m in merged]}

    def run(self):
        while True:
            try:
                self.refresh()
            except Exception as e:  # keep the last good list on screen and say why it is old
                self.data = {**self.data, "error": str(e)[:300]}
            time.sleep(PR_EVERY)


def paths(pr):
    return [f["path"] for f in pr.get("files") or []]


def line_of(title, files, lines):
    """The feature line a PR belongs on: a line's word in the title, else the one feature folder a feat PR edits."""
    for name, words in lines.items():
        if any(re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", title, re.I) for w in words):
            return name
    folders = {p.split("/")[1] for p in files if p.startswith("features/") and p.count("/") > 1}
    if title.startswith("feat") and len(folders) == 1:
        return next((name for name, words in lines.items() if folders & set(words)), OTHER)
    return OTHER


def place(pr, work, reviewing):
    """(station, label, mood) for an open PR. reviewing is the round under way, or None. mood: stop | ready | moving | waiting."""
    rounds, hold = pr["review"], work.get("hold")
    unmoved = bool(rounds and rounds["head"]) and pr["head"].startswith(rounds["head"])
    approved_here = pr["streak"] > 0 and pr["head"].startswith(pr["reviewed_head"] or "-")
    started = bool(rounds or pr["streak"])
    at = (3 if pr["at_bar"] else 2.5 if approved_here else 2 if started
          else board.STATIONS.index(work["at"]) if work.get("at") else 1 if pr["draft"] else 1.5)
    if pr["ci"] == "failed":
        return at, "CI failed", "stop"
    if reviewing:
        return at, f"in review round {reviewing}", "moving"
    if rounds and rounds["blockers"] and unmoved:
        return at, count(rounds["blockers"], "blocker"), "stop"
    if pr["status"] == "ready":
        return at, "ready to merge", "ready"
    if hold:
        return at, hold, "waiting"
    if pr["conflict"]:
        return at, "conflicts with main", "stop"
    if pr["status"] == "behind":
        return at, "needs main merged in", "waiting"
    if pr["at_bar"]:
        return at, "waiting for CI" if pr["ci"] == "running" else "approved", "waiting"
    if at == 2.5:
        return at, "one more review", "moving"
    if started:
        return at, "needs another review", "moving"
    return at, "being built" if at <= 1 else "needs its first review", "moving" if at <= 1 else "waiting"


def ahead(pr, live):
    """What a PR under review still needs before it can merge."""
    if live["pushed"]:
        return "This round pushed changes, so expect at least one more round."
    if pr["streak"] > 0 and pr["head"].startswith(pr["reviewed_head"] or "-"):
        return "If this round changes nothing, it can merge."
    return "It needs at least one more round after this one."


def watch(l, reader):
    """A running lane's round so far, or None before it has written anything."""
    n = l.get("round") or 1
    got = reader.round(os.path.join(lane.LANES, l["id"], f"round-{n}.jsonl"))
    return got and {**got, "round": n, "started": stamp(l.get("round_started_at")),
                    "steps": list(progress.STEPS) if l.get("kind") == "review" else None}


def begun(number):
    """When each review round on a PR started, for the rounds a lane ran. GitHub only knows when a round ended."""
    out = {}
    for path in glob.glob(os.path.join(lane.LANES, f"review-{number}", "round-*.jsonl")):
        try:
            out[int(os.path.basename(path)[6:-6])] = os.stat(path).st_birthtime * 1000
        except (OSError, ValueError, AttributeError):
            continue
    return out


def choices(d):
    """The options a decision offers, as a list."""
    given = d.get("options") or []
    return [str(o) for o in given] if isinstance(given, list) else [str(given)]


def version(d):
    """A mark for what the page shows of a decision, so a pick counts only for the wording the director read."""
    shown = [d.get("question"), choices(d), d.get("pick"), d.get("notes"), d.get("pr"), d.get("asked_at")]
    return hashlib.sha256(json.dumps(shown).encode()).hexdigest()


def answer(decision, choice, seen):
    """Record the director's pick on the board, or say why not. The pick must be one of the options on offer, and seen
    must be the version() of the decision as it still stands."""
    def change(b):
        d = (b.get("decisions") or {}).get(decision)
        if not d or d["state"] == "settled":
            raise ValueError("That question is already closed.")
        if seen != version(d) or choice not in choices(d):
            raise ValueError("The question changed. Read it again, then pick.")
        told = {"at": board.now(), "text": f"The director picked \"{choice}\" on the dashboard for: {d['question']}"}
        return {**b, "log": [*b.get("log", []), told], "decisions": {**b["decisions"], decision: {
            **d, "state": "settled", "answer": choice, "answered_at": told["at"], "heard": False}}}

    board.update(change)


def feed(b, data):
    """The board's log with every verdict and merge GitHub knows about, newest first. The board's own line wins."""
    log = [{"at": stamp(e["at"]), "text": e["text"]} for e in b.get("log") or []]
    told = {m.groups() for e in log for m in [re.match(r"(\d+) approved in round (\d+)", e["text"])] if m}
    for p in data["prs"]:
        for r in p.get("rounds") or []:
            if (str(p["number"]), str(r["round"])) not in told:
                word = "approved" if r["verdict"].startswith("APPROVED") else "stopped for an answer"
                pushed = f", with {count(len(r['commits']), 'commit')} pushed" if r["commits"] else ""
                log.append({"at": r["at"], "text": f"{p['number']} {word} in round {r['round']}{pushed}"})
    log += [{"at": stamp(m["at"]), "text": f"{m['number']} merged: {bare(m['title'])}"} for m in data["merged"]]
    return sorted(log, key=lambda e: e["at"] or 0, reverse=True)[:40]


def bare(title):
    """A PR title without its `feat(scope): ` prefix, which the line it sits on already says."""
    text = re.sub(r"^\w+(\([^)]*\))?!?:\s*", "", title)
    return text[:1].upper() + text[1:]


def count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def build(b, people, data, dag, now, lanes=(), live=None, starts=None):
    """Everything the page draws, worked out here so it can be tested. live is watch() for each running lane, by lane id.
    starts is begun() for each PR, by number."""
    lines, work = b.get("lines") or {}, b.get("work") or {}
    owned = {w["pr"]: (i, w) for i, w in work.items() if w.get("pr")}
    reviewing = {l["pr"]: l.get("round") or 1 for l in lanes if l["state"] == "running" and l.get("pr")}
    me = (b.get("orchestrator") or {}).get("name") or "orch"
    live = live or {}
    seen = {l["pr"]: live[l["id"]] for l in lanes if l.get("pr") and live.get(l["id"])}
    # A decision that names its PR says what the PR is stopped on, so the PR's own notice would only repeat it.
    about = [(d["pr"], d["state"]) for d in (b.get("decisions") or {}).values() if d.get("pr")]
    asked = {n for n, state in about if state != "settled"}
    answered = {n for n, _ in about} - asked
    rows, needs = [], []
    for p in data["prs"]:
        _, w = owned.get(p["number"], (None, {}))
        at, label, mood = place(p, w, reviewing.get(p["number"]))
        if mood == "stop" and label.endswith(("blocker", "blockers")) and p["number"] in answered:
            label, mood = "applying your answer", "moving"
        going = seen.get(p["number"])
        if going:
            # Half a station is one round, so a round under way moves the train up to it.
            at += 0.4 * going["step"] / len(progress.STEPS)
            going = {**going, "ahead": ahead(p, going), "quiet": going["step"] < 4 and now - going["heard"] > QUIET * 60000}
        line = w.get("line") or line_of(p["title"], p["files"], lines)
        mine = {f for f in p["files"] if not f.endswith(("/decisions.md", "/residuals.md"))}
        shared = {o["number"]: sorted(mine & set(o["files"])) for o in data["prs"] if o is not p and mine & set(o["files"])}
        rows.append({"key": f"pr{p['number']}", "pr": p["number"], "title": w.get("title") or bare(p["title"]), "full": p["title"],
                     "url": p["url"], "line": line, "at": at, "label": label, "mood": mood, "owner": w.get("owner"),
                     "note": w.get("note"), "reason": p["reason"], "ci": p["ci"], "branch": p["branch"],
                     "round": (p["review"] or {}).get("round"), "verdict": (p["review"] or {}).get("verdict"), "shared": shared,
                     "live": going, "jobs": p.get("jobs"), "opened": p.get("opened"), "streak": p["streak"],
                     "rounds": [{**r, "start": (starts or {}).get(p["number"], {}).get(r["round"])} for r in (p.get("rounds") or [])[::-1]]})
        if label.endswith(("blocker", "blockers")) and mood == "stop" and p["number"] not in asked:
            needs.append({"key": f"pr{p['number']}", "question": f"{w.get('title') or bare(p['title'])} is stopped on {label}",
                          "points": p["review"]["summaries"], "where": w.get("owner"), "since": p["review"]["at"], "pr": p["number"]})
    for i, w in work.items():
        if w.get("pr"):
            continue
        at = board.STATIONS.index(w.get("at", "queued"))
        rows.append({"key": f"work-{i}", "pr": None, "title": w["title"], "full": w["title"], "line": w.get("line") or OTHER, "at": at,
                     "label": w.get("hold") or w["stage"], "mood": "waiting" if w.get("hold") or not at else "moving",
                     "owner": w.get("owner"), "note": w.get("note"), "shared": {},
                     # A lane started for work with no PR yet carries the work's own id.
                     "live": live.get(i) and {**live[i], "quiet": now - live[i]["heard"] > QUIET * 60000}})
    cutoff = now - JUST_MERGED * 60000
    today = {}
    for m in data["merged"]:
        line = line_of(m["title"], m["files"], lines)
        today[line] = today.get(line, 0) + 1
        if stamp(m["at"]) >= cutoff:
            rows.append({"key": f"pr{m['number']}", "pr": m["number"], "title": bare(m["title"]), "full": m["title"], "url": m["url"],
                         "line": line, "at": 4, "label": "just merged", "mood": "ready", "owner": None, "shared": {}})
    for i, d in (b.get("decisions") or {}).items():
        if d["state"] != "settled":
            needs.append({"key": f"d-{i}", "question": d["question"], "decision": i, "version": version(d), "options": choices(d), "pr": d.get("pr"), "pick": d.get("pick"),
                          "points": [x for x in (d.get("notes"),) if x], "talking": d["state"] == "talking",
                          "where": d.get("where") or me, "since": stamp(d.get("asked_at"))})
    for l in lanes:
        if l["state"] in ("blocked", "failed") and not l.get("told"):
            needs.append({"key": f"l-{l['id']}", "question": f"Lane {l['id']} stopped: {l.get('reason')}", "points": (l.get("last") or {}).get("blockers") or [],
                          "where": me, "since": stamp(l.get("finished_at"))})
    for s in people:
        # The orchestrator's own questions are decisions on the board.
        if s.get("asks") and s["name"] != me:
            needs.append({"key": f"q-{s['name']}", "question": s["asks"]["question"], "points": [s["asks"]["before"]], "where": s["name"],
                          "since": s["asks"]["at"]})
        if s["status"] == "waiting":
            needs.append({"key": f"s-{s['name']}", "question": f"{s['name']} is waiting for your answer", "points": [],
                          "where": s["name"], "since": s["since"]})
    needs.sort(key=lambda n: n["since"] or now)
    names = [*lines, *([] if OTHER in lines else [OTHER])]
    held = {}
    for r in rows:
        if r["owner"]:
            held.setdefault(r["owner"], []).append(str(r["pr"]) if r["pr"] else r["title"])
    by_pr = {str(r["pr"]) if r["pr"] else r["title"]: r for r in rows}
    for s in people:
        # A session's words belong on a row only when it has one, or they may be about the other.
        if len(held.get(s["name"], [])) == 1 and s["name"] != me and s.get("words"):
            row = by_pr[held[s["name"]][0]]
            if not row.get("live"):
                row["live"] = {"words": s["words"], "steps": None, "step": 0}
    for n in needs:
        mine = [r for r in rows if r["pr"] == n.get("pr")] if n.get("pr") else [r for r in rows if r["owner"] == n["where"] != me]
        if len(mine) == 1:
            mine[0]["asks"] = True
    merges = [{"pr": m["number"], "title": bare(m["title"]), "url": m["url"], "at": stamp(m["at"]), "line": line_of(m["title"], m["files"], lines)}
              for m in data["merged"]]
    order = {"waiting": 0, "busy": 1, "shell": 1}
    return {"needs": needs, "next": b.get("next") or [], "log": feed(b, data), "board_at": b.get("updated_at"),
            "merges": sorted(merges, key=lambda m: m["at"] or 0),
            "pulse": {"lanes": sum(l["state"] == "running" for l in lanes), "open": len(data["prs"]), "merged": len(data["merged"]),
                      "ci": sum(p["ci"] == "running" for p in data["prs"])},
            "lines": [{"name": n, "merged": today.get(n, 0), "rows": sorted((r for r in rows if r["line"] == n),
                                                                           key=lambda r: (-r["at"], r["pr"] or 10**9))} for n in names],
            "sessions": sorted(({**s, "holds": held.get(s["name"], [])} for s in people), key=lambda s: (order.get(s["status"], 2), s["name"])),
            "road": road(dag, data, lines) if dag else None}


TOKEN = re.compile(r'''\s+|//[^\n]*|/\*.*?\*/|(?P<string>"(?:[^"\\\n]|\\.)*")|(?P<key>[A-Za-z_]\w*)(?=\s*:)'''
                   r'''|(?P<word>(?:true|false|null)\b|-?\d+(?:\.\d+)?(?![\w.]))|(?P<mark>[\[\]{},:])''', re.S)


def literal(text, name):
    """The array `var <name> = [...]` as data. It is only ever read, never run: anything but plain values is refused."""
    start = re.search(rf"\bvar {name} = (?=\[)", text)
    if not start:
        raise ValueError(f"no {name} array in the file")
    at, depth, out = start.end(), 0, []
    while True:
        t = TOKEN.match(text, at)
        if not t:
            raise ValueError(f"{name} holds something other than plain values at line {text.count(chr(10), 0, at) + 1}")
        at = t.end()
        if t["key"]:
            out.append(json.dumps(t["key"]))
        elif t["mark"]:
            if t["mark"] in "]}" and out[-1] == ",":
                out.pop()
            out.append(t["mark"])
            depth += (t["mark"] in "[{") - (t["mark"] in "]}")
            if not depth:
                return json.loads("".join(out))
        elif t["string"] or t["word"]:
            out.append(t["string"] or t["word"])


class Dag:
    """The launch plan's items and their order, read from the arrays in docs/v1-launch-dag.html."""
    def __init__(self, repo):
        self.path, self.seen, self.value, self.error = os.path.join(repo, "docs", "v1-launch-dag.html"), None, None, None

    def read(self):
        try:
            mtime = os.stat(self.path).st_mtime_ns
            if mtime != self.seen:
                self.seen = mtime
                with open(self.path, encoding="utf8") as f:
                    text = f.read()
                self.value, self.error = {"nodes": literal(text, "nodes"), "edges": literal(text, "edges")}, None
        except (OSError, ValueError) as e:
            self.error = f"The launch plan could not be read: {str(e)[:200]}"
        return self.value


def road(dag, data, lines):
    """What is left before launch: what can start, what each item waits for and opens up, and the longest chain."""
    nodes = {n["id"]: n for n in dag["nodes"]}
    left = {i for i, n in nodes.items() if not n.get("done")}
    edges = [e for e in dag["edges"] if e["f"] in left and e["t"] in left]
    needs = {i: [e["f"] for e in edges if e["t"] == i and not e.get("soft")] for i in left}
    after = {i: [e["f"] for e in edges if e["t"] == i and e.get("soft")] for i in left}
    opens = {i: [e["t"] for e in edges if e["f"] == i and not e.get("soft")] for i in left}
    depth = {}

    def deep(i, trail=()):
        if i in trail:
            raise ValueError(f"the launch plan has a loop at {i}")
        if i not in depth:
            depth[i] = 1 + max((deep(f, (*trail, i)) for f in needs[i]), default=-1)
        return depth[i]

    def reach(i):
        seen, stack = set(), [i]
        while stack:
            for t in opens[stack.pop()]:
                if t not in seen:
                    seen.add(t)
                    stack.append(t)
        return seen

    for i in left:
        deep(i)
    chain = longest({i: needs[i] + after[i] for i in left})
    by_issue = {}
    for p in data["prs"]:
        line = line_of(p["title"], p["files"], lines)
        tied = re.findall(r"issue(\d+)", p["branch"]) + [w[1:] for w in lines.get(line, []) if w.startswith("#")]
        for n in set(tied):
            by_issue.setdefault(n, []).append(p["number"])
    issues = data["issues"]
    stale = [f"#{n} is closed but not marked done" for n in left if n.isdigit() and issues.get(int(n), {}).get("open") is False]
    stale += [f"#{n} is done here but still open" for n in nodes if n not in left and n.isdigit() and issues.get(int(n), {}).get("open")]
    stale += [f"#{n} is in the milestone but not in the plan" for n, v in issues.items() if v["open"] and str(n) not in nodes]
    return {"total": len(nodes), "done": len(nodes) - len(left), "chain": chain,
            "finished": [{"id": i, "label": n["label"], "issue": i if i.isdigit() else None} for i, n in nodes.items() if i not in left], "stale": sorted(stale),
            "items": [{"id": i, "label": nodes[i]["label"], "issue": i if i.isdigit() else None, "note": nodes[i].get("note"),
                       "started": "◐" in nodes[i]["num"] or bool(by_issue.get(i)), "depth": depth[i], "needs": needs[i], "after": after[i],
                       "opens": opens[i], "unlocks": len(reach(i)), "prs": by_issue.get(i, []),
                       "line": next((n for n, words in lines.items() if f"#{i}" in words), None)}
                      for i in sorted(left, key=lambda i: (depth[i], -len(reach(i)), i))]}


def check_plan(repo):
    """Lines naming every place docs/v1-launch-dag.html is broken or behind GitHub."""
    dag = Dag(repo)
    plan = dag.read()
    if dag.error:
        return [dag.error]
    nodes = {n["id"]: n for n in plan["nodes"]}
    found = [f"edge {e['f']} to {e['t']} names an item that is not in the plan" for e in plan["edges"] if not {e["f"], e["t"]} <= set(nodes)]
    found += [f"edge {e['f']} to {e['t']} does not run to a later column" for e in plan["edges"]
              if {e["f"], e["t"]} <= set(nodes) and nodes[e["f"]]["wave"] >= nodes[e["t"]]["wave"]]
    issues = json.loads(run(["gh", "issue", "list", "--milestone", MILESTONE, "--state", "all", "--limit", "500", "--json", "number,state,title"], repo))
    return found + road(plan, {"prs": [], "issues": {i["number"]: {"open": i["state"] == "OPEN"} for i in issues}}, {})["stale"]


def longest(before):
    """The longest run of items that go one after another, counting the orderings that only save rework."""
    best = {}

    def to(i, trail=()):
        if i in trail:
            raise ValueError(f"the launch plan has a loop at {i}")
        if i not in best:
            best[i] = max((to(f, (*trail, i)) for f in sorted(before[i])), key=len, default=[]) + [i]
        return best[i]

    return max((to(i) for i in sorted(before)), key=len, default=[])


def snapshot(prs, dag, repo, reader):
    now = datetime.datetime.now().timestamp() * 1000
    errors, data = [], prs.data
    if data["error"]:
        errors.append(f"GitHub check failed: {data['error']}")
    try:
        b = board.load()
        found = board.problems(b)
    except ValueError as e:
        b, found = {}, [f"not valid JSON: {e}"]
    if found:
        b = {}
        errors.append("The board file is broken: " + "; ".join(found))
    plan, people, lanes = dag.read(), sessions(repo), lane.every()
    people = [{**s, **reader.session(s["id"])} for s in people]
    live = {l["id"]: watch(l, reader) for l in lanes if l["state"] == "running"}
    starts = {p["number"]: begun(p["number"]) for p in data["prs"]}
    if dag.error:
        errors.append(dag.error)
    try:
        page = build(b, people, data, plan, now, lanes, live, starts)
    except ValueError as e:
        errors.append(str(e))
        page = build(b, people, data, None, now, lanes, live, starts)
    return {"now": now, "github_at": data["at"], "repo": data.get("repo"), "errors": errors, **page}


def notifier():
    """The small app that sends notifications under our own icon, built when it is missing or behind its sources."""
    source, app = os.path.join(HERE, "notifier"), os.path.expanduser("~/.claude/cache/orchestrator/Orchestrator.app")
    binary = os.path.join(app, "Contents", "MacOS", "Orchestrator")
    if not os.path.exists(binary) or os.path.getmtime(binary) < max(os.path.getmtime(f) for f in glob.glob(os.path.join(source, "*"))):
        subprocess.run([os.path.join(source, "build.sh"), app], capture_output=True, text=True, check=True, timeout=180)
    return binary


def notify(title, text):
    """A Mac notification. The words go in as arguments, so nothing in them can run. Apple's script runner sends it, under its
    own icon, when our app can't."""
    try:
        sent = subprocess.run([notifier(), title, text], capture_output=True, text=True, timeout=20)
        if sent.returncode == 0:
            return
        why = sent.stderr.strip() or f"exit {sent.returncode}"
    except (OSError, subprocess.SubprocessError) as e:
        why = f"{type(e).__name__}: {getattr(e, 'stderr', None) or e}"
    print(f"notifications: our own app could not send, {why[:300]}", file=sys.stderr, flush=True)
    subprocess.run(["osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run",
                    title, text], capture_output=True, timeout=20)


class Bell:
    """Picks out what newly needs the director. A need must last two looks, since a session often moves on by itself,
    and whatever was already waiting at the first look is old news."""
    def __init__(self):
        self.told, self.before = None, set()

    def ring(self, needs):
        now = {(n["key"], n["question"]): n for n in needs}
        if self.told is None:
            self.told = set(now)
        new = [n for k, n in now.items() if k in self.before and k not in self.told]
        self.told = (self.told & set(now)) | {(n["key"], n["question"]) for n in new}
        self.before = set(now)
        return new


def listen(look):
    """Watch look() for something new that needs the director, and say so."""
    bell = Bell()
    while True:
        try:
            for n in bell.ring(look()["needs"]):
                notify(f"You're needed, in {n['where']}" if n.get("where") else "You're needed", n["question"][:200])
        except Exception as e:  # a bad read must not end the notifications
            print(f"notifications: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr, flush=True)
        time.sleep(NOTIFY_EVERY)


def handler(prs, dag, repo, port, reader=None):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    reader = reader or progress.Reader()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            # A web page elsewhere could point its own domain here, so only local names are answered.
            if self.headers.get("Host") not in hosts:
                return self.reply(403, "text/plain", b"forbidden")
            if self.path == "/":
                with open(os.path.join(HERE, "dashboard.html"), "rb") as f:
                    return self.reply(200, "text/html; charset=utf-8", f.read())
            if self.path == "/data.json":
                return self.reply(200, "application/json", json.dumps(snapshot(prs, dag, repo, reader)).encode())
            self.reply(404, "text/plain", b"not found")

        def do_POST(self):
            # Only this page may post: another site's page can't send JSON here without its own Origin showing.
            origin = (self.headers.get("Origin") or "").removeprefix("http://")
            if self.headers.get("Host") not in hosts or origin not in hosts or self.headers.get("Content-Type") != "application/json":
                return self.reply(403, "text/plain", b"forbidden")
            if self.path != "/answer":
                return self.reply(404, "text/plain", b"not found")
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= BODY_LIMIT:
                    raise ValueError("The answer was empty or too long.")
                sent = json.loads(self.rfile.read(size))
                answer(str(sent["decision"]), str(sent["choice"]), sent["version"])
            except (ValueError, KeyError, TypeError, SystemExit) as e:
                return self.reply(409, "application/json", json.dumps({"error": str(e)}).encode())
            self.reply(200, "application/json", b"{}")

        def reply(self, code, kind, body):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            # Another site must not show this page in a frame and steer a click onto an answer.
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--port", type=int, default=4747)
    ap.add_argument("--check-plan", action="store_true")
    a = ap.parse_args()
    if a.check_plan:
        print("\n".join(check_plan(a.repo)) or "The launch plan matches GitHub.")
        return
    prs = PRs(a.repo)
    dag, reader = Dag(a.repo), progress.Reader()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), handler(prs, dag, a.repo, a.port, reader))
    prs.start()
    threading.Thread(target=listen, args=(lambda: snapshot(prs, dag, a.repo, reader),), daemon=True).start()
    print(f"http://localhost:{a.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
