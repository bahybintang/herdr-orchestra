import http.client, json, os, re, socket, tempfile, threading, time, unittest
from http.server import ThreadingHTTPServer
from tests import REPO
from unittest import mock

os.environ["ONCALL_DB"] = os.path.join(tempfile.mkdtemp(), "x.db")
from oncall_agent import web
from oncall_agent.ops import OpsError
from oncall_agent.store import Store


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def read(name, mode="r"):
    with open(os.path.join(web.PAGES, name), mode) as f:
        return f.read()


class Ops:
    def __init__(self):
        self.log, self.down = [], False

    def ack(self, i):
        if self.down:
            raise OpsError("Opsgenie is down")
        self.log.append(i)
        return not getattr(self, "deaf", False)

    def close(self, i):
        return self.ack("close " + i)

    def snooze(self, i, until):
        self.until = until
        return self.ack("snooze " + i)

    def alert(self, i):
        return {"status": getattr(self, "status", "open")}


class Svc:
    def __init__(self, s, port):
        self.s, self.o, self.last_primary, self.cfg, self.killed = (
            s,
            Ops(),
            True,
            {"port": port, "deadline_minutes": {"P1": 5}, "max_parallel": 4},
            [],
        )

    def kill(self, i):
        self.killed.append(i)

    def free(self, i):
        self.freed = i


