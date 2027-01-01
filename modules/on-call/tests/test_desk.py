"""The controls while on-call is off. What must hold: one way to save, nothing goes on after the process ends, and no VPN stays up without a guard."""

import io, json, os, tempfile, unittest
from unittest import mock
from oncall_agent import customers, desk, settings, store, vpn, web
from oncall_agent.ops import OpsError
from oncall_agent.power import LABEL


class Ops:
    def __init__(self):
        self.done = []

    def on_call_ids(self, n):
        if n != "Other":
            raise OpsError("no such schedule")

    def ack(self, i):
        self.done.append(("ack", i))
        return True

    def close(self, i):
        self.done.append(("close", i))
        return True


class Jobs:
    up = ()

    def loaded(self, j):
        return j in self.up


class T(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.d, self.s = d, store.Store(os.path.join(d, "t.db"))
        for x in (
            mock.patch.dict(os.environ, ONCALL_CONFIG=os.path.join(d, "config.json")),
            mock.patch.object(customers, "PATH", os.path.join(d, "customers.json")),
            mock.patch.object(settings, "ROOT", d),
            mock.patch.dict(customers.VPN_GROUPS, {"Acme - Prod": "acme", "Globex - Prod": "globex"}, clear=True),
            mock.patch.dict(customers.CUSTOMERS, {}, clear=True),
            mock.patch.object(desk, "tell", lambda *a: self.told.append(a)),
            mock.patch.object(web, "SVC", None),
        ):
            x.start()
            self.addCleanup(x.stop)
        self.put("config.json", {"slack_post": "off"})
        self.put("customers.json", {"acme": {"title": ["Acme"]}})
        self.told, self.o, self.jobs = [], Ops(), Jobs()
        self.p = mock.Mock(s=self.s, o=self.o, jobs=self.jobs)
        self.k = desk.Desk(self.p, call=lambda *a: None)
        self.s.x(
            "INSERT INTO alerts(id,tiny,priority,customer,title,created,state,verdict) VALUES('a','7','P2','acme','Acme down',1,'done','real')"
        )

    def put(self, n, d):
        with open(os.path.join(self.d, n), "w") as f:
            json.dump(d, f)

    def config(self):
        with open(os.path.join(self.d, "config.json")) as f:
            return json.load(f)

    def draft(self, kind, text="x"):
        self.s.x("INSERT INTO outbox(alert,ts,kind,text) VALUES('a',1,?,?)", kind, text)
        return self.s.one("SELECT MAX(n) n FROM outbox")["n"]

    def status(self, n):
        return self.s.one("SELECT status,detail FROM outbox WHERE n=?", n)

    @mock.patch.object(settings, "absent", lambda: [])  # not every computer has these programs
    def test_the_form_gives_each_number_its_range(self):
        import contextlib, io
        from oncall_agent import click

        with contextlib.redirect_stdout(io.StringIO()) as o:
            click.form(self.k)
        f = {x["key"]: x.get("range") for g in json.loads(o.getvalue())["groups"] for x in g["fields"]}
        self.assertEqual(
            (f["budget_usd"], f["poll_seconds"], f["max_parallel"], f["port"]),
            ([0.1, 1000, 1, "", "$", 2], [10, 60, 5, "sec", "", 0], [1, 99, 1, "", "", 0], None),
        )

    @mock.patch.object(settings, "absent", lambda: [])
    def test_settings_go_through_the_checked_save(self):
        page = self.k.get("/api/settings")
        self.assertTrue(page["off"])
        self.assertEqual(len(page["groups"]), len(settings.GROUPS) + 1)
        r = self.k.post("/api/settings", {"group": "work", "values": {"max_parallel": "3"}, "rev": page["rev"]})
        self.assertEqual((r, self.config()["max_parallel"]), ({"ok": True, "rev": settings.rev(), "off": True}, 3))
        for group, values, why in (
            ("work", {"max_parallel": "100"}, "whole number"),
            ("duty", {"schedule": "Nope"}, "no such schedule"),
            ("work", {"hard_limit_minutes": "3"}, "must end later"),
        ):
            with self.assertRaises((desk.Failed, ValueError, OpsError)) as e:
                self.k.post("/api/settings", {"group": group, "values": values, "rev": settings.rev()})
            self.assertIn(why, str(e.exception))
        with self.assertRaisesRegex(desk.Failed, "changed in the meantime"):
            self.k.post("/api/settings", {"group": "work", "values": {}, "rev": page["rev"]})
        self.assertNotIn(
            "restart",
            self.k.post("/api/settings", {"group": "computer", "values": {"port": "9000"}, "rev": settings.rev()}),
        )

    def test_the_running_service_gets_the_request(self):
        got = []
        k = desk.Desk(self.p, call=lambda *a: got.append(a) or {"ok": True})
        self.assertEqual(
            (k.get("/api/vpn"), k.post("/api/hold", {"on": True}), got),
            ({"ok": True}, {"ok": True}, [("/api/vpn",), ("/api/hold", {"on": True})]),
        )
        self.assertIsNone(self.s.get("hold_vpn"))

    def test_nothing_is_written_while_it_starts_or_stops(self):
        self.jobs.up = (LABEL,)
        for f in (lambda: self.k.get("/api/settings"), lambda: self.k.post("/api/hold", {"on": True})):
            self.assertRaisesRegex(desk.Failed, "does not answer", f)
        self.assertIsNone(self.s.get("hold_vpn"))

    def test_a_repeated_bug_is_answered_while_off(self):
        now = __import__("time").time()

        def bugs(title):
            for i in range(3):
                self.s.x(
                    "INSERT INTO alerts(id,tiny,priority,customer,title,shape,resource,created,seen,started,state,verdict,cost) VALUES(?,?,'P3','acme',?,?,'r',?,?,?,'done','known',1)",
                    f"{title}{i}",
                    f"{title}{i}",
                    title,
                    title,
                    now - i,
                    now - i,
                    now - i,
                )

        for title, do in (("Disk", "mute"), ("Queue", "leave"), ("Cache", "fix")):
            bugs(title)
            (q,) = self.k.get("/api/state")["repeats"]
            self.assertEqual(q["title"], title)
            self.assertEqual(self.k.post("/api/repeat", {"key": q["key"], "do": do}), {"ok": True, "off": True})
            self.assertEqual(self.k.get("/api/state")["repeats"], [])
        (m,) = self.k.get("/api/state")["mutes"]
        self.assertEqual(m["title"], "Disk")
        self.k.post("/api/repeat", {"key": m["key"], "do": "unmute"})
        self.assertEqual(self.k.get("/api/state")["mutes"], [])
        with self.assertRaisesRegex(desk.Failed, "not muted any more"):
            self.k.post("/api/repeat", {"key": m["key"], "do": "unmute"})

    def test_a_control_that_needs_the_service_says_why(self):
        for p in desk.NEEDS_ON:
            self.assertRaisesRegex(desk.Failed, "On-call is off", self.k.post, p, {"id": "a"})
        for p in desk.SWITCH:
            self.assertRaisesRegex(desk.Failed, "switch", self.k.post, p, {})

    def test_alerts_and_switches_that_need_only_the_database(self):
        self.k.post("/api/feedback", {"id": "a", "value": "right"})
        self.k.post("/api/hold", {"on": True})
        self.k.post("/api/expose", {"on": True})
        self.assertEqual(
            (
                self.s.one("SELECT feedback FROM alerts")["feedback"],
                self.s.get("hold_vpn"),
                self.s.get("phone_access"),
                web.EXPOSED["srv"],
            ),
            ("right", True, True, None),
        )
        n = self.draft("command")
        self.k.post("/api/outbox", {"n": n, "done": True})
        self.assertEqual(self.status(n)["status"], "done")
        n = self.draft("close_alert")
        self.k.post("/api/close", {"n": n})
        self.assertEqual((self.status(n)["status"], self.o.done), ("done", [("close", "a")]))

    def test_a_draft_is_finished_before_the_process_ends(self):
        n = self.draft("jira")
        with (
            mock.patch.object(desk.decide, "find", lambda x: x),
            mock.patch.object(desk.decide.jira, "__defaults__", (None, lambda *a: ("OPS-1", None))),
        ):
            self.k.post("/api/jira", {"n": n})
        self.assertEqual(self.status(n), {"status": "done", "detail": "OPS-1"})
        self.put(
            "config.json",
            {"slack_post": "on", "slack": {"team": "T1234567", "user": "U1234567", "channels": ["C1234567"]}},
        )
        n = self.draft("internal_thread", "Known noise, no impact.")
        self.k.svc.slack.run = mock.Mock(side_effect=OSError)
        with self.assertRaisesRegex(desk.Failed, "It did not work"):
            self.k.post("/api/slack", {"n": n})
        self.assertEqual(self.status(n)["status"], "failed")  # "posting" would wait for the next shift

    # ---- the VPN
    def switch(self, on=True, cli=None, **kw):
        t, self.up, self.net = [1000.0], set(), True
        self.t = t

        def run(*a, hidden=False):
            if a[0] == "list-connections":
                return json.dumps([{"profile-name": p, "connection-status": "Connected"} for p in self.up])
            if a[0] == "list-profiles":
                return json.dumps([{"profile-name": p, "auth-type": "cert"} for p in customers.VPN_GROUPS])
            (self.up.add if a[0] == "connect" else self.up.discard)(a[-1])
            return ""

        def sleep(n):
            t[0] += n
            if self.v.looked or self.v.since:
                self.v.guard()

        make = lambda health: (
            setattr(
                self,
                "v",
                vpn.Vpn(
                    self.s,
                    lambda x: None,
                    health,
                    lambda *a: None,
                    now=lambda: t[0],
                    cfg={},
                    cli=run,
                    sleep=lambda n: t.__setitem__(0, t[0] + n),
                    spawn=lambda f: f(),
                    reach=lambda: self.net and not self.cuts,
                    present=lambda: True,
                ),
            )
            or self.v
        )
        self.cuts = kw.get("cuts", False)
        self.s.set("vpn_hand", {"id": "i", "profile": "Acme - Prod", "at": 0})
        if not on:
            self.up.add("Acme - Prod")
        desk.guarded(
            self.s,
            {"id": "i", "profile": "Acme - Prod", "off": not on, "force": False},
            make,
            sleep,
            lambda: t[0],
            lambda f: None,
        )
        return self.s.get("vpn_manual_result")["status"]

    def test_the_guard_stays_as_long_as_in_the_service(self):
        self.assertEqual(self.switch(), "connected")
        self.assertEqual(self.up, {"Acme - Prod"})
        self.assertGreaterEqual(self.t[0], 1000 + vpn.WATCH)
        self.assertIsNone(self.s.get("vpn_hand"))

    def test_a_vpn_that_cuts_the_network_goes_down(self):
        real = vpn.Vpn.take_down

        def down(v, p):
            self.cuts = False
            return real(v, p)

        with mock.patch.object(vpn.Vpn, "take_down", down):
            self.assertEqual(self.switch(cuts=True), "connected")
        self.assertEqual(self.up, set())
        self.assertLess(self.t[0], 1100)
        self.assertIn("cut this computer off", self.s.get("vpn_note")["text"])
        self.assertEqual(len(self.told), 1)

    def test_a_disconnect_needs_no_guard(self):
        self.assertEqual(self.switch(on=False), "disconnected")
        self.assertEqual(self.up, set())
        self.assertLess(self.t[0], 1050)

    def test_without_its_guard_the_vpn_goes_down(self):
        cut = []
        m = {"id": "i", "profile": "Acme - Prod", "off": False}
        desk.supervise(self.s, m, run=lambda a: mock.Mock(returncode=-9), cli=lambda *a: cut.append(a))
        self.assertEqual(cut, [("disconnect", "--profile-name", "Acme - Prod")])
        self.assertEqual(self.s.get("vpn_manual_result")["status"], "failed")
        cut.clear()
        desk.supervise(self.s, m, run=lambda a: mock.Mock(returncode=0), cli=lambda *a: cut.append(a))
        self.assertEqual(cut, [])

    def test_one_switch_at_a_time_and_only_known_profiles(self):
        started = []
        h = desk.HandVpn(self.s, {}, spawn=lambda a, **k: started.append((a, k)))
        os.makedirs(desk.DATA, exist_ok=True)
        self.assertIn("error", h.by_hand("Other", True))
        r = h.by_hand("Acme - Prod", True)
        self.assertTrue(r["ok"])
        self.assertTrue(started[0][1]["start_new_session"])
        self.assertEqual(
            json.loads(started[0][0][-1]), {"id": r["id"], "profile": "Acme - Prod", "off": False, "force": False}
        )
        self.assertIn("still running", h.by_hand("Globex - Prod", True)["error"])
        self.assertEqual(len(started), 1)

    def test_where_the_settings_are(self):
        self.assertFalse(settings.page()["moved"])
        os.mkdir(os.path.join(self.d, "launchd"))
        self.assertTrue(settings.page()["moved"])
        self.assertEqual(settings.page(remote=True)["groups"], [])
        b = {"group": "work", "values": {"max_parallel": "3"}, "rev": settings.rev()}
        svc = self.k.svc
        self.assertIn("in Herdr", settings.save(svc, b, remote=True)["error"])
        self.assertTrue(settings.save(svc, b)["ok"])
        settings.save(svc, {"group": "computer", "values": {"web_settings": "true"}, "rev": settings.rev()})
        self.assertIs(self.config()["web_settings"], True)
        self.assertFalse(settings.page()["moved"])
        phone = {g["id"] for g in settings.page(remote=True)["groups"]}
        self.assertEqual(phone, {g["id"] for g in settings.GROUPS if not g["laptop"]})
        self.assertNotIn("computer", phone)

    def test_each_group_says_when_a_change_counts(self):
        self.assertEqual(
            set(settings.USED), {g["id"] for g in settings.GROUPS} | {"customer"}
        )  # a new group needs its own two texts, on and off
        self.assertTrue(all(len(g["used"]) == 2 for g in self.k.get("/api/settings")["groups"]))

    def test_a_new_schedule_is_read_at_the_next_tick(self):
        self.s.set("shift_next", 9e9)
        save = lambda v: self.k.post("/api/settings", {"group": "duty", "values": v, "rev": settings.rev()})
        save({"poll_seconds": "30"})
        self.assertEqual(self.s.get("shift_next"), 9e9)
        save({"schedule": "Other"})
        self.assertEqual(self.s.get("shift_next"), 0)

    def test_errors_end_the_command(self):
        with mock.patch("sys.stdin", io.StringIO("{}")), self.assertRaises(SystemExit) as e:
            desk.main(["post", "/api/restart"], self.k)
        self.assertIn("nothing to restart", str(e.exception))


if __name__ == "__main__":
    unittest.main()
