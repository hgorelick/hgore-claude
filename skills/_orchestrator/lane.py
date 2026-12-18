#!/usr/bin/env python3
"""Run each lane as its own `claude -p` process, so the orchestrator session can be cleared at any time.

  lane.py review <pr> ... [--note TEXT] [--rounds-done N]   review rounds on each PR until it reaches the merge bar
  lane.py run <id> --skill NAME --worktree DIR --prompt-file FILE [--model NAME]   one lane from a ready prompt, one round
  lane.py wait                 block until a lane finishes, or the director answers on the dashboard, then print it once
  lane.py list                 every lane, one line each
  lane.py show <id>            a lane's state and its last report in full
  lane.py stop <id>            stop a running lane
  lane.py clear <id>           forget a finished lane

A lane lives in ~/.claude/cache/orchestrator/lanes/<id>/ (ORCH_LANES overrides the parent): lane.json, the prompt, and per
round the event stream and the final report. A detached driver process owns it. The driver belongs to no session, so a
clear, a crash or a closed terminal leaves it running.

A review lane starts a fresh process per round and stops on its own when:
  bar      pr_ready.py says the PR is at the merge bar
  blocked  the verdict needs the director, or the round limit is reached
  failed   no report, an error, or approvals that never reach the bar

The prompt is built from the templates in _parallel-common/wave.md and parallel-review-pr/SKILL.md, so they stay the one
copy of the lane rules.
"""
import argparse
import datetime
import fcntl
import glob
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.dirname(HERE)
LANES = os.path.expanduser(os.environ.get("ORCH_LANES", "~/.claude/cache/orchestrator/lanes"))
PR_READY = os.path.join(SKILLS, "merge-and-cleanup", "pr_ready.py")
MAX_ROUNDS = 10
QUIET_LIMIT = 90 * 60  # seconds with no event before a round is asked for its report, then given up on
OVER = ("bar", "done", "blocked", "failed", "stopped")
FIELDS = ("LANE", "VERDICT", "ROUND", "PR", "STATE", "HEAD", "PUSHED", "NOTES")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def folder(lane_id):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", lane_id):
        raise SystemExit(f"bad lane id: {lane_id!r}")
    return os.path.join(LANES, lane_id)