class T(unittest.TestCase):
    def setUp(self):
        self.s, self.port = Store(os.path.join(tempfile.mkdtemp(), "t.db")), free()
        self.v = Svc(self.s, self.port)
        self.srv = web.start(self.v)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        for n, (i, c, st) in enumerate(
            (("a", "Acme", "done"), ("b", "Globex", "investigating"), ("c", "Acme", "done"))
        ):
            self.s.x(
                "INSERT INTO alerts(id,tiny,priority,customer,title,created,acked,seen,state,verdict) VALUES(?,?,?,?,?,?,?,?,?,?)",
                i,
                str(n),
                "P1",
                c,
                "secret title " + i,
                time.time() - 100 * n,
                time.time(),
                time.time(),
                st,
                "real" if st == "done" else None,
            )

    def ask(self, path, method="GET", body=None, port=None, host=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=10)
        h = {k.replace("_", "-"): v for k, v in h.items()}
        try:
            c.request(method, path, body, {"Host": host or f"127.0.0.1:{self.port}", **h})
            r = c.getresponse()
            return r.status, r.read(), r.headers
        finally:
            c.close()

    def post(self, path, b, **k):
        c, t, _ = self.ask(path, "POST", json.dumps(b), X_Oncall="1", **k)
        return c, json.loads(t)

    def remote(self):
        r = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        r.daemon_threads, r.remote = True, True
        web.EXPOSED.update(ip="100.64.0.1", password="pw", sessions=set(), fails=0)
        threading.Thread(target=r.serve_forever, daemon=True).start()
        self.addCleanup(
            lambda: (
                r.shutdown(),
                r.server_close(),
                web.EXPOSED.update(ip=None, password=None, sessions=set(), fails=0),
            )
        )
        return dict(port=r.server_address[1], host=f"100.64.0.1:{self.port}")

    def test_wrong_host(self):
        for p in ("/", "/style.css", "/api/state"):
            self.assertEqual(self.ask(p, host="evil.example")[0], 403)
        self.assertEqual(self.ask("/api/stop", "POST", "{}", host="evil.example", X_Oncall="1")[0], 403)

    def test_shift_and_gap_leave_when_they_are_old(self):
        st = lambda: json.loads(self.ask("/api/state")[1])
        now = time.time()
        self.assertEqual((st()["shift"], st()["gap"]), (None, None))
        self.s.set("shift", {"from": now - 9, "to": now + 9})
        self.s.set("gap", {"from": now - 900, "to": now - 9})
        self.assertTrue(st()["shift"] and st()["gap"])
        self.s.set("shift", {"from": now - 9, "to": now - 1})
        self.s.set("gap", {"from": 1, "to": now - 90000})
        self.assertEqual((st()["shift"], st()["gap"]), (None, None))

    def test_parts_that_are_missing_or_broken_are_left_out(self):
        def broken():
            raise OSError("no answer")

        self.v.sso = type("S", (), {"missing": lambda s: broken()})()
        self.v.vpn = type("V", (), {"present": lambda s: True, "groups": ["x"]})()
        with mock.patch.object(web, "find", lambda n: n == "claude"):
            web.PARTS["at"] = 0
            p = json.loads(self.ask("/api/state")[1])["parts"]
        self.assertEqual([k for k, v in p.items() if v], ["vpn"])
        web.PARTS["at"] = 0  # claude alone starts no agent: that needs crew too
        with mock.patch.object(web, "find", lambda n: True), mock.patch.object(web, "MAC", True):
            p = json.loads(self.ask("/api/state")[1])["parts"]
        self.assertEqual([k for k, v in p.items() if not v], ["aws", "restart"])
        web.PARTS["at"] = 0

    def test_events_are_plain_json(self):
        for i in range(205):
            self.s.event("a", "note", f"n{i}")
        self.s.event("b", "note", "other")
        r = json.loads(self.ask("/api/events/a")[1])
        self.assertEqual((len(r), r[0]["text"], r[-1]["text"]), (200, "n5", "n204"))
        self.assertEqual(json.loads(self.ask("/api/events/zz")[1]), [])
        self.assertEqual(self.ask("/api/events/a", host="evil.example")[0], 403)

    def test_post_needs_the_header(self):
        self.s.set("enabled", {"on": True})
        self.assertEqual(self.ask("/api/stop", "POST", "{}")[0], 403)
        self.assertTrue(self.s.get("enabled")["on"])
        self.assertEqual(self.post("/api/stop", {})[0], 200)
        self.assertFalse(self.s.get("enabled")["on"])

    def test_static_is_a_fixed_list(self):
        for p, (name, ctype) in web.STATIC.items():
            c, b, h = self.ask(p)
            self.assertEqual((c, h["Content-Type"]), (200, ctype))
            self.assertEqual(
                b if p != "/" else re.sub(rb'(style-nonce" content=")[\w-]+', rb"\1__NONCE__", b), read(name, "rb")
            )
        for p in (
            "/web.py",
            "/nope.css",
            "/../web.py",
            "/%2e%2e/web.py",
            "/style.css/../web.py",
            "//etc/passwd",
            "/config.json",
        ):
            self.assertEqual(self.ask(p)[0], 404, p)

    def test_csp_is_strict(self):
        csp = self.ask("/")[2]["Content-Security-Policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        for bad in ("unsafe", "http:", "https:", "*", "data:"):
            self.assertNotIn(bad, csp)

    def test_style_nonce_is_new_each_time_and_not_for_scripts(self):
        n = []
        for _ in range(2):
            _, b, h = self.ask("/")
            c = h["Content-Security-Policy"]
            x = re.search(rb'style-nonce" content="([\w-]{20,})"', b)[1].decode()
            self.assertIn(f"style-src 'self' 'nonce-{x}'", c)
            self.assertIn("script-src 'self';", c)
            n.append(x)
        self.assertNotEqual(*n)

    def test_sso_window_is_for_the_laptop_only(self):
        class Sso:
            asked = []

            def overview(self):
                return {"available": True}

            def by_hand(self, what):
                self.asked.append(what)
                return {"ok": True}

        self.v.sso = Sso()
        r = self.remote()
        self.assertEqual(self.ask("/api/sso", **r)[0], 401)
        web.EXPOSED["sessions"].add("k")
        r["Cookie"] = "oncall=k"
        self.assertEqual(
            [self.post("/api/sso", {"do": d}, **r)[0] for d in ("window", "done", "other", "login")],
            [403, 403, 403, 200],
        )
        self.assertEqual(self.post("/api/sso", {"do": "window"})[0], 200)
        self.assertEqual(Sso.asked, ["login", "window"])
        self.assertEqual(self.ask("/api/sso", "POST", "{}")[0], 403)
        self.assertEqual(json.loads(self.ask("/api/sso")[1]), {"available": True})

    def test_sso_auto_from_a_phone_changes_only_that(self):
        with mock.patch.object(web.settings, "save", lambda svc, b: b) as _:
            r = self.remote()
            web.EXPOSED["sessions"].add("k")
            b = self.post(
                "/api/sso", {"do": "auto", "on": False, "values": {"sso_session": "x"}}, Cookie="oncall=k", **r
            )[1]
        self.assertEqual((b["group"], b["values"]), ("aws", {"sso_auto_login": "false"}))

    def test_page_asks_for_nothing_remote(self):
        for m in re.findall(r'(?:src|href)="([^"]*)"', read("index.html")) + re.findall(
            r"url\(([^)]*)\)", read("style.css")
        ):
            self.assertRegex(m.strip("\"'"), r"^(/[\w.]+|data:image/svg\+xml.*)$")
        self.assertNotIn("style=", read("index.html"))
        self.assertNotRegex(read("index.html"), r"<script(?![^>]*src=)")
        src = ""
        for d, _, fs in os.walk(os.path.join(REPO, "ui", "src")):
            for f in fs:
                with open(os.path.join(d, f)) as x:
                    src += x.read()
        self.assertIn("react", src)
        for bad in ("dangerouslySetInnerHTML", "innerHTML", "insertAdjacentHTML", "eval("):
            self.assertNotIn(bad, src.replace("never use dangerouslySetInnerHTML", ""))

    def test_exposed_needs_a_session(self):
        r = self.remote()
        for p in ("/", "/api/state", "/api/history", "/api/alert/a", "/api/stream/a", "/app.js", "/style.css"):
            c, b, _ = self.ask(p, **r)
            self.assertEqual(c, 200 if p == "/" else 401, p)
            self.assertNotIn(b"secret", b)
            self.assertNotIn(b"Acme", b)
            self.assertIn(b"Password", b)
        self.assertEqual(self.ask("/api/state", Cookie="oncall=guess", **r)[0], 401)
        self.assertEqual(self.ask("/api/stop", "POST", "{}", X_Oncall="1", **r)[0], 401)
        self.assertEqual(self.ask("/", **{**r, "host": f"127.0.0.1:{self.port}"})[0], 403)

    def test_an_approved_phone_needs_no_password(self):
        p, old = web.phones, (web.phones.ask, web.phones.FRESH)
        self.addCleanup(lambda: (setattr(p, "ask", old[0]), setattr(p, "FRESH", old[1]), p.SEEN.clear()))
        p.SEEN.clear()
        p.FRESH = 0
        node, r = {"StableID": "n1", "User": 7}, self.remote()
        peer = lambda i, **k: {"ID": i, "UserID": 7, "OS": "android", "HostName": i, **k}
        p.ask = lambda *a: (
            {
                "Self": {"UserID": 7},
                "Peer": {
                    "1": peer("n1"),
                    "2": peer("srv", OS="linux"),
                    "3": peer("other", UserID=8),
                    "4": peer("tag", Tags=["tag:x"]),
                    "5": peer("shared", ShareeNode=True),
                },
            }
            if a[0] == "status"
            else {"Node": node}
        )
        get = lambda **h: self.ask("/api/state", **r, **h)[0]
        self.assertEqual(get(), 401)
        self.assertEqual([x["id"] for x in p.listed(self.s)], ["n1"])
        for bad in ("srv", "other", "tag", "shared", "nope"):
            self.assertEqual(self.post("/api/phone", {"id": bad, "on": True})[0], 400)
        self.assertEqual(self.post("/api/phone", {"id": "n1", "on": True}), (200, {"ok": True}))
        self.assertEqual(get(), 200)
        self.assertEqual(self.post("/api/phone", {"id": "n1", "on": False}, **r)[0], 403)
        self.assertEqual(self.post("/api/expose", {"on": True}, **r)[0], 403)
        self.assertEqual(self.ask("/api/stop", "POST", "{}", **r)[0], 403)
        self.assertEqual(json.loads(self.ask("/api/remote", **r)[1])["phones"], [])
        for k, v in (("StableID", "n2"), ("StableID", None), ("User", 8), ("User", None), ("Tags", ["tag:x"])):
            was = dict(node)
            node[k] = v
            self.assertEqual(get(X_Forwarded_For="100.64.0.9", Tailscale_User_Login="me"), 401, (k, v))
            node.clear()
            node.update(was)
        self.assertEqual(get(), 200)
        good = p.ask
        p.ask = lambda *a: None
        self.assertEqual(get(), 401)
        p.ask = good
        self.assertEqual(self.post("/api/phone", {"id": "n1", "on": False})[0], 200)
        self.assertEqual(get(), 401)

    def test_duty_by_hand(self):
        t = time.time() + 3600
        self.assertEqual(self.post("/api/duty", {"mode": "on"})[0], 400)
        self.assertEqual(self.post("/api/duty", {"mode": "x"})[0], 400)
        self.assertEqual(self.post("/api/duty", {"mode": "off", "until": 5})[0], 400)
        self.post("/api/duty", {"mode": "on", "until": t})
        self.assertEqual(self.s.get("enabled"), {"on": True, "force": True, "until": t, "then": "auto"})
        self.post("/api/duty", {"mode": "auto"})
        self.assertEqual(self.s.get("enabled"), {"on": True})
        self.post("/api/duty", {"mode": "off"})
        self.assertFalse(self.s.get("enabled")["on"])

    def test_only_my_own_home_router_can_be_approved(self):
        from oncall_agent import phones as p

        old = p.ask
        self.addCleanup(lambda: setattr(p, "ask", old))
        peer = lambda i, **k: {"ID": i, "UserID": 7, "OS": "linux", "HostName": i, **k}
        p.ask = lambda *a: {
            "Self": {"UserID": 7},
            "Peer": {
                "1": peer("pi", PrimaryRoutes=["192.0.2.0/24"]),
                "2": peer("srv", ExitNodeOption=True),
                "3": peer("theirs", UserID=8, PrimaryRoutes=["192.0.2.0/24"]),
            },
        }
        self.assertEqual([x["id"] for x in p.mine()], ["pi"])
        self.assertIn("Home network", p.mine()[0]["name"])
        self.assertEqual(p.approve(self.s, "pi", True), {"ok": True})
        self.assertIn("error", p.approve(self.s, "srv", True))

    @mock.patch.object(web.settings, "absent", lambda: [])  # not every computer has these programs
    def test_settings_over_the_phone(self):
        r = self.remote()
        web.EXPOSED["sessions"].add("k")
        r["Cookie"] = "oncall=k"
        p = json.loads(self.ask("/api/settings", **r)[1])
        self.assertEqual({g["id"] for g in p["groups"]}, {"work", "less", "duty", "vpn"})
        for g in ("slack", "computer", "customer:acme"):
            self.assertIn(
                "laptop", self.post("/api/settings", {"group": g, "rev": p["rev"], "values": {}}, **r)[1]["error"]
            )
        self.assertEqual(self.post("/api/restart", {}, **r)[0], 403)
        self.assertIn("error", self.post("/api/restart", {})[1])

    def test_vpn_by_hand(self):
        got = []
        self.v.vpn = type(
            "V",
            (),
            {
                "overview": lambda s: {"available": True, "profiles": []},
                "by_hand": lambda s, *a: got.append(a) or {"ok": True, "id": "1"},
            },
        )()
        self.assertTrue(json.loads(self.ask("/api/vpn")[1])["available"])
        self.assertEqual(self.post("/api/vpn", {"profile": "P", "on": True})[0], 200)
        self.post("/api/vpn", {"profile": "P", "on": "yes", "force": 1})
        self.assertEqual(got, [("P", True, False), ("P", False, False)])
        r = self.remote()
        self.assertEqual(self.ask("/api/vpn", **r)[0], 401)
        self.assertEqual(self.ask("/api/vpn", "POST", "{}")[0], 403)

    def test_exposed_login(self):
        r = self.remote()
        c, b, h = self.ask("/login", "POST", "p=nope", **r)
        self.assertEqual(c, 401)
        self.assertIn(b"Wrong password", b)
        self.assertIsNone(h["Set-Cookie"])
        c, _, h = self.ask("/login", "POST", "p=pw", **r)
        self.assertEqual(c, 303)
        self.assertIn("HttpOnly", h["Set-Cookie"])
        k = h["Set-Cookie"].split(";")[0]
        self.assertEqual(self.ask("/api/state", Cookie=k, **r)[0], 200)
        self.assertEqual(self.post("/api/expose", {"on": True}, Cookie=k, **r)[0], 403)

    def test_an_answered_page_stays_until_it_is_settled(self):
        t = time.time()
        ids = lambda: [a["id"] for a in web.state()["active"]]
        self.assertNotIn("a", ids())
        self.assertEqual(self.post("/api/settle", {"id": "a"})[0], 400)
        self.s.update("a", paged=t - 50, answered=t - 20, recommendation="do it")
        self.assertIn("a", ids())
        self.assertEqual(self.post("/api/settle", {"id": "a"})[0], 200)
        self.assertNotIn("a", ids())
        self.s.update("a", settled=None, answered=t - 90000, paged=t - 90000)
        self.assertIn("a", ids())  # it never goes calm by age
        self.s.update("a", released=t)
        self.assertNotIn("a", ids())
        self.s.update("a", page_failed=t)
        self.assertIn("a", ids())

    def test_an_ack_that_opsgenie_does_not_confirm_is_an_error(self):
        self.v.o.deaf = True
        self.s.update("b", paged=1)
        self.assertEqual(self.post("/api/answer", {"id": "b"})[0], 400)
        self.assertEqual(self.post("/api/kill", {"id": "b"})[0], 400)
        r = self.s.one("SELECT answered,state FROM alerts WHERE id='b'")
        self.assertEqual(r, {"answered": None, "state": "investigating"})
        self.v.o.deaf = False
        self.assertEqual(self.post("/api/kill", {"id": "b"})[0], 200)
        self.assertEqual(self.v.freed, "b")

    def test_an_older_database_is_brought_up_to_date(self):
        import sqlite3

        p, now = os.path.join(tempfile.mkdtemp(), "old.db"), time.time()
        Store(p)
        c = sqlite3.connect(p)
        for x in ("alerts DROP COLUMN settled", "alerts DROP COLUMN page_failed", "outbox DROP COLUMN changes"):
            c.execute("ALTER TABLE " + x)
        c.execute(
            "INSERT INTO alerts(id,paged,answered) VALUES('old',?,?),('new',?,?)",
            (now - 90000, now - 89000, now - 100, now - 50),
        )
        c.execute("INSERT INTO outbox(kind) VALUES('command'),('jira')")
        c.commit()
        c.close()
        s = Store(p)
        self.assertEqual([bool(r["settled"]) for r in s.q("SELECT settled FROM alerts ORDER BY id")], [False, True])
        self.assertEqual([r["changes"] for r in s.q("SELECT changes FROM outbox ORDER BY n")], [1, 0])

    def test_errors_come_back_as_errors(self):
        self.assertEqual(self.post("/api/answer", {"id": "zz"}), (400, {"error": "no such alert"}))
        self.assertEqual(self.post("/api/nope", {}), (404, {"error": "not found"}))
        self.assertEqual(self.post("/api/kill", {"id": "a"}), (400, {"error": "it is not running"}))
        self.assertIn("error", self.post("/api/feedback", {"id": "a", "value": "x"})[1])
        self.v.o.down = True
        self.assertEqual(self.post("/api/answer", {"id": "b"}), (400, {"error": "Opsgenie is down"}))
        self.assertIsNone(self.s.one("SELECT answered FROM alerts WHERE id='b'")["answered"])
        c, b, _ = self.ask("/api/stop", "POST", "not json", X_Oncall="1")
        self.assertEqual(c, 400)
        self.assertIn("error", json.loads(b))
        self.assertEqual(self.ask("/api/alert/zz")[0], 404)

    def test_state_for_the_page(self):
        self.s.event("b", "note", "found it")
        s = json.loads(self.ask("/api/state")[1])
        self.assertEqual(s["customers"], ["Acme", "Globex"])
        self.assertEqual({a["id"] for a in s["timeline"]}, {"a", "b", "c"})
        self.assertEqual(
            (s["latest"]["b"], s["activity"]["b"]["kind"], s["limits"]["deadline_minutes"]),
            ("found it", "note", {"P1": 5}),
        )
        self.assertEqual([a["id"] for a in s["active"]], ["b"])

    def test_a_question_under_way_is_in_the_state(self):
        get = lambda: [a["id"] for a in json.loads(self.ask("/api/state")[1])["follows"]]
        self.assertEqual(get(), [])
        self.s.update("a", follow=1.0)
        self.assertEqual(get(), ["a"])

    def test_history_filters_and_pages(self):
        ids = lambda q: [a["id"] for a in json.loads(self.ask("/api/history" + q)[1])]
        at = self.s.one("SELECT created FROM alerts WHERE id='b'")["created"]
        self.assertEqual(ids(""), ["a", "b", "c"])
        self.assertEqual(ids("?customer=Acme"), ["a", "c"])
        self.assertEqual(ids(f"?before={at}"), ["c"])
        self.assertEqual(ids("?before=x"), ["a", "b", "c"])

    def test_tailscale_off_is_a_clear_error(self):
        old, find = web.tailscale_ip, web.find
        web.find = lambda n: None
        self.assertIn("not installed", web.expose(True)["error"])
        web.find = lambda n: "/x/" + n
        try:
            for ip in (lambda: None, lambda: "192.0.2.1"):  # not connected; an address this machine does not have
                web.tailscale_ip = ip
                self.assertIn("Tailscale is off", web.expose(True)["error"])
                self.assertIsNone(web.EXPOSED["srv"])
        finally:
            web.tailscale_ip, web.find = old, find

    def test_close_draft_closes_in_opsgenie(self):
        s, o = self.s, self.v.o
        s.update("a", paged=1, answered=2)
        s.update("c", settled=None)
        for n, (a, k) in enumerate(
            (("a", "close_alert"), ("c", "close_alert"), ("c", "mute"), ("c", "close_alert")), 1
        ):
            s.x("INSERT INTO outbox(n,alert,ts,kind,text,status) VALUES(?,?,1,?,'x','waiting')", n, a, k)
        st = lambda n: s.one("SELECT status FROM outbox WHERE n=?", n)["status"]
        self.assertIn(
            "error", self.post("/api/outbox", {"n": 1, "done": True})[1]
        )  # an old open page cannot mark it closed
        o.deaf = True
        self.assertEqual(self.post("/api/close", {"n": 1})[1], {"error": web.decide.NOT_CLOSED})
        self.assertEqual(st(1), "waiting")
        o.deaf = False
        o.down = True
        self.assertIn("error", self.post("/api/close", {"n": 1})[1])
        self.assertEqual(st(1), "waiting")
        o.down = False
        o.log.clear()
        self.assertEqual(self.post("/api/close", {"n": 1})[1], {"ok": True})
        self.assertEqual((st(1), o.log), ("done", ["close a"]))
        self.assertTrue(s.one("SELECT settled FROM alerts WHERE id='a'")["settled"])
        self.assertIn("error", self.post("/api/close", {"n": 1})[1])
        self.assertIn("error", self.post("/api/close", {"n": 3})[1])
        self.assertIn("error", self.post("/api/close", {"n": 99})[1])
        self.assertEqual(self.post("/api/outbox", {"n": 4})[1], {"ok": True})
        self.assertEqual((st(4), o.log), ("dismissed", ["close a"]))
        self.post("/api/close", {"n": 2})
        self.assertIsNone(s.one("SELECT settled FROM alerts WHERE id='c'")["settled"])

    def draft(self, n, a, k, text="x", **kw):
        self.s.x(
            "INSERT INTO outbox(n,alert,ts,kind,text,status,hours) VALUES(?,?,1,?,?,'waiting',?)",
            n,
            a,
            k,
            text,
            kw.get("hours"),
        )

    def row(self, n):
        return self.s.one("SELECT * FROM outbox WHERE n=?", n)

    def test_mute_is_a_snooze_with_an_end(self):
        o = self.v.o
        for n, h, want in ((1, 6, 6), (2, None, 24), (3, 9999, 168), (4, -5, 1)):
            self.draft(n, "a", "mute", hours=h)
            self.assertEqual(self.post("/api/mute", {"n": n})[1], {"ok": True})
            self.assertAlmostEqual(o.until - time.time(), want * 3600, delta=30)
            self.assertEqual(self.row(n)["status"], "done")
        self.draft(5, "a", "mute")
        o.status = "closed"
        self.assertIn("closed already", self.post("/api/mute", {"n": 5})[1]["error"])
        o.status = "open"
        o.deaf = True
        self.assertEqual(self.post("/api/mute", {"n": 5})[1], {"error": web.decide.NOT_MUTED})
        self.assertEqual(self.row(5)["status"], "waiting")
        self.draft(6, "a", "close_alert")
        self.assertIn("error", self.post("/api/mute", {"n": 6})[1])

    def test_the_hours_of_a_mute_can_be_typed(self):
        o = self.v.o
        for n, h in enumerate((1, "7", 168), 20):
            self.draft(n, "a", "mute", hours=6)
            self.assertEqual(self.post("/api/mute", {"n": n, "hours": h})[1], {"ok": True})
            self.assertAlmostEqual(o.until - time.time(), int(h) * 3600, delta=30)
        self.draft(30, "a", "mute")
        o.until = None
        for h in (0, 169, "", "2.5", -1, "abc", True, 1e9):
            self.assertEqual(self.post("/api/mute", {"n": 30, "hours": h})[1], {"error": web.decide.WRONG_HOURS})
        self.assertEqual((o.until, self.row(30)["status"]), (None, "waiting"))

    def test_jira_ticket(self):
        d, s = web.decide, self.s
        self.addCleanup(setattr, d, "find", d.find)
        self.addCleanup(setattr, d, "need", d.need)
        self.addCleanup(d.CUSTOMERS.clear)
        d.CUSTOMERS["Acme"] = {"jira": "Acme"}
        d.find = d.need = lambda p: "/bin/" + p
        runs = []

        class P:
            returncode, stdout, stderr = (
                0,
                '{"key": "OPS-12", "self": "https://acme.atlassian.net/rest/api/3/issue/1"}',
                "",
            )

        def make(t, b):
            return d.create(t, b, run=lambda a, **k: (runs.append(a), P)[1])

        self.draft(1, "a", "jira", "# Title: Raise the limit\nBecause; $(id) `x`")
        self.assertEqual(d.jira(s, 1, start=lambda f: f(), make=make), {"ok": True})
        a = runs[0]
        self.assertEqual(a[a.index("--summary") + 1], "Acme - Raise the limit")
        self.assertIn("$(id)", a[a.index("--description") + 1])
        self.assertEqual(
            (self.row(1)["status"], self.row(1)["detail"], json.loads(self.row(1)["links"])),
            ("done", "OPS-12", ["https://acme.atlassian.net/browse/OPS-12"]),
        )
        self.assertIn("error", d.jira(s, 1, make=make))
        self.assertEqual(len(runs), 1)  # a second click creates nothing

        def slow(*a, **k):
            raise __import__("subprocess").TimeoutExpired("acli", 60)

        self.draft(2, "a", "jira")
        d.jira(s, 2, start=lambda f: f(), make=lambda t, b: d.create(t, b, run=slow))
        self.assertEqual(self.row(2)["status"], "failed")
        self.assertIn("Look in Jira", self.row(2)["detail"])
        self.draft(3, "a", "jira")
        d.jira(s, 3, start=lambda f: None)
        web.knowledge.resume(s)
        self.assertIn("Look in Jira", self.row(3)["detail"])
        d.find = lambda p: None
        self.assertIn("error", d.jira(s, 3))
        self.assertIsNone(d.where({"kind": "jira"}))

    def test_close_skips_a_closed_alert(self):
        from oncall_agent.ops import Ops as Real

        for first, calls in (("closed", 0), ("open", 1)):
            o, sent, now = Real(), [], [first]
            o.alert = lambda i: {"status": now[0]}

            def act(i, action, body, want):
                sent.append(action)
                now[0] = "closed"
                return want(o.alert(i))

            o._act = act
            self.assertTrue(o.close("x"))
            self.assertEqual(sent, ["close"] * calls)


if __name__ == "__main__":
    unittest.main()
