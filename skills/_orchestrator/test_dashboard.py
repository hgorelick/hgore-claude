import contextlib
import http.client
import http.server
import json
import os
import tempfile
import threading
import types
import unittest
from unittest import mock

import board
import dashboard


class Ci(unittest.TestCase):
    def test_states(self):
        ok = {"status": "COMPLETED", "conclusion": "SUCCESS"}
        self.assertEqual(dashboard.ci([]), "none")
        self.assertEqual(dashboard.ci([ok, {"status": "COMPLETED", "conclusion": "SKIPPED"}]), "green")
        self.assertEqual(dashboard.ci([ok, {"status": "IN_PROGRESS", "conclusion": ""}]), "running")
        self.assertEqual(dashboard.ci([{"state": "PENDING"}]), "running")
        self.assertEqual(dashboard.ci([{"status": "IN_PROGRESS"}, {"status": "COMPLETED", "conclusion": "FAILURE"}]), "failed")


LINES = {"Cards": ["media-card", "#134"], "Chat": ["chat"]}


def pr(number=1, **over):
    return {"number": number, "title": "fix: a", "branch": "a", "url": "u", "head": "abc123", "draft": False, "conflict": False,
            "ci": "green", "status": "blocked", "at_bar": False, "streak": 0, "kind": "impl", "reviewed_head": None, "reason": None,
            "files": [], "review": None, **over}


def verdict(head="abc123", blockers=0):
    return {"round": 1, "verdict": "x", "blockers": blockers, "summaries": ["s"] * blockers, "head": head, "at": 5}


def page(b=None, prs=(), people=(), merged=(), dag=None, issues=None, lanes=(), live=None):
    return dashboard.build(b or {}, list(people), {"prs": list(prs), "merged": list(merged), "issues": issues or {}}, dag, 10**12, lanes, live)


class Place(unittest.TestCase):
    def test_station_label_and_mood(self):
        bar = {"at_bar": True, "streak": 2, "reviewed_head": "abc"}
        for over, work, lane, want in (
                ({}, {}, None, (1.5, "needs its first review", "waiting")),
                ({}, {"at": "building"}, None, (1, "being built", "moving")),
                ({"review": verdict()}, {"at": "building"}, None, (2, "needs another review", "moving")),
                ({"review": verdict(), "streak": 1, "reviewed_head": "abc"}, {}, None, (2.5, "one more review", "moving")),
                ({"review": verdict(blockers=2)}, {}, None, (2, "2 blockers", "stop")),
                ({"review": verdict(blockers=2)}, {}, 4, (2, "in review round 4", "moving")),
                # Commits after the verdict usually answer its blockers, so they no longer wait on anyone.
                ({"review": verdict(head="old", blockers=1)}, {}, None, (2, "needs another review", "moving")),
                ({**bar, "ci": "running"}, {}, None, (3, "waiting for CI", "waiting")),
                ({**bar, "ci": "failed"}, {"hold": "waits for 9"}, None, (3, "CI failed", "stop")),
                ({**bar, "conflict": True}, {"hold": "waits for 9"}, None, (3, "waits for 9", "waiting")),
                ({**bar, "conflict": True}, {}, None, (3, "conflicts with main", "stop")),
                ({**bar, "status": "ready"}, {"hold": "waits for 9"}, None, (3, "ready to merge", "ready")),
                ({**bar, "status": "behind"}, {}, None, (3, "needs main merged in", "waiting"))):
            self.assertEqual(dashboard.place(pr(**over), work, lane), want, (over, work, lane))


class Lines(unittest.TestCase):
    def test_a_word_in_the_title_then_a_feat_prs_one_folder(self):
        for title, files, want in (("feat(chat): x", [], "Chat"), ("docs: media-card plan", [], "Cards"),
                                   ("fix: chatter", [], dashboard.OTHER), ("ci: x", ["features/chat/a.md"], dashboard.OTHER),
                                   ("feat: x", ["features/chat/a.md", "b"], "Chat"),
                                   ("feat: x", ["features/chat/a.md", "features/media-card/a.md"], dashboard.OTHER)):
            self.assertEqual(dashboard.line_of(title, files, LINES), want, title)


class Titles(unittest.TestCase):
    def test_bare(self):
        self.assertEqual([dashboard.bare(t) for t in ("feat(chat): end to end", "ci: x: y", "Plain")], ["End to end", "X: y", "Plain"])