def load(lane_id):
    try:
        with open(os.path.join(folder(lane_id), "lane.json"), encoding="utf8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise SystemExit(f"no lane called {lane_id}")


def save(lane_id, **changes):
    """Merge changes into lane.json under a lock, replacing the file whole."""
    d = folder(lane_id)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = os.path.join(d, "lane.json")
        try:
            with open(path, encoding="utf8") as f:
                lane = json.load(f)
        except FileNotFoundError:
            lane = {}
        lane.update(changes)
        fd, tmp = tempfile.mkstemp(dir=d)
        with os.fdopen(fd, "w", encoding="utf8") as f:
            json.dump(lane, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    return lane


def started(pid):
    """A process's start time, which tells it apart from a later process with the same id."""
    out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return out or None


def every():
    """All lanes, oldest first. A lane whose driver is gone without saying so is failed, not running."""
    found = []
    for path in glob.glob(os.path.join(LANES, "*", "lane.json")):
        try:
            with open(path, encoding="utf8") as f:
                lane = json.load(f)
        except (OSError, ValueError):
            continue
        if lane.get("state") == "running" and lane.get("pid") and started(lane["pid"]) != lane.get("proc_start"):
            lane = load(lane["id"])  # it may have finished between the two reads
            if lane["state"] == "running":
                lane = save(lane["id"], state="failed", reason="its process is gone and left no result", finished_at=now())
        found.append(lane)
    return sorted(found, key=lambda l: l.get("started_at") or "")


def report(text):
    """The return block at the end of a lane's final message, or None. The last block wins."""
    at = [m.start() for m in re.finditer(r"^LANE: ", text or "", re.M)]
    if not at:
        return None
    block = text[at[-1]:]
    got = {}
    for key in FIELDS:
        m = re.search(rf"^{key}:[ \t]*(.*)$", block, re.M)
        got[key.lower()] = m.group(1).strip() if m else ""
    m = re.search(r"^BLOCKERS:[ \t]*\n((?:[ \t]*- .*\n?)*)", block, re.M)
    got["blockers"] = [l.strip()[2:] for l in m.group(1).splitlines()] if m else []
    return got if got["verdict"] else None


def after_round(got, at_bar, rounds, limit, idle_approvals):
    """(state, reason) once a review round has reported. State 'running' means start the next round."""
    if not got["verdict"].startswith("APPROVED"):
        blocked = got["verdict"].startswith("NEEDS USER INPUT")
        return ("blocked", f"{len(got['blockers'])} blocker(s) need the director") if blocked else ("failed", f"verdict was {got['verdict']}")
    if at_bar:
        return "bar", "two clean approvals, at the merge bar"
    if rounds >= limit:
        return "blocked", f"{limit} rounds without reaching the merge bar"
    if idle_approvals >= 2:
        return "failed", "approved twice with nothing pushed, but pr_ready.py still says it is not at the bar"
    return "running", None


def fence(path, after):
    """The first fenced block after a line of a skill file, with its own indent removed."""
    with open(path, encoding="utf8") as f:
        text = f.read()
    at = text.find(after)
    m = re.compile(r"^([ \t]*)```[^\n]*\n(.*?)^\1```", re.M | re.S).search(text, at) if at >= 0 else None
    if not m:
        raise SystemExit(f"no template after {after!r} in {path}")
    pad = m.group(1)
    return "".join(l[len(pad):] if l.startswith(pad) else l for l in m.group(2).splitlines(True)).rstrip("\n")


def review_prompt(lane, siblings, notes):
    extras = fence(os.path.join(SKILLS, "parallel-review-pr", "SKILL.md"), "`{lane_extras}`")
    if notes:
        extras += "\n" + "\n".join("- " + n for n in notes)
    values = {"parallel_skill": "/parallel-review-pr", "feature_ref": "PRs", "wave": str(lane["pr"]), "slug": lane["slug"],
              "wrapped_skill": "review-pr-v2", "wrapped_args": "(no arguments: it finds the PR from the current branch)",
              "main_root": lane["main_root"], "siblings": siblings or "- none", "lane_extras": extras}
    text = fence(os.path.join(SKILLS, "_parallel-common", "wave.md"), "### Lane prompt")
    for key, value in values.items():
        text = text.replace("{" + key + "}", value)
    text = text.replace("{worktree}", lane["worktree"])
    left = re.findall(r"\{[a-z_]+\}", text)
    if left:
        raise SystemExit(f"the lane template has fields this script does not fill: {', '.join(sorted(set(left)))}")
    return text


def siblings(lane):
    return "\n".join(f"- {l['slug']}: {l['worktree']}" for l in every() if l["state"] == "running" and l["id"] != lane["id"])


def settings(main_root):
    """What this checkout's own sessions run with. A worktree has no settings.local.json, so a lane gets main's copy."""
    out = {}
    try:
        with open(os.path.join(main_root, ".claude", "settings.local.json"), encoding="utf8") as f:
            out = json.load(f)
    except FileNotFoundError:
        pass
    out["autoMemoryDirectory"] = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", main_root) + "/memory")
    return out


def child_env():
    """This session's identity stays out of the lane, and so does any API key, so a lane uses the signed-in plan."""
    env = {k: v for k, v in os.environ.items()
           if k == "CLAUDE_CONFIG_DIR" or not k.startswith(("CLAUDE", "ANTHROPIC_"))}
    # One round may wait on CI for longer than the default cap on background work.
    return {**env, "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "0"}


def ask(proc, text):
    proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
    proc.stdin.flush()


def one_round(lane, n, prompt, quiet=QUIET_LIMIT, command=("claude",)):
    """Run one process to its report. Returns (report or None, final text, error or None).

    Input stays open, so the process is still there when a lane ends a turn to wait on its own background work."""
    d = folder(lane["id"])
    with open(os.path.join(d, "settings.json"), "w", encoding="utf8") as f:
        json.dump(settings(lane["main_root"]), f)
    args = [*command, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--permission-mode", "auto", "--permission-prompts", "none", "--settings", os.path.join(d, "settings.json"), "--name", f"lane {lane['id']} round {n}"]
    if lane.get("effort"):
        args += ["--effort", lane["effort"]]
    if lane.get("model"):
        args += ["--model", lane["model"]]
    with open(os.path.join(d, f"round-{n}.jsonl"), "w", encoding="utf8") as log, \
            open(os.path.join(d, f"round-{n}.err"), "w", encoding="utf8") as err:
        proc = subprocess.Popen(args, cwd=lane["worktree"], env=child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=err, text=True, encoding="utf8", start_new_session=True)
        save(lane["id"], child=proc.pid)
        last, nudged, gave_up = [time.time()], [False], [False]

        def watch():
            while proc.poll() is None:
                time.sleep(min(30, quiet / 4))
                if time.time() - last[0] < quiet:
                    continue
                last[0] = time.time()
                if nudged[0]:
                    gave_up[0] = True
                    kill(proc.pid)
                    return
                nudged[0] = True
                try:
                    ask(proc, "Nothing has happened for a long time. Check your background work, then finish and end with the LANE block.")
                except (OSError, ValueError):
                    return

        threading.Thread(target=watch, daemon=True).start()
        got, text, error = None, "", None
        try:
            ask(proc, prompt)
            for line in proc.stdout:
                last[0] = time.time()
                log.write(line)
                log.flush()
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("subtype") == "init" and event.get("session_id"):
                    save(lane["id"], session_id=event["session_id"])
                if event.get("type") != "result":
                    continue
                text = event.get("result") or text
                if event.get("is_error"):
                    error = (event.get("result") or event.get("subtype") or "error")[:400]
                    break
                got = report(text)
                if got:
                    break
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(60)
            except subprocess.TimeoutExpired:
                kill(proc.pid)
                proc.wait()
    with open(os.path.join(d, f"round-{n}.txt"), "w", encoding="utf8") as f:
        f.write(text)
    if not got and not error:
        with open(os.path.join(d, f"round-{n}.err"), encoding="utf8") as f:
            tail = f.read().strip()[-300:]
        error = "went quiet and was stopped" if gave_up[0] else f"ended with no report (exit {proc.returncode}) {tail}".strip()
    return got, text, error


def kill(pid):
    """Stop a process this script started, with everything in its own group."""
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


def at_bar(lane):
    p = subprocess.run([sys.executable, PR_READY, str(lane["pr"])], cwd=lane["main_root"], capture_output=True, text=True, timeout=300)
    if p.returncode:
        raise RuntimeError("pr_ready.py failed: " + (p.stderr.strip().splitlines() or ["no output"])[-1][:200])
    return json.loads(p.stdout)["at_bar"]


def drive(lane_id):
    lane = save(lane_id, pid=os.getpid(), proc_start=started(os.getpid()))
    idle, notes = 0, list(lane.get("notes") or [])
    try:
        while True:
            n = lane["round"] + 1
            lane = save(lane_id, round=n, round_started_at=now())
            if lane["kind"] == "review":
                prompt = review_prompt(lane, siblings(lane), notes)
            else:
                with open(os.path.join(folder(lane_id), "prompt.md"), encoding="utf8") as f:
                    prompt = f.read()
            got, text, error = one_round(lane, n, prompt)
            if not got:
                save(lane_id, state="failed", reason=error, finished_at=now())
                return
            lane = save(lane_id, last=got)
            if lane["kind"] != "review":
                save(lane_id, state="done", reason=got["verdict"], finished_at=now())
                return
            idle = idle + 1 if got["verdict"].startswith("APPROVED") and got["pushed"].lower().startswith("no") else 0
            bar = got["verdict"].startswith("APPROVED") and at_bar(lane)
            state, reason = after_round(got, bar, n, lane["limit"], idle)
            lane = save(lane_id, state=state, reason=reason, **({} if state == "running" else {"finished_at": now()}))
            if state != "running":
                return
            notes = list(lane.get("notes") or []) + ([f"The last round left this note. Check it as you would any claim: {got['notes']}"]
                                                     if got["notes"] not in ("", "-") else [])
    except BaseException as e:
        save(lane_id, state="failed", reason=f"{type(e).__name__}: {str(e)[:300]}", finished_at=now())
        raise


def detach(lane_id):
    """Start the driver with no ties to this session: its parent is launchd, in its own process group."""
    log = open(os.path.join(folder(lane_id), "driver.log"), "a")
    if os.fork():
        os.wait()
        return
    os.setsid()
    if os.fork():
        os._exit(0)
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
    os.dup2(log.fileno(), 1)
    os.dup2(log.fileno(), 2)
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), "_drive", lane_id])


def launch(lane):
    for other in every():
        if other["state"] == "running" and (other["id"] == lane["id"] or other["worktree"] == lane["worktree"]):
            raise SystemExit(f"lane {other['id']} is already running in {other['worktree']}")
    d = folder(lane["id"])
    for old in glob.glob(os.path.join(d, "round-*")) + glob.glob(os.path.join(d, "lane.json")):
        os.remove(old)
    save(lane["id"], **lane, state="running", started_at=now(), told=False, effort=os.environ.get("CLAUDE_EFFORT"))
    detach(lane["id"])
    print(f"started {lane['id']} in {lane['worktree']}")


def checked(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"{' '.join(cmd[:3])} failed: {p.stderr.strip()[:300]}")
    return p.stdout


def main_root(where):
    return os.path.dirname(os.path.realpath(os.path.join(where, checked(["git", "-C", where, "rev-parse", "--git-common-dir"]).strip())))


def review(prs, notes, rounds_done, root):
    trees, path = {}, None
    for line in checked(["git", "-C", root, "worktree", "list", "--porcelain"]).splitlines():
        if line.startswith("worktree "):
            path = line[9:]
        elif line.startswith("branch refs/heads/"):
            trees[line[18:]] = path
    for pr in prs:
        v = json.loads(checked(["gh", "pr", "view", str(pr), "--json", "state,headRefName"], root))
        branch = v["headRefName"]
        if v["state"] != "OPEN" or branch.endswith("-plan"):
            print(f"skipped {pr}: {'a plan PR' if v['state'] == 'OPEN' else 'it is ' + v['state'].lower()}")
        elif branch not in trees:
            print(f"skipped {pr}: no worktree has {branch}. Create one with worktree.sh first")
        elif checked(["git", "-C", trees[branch], "status", "--porcelain"]):
            print(f"skipped {pr}: {trees[branch]} has uncommitted changes")
        else:
            launch({"id": f"review-{pr}", "kind": "review", "skill": "/parallel-review-pr", "pr": pr, "slug": branch, "notes": notes,
                    "worktree": trees[branch], "main_root": root, "round": rounds_done, "limit": rounds_done + MAX_ROUNDS})


def line(lane):
    when = lane.get("finished_at") or lane.get("round_started_at") or lane.get("started_at")
    return f"{lane['id']} | {lane['state']} | round {lane.get('round', 0)} | since {when}" + (f" | {lane['reason']}" if lane.get("reason") else "")


def summary(lane):
    last = lane.get("last") or {}
    out = [line(lane), f"worktree: {lane['worktree']}"]
    out += [f"{k}: {last[k]}" for k in ("verdict", "pr", "state", "head", "pushed", "notes") if last.get(k)]
    out += [f"blocker: {b}" for b in last.get("blockers") or []]
    return "\n".join(out)


def answers():
    """Print the director's dashboard picks that nobody has heard yet, and mark them heard. Returns (printed any, still asking)."""
    import board  # board.py imports this file
    decisions = board.load().get("decisions") or {}
    fresh = {i: d for i, d in decisions.items() if d.get("answer") and not d.get("heard")}
    for i, d in fresh.items():
        print(f"answered on the dashboard | {i} | {d['question']} | pick: {d['answer']}\n", flush=True)
    if fresh:
        board.update(lambda b: board.merge(b, {"decisions": {i: {"heard": True} for i in fresh if i in b.get("decisions", {})}}), touch=False)
    return bool(fresh), any(d.get("state") == "waiting" and d.get("options") for d in decisions.values())


def wait():
    """Say what finished or was answered since anyone last asked. A lane is marked told only once its line is printed."""
    while True:
        answered, asking = answers()
        lanes = every()
        fresh = [l for l in lanes if l["state"] in OVER and not l.get("told")]
        if fresh:
            for lane in fresh:
                print(summary(lane) + "\n", flush=True)
                save(lane["id"], told=True)
        if fresh or answered:
            return
        if not asking and not any(l["state"] == "running" for l in lanes):
            print("no lanes are running")
            return
        time.sleep(15)


def stop(lane_id):
    lane = load(lane_id)
    if lane["state"] != "running":
        raise SystemExit(f"{lane_id} is not running")
    if lane.get("pid") and started(lane["pid"]) == lane.get("proc_start"):
        os.kill(lane["pid"], signal.SIGKILL)  # first, so it cannot start another round
    if lane.get("child"):
        kill(lane["child"])
    save(lane_id, state="stopped", reason="stopped by the orchestrator", finished_at=now(), told=True)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("review")
    r.add_argument("prs", nargs="+", type=int)
    r.add_argument("--note", action="append", default=[])
    r.add_argument("--rounds-done", type=int, default=0)
    r.add_argument("--repo", default=os.getcwd())
    g = sub.add_parser("run")
    g.add_argument("id")
    g.add_argument("--skill", required=True)
    g.add_argument("--worktree", required=True)
    g.add_argument("--prompt-file", required=True)
    g.add_argument("--model", help="the model the hosting skill names for its lanes")
    for name in ("show", "stop", "clear", "_drive"):
        sub.add_parser(name).add_argument("id")
    sub.add_parser("wait")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    if a.cmd == "review":
        review(a.prs, a.note, a.rounds_done, main_root(a.repo))
    elif a.cmd == "run":
        tree = os.path.realpath(a.worktree)
        with open(a.prompt_file, encoding="utf8") as f:
            prompt = f.read()
        if "LANE: " not in prompt:
            raise SystemExit("the prompt must ask for the LANE block, or the result can't be read")
        os.makedirs(folder(a.id), exist_ok=True)
        with open(os.path.join(folder(a.id), "prompt.md"), "w", encoding="utf8") as f:
            f.write(prompt)
        launch({"id": a.id, "kind": "once", "skill": a.skill, "slug": a.id, "worktree": tree, "main_root": main_root(tree), "round": 0,
                "model": a.model})
    elif a.cmd == "wait":
        wait()
    elif a.cmd == "list":
        print("\n".join(map(line, every())) or "no lanes")
    elif a.cmd == "show":
        lane = load(a.id)
        print(summary(lane))
        path = os.path.join(folder(a.id), f"round-{lane.get('round')}.txt")
        if os.path.exists(path):
            with open(path, encoding="utf8") as f:
                print("\n" + f.read())
    elif a.cmd == "stop":
        stop(a.id)
        print("stopped")
    elif a.cmd == "clear":
        if load(a.id)["state"] == "running":
            raise SystemExit("it is still running")
        os.rename(os.path.join(folder(a.id), "lane.json"), os.path.join(folder(a.id), "lane.old.json"))
        print("cleared")
    elif a.cmd == "_drive":
        drive(a.id)


if __name__ == "__main__":
    main(sys.argv[1:])
