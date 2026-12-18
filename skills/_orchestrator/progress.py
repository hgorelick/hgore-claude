"""What each lane and session is doing right now, read from the files Claude Code already writes as it works.

A lane's round is an event stream (lane.py's round-N.jsonl). A session's is its transcript. Both only grow, so a
round is read once and then only its new lines are, which keeps a refresh every few seconds cheap.
"""
import datetime
import glob
import json
import os
import re
import threading

PROJECTS = os.path.expanduser(os.environ.get("ORCH_PROJECTS", "~/.claude/projects"))
# The stages of /review-pr-v2, as a person watching would name them.
STEPS = ("Reading the PR", "Reviewers at work", "Looking for more of the same", "Fixes and write-up", "Waiting for CI")
KEEP = 12  # updates kept per lane
LONGEST = 320
TAIL = 1024 * 1024


def stamp(text):
    """An ISO time as milliseconds, or None."""
    try:
        return datetime.datetime.fromisoformat(text).timestamp() * 1000
    except (TypeError, ValueError):
        return None


def tidy(text):
    """A message as one plain paragraph: no markdown, no report block, cut at a word."""
    text = re.split(r"^LANE: ", text, maxsplit=1, flags=re.M)[0]
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\*\*|`|^#+ ", "", text, flags=re.M)
    text = " ".join(text.split())
    return text if len(text) <= LONGEST else text[:LONGEST].rsplit(" ", 1)[0] + "…"


def spoken(event):
    """The plain messages in an event, leaving out anything a helper said."""
    if event.get("type") != "assistant" or event.get("parent_tool_use_id") or event.get("isSidechain"):
        return []
    blocks = (event.get("message") or {}).get("content")
    texts = [tidy(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"] if isinstance(blocks, list) else []
    return [{"at": stamp(event.get("timestamp")), "text": t} for t in texts if t]


def asks(event):
    """The question a message ends on, or None. Sessions ask in plain text, as their last line."""
    if not spoken(event):
        return None
    text = "\n".join(b.get("text") or "" for b in event["message"]["content"] if b.get("type") == "text")
    last = ([l for l in text.splitlines() if l.strip()] or [""])[-1].strip().rstrip("*_")
    return {"at": stamp(event.get("timestamp")), "question": tidy(last), "before": tidy(text)} if last.endswith("?") else None


def stage(name):
    """The step a helper belongs to, from the name /review-pr-v2 gives it."""
    return 3 if re.match(r"re-?pass", name, re.I) else 2 if re.search(r"\bsweep\b", name, re.I) else 1


class Round:
    def __init__(self):
        self.words, self.helpers, self.ended = [], {}, set()
        self.step, self.since, self.last_push, self.last_helper = 0, None, None, None

    def take(self, event):
        when = stamp(event.get("timestamp") or event.get("written_at"))
        self.words = (self.words + spoken(event))[-KEEP:]
        if event.get("type") == "assistant" and not event.get("parent_tool_use_id"):
            for b in event["message"].get("content") or []:
                if b.get("type") == "tool_use" and b.get("name") == "Agent":
                    self.helpers[b["id"]] = stage(str(b["input"].get("description") or ""))
                    self.last_helper = when
        elif event.get("subtype") == "task_notification":
            self.ended.add(event.get("tool_use_id"))
        elif event.get("subtype") == "code_change_published" and event.get("action") == "pushed":
            self.last_push = when
        step = self.now()
        if step != self.step or self.since is None:
            self.step, self.since = step, when or self.since

    def now(self):
        if self.last_push and self.last_push >= (self.last_helper or 0):
            return 4
        kinds = set(self.helpers.values())
        if 3 in kinds:
            return 3
        if 2 in kinds:
            return 2 if any(k == 2 and i not in self.ended for i, k in self.helpers.items()) else 3
        return 1 if kinds else 0

    def view(self):
        mine = [i for i, k in self.helpers.items() if k == self.step]
        return {"step": self.step, "since": self.since, "pushed": self.last_push is not None, "words": self.words[::-1],
                "helpers": {"done": sum(i in self.ended for i in mine), "total": len(mine)}}


class Reader:
    """Remembers how far into each file it has read. The server answers on several threads, so reads take a lock."""
    def __init__(self):
        self.lock, self.rounds, self.tails = threading.Lock(), {}, {}

    def round(self, path):
        with self.lock:
            try:
                with open(path, "rb") as f:
                    s = os.fstat(f.fileno())
                    inode, offset, state = self.rounds.get(path, (None, 0, None))
                    if inode != s.st_ino or s.st_size < offset:
                        offset, state = 0, Round()
                    f.seek(offset)
                    new = f.read()
            except OSError:
                self.rounds.pop(path, None)
                return None
            new = new[:new.rfind(b"\n") + 1]  # the last line may still be being written
            for line in new.splitlines():
                try:
                    state.take(json.loads(line))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue  # one odd event must not hide the rest
            self.rounds[path] = (s.st_ino, offset + len(new), state)
            return {**state.view(), "heard": s.st_mtime * 1000}

    def transcript(self, path):
        """A session's latest messages, newest first, and the last question it asked that the director has not typed
        anything after. Only the end of the file is read: a session can run for days."""
        with self.lock:
            try:
                with open(path, "rb") as f:
                    s = os.fstat(f.fileno())
                    key = (s.st_mtime_ns, s.st_size)
                    if self.tails.get(path, (None,))[0] == key:
                        return self.tails[path][1]
                    f.seek(max(0, s.st_size - TAIL))
                    lines = f.read().splitlines()[1 if s.st_size > TAIL else 0:]
            except OSError:
                return {"words": [], "asks": None}
            words, question = [], None
            for line in lines:
                try:
                    event = json.loads(line)
                    words += spoken(event)
                    typed = event.get("type") == "user" and (event.get("origin") or {}).get("kind") == "human"
                    question = None if typed else asks(event) or question
                except (ValueError, TypeError, AttributeError):
                    continue
            self.tails[path] = (key, {"words": words[::-1][:KEEP], "asks": question})
            return self.tails[path][1]

    def session(self, session_id):
        found = glob.glob(os.path.join(PROJECTS, "*", glob.escape(session_id or "none") + ".jsonl"))
        return self.transcript(max(found, key=os.path.getmtime)) if found else {"words": [], "asks": None}
