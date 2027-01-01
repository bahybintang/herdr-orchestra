import json, os, tempfile, unittest
from types import SimpleNamespace
from tests import EXAMPLE

os.environ["ONCALL_CUSTOMERS"] = EXAMPLE
os.environ["ONCALL_DB"] = os.path.join(tempfile.mkdtemp(), "x.db")
from oncall_agent import grouping, service
from oncall_agent.ops import OpsError
from oncall_agent.store import Store

service.REPORTS = tempfile.mkdtemp()


class Fake:
    def __init__(self):
        self.a, self.log, self.oncall, self.down, self.rules = {}, [], True, False, "normal"

    def add(self, i, p="P1", msg='[Acme] ALARM: "x-1"', t=0):
        self.a[i] = dict(
            id=i,
            tinyId=i,
            priority=p,
            message=msg,
            status="open",
            acknowledged=False,
            createdAt="2026-12-27T12:00:00Z",
            integration={"name": "Acme Amazon SNS"},
        )

    def _d(self):
        if self.down:
            raise OpsError("down")

    def key(self, w):
        return "k"

    def on_call_ids(self, s):
        self._d()
        return ["me"] if self.oncall else ["other"]

    def alerts(self, q):
        self._d()
        return [dict(x) for x in self.a.values()]

    def alert(self, i):
        self._d()
        return dict(self.a[i])

    def look(self, i):
        return self.alert(i)

    def note(self, i, t):
        return True

    def ack(self, i):
        self._d()
        self.a[i]["acknowledged"] = True
        self.log.append(("ack", i))
        return True

    def unack(self, i, w):
        self._d()
        self.a[i]["acknowledged"] = False
        self.log.append(("unack", i))
        return True

    def call_user(self, u, i, w):
        self._d()
        self.a[i]["acknowledged"] = False
        self.log.append(("call", i))
        return True

    def received(self, u, i, t):
        self._d()
        return getattr(self, "phone", True)

    def push(self, u, i):
        self._d()
        self.log.append(("push", i))
        return True

    def enter_duty(self, u, d):
        self.rules = "delayed"

    def leave_duty(self, u):
        self._d()
        self.rules = "normal"
        return True