class Jobs(unittest.TestCase):
    def test_counts_what_runs(self):
        got = dashboard.jobs([{"name": "a", "status": "COMPLETED", "conclusion": "SUCCESS"}, {"name": "b", "status": "COMPLETED", "conclusion": "SKIPPED"},
                                         {"name": "c", "status": "IN_PROGRESS", "conclusion": ""}, {"name": "d", "status": "COMPLETED", "conclusion": "FAILURE"},
                                         {"context": "e", "state": "PENDING"}])
        self.assertEqual((got["done"], got["total"], got["failed"]), (2, 4, ["d"]))
        self.assertEqual([(j["name"], j["state"]) for j in got["each"]], [("d", "failed"), ("c", "running"), ("e", "queued"), ("a", "passed")])


class Rounds(unittest.TestCase):
    def test_each_verdict_has_the_commits_since_the_last(self):
        def said(at, word, extra=""):
            return {"submittedAt": at, "body": f"## Tribunal v2 — Verdict: {word}\n{extra}", "authorAssociation": "OWNER"}
        got = dashboard.rounds({"reviews": [said("2026-01-01T02:00:00Z", "APPROVED"), said("2026-01-01T04:00:00Z", "NEEDS USER INPUT", "\n**Invocation:** 3 (prior: 2)")],
                                "commits": [{"messageHeadline": h, "authoredDate": f"2026-01-01T0{n}:00:00Z"} for n, h in ((1, "first"), (3, "fix"), (5, "later"))]})
        self.assertEqual([(r["round"], r["verdict"], r["commits"]) for r in got], [(1, "APPROVED", []), (3, "NEEDS USER INPUT", ["fix"])])
        opened = dashboard.rounds({"createdAt": "2026-01-01T00:30:00Z", "reviews": [said("2026-01-01T02:00:00Z", "APPROVED")],
                                   "commits": [{"messageHeadline": h, "authoredDate": f"2026-01-01T0{n}:00:00Z"} for n, h in ((0, "before"), (1, "after"))]})
        self.assertEqual(opened[0]["commits"], ["after"])


def going(step=1, pushed=False, heard=10**12):
    return {"step": step, "since": 1, "pushed": pushed, "words": [{"at": 1, "text": "hi"}], "helpers": {"done": 0, "total": 1}, "heard": heard}


class Live(unittest.TestCase):
    LANE = {"id": "review-1", "pr": 1, "state": "running", "round": 3}

    def row(self, live, **over):
        return page(None, [pr(1, **over)], lanes=[self.LANE], live={"review-1": live})["lines"][0]["rows"][0]

    def test_a_running_round_moves_its_train_and_says_what_is_left(self):
        clean = {"review": verdict(), "streak": 1, "reviewed_head": "abc"}
        for live, over, at, left in ((going(0), clean, 2.5, "can merge"), (going(3), clean, 2.74, "can merge"),
                                     (going(4, True), clean, 2.82, "one more round"), (going(0), {"review": verdict()}, 2, "after this one")):
            row = self.row(live, **over)
            self.assertAlmostEqual(row["at"], at)
            self.assertIn(left, row["live"]["ahead"])

    def test_quiet_is_about_the_lane_and_never_about_ci(self):
        old = 10**12 - 16 * 60000
        self.assertEqual([self.row(going(s, heard=h))["live"]["quiet"] for s, h in ((1, old), (4, old), (1, 10**12))], [True, False, False])

    def test_a_sessions_words_show_on_its_only_row(self):
        people = [{"name": "chat", "status": "busy", "since": 1, "words": [{"at": 1, "text": "hello"}]}]
        work = {i: {"title": i, "owner": "chat", "stage": "s"} for i in ("a", "b")}
        one = page({"work": {"a": work["a"]}}, people=people)["lines"][0]["rows"]
        self.assertEqual(one[0]["live"]["words"][0]["text"], "hello")
        self.assertFalse(any(r.get("live") for r in page({"work": work}, people=people)["lines"][0]["rows"]))


    def test_a_lane_building_something_with_no_pr_shows_on_its_work(self):
        work = {"a": {"title": "A", "owner": "orch", "stage": "s", "at": "building"}}
        row = page({"work": work}, live={"a": going(heard=1)})["lines"][0]["rows"][0]
        self.assertEqual((row["live"]["words"][0]["text"], row["live"]["quiet"]), ("hi", True))

    def test_a_round_gets_the_start_its_lane_recorded(self):
        past = [{"round": n, "verdict": "APPROVED", "at": n, "commits": []} for n in (1, 2)]
        got = dashboard.build({}, [], {"prs": [pr(1, rounds=past)], "merged": [], "issues": {}}, None, 10**12, starts={1: {2: 7}})
        self.assertEqual([(r["round"], r["start"]) for r in got["lines"][0]["rows"][0]["rounds"]], [(2, 7), (1, None)])


