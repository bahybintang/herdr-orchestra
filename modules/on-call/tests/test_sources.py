"""Opsgenie and PagerDuty together. In doubt the engineer is paged: each test of a failure ends with a phone that rings, or with an alert that notifies by itself."""

import contextlib, io, os, tempfile, threading, time, unittest, urllib.error
from unittest import mock
from tests import EXAMPLE

os.environ["ONCALL_CUSTOMERS"] = EXAMPLE
os.environ["ONCALL_DB"] = os.path.join(tempfile.mkdtemp(), "x.db")
from oncall_agent import answer, handover, ops, pagerduty, power, service, sources, web
from oncall_agent.ops import OpsError
from oncall_agent.pagerduty import iso
from oncall_agent.store import DEFAULTS, Store
from tests.fake_pagerduty import ME, FakePager
from tests.test_service import Fake

service.REPORTS = tempfile.mkdtemp()
KEY = "0123456789abcdef" * 3


class Og(Fake):
    """Opsgenie with a key for each alert and links between time and phone."""

    def new(self, i, t, p="P2", key=KEY, msg="[Acme] x is down"):
        self.add(i, p, msg)
        self.a[i].update(createdAt=iso(t), alias=key)

    def close(self, i):
        self._d()
        self.a[i]["status"] = "closed"
        return True

    def snooze(self, i, u):
        self._d()
        self.log.append(("snooze", i))
        return True

    def shift(self, u, s, now):
        self._d()
        return getattr(self, "sh", None)

    def leave_duty(self, u):
        self._d()
        self.rules = "normal"
        self.log.append(("rules back",))
        return True