class T(unittest.TestCase):
    def setUp(self):
        self.t = service.ts("2026-12-27T12:00:10Z")
        p = os.path.join(tempfile.mkdtemp(), "t.db")
        self.s, self.o, self.started, self.notes = Store(p), Fake(), [], []
        self.s.set("uid", "me")
        self.s.set("enabled", {"on": True})
        self.v = service.Service(
            self.s,
            self.o,
            launch=lambda r: self.started.append(r["id"]),
            notifier=lambda *a: self.notes.append(a),
            clock=lambda: self.t,
        )

    def go(self, sec=0):
        self.t += sec
        self.v.tick()
        self.v.step()
        self.v.beat()

    def verdict(self, i, v):
        self.s.update(i, verdict=v, summary="s", severity="SEV2", confidence="high")
        self.v.ended(i)

    def st(self, i):
        return self.s.one("SELECT * FROM alerts WHERE id=?", i)

    def test_a_long_silence_is_remembered(self):
        self.v.beat()
        self.go(100)
        self.assertIsNone(self.s.get("gap"))
        a = self.t
        self.t += 3600
        self.v.beat()
        self.assertEqual(self.s.get("gap"), {"from": a, "to": a + 3600})
        self.go(20)
        self.assertEqual(self.s.get("gap")["to"], a + 3600)

    def test_silence_while_switched_off_is_no_gap(self):
        self.v.beat()
        self.s.set("enabled", {"on": False})
        self.t += 3600
        self.v.beat()
        self.assertIsNone(self.s.get("gap"))

    def test_shift_times(self):
        from oncall_agent.ops import Ops

        p = lambda a, b, who="me": {
            "startDate": f"2026-12-{a}:00:00Z",
            "endDate": f"2026-12-{b}:00:00Z",
            "recipient": {"id": who},
        }
        o, now = Ops(), service.ts("2026-12-27T12:00:00Z")
        get = lambda *rot: (
            setattr(o, "call", lambda *a, **k: {"data": {"finalTimeline": {"rotations": list(rot)}}}),
            o.shift("me", "S", now),
        )[1]
        z = lambda t: service.ts(f"2026-12-{t}:00:00Z")
        self.assertEqual(
            get(
                {}, {"periods": [p("27T07", "27T15"), p("28T07", "28T15")]}, {"periods": [p("27T15", "27T23", "other")]}
            ),
            {"from": z("27T07"), "to": z("27T15")},
        )
        self.assertEqual(
            get({"periods": [p("27T07", "27T15")]}, {"periods": [p("27T15", "27T23")]}),
            {"from": z("27T07"), "to": z("27T23")},
        )
        self.assertEqual(
            get({"periods": [p("27T01", "27T07"), p("28T07", "28T15")]}), {"from": z("28T07"), "to": z("28T15")}
        )
        self.assertIsNone(get({"periods": [{"startDate": "2026-12-27T07:00:00Z", "endDate": "2026-12-27T15:00:00Z"}]}))

    def test_unreadable_shift_does_not_stay_old(self):
        self.s.set("shift", {"from": 1, "to": 2})
        self.o.shift = lambda *a: self.o._d()
        self.o.down = True
        self.v.read_shift()
        self.assertIsNone(self.s.get("shift"))

    def test_noise_is_silent(self):
        self.o.add("1", "P2")
        self.go()
        self.assertEqual(self.started, ["1"])
        self.verdict("1", "noise")
        self.go(3600)
        self.assertEqual(self.o.log, [("ack", "1")])
        self.assertEqual(self.notes, [])

    def test_real_calls_once_and_stays_unacked(self):
        self.o.add("1", "P3")
        self.go()
        self.s.update("1", verdict="real", summary="down")
        self.go(2)
        self.go(2)
        self.assertEqual(self.o.log.count(("call", "1")), 1)
        self.v.ended("1")
        self.go(301)
        self.go(60)
        self.assertEqual(self.o.log.count(("ack", "1")), 1)
        self.assertFalse(self.o.a["1"]["acknowledged"])
        self.assertIsNone(self.st("1")["answered"])

    def test_a_page_is_sent_again_until_the_phone_confirms_it(self):
        n = lambda: self.o.log.count(("push", "1"))
        bad = lambda: self.s.get("health", {}).get("Page not delivered")
        self.o.phone = False
        self.o.add("1")
        self.go()
        self.verdict("1", "real")
        self.go(12)
        self.assertEqual((n(), bad()), (0, None))
        self.go(20)
        self.assertEqual(n(), 1)
        self.assertIn("#1", bad())
        self.go(12)
        self.assertEqual(n(), 1)
        self.go(20)
        self.assertEqual(n(), 2)
        self.o.phone = True
        self.go(12)
        self.assertIsNone(bad())
        self.go(90)
        self.assertEqual(n(), 2)

    def test_an_answer_ends_the_repeats(self):
        self.o.phone = False
        self.o.add("1")
        self.go()
        self.verdict("1", "real")
        self.go(40)
        self.assertEqual(self.o.log.count(("push", "1")), 1)
        self.o.a["1"]["acknowledged"] = True
        self.go(40)
        self.assertEqual(self.o.log.count(("push", "1")), 1)
        self.assertIsNone(self.s.get("health", {}).get("Page not delivered"))

    def test_answered_is_not_handed_back(self):
        self.o.add("1")
        self.go()
        self.verdict("1", "real")
        self.o.a["1"]["acknowledged"] = True
        self.go(20)
        self.assertTrue(self.st("1")["answered"])
        self.s.set("enabled", {"on": False})
        self.go(5)
        self.assertNotIn(("unack", "1"), self.o.log)

    def test_answered_page_is_settled_when_the_alert_closes(self):
        self.o.add("1")
        self.go()
        self.verdict("1", "real")
        self.o.a["1"]["acknowledged"] = True
        self.go(20)
        self.go(70)
        self.assertIsNone(self.st("1")["settled"])
        self.o.a["1"]["status"] = "closed"
        self.go(70)
        self.assertTrue(self.st("1")["settled"])

    def test_joined_alerts_do_not_stay_silent_when_the_lead_ends_early(self):
        self.o.add("1")
        self.go()
        self.s.x(
            "INSERT INTO alerts(id,tiny,priority,customer,title,created,seen,acked,state,lead) VALUES('2','2','P2','Acme','x',0,0,0,'queued','1')"
        )
        self.v.release(self.st("1"), "stopped")
        r = self.st("2")
        self.assertIsNone(r["lead"])
        self.assertEqual(r["state"], "queued")
        self.assertGreater(r["acked"], 0)

    def test_a_p1_is_paged_in_time_when_its_vpn_cuts_the_network(self):
        """The VPN connects, a little later the network is gone, and without the guard a P1 would stay silent."""

        def run(guarded):
            self.setUp()
            up, v, down = {"Acme - Prod"}, self.v.vpn, []

            def cli(*a, **k):
                if a[0] == "disconnect":
                    up.discard(a[-1])
                return json.dumps([{"profile-name": p, "connection-status": "Connected"} for p in up])

            v.cli, v.sleep = cli, lambda n: setattr(self, "t", self.t + n)
            v.present = lambda: True
            v.reach = lambda: not self.o.down
            self.s.set("vpn_original", {"mine": ["Acme - Prod"], "down": []})
            self.o.add("1")
            self.go()
            t = self.t
            for _ in range(130):
                self.o.down = bool(up) and self.t - t > 120
                down.append(self.o.down)
                v.reach = lambda: not (up and self.t - t > 120)
                if guarded:
                    v.guard()
                self.o.down = bool(up) and self.t - t > 120
                self.go(5)
            return (
                self.o.log.count(("call", "1")) + self.o.log.count(("unack", "1")),
                (self.st("1")["paged"] or 0) - t,
                sum(down) * 5,
            )

        n, after, dark = run(True)
        self.assertEqual(n, 1)
        self.assertLess(after, 330)
        self.assertLess(dark, 20)
        self.assertEqual(run(False)[0], 0)  # without the guard nothing goes out in all this time

    def test_a_page_is_handed_back_later_when_opsgenie_is_down(self):
        self.o.add("1")
        self.go()
        self.o.down = True
        self.verdict("1", "real")
        self.assertEqual(self.st("1")["state"], "releasing")
        self.o.down = False
        self.go(5)
        self.assertEqual(self.st("1")["state"], "released")
        self.assertIn(("unack", "1"), self.o.log)

    def test_a_page_that_fails_is_marked(self):
        self.o.add("1")
        self.go()
        self.o.call_user = lambda *x: False
        self.verdict("1", "real")
        r = self.st("1")
        self.assertTrue(r["page_failed"])
        self.assertEqual(r["state"], "released")
        self.assertIn(("unack", "1"), self.o.log)

    def test_unsure(self):
        self.v.cfg["group_pages"] = False
        for i, p in (("1", "P1"), ("2", "P2"), ("3", "P3")):
            self.o.add(i, p, f'[Acme] ALARM: "{"abc"[int(i) - 1]}"')
        self.go()
        [self.verdict(i, "unsure") for i in "123"]
        self.assertEqual({i for k, i in self.o.log if k == "call"}, {"1", "2"})
        self.assertEqual(self.notes[-1][0], "P3 could not be checked")

    def test_deadlines(self):
        self.o.add("1", "P1")
        self.o.add("2", "P2", "[Acme] other")
        self.go()
        self.go(301)
        self.assertIn(("call", "1"), self.o.log)
        self.assertNotIn(("call", "2"), self.o.log)
        self.go(700)
        self.assertIn(("call", "2"), self.o.log)

    def test_not_primary_or_off(self):
        self.o.oncall = False
        self.o.add("1")
        self.go()
        self.assertEqual((self.o.log, self.o.rules), ([], "normal"))

    def test_shift_end_releases(self):
        self.o.add("1")
        self.go()
        self.assertEqual(self.o.rules, "delayed")
        self.o.oncall = False
        self.go(60)
        self.assertIn(("unack", "1"), self.o.log)
        self.assertEqual(self.o.rules, "normal")
        self.assertEqual(self.st("1")["state"], "released")

    def test_until(self):
        self.s.set("enabled", {"on": True, "until": self.t + 100})
        self.go()
        self.go(120)
        self.assertEqual(self.o.rules, "normal")

    def test_override_on_works_without_the_shift_and_ends(self):
        self.o.oncall = False
        self.s.set("enabled", {"on": True, "force": True, "until": self.t + 600, "then": "auto"})
        self.o.add("1")
        self.go()
        self.assertEqual((self.o.rules, self.started != []), ("delayed", True))
        self.go(700)
        self.assertEqual((self.o.rules, self.s.get("enabled")), ("normal", {"on": True}))

    def test_override_off_ends_by_itself(self):
        self.s.set("enabled", {"on": False, "until": self.t + 600, "then": "auto"})
        self.go()
        self.assertEqual(self.o.rules, "normal")
        self.go(700)
        self.go()
        self.assertEqual(self.o.rules, "delayed")
        self.s.set("enabled", {"on": False})
        self.go()
        self.go(9999)
        self.assertEqual(self.o.rules, "normal")  # a plain stop has no end

    def test_person_acked(self):
        self.o.add("1")
        self.o.a["1"]["acknowledged"] = True
        self.go()
        self.assertEqual((self.started, self.st("1")["state"]), ([], "taken"))

    def test_low_priority_ignored(self):
        self.o.add("1", "P4")
        self.go()
        self.assertIsNone(self.st("1"))

    def test_burst_joins(self):
        for i in "123456":
            self.o.add(i, "P3", f'[Acme] ALARM: "node-{i}"')
        self.go()
        self.assertEqual(len(self.started), 1)
        self.verdict(self.started[0], "real")
        self.assertEqual(sum(k == "call" for k, _ in self.o.log), 1)
        self.assertTrue(all(self.st(i)["state"] == "done" for i in "123456"))

    def test_p1_does_not_join_p3(self):
        self.o.add("1", "P3")
        self.go()
        self.o.add("2", "P1")
        self.go(20)
        self.assertEqual(self.started, ["1", "2"])

    def test_p1_jumps_full_queue(self):
        for i in range(8):
            self.o.add(str(i), "P3", f"[Acme] {'abcdefgh'[i]} alert")
        self.go()
        self.assertEqual(len(self.started), 4)
        self.o.add("9", "P1", "[Acme] big")
        self.go(20)
        self.assertEqual(self.started[-1], "9")

    def test_agent_crash_twice(self):
        self.o.add("1", "P2")
        self.go()
        self.v.ended("1", "limit")
        self.go(2)
        self.assertEqual(self.started, ["1", "1"])
        self.v.ended("1", "limit")
        self.assertIn(("call", "1"), self.o.log)

    def test_watchdog(self):
        self.o.add("1")
        self.go()
        self.assertFalse(service.watchdog(self.s, self.o, self.t + 60))
        n = service.notify
        service.notify = lambda *a: None
        try:
            self.assertTrue(service.watchdog(self.s, self.o, self.t + 200))
        finally:
            service.notify = n
        self.assertIn(("unack", "1"), self.o.log)
        self.assertEqual(self.o.rules, "normal")

    def test_opsgenie_down_during_release_retries(self):
        self.o.add("1")
        self.go()
        self.o.down = True
        self.s.set("enabled", {"on": False})
        self.go(5)
        self.assertEqual(self.st("1")["state"], "releasing")
        self.o.down = False
        self.go(5)
        self.assertIn(("unack", "1"), self.o.log)
        self.assertEqual(self.o.rules, "normal")

    def test_failed_ack_is_ours_and_tried_again(self):
        real = self.o.ack
        self.o.ack = lambda i: False
        self.o.add("1")
        self.go()
        self.assertEqual(self.s.one("SELECT todo FROM refs WHERE id='1'")["todo"], "join")
        self.o.ack = real
        self.go(20)
        self.assertIsNone(self.s.one("SELECT todo FROM refs WHERE id='1'")["todo"])
        self.assertEqual(self.started, ["1"])

    def test_the_cost_limit_pages_and_never_starts_again(self):
        for p in ("P1", "P2", "P3"):
            self.setUp()
            self.o.add("1", p)
            self.go()
            self.v.ended("1", grouping.BROKE)
            self.assertEqual(
                (self.o.log.count(("call", "1")), self.started, self.st("1")["verdict"], self.st("1")["state"]),
                (1, ["1"], "unsure", "done"),
                p,
            )

    def test_the_answer_of_the_cli_at_the_cost_limit(self):
        for more in ({"is_error": True}, {"is_error": False}):
            self.setUp()
            self.o.add("1", "P3")
            self.go()
            p = SimpleNamespace(
                stdin=SimpleNamespace(write=lambda *a: None, close=lambda: None),
                stdout=[
                    json.dumps({"type": "result", "subtype": "error_max_budget_usd", "total_cost_usd": 8.01, **more})
                ],
                wait=lambda: None,
            )
            self.v.read_agent("1", p, "x")
            self.assertEqual((self.o.log.count(("call", "1")), self.st("1")["cost"], self.started), (1, 8.01, ["1"]))

    def test_mail_is_unknown_customer(self):
        self.o.add("1", "P2", "RE: Acme VPN is down")
        self.o.a["1"]["integration"]["name"] = "Email - Inbox"
        self.go()
        self.assertEqual(self.st("1")["customer"], "unknown")


if __name__ == "__main__":
    unittest.main()