class Feed(unittest.TestCase):
    def test_verdicts_and_merges_join_the_log_once(self):
        b = {"log": [{"at": "2026-01-01T00:00:00+00:00", "text": "1 approved in round 1 with a typo fixed"}]}
        past = [{"round": 1, "verdict": "APPROVED", "at": 1, "commits": []}, {"round": 2, "verdict": "APPROVED", "at": 2 * 10**12, "commits": ["x"]}]
        merged = [{"number": 5, "title": "fix: old", "url": "u", "at": "2099-01-01T00:00:00Z", "files": []}]
        self.assertEqual([e["text"] for e in page(b, [pr(1, rounds=past)], merged=merged)["log"]],
                         ["5 merged: Old", "1 approved in round 2, with 1 commit pushed", "1 approved in round 1 with a typo fixed"])


class Build(unittest.TestCase):
    def test_needs_you_is_oldest_first_and_skips_settled(self):
        b = {"decisions": {"a": {"question": "A?", "state": "waiting", "asked_at": "2026-01-01T00:00:00+00:00"},
                           "b": {"question": "B?", "state": "settled"}},
             "work": {"w": {"title": "W", "owner": "mcc", "stage": "s", "pr": 1}}}
        got = page(b, [pr(review=verdict(blockers=1))], [{"name": "fixes", "status": "waiting", "since": 10**11}])["needs"]
        self.assertEqual([(n["question"], n["where"]) for n in got],
                         [("W is stopped on 1 blocker", "mcc"), ("fixes is waiting for your answer", "fixes"), ("A?", "orch")])

    def test_a_question_in_plain_text_needs_you_unless_it_is_the_orchestrators(self):
        people = [{"name": n, "status": "idle", "since": 1, "asks": {"at": 5, "question": f"{n}?", "before": "x"}} for n in ("a", "orch")]
        self.assertEqual([(n["question"], n["where"], n["since"]) for n in page(people=people)["needs"]], [("a?", "a", 5)])

    def test_a_need_marks_the_one_row_it_is_about(self):
        work = {i: {"title": i, "owner": o, "stage": "s"} for i, o in (("a", "x"), ("b", "y"), ("c", "y"), ("d", "orch"))}
        people = [{"name": n, "status": "waiting", "since": 1} for n in ("x", "y")]
        got = page({"work": work, "decisions": {"q": {"question": "Q?", "state": "waiting", "options": "only"}}}, people=people)
        self.assertEqual([r["title"] for l in got["lines"] for r in l["rows"] if r.get("asks")], ["a"])
        self.assertEqual([n["options"] for n in got["needs"] if n.get("decision")], [["only"]])

    def test_a_decision_about_a_pr_replaces_the_prs_own_notice(self):
        got = page({"decisions": {"q": {"question": "Q?", "state": "waiting", "pr": 1}}}, [pr(1, review=verdict(blockers=1)), pr(2, review=verdict(blockers=1))])
        self.assertEqual([n["key"] for n in got["needs"]], ["pr2", "d-q"])
        self.assertTrue(all(r["asks"] for r in got["lines"][0]["rows"]))
        got = page({"decisions": {"q": {"question": "Q?", "state": "settled", "pr": 1}}}, [pr(1, review=verdict(blockers=1))])
        self.assertEqual((got["needs"], got["lines"][0]["rows"][0]["label"], got["lines"][0]["rows"][0]["mood"]), ([], "applying your answer", "moving"))

    def test_lanes_show_their_round_and_ask_only_until_told(self):
        stopped = {"id": "review-2", "pr": 2, "state": "blocked", "reason": "1 blocker", "last": {"blockers": ["[A] x"]}}
        got = page(None, [pr(1), pr(2)], lanes=[{"id": "review-1", "pr": 1, "state": "running", "round": 3}, stopped])
        self.assertEqual([r["label"] for r in got["lines"][0]["rows"]], ["in review round 3", "needs its first review"])
        self.assertEqual([(n["question"], n["points"]) for n in got["needs"]], [("Lane review-2 stopped: 1 blocker", ["[A] x"])])
        self.assertEqual(page(None, [], lanes=[{**stopped, "told": True}])["needs"], [])

    def test_rows_merges_and_shared_files(self):
        b = {"lines": LINES, "work": {"plan": {"title": "Plan", "owner": "x", "stage": "soon", "line": "Chat"}}}
        merged = [{"number": 5, "title": "feat(chat): old", "url": "u", "at": "2001-01-01T00:00:00Z", "files": []},
                  {"number": 6, "title": "feat(chat): new", "url": "u", "at": "2099-01-01T00:00:00Z", "files": []}]
        got = page(b, [pr(1, files=["a", "f/decisions.md"]), pr(2, files=["a", "f/decisions.md"])], merged=merged)["lines"]
        self.assertEqual([(l["name"], l["merged"], [r["key"] for r in l["rows"]]) for l in got],
                         [("Cards", 0, []), ("Chat", 2, ["pr6", "work-plan"]), (dashboard.OTHER, 0, ["pr1", "pr2"])])
        self.assertEqual(got[2]["rows"][0]["shared"], {2: ["a"]})