class T(unittest.TestCase):
    def setUp(self):
        self.t = float(service.ts("2026-12-30T12:00:00Z"))
        p = os.path.join(tempfile.mkdtemp(), "t.db")
        clock = lambda: self.t
        for m in ("oncall_agent.pagerduty.time.time",):
            mk = mock.patch(m, clock)
            mk.start()
            self.addCleanup(mk.stop)
        self.s, self.og, self.pd, self.started, self.notes = Store(p), Og(), FakePager(clock), [], []
        self.s.set("uid", "me")
        self.s.set("enabled", {"on": True})
        self.o = sources.Sources(self.s, {"opsgenie": self.og, "pagerduty": self.pd}, clock)
        self.v = service.Service(
            self.s,
            self.o,
            launch=lambda r: self.started.append(r["id"]),
            notifier=lambda *a: self.notes.append(a),
            clock=clock,
        )
        self.v.cfg.update(pagerduty_on=True, schedule="SRE Schedule")
        self.o.cfg = lambda: self.v.cfg

    def go(self, sec=0, step=10):
        end = self.t + sec
        while True:
            self.pd.turn()
            self.v.tick()
            self.v.step()
            self.v.beat()
            if self.t >= end:
                return
            self.t = min(self.t + step, end)

    def verdict(self, i, v):
        self.s.update(i, verdict=v, summary="s", severity="SEV2", confidence="high")
        self.v.ended(i)

    def st(self, i):
        return self.s.one("SELECT * FROM alerts WHERE id=?", i)

    def ref(self, i):
        return self.s.one("SELECT * FROM refs WHERE id=?", i)

    def health(self, k):
        return self.s.get("health", {}).get(k)

    def n(self, log, *e):
        return log.log.count(e)

    def silent(self, i):
        return self.pd.i[i]["status"] == "acknowledged" and not self.pd.i[i]["wake"]

    def both(self, first="og", gap=1, **k):
        """The same alert in both tools, seen in the same round."""
        self.og.new("1", self.t)
        self.pd.add("Q1", KEY, at=self.t + gap, **k)
        self.go()

    # ---- PagerDuty alone
    def only_pd(self):
        self.v.cfg["opsgenie_on"] = False

    def test_pagerduty_alone_investigates_and_stays_quiet(self):
        self.only_pd()
        self.pd.add("Q1")
        self.go()
        self.assertEqual(self.started, ["pd-Q1"])
        self.assertEqual((self.st("pd-Q1")["tiny"], self.st("pd-Q1")["customer"]), ("PD101", "acme"))
        self.verdict("pd-Q1", "noise")
        self.go(86400, 600)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 0)
        self.assertTrue(self.silent("Q1"))
        self.assertEqual(self.og.log, [])

    def test_a_page_rings_and_an_answer_ends_it(self):
        self.only_pd()
        self.pd.add("Q1")
        self.go()
        self.verdict("pd-Q1", "real")
        self.go(50)
        self.assertIsNone(self.st("pd-Q1")["answered"])  # the snooze runs: not an answer
        self.go(90)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
        self.assertIn("cannot say whether the phone got it", str(self.s.q("SELECT text FROM events")))
        self.assertIsNone(self.health("Page not delivered"))
        self.pd.put("Q1", status="acknowledged")
        self.go(20)
        self.assertTrue(self.st("pd-Q1")["answered"])
        self.go(3600, 60)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
        self.assertTrue(self.silent("Q1"))

    def test_an_answer_before_it_rings_counts(self):
        self.only_pd()
        self.pd.add("Q1")
        self.go()
        self.verdict("pd-Q1", "real")
        self.t += 20
        self.assertEqual(answer.take(self.s, self.o, "pd-Q1"), {"ok": True})
        self.go(600)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 0)

    def test_a_page_never_restarts_the_escalation(self):
        self.only_pd()
        self.pd.add("Q1")
        self.go()
        self.verdict("pd-Q1", "real")
        n = len(self.pd.log)
        self.go(1500)
        self.assertEqual([x for x in self.pd.log[n:] if x[0] in ("ack", "snooze", "mine", "policy")], [])
        self.assertEqual(self.pd.i["Q1"]["status"], "triggered")

    def test_no_app_alert_sent_is_said(self):
        self.only_pd()
        self.pd.add("Q1")
        self.go()
        self.pd.delay = None
        self.verdict("pd-Q1", "real")
        self.go(200)
        self.assertIn("#PD101", self.health("Page not delivered"))

    def test_a_dead_computer_rings_by_itself(self):
        self.only_pd()
        self.pd.add("Q1", p="P1")
        self.go()
        self.assertIn(("snooze", "Q1", 900), self.pd.log)
        self.t += 961
        self.pd.turn()
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)  # nothing of the agent ran

    def test_a_long_investigation_keeps_it_quiet(self):
        self.only_pd()
        self.v.cfg.update(hard_limit_minutes=60, deadline_minutes={"P1": 5, "P2": 15, "P3": 50})
        self.pd.add("Q1", p="P3")
        self.go(3300, 20)
        self.v.cfg["deadline_minutes"]["P3"] = 58
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 0)

    def test_who_unacknowledged_it_wants_it_to_ring(self):
        self.only_pd()
        self.pd.add("Q1", p="P3")
        self.go()
        self.pd.i["Q1"].update(status="triggered", since=self.t, wake=None)
        self.verdict("pd-Q1", "noise")
        self.go(90)
        self.assertEqual(self.pd.i["Q1"]["status"], "triggered")

    def test_an_acknowledgement_timeout_rings_when_it_is_judged(self):
        self.only_pd()
        self.pd.add("Q1")
        self.go()
        self.verdict("pd-Q1", "noise")
        self.go(30)
        self.pd.i["Q1"].update(status="triggered", since=self.t)
        self.go(120)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)

    def test_only_high_urgency_and_only_my_policies(self):
        self.only_pd()
        self.pd.add("Q1", urgency="low")
        self.pd.add("Q2", policy="POTHER")
        self.go()
        self.assertEqual((self.started, self.pd.log), ([], []))

    def test_levels(self):
        f = lambda **k: (self.pd.add("X", **k), self.pd.full("pd-X"))[1]["priority"]
        self.assertEqual(
            [
                f(p="P1"),
                f(p="P4"),
                f(details={}, sev="critical"),
                f(details={}, sev="error"),
                f(details={}, service="acme-prod-p3"),
                f(details={"AlarmName": "db-critical"}),
                f(urgency="low"),
            ],
            ["P1", "P3", "P2", "P3", "P3", "P1", "P4"],
        )

    def test_unreadable_details_do_not_hide_an_incident(self):
        self.only_pd()
        self.pd.refuse.add(("GET", "alerts"))
        self.pd.add("Q1", sev="error")
        self.go()
        self.assertEqual((self.started, self.st("pd-Q1")["priority"]), (["pd-Q1"], "P2"))

    def test_a_strange_answer_is_a_failure_and_no_crash(self):
        self.pd.call = lambda *a, **k: {"what": 1}
        self.og.new("1", self.t)
        self.go()
        self.assertEqual(self.started, ["1"])
        self.assertFalse((self.s.get("duty")).get("pagerduty"))

    def test_taken_by_a_person(self):
        self.only_pd()
        self.pd.add("Q1")
        self.pd.i["Q1"]["status"] = "acknowledged"
        self.go()
        self.assertEqual((self.started, self.st("pd-Q1")["state"]), ([], "taken"))

    def test_a_colleague_takes_it_while_it_rings(self):
        """Then it is theirs: not paged again, not taken back, also not when on-call stops."""
        for direct in (False, True):
            self.setUp()
            if direct:
                self.direct(9000)
            else:
                self.only_pd()
                self.pd.add("Q1")
                self.go()
            self.verdict("pd-Q1", "real")
            self.go(130)
            self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
            self.pd.take("Q1")
            n = len(self.pd.log)
            self.go(900)
            self.s.set("enabled", {"on": False})
            self.go(900)
            self.assertTrue(self.st("pd-Q1")["answered"])
            self.assertEqual((self.pd.log[n:], self.o.left()), ([], []))
            self.assertEqual(self.pd.i["Q1"]["assignments"], [{"assignee": {"id": "POTHER"}}])

    # ---- duty
    def test_no_app_alert_rule_means_no_duty_there(self):
        self.pd.delay = None
        self.pd.add("Q1", title="[Acme] disk full")
        self.og.new("2", self.t, key="other-key")
        self.go()
        self.assertEqual((self.started, self.v.on()), (["2"], ["opsgenie"]))
        self.assertIn("no app alert", self.health("PagerDuty set-up"))
        self.assertEqual(self.pd.log, [])
        self.pd.delay = 1
        self.go(310)
        self.assertIn("pd-Q1", self.started)
        self.assertIsNone(self.health("PagerDuty set-up"))

    def test_an_immediate_rule_is_said(self):
        self.pd.delay = 0
        self.go()
        self.assertIn("rings once", self.health("PagerDuty set-up"))
        self.assertEqual(self.v.on(), ["opsgenie", "pagerduty"])

    def test_primary_in_one_tool_only(self):
        self.og.oncall = False
        self.og.new("1", self.t, key="a-different-key")
        self.pd.add("Q1")
        self.go()
        self.assertEqual((self.started, self.og.rules, self.og.log), (["pd-Q1"], "normal", []))
        self.assertEqual(
            [(x["id"], x["duty"], x["primary"]) for x in sources.view(self.s, self.v.cfg)],
            [("opsgenie", False, False), ("pagerduty", True, True)],
        )

    def test_the_shift_ends_in_one_tool_first(self):
        self.both()
        self.pd.add("Q2", "k" * 40, title="[Acme] other")
        self.go()
        self.pd.oncall = False
        self.go(60)
        self.assertEqual(self.v.on(), ["opsgenie"])
        self.go(130)
        self.assertEqual([self.n(self.pd, "rings", i) for i in ("Q1", "Q2")], [1, 1])
        self.assertEqual(
            (self.st("1")["state"], self.st("pd-Q2")["state"], self.og.rules), ("investigating", "released", "delayed")
        )
        self.assertNotIn(("unack", "1"), self.og.log)
        self.og.oncall = False
        self.go(60)
        self.assertIn(("unack", "1"), self.og.log)
        self.assertEqual((self.og.rules, self.s.get("on_duty")), ("normal", False))
        self.assertEqual(self.n(self.pd, "rings", "Q1"), 1)

    def test_on_now_outside_the_shift_pages_and_goes_back(self):
        self.only_pd()
        self.pd.oncall = False
        self.s.set("enabled", {"on": True, "force": True, "until": self.t + 9000})
        self.pd.add("Q1")
        self.pd.i["Q1"]["assignments"] = [{"assignee": {"id": "POTHER"}}]
        self.go()
        self.verdict("pd-Q1", "real")
        self.assertIn(("mine", "Q1"), self.pd.log)
        self.go(300)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
        self.assertNotIn(("policy", "Q1"), self.pd.log)
        self.go(400)
        self.assertEqual(self.n(self.pd, "policy", "Q1"), 1)

    def test_an_answered_page_is_not_given_back(self):
        self.only_pd()
        self.pd.oncall = False
        self.s.set("enabled", {"on": True, "force": True, "until": self.t + 9000})
        self.pd.add("Q1")
        self.pd.i["Q1"]["assignments"] = []
        self.go()
        self.verdict("pd-Q1", "real")
        self.go(150)
        answer.take(self.s, self.o, "pd-Q1")
        self.go(900)
        self.assertNotIn(("policy", "Q1"), self.pd.log)

    # ---- one tool is dead
    def test_pagerduty_dead_stops_nothing(self):
        for why in ("the key is refused (HTTP 401)", "timed out"):
            self.setUp()
            self.pd.down = why
            self.og.new("1", self.t)
            self.go()
            self.assertEqual(self.started, ["1"])
            self.verdict("1", "real")
            self.go(700)
            self.assertEqual(self.n(self.og, "call", "1"), 1)
            self.assertIn(why.split(" (")[0], self.health("PagerDuty"))
            self.og.oncall = False
            self.go(60)
            self.assertEqual((self.og.rules, self.s.get("on_duty")), ("normal", False))

    def test_opsgenie_dead_stops_nothing(self):
        self.go()
        self.og.down = True
        self.pd.add("Q1")
        self.go(700)
        self.assertEqual(self.started, ["pd-Q1"])
        self.assertTrue(self.health("Opsgenie"))
        self.verdict("pd-Q1", "real")
        self.go(150)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)

    def test_opsgenie_dies_with_a_shared_alert_and_the_page_goes_through_pagerduty(self):
        self.both()
        self.og.down = True
        self.verdict("1", "real")
        self.assertFalse(self.st("1")["page_failed"])
        self.go(130)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
        self.og.down = False
        self.pd.put("Q1", status="acknowledged")
        self.go(60)
        self.assertTrue(self.st("1")["answered"])
        self.assertTrue(self.og.a["1"]["acknowledged"])

    def test_opsgenie_dies_after_the_page(self):
        self.og.phone = False
        self.both()
        self.verdict("1", "real")
        self.go(10)
        self.og.down = True
        self.go(260)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)

    def test_a_confirmed_page_is_not_doubled_when_opsgenie_goes_silent(self):
        self.both()
        self.verdict("1", "real")
        self.go(20)
        self.og.down = True
        self.go(600)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 0)

    def test_both_dead_keeps_trying(self):
        self.both()
        self.og.down = True
        self.pd.down = "timed out"
        self.verdict("1", "real")
        self.go(60)
        self.assertEqual(self.st("1")["state"], "releasing")
        self.pd.down = None
        self.go(200)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
        self.og.down = False
        self.go(40)
        self.assertIn(("unack", "1"), self.og.log)
        self.assertEqual(self.st("1")["state"], "released")

    def test_a_dead_tool_is_not_asked_all_the_time(self):
        n = []
        self.go()
        real = self.pd.call

        def call(*a, **k):
            n.append((self.t, getattr(ops.SHORT, "on", False)))
            raise OpsError("timed out")

        self.pd.call = call
        self.go(60, 2)
        self.pd.call = real
        self.assertLess(len(n), 12)
        self.assertTrue(all(short for _, short in n[2:]))
        self.go(40)
        self.assertFalse(getattr(ops.SHORT, "on", False))
        self.assertIsNone(self.health("PagerDuty"))

    # ---- the same alert in both
    def test_one_alert_one_investigation_one_page(self):
        self.both()
        self.assertEqual(self.started, ["1"])
        self.assertIsNone(self.st("pd-Q1"))
        self.assertEqual([r["source"] for r in sources.listed(self.s, "1")], ["opsgenie", "pagerduty"])
        self.verdict("1", "real")
        self.go(900)
        self.assertEqual((self.n(self.og, "call", "1"), self.n(self.pd, "phone", "Q1")), (1, 0))
        self.assertTrue(self.silent("Q1"))
        self.assertIsNone(self.st("1")["answered"])  # the silent copy is ours, not an answer

    def test_pagerduty_first(self):
        self.pd.add("Q1", KEY)
        self.go()
        self.og.new("1", self.t + 5)
        self.go(20)
        self.assertEqual(self.started, ["pd-Q1"])
        self.assertIn(("ack", "1"), self.og.log)
        self.verdict("pd-Q1", "real")
        self.assertEqual(self.n(self.og, "call", "1"), 1)

    def test_an_answer_counts_in_both(self):
        self.og.phone = False
        self.both()
        self.verdict("1", "real")
        self.go(200)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
        self.og.a["1"]["acknowledged"] = True
        self.go(20)
        self.assertTrue(self.st("1")["answered"])
        self.assertTrue(self.silent("Q1"))

    def test_no_phone_confirmed_so_the_other_tool_pages_too(self):
        self.og.phone = False
        self.both()
        self.verdict("1", "real")
        self.go(50)
        self.assertEqual(self.n(self.pd, "rings", "Q1"), 0)
        self.go(150)
        self.assertEqual((self.n(self.pd, "phone", "Q1"), self.n(self.og, "push", "1") > 1), (1, True))

    def test_the_paging_tool_closes_it_and_the_other_does_not(self):
        self.both()
        self.verdict("1", "real")
        self.go(20)
        self.og.a["1"]["status"] = "closed"
        self.go(140)
        self.assertIsNone(self.st("1")["answered"])
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
        self.pd.put("Q1", status="resolved")
        self.go(20)
        self.assertTrue(self.st("1")["settled"])

    def test_closed_in_one_is_not_closed(self):
        self.both()
        self.verdict("1", "unsure")
        self.setUp()
        self.both()
        self.og.a["1"]["status"] = "closed"
        self.assertEqual(self.o.look("1")["status"], "open")
        self.pd.down = "timed out"
        with self.assertRaises(OpsError):
            self.o.look("1")

    def test_the_answer_is_named_and_tried_again_where_it_failed(self):
        self.both()
        self.verdict("1", "real")
        self.pd.down = "timed out"
        r = answer.take(self.s, self.o, "1")
        self.assertTrue(r["ok"])
        self.assertIn("PagerDuty did not confirm it yet", r["warn"])
        self.assertEqual(self.ref("pd-Q1")["todo"], "ack")
        self.pd.down = None
        self.go(40)
        self.assertIsNone(self.ref("pd-Q1")["todo"])
        self.assertTrue(self.silent("Q1"))

    def test_no_twin_when_it_is_not_certain(self):
        for k, og, pd in (
            ("key", {"key": "alarm-one-long"}, {"key": "alarm-two-long"}),
            ("short end", {"key": "acme-prod-abcdef0123"}, {"key": "abcdef0123"}),
            ("customer", {}, {"title": "[Globex] x", "service": "globex-prod"}),
            ("unknown", {"msg": "mail"}, {"title": "mail", "service": "x"}),
            ("no key", {"key": None}, {"key": None}),
        ):
            self.setUp()
            self.og.new("1", self.t, **og)
            self.pd.add("Q1", **{"key": KEY, **pd})
            self.go()
            self.assertEqual(len(self.s.q("SELECT id FROM alerts")), 2, k)
        self.setUp()
        self.og.new("1", self.t)
        self.pd.add("Q1", KEY, at=self.t + 700)
        self.t += 700
        self.go()
        self.assertIsNotNone(self.st("pd-Q1"))

    def test_the_end_of_a_long_key_is_the_same_key(self):
        self.og.new("1", self.t, key="acme-prod-" + KEY)
        self.pd.add("Q1", KEY)
        self.go()
        self.assertIsNone(self.st("pd-Q1"))
        self.assertEqual(self.ref("pd-Q1")["alert"], "1")

    def test_no_twin_of_a_closed_or_unreadable_alert(self):
        self.og.new("1", self.t)
        self.go()
        self.verdict("1", "noise")
        self.og.a["1"]["status"] = "closed"
        self.pd.add("Q1", KEY)
        self.go(20)
        self.assertIsNotNone(self.st("pd-Q1"))
        self.setUp()
        self.og.new("1", self.t)
        self.go()
        self.og.down = True
        self.pd.add("Q1", KEY)
        self.go(20)
        self.assertIsNotNone(self.st("pd-Q1"))

    def test_a_higher_level_raises_it_or_is_an_alert_of_its_own(self):
        self.both(p="P1")
        self.assertEqual(self.st("1")["priority"], "P1")
        self.go(310)
        self.assertTrue(self.st("1")["paged"])
        self.setUp()
        self.og.new("1", self.t, p="P3")
        self.go()
        self.verdict("1", "noise")
        self.pd.add("Q1", KEY, p="P1")
        self.go(20)
        self.assertIn("pd-Q1", self.started)

    def test_a_copy_that_is_not_acknowledged_is_tried_again(self):
        self.og.new("1", self.t)
        self.go()
        self.pd.add("Q1", KEY)
        self.pd.refuse.add(("PUT", "Q1"))
        self.go(20)
        self.assertEqual((self.ref("pd-Q1")["todo"], self.pd.i["Q1"]["status"]), ("join", "triggered"))
        self.pd.refuse.clear()
        self.go(40)
        self.assertEqual(
            (self.ref("pd-Q1")["todo"], self.pd.i["Q1"]["status"], bool(self.pd.i["Q1"]["wake"])),
            (None, "acknowledged", True),
        )

    def test_a_bug_in_the_comparison_makes_two_alerts(self):
        self.o.twin = lambda *a: 1 / 0
        self.both()
        self.assertEqual({r["id"] for r in self.s.q("SELECT id FROM alerts")}, {"1", "pd-Q1"})

    def test_close_and_mute_go_to_both(self):
        self.both()
        self.verdict("1", "noise")
        self.go(20)
        self.assertTrue(self.o.snooze("1", self.t + 7200))
        self.assertIn(("snooze", "1"), self.og.log)
        self.go(60)
        self.assertEqual(self.pd.i["Q1"]["wake"], self.t - 60 + 7200)
        self.pd.down = "timed out"
        with self.assertRaisesRegex(OpsError, "Opsgenie did it, PagerDuty did not"):
            self.o.close("1")
        self.pd.down = None
        self.t += 20
        self.assertTrue(self.o.close("1"))
        self.assertEqual((self.og.a["1"]["status"], self.pd.i["Q1"]["status"]), ("closed", "resolved"))

    # ---- stop, watchdog, handover
    def test_stop_hands_both_back(self):
        self.both()
        self.s.set("enabled", {"on": False})
        self.go(130)
        self.assertIn(("unack", "1"), self.og.log)
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 1)
        self.assertEqual((self.st("1")["state"], self.s.get("on_duty")), ("released", False))

    def test_stop_during_an_unanswered_page_wakes_the_silent_copy(self):
        self.both()
        self.verdict("1", "real")
        self.s.update("1", state="investigating")
        self.s.set("enabled", {"on": False})
        self.go(130)
        self.assertEqual(self.n(self.pd, "rings", "Q1"), 1)

    def test_a_judged_alert_does_not_ring_after_the_shift(self):
        self.only_pd()
        self.pd.add("Q1")
        self.go()
        self.verdict("pd-Q1", "noise")
        self.s.set("enabled", {"on": False})
        self.go()
        self.t += 7200
        self.pd.turn()
        self.assertEqual(self.n(self.pd, "phone", "Q1"), 0)

    def test_stop_with_one_dead_tool(self):
        self.both()
        self.pd.down = "timed out"
        self.s.set("enabled", {"on": False})
        self.go(20)
        self.assertIn(("unack", "1"), self.og.log)
        self.assertEqual(self.og.rules, "normal")
        self.assertEqual(self.o.left(), ["1 alert in PagerDuty"])
        self.assertEqual(self.st("1")["state"], "releasing")
        self.pd.down = None
        self.go(160)
        self.assertEqual((self.n(self.pd, "phone", "Q1"), self.o.left(), self.n(self.og, "unack", "1")), (1, [], 1))

    def test_watchdog_hands_both_back(self):
        self.both()
        self.t += 200
        with (
            mock.patch.object(service, "notify", lambda *a: None),
            mock.patch.object(service, "config", lambda: {**self.v.cfg}),
        ):
            self.assertTrue(service.watchdog(self.s, self.o, self.t))
        self.assertIn(("unack", "1"), self.og.log)
        self.t += 121
        self.pd.turn()
        self.assertEqual((self.n(self.pd, "phone", "Q1"), self.og.rules), (1, "normal"))

    def test_switched_off_and_gone_does_not_hold_up_the_rest(self):
        self.both()
        self.og.down = True
        self.go(20)
        self.v.cfg["opsgenie_on"] = False
        self.go(1000)
        self.assertEqual(self.o.left(), [])
        self.assertIn("given up there", str(self.s.q("SELECT text FROM events WHERE alert='service'")))
        self.assertEqual(self.v.on(), ["pagerduty"])

    def test_a_tool_that_is_switched_off_is_handed_back_and_the_other_goes_on(self):
        self.both()
        self.v.cfg["opsgenie_on"] = False
        self.go(20)
        self.assertIn(("unack", "1"), self.og.log)
        self.assertEqual(
            (self.og.rules, self.v.on(), self.st("1")["state"]), ("normal", ["pagerduty"], "investigating")
        )

    def test_a_restart_goes_on(self):
        self.both()
        self.verdict("1", "real")
        v = service.Service(self.s, self.o, launch=lambda r: None, notifier=lambda *a: None, clock=lambda: self.t)
        v.recover()
        self.assertEqual(self.st("1")["state"], "done")
        self.assertEqual(v.on(), ["opsgenie", "pagerduty"])

    def test_loose_ends_have_both_links(self):
        self.both()
        self.s.set("enabled", {"on": False})
        self.go()
        p = handover.points(self.s, False)[0]
        self.assertIn("handed back to Opsgenie and PagerDuty", p["text"])
        self.assertEqual(
            [("opsgenie" in p["links"][0]), p["links"][1]], [True, "https://example.pagerduty.com/incidents/Q1"]
        )
        self.go(130)
        self.pd.put("Q1", status="acknowledged")
        self.go(20)
        handover.refresh(self.s, self.o, self.t + 400)
        self.assertEqual([p for p in handover.points(self.s, False) if p["alert"]], [])

    def test_an_old_alert_without_copies(self):
        self.s.x("INSERT INTO alerts(id,tiny,state,created) VALUES('old','77','done',1)")
        self.assertEqual(
            [(r["source"], r["tiny"], r["link"]) for r in sources.listed(self.s, "old")],
            [("opsgenie", "77", sources.OG_LINK["eu"].format("old"))],
        )

    def test_the_region_of_opsgenie(self):
        self.assertEqual(ops.base(), "https://api.eu.opsgenie.com/v2")
        with mock.patch.object(ops, "config", lambda: {**DEFAULTS, "opsgenie_region": "us"}):
            self.assertEqual((ops.base(), ops.region()), ("https://api.opsgenie.com/v2", "us"))

    def test_the_next_shift_of_either_tool(self):
        self.og.sh = None
        self.assertEqual(self.o.shift(), {"from": self.t - 3600, "to": self.t + 3600})
        self.pd.down = "timed out"
        self.assertIsNone(self.o.shift())
        self.og.down = True
        self.t += 20
        with self.assertRaises(OpsError):
            self.o.shift()

    def test_texts(self):
        c = lambda a, b: {**DEFAULTS, "opsgenie_on": a, "pagerduty_on": b}
        self.assertEqual(
            [sources.usual(c(*x)) for x in ((True, False), (False, True), (True, True))],
            [
                "Opsgenie notifies you as usual",
                "PagerDuty notifies you as usual",
                "Opsgenie and PagerDuty notify you as usual",
            ],
        )

    # ---- found by the review of 30 December: each of these was silent, late or endless once
    def once(self, name, f):
        """Replaces a method of the PagerDuty client for its first matching call."""
        real, box = self.pd.call, []

        def call(m, p, params=None, body=None, **k):
            if not box and (m, p) == name:
                box.append(1)
                return f(lambda: real(m, p, params, body, **k))
            return real(m, p, params, body, **k)

        self.pd.call = call

    def rang(self, i="Q1"):
        return self.n(self.pd, "phone", i)

    def lost(self, go):
        go()
        raise OpsError("timed out")

    def test_an_ack_whose_reply_is_lost_is_ours(self):
        self.only_pd()
        self.pd.add("Q1")
        self.once(("PUT", "/incidents/Q1"), self.lost)
        self.go(20)
        self.assertEqual((self.started, self.ref("pd-Q1")["todo"]), (["pd-Q1"], None))
        self.assertTrue(self.pd.i["Q1"]["wake"])
        self.verdict("pd-Q1", "real")
        self.go(150)
        self.assertEqual(self.rang(), 1)

    def test_the_same_in_opsgenie(self):
        self.v.cfg["pagerduty_on"] = False
        self.og.new("1", self.t)
        real = self.og.ack

        def ack(i):
            real(i)
            self.og.ack = real
            raise OpsError("timed out")

        self.og.ack = ack
        self.go(20)
        self.assertEqual(self.started, ["1"])
        self.verdict("1", "real")
        self.assertIn(("call", "1"), self.og.log)

    def test_the_process_ends_right_after_the_ack(self):
        self.only_pd()
        self.pd.add("Q1")
        real = self.o.mark

        def mark(*a, **k):
            self.o.mark = real
            raise KeyboardInterrupt

        self.o.mark = mark
        with self.assertRaises(KeyboardInterrupt):
            self.go()
        self.assertEqual(self.pd.i["Q1"]["status"], "acknowledged")
        self.go(30)
        self.assertEqual((self.started, self.st("pd-Q1")["state"]), (["pd-Q1"], "investigating"))
        self.assertFalse(self.silent("Q1"))

    def test_a_page_next_to_a_renewal(self):
        """The renewal has looked, then the verdict comes from the other thread."""
        self.only_pd()
        self.v.cfg.update(hard_limit_minutes=60)
        self.pd.add("Q1")
        self.go()
        self.v.cfg["deadline_minutes"] = {"P1": 5, "P2": 28, "P3": 28}
        self.t += 1201
        th = threading.Thread(target=self.verdict, args=("pd-Q1", "real"))

        def look(go):
            r = go()
            th.start()
            time.sleep(0.3)
            return r

        self.once(("GET", "/incidents/Q1"), look)
        self.o.tend(self.v.minutes)
        th.join()
        self.assertIsNone(self.st("pd-Q1")["answered"])
        self.go(200)
        self.assertEqual(self.rang(), 1)
        self.assertIsNone(self.st("pd-Q1")["answered"])

    def test_an_answer_next_to_a_hand_back(self):
        self.both()
        self.pd.down = "timed out"
        self.s.set("enabled", {"on": False})
        self.go(20)
        self.pd.down = None
        self.t += 20
        self.assertTrue(answer.take(self.s, self.o, "1").get("ok"))
        self.go(300)
        self.assertEqual(self.rang(), 0)

    def join_refused(self):
        self.og.new("1", self.t)
        self.go()
        self.pd.add("Q1", KEY)
        self.pd.refuse.add(("PUT", "Q1"))
        self.go(20)
        self.assertEqual(self.ref("pd-Q1")["todo"], "join")
        self.pd.refuse.clear()

    def test_a_copy_not_confirmed_is_never_silenced_after_the_shift(self):
        for down in (False, True):
            self.setUp()
            self.join_refused()
            self.og.down = down
            self.s.set("enabled", {"on": False})
            self.go(300)
            self.assertEqual((self.pd.i["Q1"]["status"], self.rang()), ("triggered", 1), down)

    def test_a_copy_not_confirmed_when_only_its_tool_leaves(self):
        self.join_refused()
        self.pd.oncall = False
        self.go(60)
        self.verdict("1", "noise")
        self.go(600)
        self.assertEqual(self.pd.i["Q1"]["status"], "triggered")

    def test_a_hand_back_while_the_copy_joins(self):
        self.og.new("1", self.t)
        self.go()
        self.pd.add("Q1", KEY)
        real = self.o.shut

        def shut(*a):
            r = real(*a)
            t = self.v.o.twin
            self.o.twin = lambda *b: (t(*b), self.v.release(self.st("1"), "page failed"))[0]
            return r

        self.o.shut = shut
        self.go()
        del self.o.twin
        self.o.shut = real
        self.go(200)
        self.assertFalse(self.silent("Q1"))
        self.assertIn("pd-Q1", self.started)

    def direct(self, sec=300):
        self.only_pd()
        self.pd.oncall = False
        self.s.set("enabled", {"on": True, "force": True, "until": self.t + sec})
        self.pd.add("Q1")
        self.pd.i["Q1"]["assignments"] = [{"assignee": {"id": "POTHER"}}]
        self.go()

    def test_an_incident_given_to_you_goes_back_when_on_call_ends(self):
        self.direct()
        self.verdict("pd-Q1", "real")
        self.assertEqual(self.ref("pd-Q1")["direct"], 1)
        self.assertTrue(self.o.left())
        self.go(320)
        self.assertIn(("policy", "Q1"), self.pd.log)
        self.assertEqual((self.ref("pd-Q1")["direct"], self.o.left()), (None, []))

    def test_the_same_by_the_watchdog(self):
        self.direct(9000)
        self.verdict("pd-Q1", "real")
        self.t += 400
        with mock.patch("oncall_agent.service.notify"):
            service.watchdog(self.s, self.o, self.t)
        self.assertIn(("policy", "Q1"), self.pd.log)

    def test_a_page_that_stops_half_way_goes_back_to_its_policy(self):
        self.direct(9000)
        self.pd.refuse.add(("POST", "snooze"))
        self.verdict("pd-Q1", "real")
        self.pd.refuse.clear()
        self.go(400)
        self.assertIn(("policy", "Q1"), self.pd.log)
        self.assertFalse(self.silent("Q1"))

    def again(self):
        v = service.Service(self.s, self.o, launch=lambda r: None, notifier=lambda *a: None, clock=lambda: self.t)
        v.cfg.update(self.v.cfg)
        self.v = v
        self.o.cfg = lambda: v.cfg

    def test_an_older_version_ran_in_between(self):
        self.v.cfg["pagerduty_on"] = False
        self.go()
        self.s.set("on_duty", False)
        self.og.rules = "normal"
        self.again()
        self.og.new("1", self.t)
        self.go()
        self.assertEqual((self.s.get("on_duty"), self.og.rules), (True, "delayed"))
        with mock.patch("oncall_agent.service.notify"):
            self.assertTrue(service.watchdog(self.s, self.o, self.t + 600))
        self.assertIn(("unack", "1"), self.og.log)
        self.assertEqual(self.og.rules, "normal")

    def test_rules_are_restored_when_no_tool_is_marked(self):
        self.s.set("duty", {"opsgenie": False})
        self.s.set("on_duty", True)
        self.s.set("enabled", {"on": False})
        self.og.rules = "delayed"
        self.go(20)
        self.assertEqual((self.og.rules, self.s.get("on_duty")), ("normal", False))

    def test_one_tool_alone_is_always_asked(self):
        """One failed read does not turn a page into a hand-back."""
        self.v.cfg["pagerduty_on"] = False
        self.og.new("1", self.t)
        self.go()
        self.og.down = True
        with contextlib.suppress(OpsError):
            self.o.look("1")
        self.og.down = False
        self.verdict("1", "real")
        self.assertIn(("call", "1"), self.og.log)

    def test_many_alerts_are_acknowledged_side_by_side(self):
        real, now, most, lk = self.og.ack, [0], [0], threading.Lock()

        def ack(i):
            with lk:
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.05)
            with lk:
                now[0] -= 1
            return real(i)

        self.og.ack = ack
        for i in range(12):
            self.og.new(str(i), self.t, key=f"key-number-{i}", msg=f"[Acme] thing {i}")
        self.v.tick()
        self.assertGreater(most[0], 2)

    def test_an_answer_for_a_closed_copy_ends(self):
        self.both()
        self.verdict("1", "real")
        self.go(20)
        self.og.a["1"]["status"] = "closed"
        n = []
        self.og.ack = lambda i: n.append(1)
        self.pd.put("Q1", status="acknowledged")
        self.go(600)
        self.assertEqual((n, self.o.left()), ([], []))

    def test_a_colleague_keeps_a_copy_that_was_handed_back(self):
        """That person has the same alert, so it also is the answer to the page, as an acknowledgement by anyone always is. Without one, PagerDuty rings."""
        for taken in (True, False):
            self.setUp()
            self.both()
            self.og.oncall = False
            self.go(60)
            self.og.a["1"]["acknowledged"] = taken
            self.og.log.clear()
            self.verdict("1", "real")
            self.go(150)
            self.assertNotIn(("call", "1"), self.og.log)
            self.assertEqual(
                (self.og.a["1"]["acknowledged"], bool(self.st("1")["answered"]), self.rang()),
                (taken, taken, 0 if taken else 1),
            )

    def test_a_sick_tool_is_left_alone_too(self):
        n, p = [], pagerduty.Pager(lambda: self.v.cfg)
        p._keys = {"api_key": "k"}
        o = sources.Sources(self.s, {"opsgenie": self.og, "pagerduty": p}, lambda: self.t, lambda: self.v.cfg)

        def fail(r, timeout):
            n.append(timeout)
            raise urllib.error.HTTPError(r.full_url, 504, "x", {}, io.BytesIO(b"gateway"))

        with mock.patch("urllib.request.urlopen", fail), mock.patch("oncall_agent.pagerduty.time.sleep"):
            for _ in range(5):
                with contextlib.suppress(OpsError):
                    o.primary("pagerduty")
            self.assertEqual(len(n), 3)
            self.t += 20
            with contextlib.suppress(OpsError):
                o.primary("pagerduty")
        self.assertEqual(n[3:], [5])

    def test_a_clock_that_is_wrong_still_rings(self):
        for off in (-45, 45):
            self.setUp()
            self.only_pd()
            self.pd.add("Q1")
            self.go()
            with mock.patch("time.time", lambda: self.t + off):
                self.verdict("pd-Q1", "real")
                self.go(200, 5)
            self.assertEqual((self.rang(), self.st("pd-Q1")["answered"]), (1, None), off)

    def test_an_old_failure_of_another_process_gives_nothing_up(self):
        self.both()
        self.s.set("silent", {"opsgenie": self.t - 4000})
        self.v.cfg["opsgenie_on"] = False
        self.go()
        self.assertIn(("unack", "1"), self.og.log)
        self.assertEqual(self.og.rules, "normal")
        self.assertEqual(self.s.get("silent"), {})

    def test_a_page_from_before_the_upgrade_is_repeated(self):
        self.v.cfg["pagerduty_on"] = False
        self.og.phone = False
        self.og.new("1", self.t)
        self.go()
        self.verdict("1", "real")
        self.s.x("DELETE FROM refs")
        self.og.log.clear()
        self.go(600)
        self.assertTrue(self.n(self.og, "push", "1"))

    def test_less_urgent_since_the_list(self):
        self.only_pd()
        self.pd.add("Q1")
        full = self.pd.full

        def f(i):
            self.pd.i["Q1"]["urgency"] = "low"
            return full(i)

        self.pd.full = f
        self.go(20)
        self.assertEqual((self.st("pd-Q1")["priority"], self.started), ("P3", ["pd-Q1"]))

    def test_an_alert_that_waits_behind_a_page_keeps_its_hold(self):
        self.only_pd()
        self.pd.add("Q1")
        self.pd.add("Q2", "z" * 40, title="[Acme] other")
        self.go()
        self.verdict("pd-Q1", "real")
        self.verdict("pd-Q2", "unsure")
        self.go(20)
        self.assertTrue(self.st("pd-Q2")["held"])
        self.assertFalse(self.silent("Q2"))

    def test_an_ack_that_lands_after_the_watchdog_released_it(self):
        """The computer slept while the acknowledgement was on its way."""
        for og in (True, False):
            self.setUp()
            self.v.cfg["pagerduty_on" if og else "opsgenie_on"] = False
            self.go()
            tool = self.og if og else self.pd
            real = tool.ack
            self.og.new("1", self.t) if og else self.pd.add("Q1")

            def ack(i):
                tool.ack = real
                self.t += 200
                other = sources.Sources(
                    self.s, {"opsgenie": self.og, "pagerduty": self.pd}, lambda: self.t, lambda: self.v.cfg
                )
                with (
                    mock.patch("oncall_agent.service.notify"),
                    mock.patch.object(service, "config", lambda: {**self.v.cfg}),
                ):
                    service.watchdog(self.s, other, self.t)
                return real(i)

            tool.ack = ack
            self.v.tick()
            self.go(200)
            i = "1" if og else "pd-Q1"
            self.assertEqual((self.st(i)["state"], self.started, self.o.left()), ("released", [], []))
            self.assertIn(("unack", "1"), self.og.log) if og else self.assertGreaterEqual(self.rang(), 1)
            self.assertFalse(not og and self.silent("Q1"))

    def test_a_page_that_does_not_wait_for_a_joining_copy(self):
        self.og.new("1", self.t)
        self.go()
        self.pd.add("Q1", KEY)
        real = answer.turn

        def refuse(go):
            self.og.down = True
            th = threading.Thread(target=self.verdict, args=("1", "real"))
            th.start()
            th.join()
            return go()

        self.once(("PUT", "/incidents/Q1"), refuse)
        with mock.patch.object(service.answer, "turn", lambda a, w=60: real(a, min(w, 0.3))):
            self.go(300)
        self.assertGreaterEqual(self.rang(), 1)
        self.assertIsNone(self.st("1")["answered"])

    def test_an_answer_on_the_phone_just_before_on_call_ends(self):
        self.direct(9000)
        self.verdict("pd-Q1", "real")
        self.go(150)
        self.pd.put("Q1", status="acknowledged")
        n = self.rang()
        self.s.set("enabled", {"on": False})
        self.go(300)
        self.assertEqual(
            (self.rang(), self.pd.i["Q1"]["status"], bool(self.st("pd-Q1")["answered"]), self.o.left()),
            (n, "acknowledged", True, []),
        )

    def test_a_round_of_retries_has_an_end(self):
        self.v.cfg["pagerduty_on"] = False
        tried = []
        clock = [0.0]
        for i in range(12):
            self.og.new(str(i), self.t, key=f"key-number-{i}", msg=f"[Acme] thing {i}")
        self.og.ack = lambda i: False
        self.go()

        def slow(i):
            tried.append(i)
            clock[0] += 9
            return False

        self.og.ack = slow
        with mock.patch.object(sources.time, "monotonic", lambda: clock[0]):
            for _ in range(4):
                self.o.tend(self.v.minutes)
        self.assertEqual((len(tried), len(set(tried))), (12, 12))

    def test_a_page_asks_a_paused_tool_when_the_other_copy_is_closed(self):
        self.both()
        self.pd.put("Q1", status="resolved")
        self.og.down = True
        with contextlib.suppress(OpsError):
            self.o.do("opsgenie", lambda c: c.look("1"))
        self.og.down = False
        self.verdict("1", "real")
        self.assertIn(("call", "1"), self.og.log)
        self.assertIsNone(self.st("1")["page_failed"])

    def test_an_answer_found_at_the_hand_back_goes_to_the_other_copy(self):
        self.both(p="P1")
        self.verdict("1", "real")
        self.og.a["1"]["acknowledged"] = True
        self.s.set("enabled", {"on": False})
        self.go(3600, 20)
        self.assertTrue(self.st("1")["answered"])
        self.assertEqual((self.rang(), self.pd.i["Q1"]["status"]), (0, "acknowledged"))


if __name__ == "__main__":
    unittest.main()
