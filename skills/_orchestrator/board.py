#!/usr/bin/env python3
"""The orchestrator session's board: everything it must know after its context is cleared.

  board.py show              print the board as text, the form the startup hook loads
  board.py patch '<json>'    merge the JSON into the board (null deletes a key), then validate
  board.py log '<text>'      append one line to the log
  board.py hook              SessionStart hook: print the board in the orchestrator session only
  board.py resume            make this session the orchestrator, then print the board

The board is JSON at ~/.claude/cache/orchestrator/board.json (ORCH_BOARD overrides it):
  orchestrator  {name, pid, proc_start, session_id, transcripts}
  rules         [text]                         the director's standing rules for this session
  next          [text]                         what to do next, in order
  decisions     {id: {question, pick, options, source, state, notes, where, asked_at}}
                state: waiting (on the director) | talking (being discussed) | settled (not applied yet)
                options: a list of short texts. The dashboard makes each one a button
                pr: the PR it is about, when it is about one
                answer, answered_at, heard: set by the dashboard when the director presses one, which also settles it
                where: the session to answer in, when it is not this one. asked_at is stamped when left out
  work          {id: {title, owner, stage, pr, branch, note, line, at, hold}}
                line: a name in lines. at: its station on the dashboard, for work with no reviewed PR
                (queued | building | in review | approved | merged). hold: a few words on what it waits for
  lines         {name: [text]}                 the dashboard's feature lines, and the words in a PR title
                                               that put the PR on that line
  log           [{at, text}]                   newest last
"""
import datetime
import fcntl
import glob
import json
import os
import subprocess
import sys
import tempfile

import lane