def node(i, done=False, num=None):
    return {"id": i, "num": num or f"#{i}", "label": i, "done": done}


class Road(unittest.TestCase):
    DAG = {"nodes": [node("1", True), node("2"), node("3"), node("134"), node("9")],
           "edges": [{"f": "1", "t": "2"}, {"f": "2", "t": "3"}, {"f": "3", "t": "9"}, {"f": "134", "t": "3", "soft": True},
                     {"f": "2", "t": "134", "soft": True}]}

    def test_readiness_chain_and_ties(self):
        got = dashboard.road(self.DAG, {"prs": [pr(7, branch="issue2-x"), pr(8, title="feat(media-card): y")],
                                        "issues": {2: {"open": False}, 1: {"open": True}, 50: {"open": True}, 3: {"open": True}}}, LINES)
        self.assertEqual((got["total"], got["done"], got["chain"]), (5, 1, ["2", "134", "3", "9"]))
        self.assertEqual([i["id"] for i in got["finished"]], ["1"])
        items = {i["id"]: i for i in got["items"]}
        self.assertEqual((items["2"]["depth"], items["2"]["needs"], items["2"]["unlocks"], items["2"]["prs"]), (0, [], 2, [7]))
        self.assertEqual((items["3"]["depth"], items["3"]["needs"], items["3"]["after"]), (1, ["2"], ["134"]))
        self.assertEqual((items["134"]["prs"], items["134"]["line"], items["134"]["started"]), ([8], "Cards", True))
        self.assertEqual(got["stale"], ["#1 is done here but still open", "#2 is closed but not marked done",
                                        "#50 is in the milestone but not in the plan"])

    def test_a_loop_is_reported(self):
        with self.assertRaises(ValueError):
            dashboard.road({"nodes": [node("1"), node("2")], "edges": [{"f": "1", "t": "2"}, {"f": "2", "t": "1"}]},
                           {"prs": [], "issues": {}}, {})

    def test_reads_the_arrays_out_of_the_page_and_names_a_failure(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "docs"))
            path = os.path.join(d, "docs", "v1-launch-dag.html")
            with open(path, "w") as f:
                f.write("<script>\n  var nodes = [\n    { id: \"1\", tags: [2] },\n  ];\n  var edges = [\n  ];\n</script>")
            dag = dashboard.Dag(d)
            self.assertEqual(dag.read(), {"nodes": [{"id": "1", "tags": [2]}], "edges": []})
            os.remove(path)
            dag.read()
            self.assertIn("launch plan", dag.error)


class Literal(unittest.TestCase):
    def test_reads_plain_values(self):
        text = 'var nodes = [ // note\n { id: "a: b, \\"c\\" // [x]", n: -1.5, ok: true, list: [1, 2,], },\n ];'
        self.assertEqual(dashboard.literal(text, "nodes"), [{"id": 'a: b, "c" // [x]', "n": -1.5, "ok": True, "list": [1, 2]}])

    def test_refuses_anything_that_would_run(self):
        for body in ('[process.exit()]', '[{ a: f() }]', '[(() => 1)()]', '[`x`]', '[{ a: "x" + "y" }]', '[this.constructor]', '[1', '[{ get a() { return 1 } }]'):
            with self.assertRaises(ValueError, msg=body):
                dashboard.literal(f"var nodes = {body}", "nodes")


class Server(unittest.TestCase):
    def setUp(self):
        prs = types.SimpleNamespace(data={"prs": [], "merged": [], "issues": {}, "at": None, "error": None})
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), lambda *a: None)
        self.port = self.server.server_address[1]
        self.server.RequestHandlerClass = dashboard.handler(prs, dashboard.Dag("/nowhere"), "/nowhere", self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("GET", path, headers={"Host": host} if host else {})
        r = c.getresponse()
        return r.status, r.read()

    def test_serves_the_page_and_the_data(self):
        self.assertEqual(self.get("/")[0], 200)
        code, body = self.get("/data.json")
        self.assertEqual(code, 200)
        self.assertEqual(set(json.loads(body)), {"now", "github_at", "repo", "errors", "needs", "next", "log", "board_at",
                                                 "lines", "sessions", "road", "pulse", "merges"})

    def test_no_other_page_can_frame_it(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("GET", "/")
        r = c.getresponse()
        self.assertEqual((r.getheader("Content-Security-Policy"), r.getheader("X-Frame-Options")), ("frame-ancestors 'none'", "DENY"))

    def test_refuses_other_hosts_and_paths(self):
        self.assertEqual(self.get("/data.json", "evil.example")[0], 403)
        self.assertEqual(self.get("/../board.py")[0], 404)

    def post(self, sent, path="/answer", **headers):
        here = f"localhost:{self.port}"
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("POST", path, body=json.dumps(sent), headers={"Host": here, "Origin": f"http://{here}", "Content-Type": "application/json", **headers})
        return c.getresponse().status

    def test_a_button_settles_its_decision_once_and_wait_passes_it_on(self):
        with on_a_board({"decisions": {"d": {"question": "Q?", "state": "waiting", "options": ["yes", "no"]}}}) as path:
            good = {"decision": "d", "choice": "yes", "version": dashboard.version(board.load(path)["decisions"]["d"])}
            for headers in ({"Origin": "http://evil.example"}, {"Origin": ""}, {"Host": "evil.example"}, {"Content-Type": "text/plain"}):
                self.assertEqual(self.post(good, **headers), 403, headers)
            self.assertEqual([self.post(x) for x in ({**good, "choice": "maybe"}, {**good, "decision": "other"}, {**good, "version": "old"}, {}, [])], [409] * 5)
            board.update(lambda b: board.merge(b, {"decisions": {"d": {"question": "Something else?"}}}))
            self.assertEqual(self.post(good), 409)
            board.update(lambda b: board.merge(b, {"decisions": {"d": {"question": "Q?"}}}))
            self.assertEqual(board.load(path)["decisions"]["d"]["state"], "waiting")
            self.assertEqual([self.post(good), self.post({**good, "choice": "no"})], [200, 409])
            d = board.load(path)["decisions"]["d"]
            self.assertEqual((d["state"], d["answer"]), ("settled", "yes"))
            with mock.patch("builtins.print") as out:
                self.assertEqual([dashboard.lane.answers(), dashboard.lane.answers()], [(True, False), (False, False)])
            self.assertIn("pick: yes", out.call_args_list[0][0][0])


@contextlib.contextmanager
def on_a_board(b):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "board.json")
        with open(path, "w") as f:
            json.dump(b, f)
        with mock.patch.object(board, "BOARD", path):
            yield path


class Notices(unittest.TestCase):
    def test_rings_once_for_something_new_that_lasts(self):
        a, b, bell = {"key": "a", "question": "A?"}, {"key": "b", "question": "B?"}, dashboard.Bell()
        self.assertEqual([[n["key"] for n in bell.ring(x)] for x in ([a], [a, b], [a, b], [a, b], [a], [a, b], [a, b])], [[], [], ["b"], [], [], [], ["b"]])

    def sent(self, *results):
        """The commands notify() runs when they end as given: an exit code, or an exception."""
        ends = [r if isinstance(r, Exception) else types.SimpleNamespace(returncode=r, stderr="") for r in results]
        with mock.patch.object(dashboard, "notifier", return_value="/x/Orchestrator"), mock.patch.object(dashboard.subprocess, "run", side_effect=ends) as run, \
                mock.patch("builtins.print"):
            dashboard.notify("T", "words")
        return [c[0][0] for c in run.call_args_list]

    def test_our_own_app_sends_it(self):
        self.assertEqual(self.sent(0), [["/x/Orchestrator", "T", "words"]])

    def test_a_notice_still_arrives_when_our_app_cannot_send_it(self):
        for end in (3, dashboard.subprocess.TimeoutExpired("Orchestrator", 1), OSError("gone")):
            first, second = self.sent(end, 0)
            self.assertEqual((second[0], second[-2:]), ("osascript", ["T", "words"]))


if __name__ == "__main__":
    unittest.main()