BOARD = os.path.expanduser(os.environ.get("ORCH_BOARD", "~/.claude/cache/orchestrator/board.json"))
SESSIONS = os.path.expanduser(os.environ.get("ORCH_SESSIONS", "~/.claude/sessions"))
# Claude Code replaces a hook's output with a short preview above 10,000 characters.
SHOW_LIMIT = 9500
LOG_KEEP = 200
STATES = ("waiting", "talking", "settled")
STATIONS = ("queued", "building", "in review", "approved", "merged")
MAPS = {"decisions": ("question", "state"), "work": ("title", "owner", "stage")}
LISTS = ("rules", "next", "log")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load(path=None):
    try:
        with open(path or BOARD, encoding="utf8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def merge(target, patch):
    """JSON merge patch (RFC 7386): objects merge, null deletes, anything else replaces."""
    if not isinstance(patch, dict):
        return patch
    out = dict(target) if isinstance(target, dict) else {}
    for k, v in patch.items():
        if v is None:
            out.pop(k, None)
        else:
            out[k] = merge(out.get(k), v)
    return out


def problems(b):
    found = [f"unknown key {k!r}" for k in b if k not in (*MAPS, *LISTS, "lines", "orchestrator", "updated_at")]
    for key in LISTS:
        if not isinstance(b.get(key, []), list):
            found.append(f"{key} must be a list")
    for key, required in MAPS.items():
        entries = b.get(key, {})
        if not isinstance(entries, dict):
            found.append(f"{key} must be an object")
            continue
        for i, e in entries.items():
            if not isinstance(e, dict):
                found.append(f"{key}.{i} must be an object")
                continue
            found += [f"{key}.{i} has no {f}" for f in required if not e.get(f)]
            if key == "decisions" and e.get("state") not in STATES:
                found.append(f"decisions.{i}.state must be one of {', '.join(STATES)}")
            if key == "decisions" and e.get("asked_at") and not is_time(e["asked_at"]):
                found.append(f"decisions.{i}.asked_at must be a time with its zone, like {now()}")
            if key == "work" and e.get("at") and e["at"] not in STATIONS:
                found.append(f"work.{i}.at must be one of {', '.join(STATIONS)}")
            if key == "work" and e.get("line") and e["line"] not in (b.get("lines") or {}):
                found.append(f"work.{i}.line is not in lines: {e['line']}")
    lines = b.get("lines", {})
    if not isinstance(lines, dict) or not all(
            isinstance(v, list) and all(isinstance(t, str) and t for t in v) for v in lines.values()):
        found.append("lines must be an object of name to a list of words")
    return found


def is_time(text):
    try:
        return datetime.datetime.fromisoformat(text).tzinfo is not None
    except (TypeError, ValueError):
        return False


def stamped(b):
    """Every decision carries the time it was first asked, so the page can say how long it has waited."""
    decisions = b.get("decisions")
    if not isinstance(decisions, dict):
        return b
    return {**b, "decisions": {i: {**d, "asked_at": now()} if isinstance(d, dict) and not d.get("asked_at") else d
                               for i, d in decisions.items()}}


def update(change, path=None, touch=True):
    """Apply change(board) under a lock and replace the file whole, so a reader never sees half."""
    path = path or BOARD
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        b = change(load(path))
        found = problems(b)
        if found:
            raise SystemExit("board not changed: " + "; ".join(found))
        b["log"] = b.get("log", [])[-LOG_KEEP:]
        if touch:
            b["updated_at"] = now()
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
        with os.fdopen(fd, "w", encoding="utf8") as f:
            json.dump(b, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    return b


def show(b, limit=SHOW_LIMIT):
    """The board as text. When it is too long the log is cut first, and a cut is always stated."""
    o = b.get("orchestrator", {})
    lines = [f"# Orchestrator board (updated {b.get('updated_at', 'never')})",
             "You are the orchestrator session. Procedure: ~/.claude/skills/_parallel-common/wave.md "
             "§ Orchestrator session. This board replaces your lost context: continue from it, and check "
             "live state (gh, worktrees, ListAgents) before acting on anything it says."]
    if o.get("transcripts"):
        lines.append(f"Earlier transcript, for details: {o['transcripts'][-1]}")
    lines += ["", "## Standing rules from the director"] + [f"- {r}" for r in b.get("rules", [])]
    lines += ["", "## Decisions"]
    for i, d in b.get("decisions", {}).items():
        lines.append(f"- [{d['state']}] {i}: {d['question']}")
        for k in ("source", "where", "options", "pick", "answer", "notes"):
            if d.get(k):
                lines.append(f"  {k}: {d[k]}")
    lines += ["", "## Lanes (separate processes, see lane.py. They outlive a clear)"]
    lines += [f"- {lane.line(l)}" for l in lane.every() if l["state"] == "running" or not l.get("told")] or ["- none running"]
    lines += ["", "## Work"]
    for i, w in b.get("work", {}).items():
        bits = [f"- {i}" + (f" (PR {w['pr']})" if w.get("pr") else ""), w["title"],
                f"owner: {w['owner']}", w["stage"]] + [f"{k}: {w[k]}" for k in ("line", "at", "hold") if w.get(k)]
        lines.append(" | ".join(bits) + (f" | {w['note']}" if w.get("note") else ""))
    if b.get("lines"):
        lines += ["", "Dashboard lines: " + ", ".join(b["lines"])]
    lines += ["", "## Next"] + [f"{n}. {t}" for n, t in enumerate(b.get("next", []), 1)]
    head = "\n".join(lines)
    if len(head) > limit:
        note = f"\n\nCUT: the board is longer than a hook may print. Read {BOARD} in full before acting."
        return head[:limit - len(note)] + note
    log = [f"- {e['at']} {e['text']}" for e in b.get("log", [])]
    title, kept, room = "\n\n## Log, newest first", [], limit - len(head) - 120
    for e in reversed(log):
        if room - len(title) - len(e) - 1 < 0:
            break
        room -= len(e) + 1
        kept.append(e)
    if not kept:
        return head
    cut = f"\n({len(log) - len(kept)} older lines are in {BOARD})" if len(kept) < len(log) else ""
    return head + title + "\n" + "\n".join(kept) + cut


def ancestors(pid):
    seen = []
    while pid > 1 and pid not in seen:
        seen.append(pid)
        out = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        pid = int(out) if out.isdigit() else 0
    return seen


def own_session(pids):
    """The session record of the nearest ancestor Claude process, or {}."""
    for pid in pids:
        try:
            with open(os.path.join(SESSIONS, f"{pid}.json"), encoding="utf8") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return {}


def is_orchestrator(o, session, hook_input):
    """The same process as before (a clear keeps it), or a session carrying the board's name."""
    if not o.get("name"):
        return False
    same_process = session.get("pid") and (session["pid"], session.get("procStart")) == (o.get("pid"), o.get("proc_start"))
    return bool(same_process) or o["name"] in (session.get("name"), hook_input.get("session_title"))


def hook(stdin):
    try:
        data = json.loads(stdin or "{}")
    except ValueError:
        data = {}
    b = load()
    session = own_session(ancestors(os.getppid()))
    if not is_orchestrator(b.get("orchestrator", {}), session, data):
        return ""
    # The hook's own write must not make an old board look fresh.
    return show(update(claimed_by(session, data.get("session_id"), data.get("transcript_path")), touch=False))


def resume():
    session = own_session(ancestors(os.getppid()))
    if not session.get("pid"):
        raise SystemExit("no Claude session found above this process")
    o = load().get("orchestrator", {})
    try:
        with open(os.path.join(SESSIONS, f"{o.get('pid')}.json"), encoding="utf8") as f:
            held = json.load(f)
        os.kill(held["pid"], 0)
    except (OSError, ValueError, KeyError):
        held = {}
    if held and held["pid"] != session["pid"] and held.get("procStart") == o.get("proc_start"):
        raise SystemExit(f"another live session holds the role: {held.get('name')} (process {held['pid']})")
    sid = session.get("sessionId")
    paths = glob.glob(os.path.join(os.path.dirname(os.path.realpath(SESSIONS)) + "*", "projects", "*", f"{sid}.jsonl"))
    return show(update(claimed_by(session, sid, paths[0] if paths else None), touch=False))


def claimed_by(session, session_id, path):
    def claim(board):
        o = dict(board.get("orchestrator", {}))
        if session.get("pid"):
            o["pid"], o["proc_start"] = session["pid"], session.get("procStart")
        if session_id and path and session_id != o.get("session_id"):
            if o.get("transcript"):
                o["transcripts"] = [*o.get("transcripts", []), o["transcript"]][-10:]
            o["session_id"], o["transcript"] = session_id, path
        return {**board, "orchestrator": o}

    return claim


def main(argv):
    cmd, rest = (argv[0] if argv else "show"), argv[1:]
    if cmd == "show":
        print(show(load()))
    elif cmd == "patch" and len(rest) == 1:
        patch = json.loads(rest[0])
        update(lambda b: stamped(merge(b, patch)))
        print("ok")
    elif cmd == "log" and len(rest) == 1:
        update(lambda b: {**b, "log": [*b.get("log", []), {"at": now(), "text": rest[0]}]})
        print("ok")
    elif cmd == "hook":
        text = hook(sys.stdin.read())
        if text:
            print(text)
    elif cmd == "resume":
        print(resume())
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
