"""Grouping, the second look and the cost limit. In every doubtful case the phone must ring."""

import json, unittest
from tests import test_service  # first: it points the agent at the example customers
from oncall_agent import grouping, service


class T(test_service.T):
    def setUp(self):
        super().setUp()
        self.o.look = self.o.alert
        self.o.notes = []
        self.o.note = lambda i, t: self.o.notes.append(i)
        self.v.cfg.update(group_pages=True, look_again=True)

    def calls(self, i):
        return self.o.log.count(("call", i))

    def two(self, a="P1", b="P2", first="unsure", second="unsure", gap=30):
        """Alert 1 pages, alert 2 of the same customer follows."""
        self.o.add("1", a, "[Acme] first")
        self.go()
        self.verdict("1", first)
        self.t += gap
        self.o.add("2", b, "[Acme] second")
        self.go()
        self.verdict("2", second)
        self.go(2)

    def answer(self, i):
        self.o.a[i]["acknowledged"] = True

    # --- one page
    def test_a_second_unsure_joins_the_page(self):
        self.two()
        self.assertEqual((self.calls("1"), self.calls("2")), (1, 0))
        self.assertEqual(self.st("2")["held_by"], "1")
        self.assertEqual(self.o.notes, ["1"])
        self.answer("1")
        self.go(20)
        self.go(600)
        self.assertEqual(self.calls("2"), 0)

    def test_the_joined_alert_ends_quietly_when_it_closes(self):
        self.two()
        self.answer("1")
        self.go(20)
        self.o.a["2"]["status"] = "closed"
        self.go(20)
        self.o.a["1"]["status"] = "closed"
        self.go(70)
        self.go(3600)
        self.assertEqual(self.calls("2"), 0)
        self.assertTrue(self.st("2")["settled"])

    def test_the_joined_alert_you_took_yourself_ends_the_hold(self):
        self.two()
        self.s.update("2", answered=self.t)
        self.go(4000)
        self.assertEqual(self.calls("2"), 0)

    # --- the time on the screen is the time of the page
    def seen(self):
        return next(iter(grouping.joined(self.s, self.v.pushed, self.t)), None)

    def paged_at(self, limit=4000):
        while self.t < limit + self.t0 and not self.calls("2"):
            self.go(2)
        return self.t

    def test_the_screen_says_when_it_pages_if_nobody_answers(self):
        self.two()
        self.t0 = self.t
        x = self.seen()
        self.assertEqual((x["with"]["id"], x["with"]["answered"]), ("1", None))
        self.assertEqual(x["pages_by"] % 60, 0)
        at = self.st("1")["paged"] + grouping.ANSWER
        self.assertTrue(at <= x["pages_by"] < at + 60)
        got = self.paged_at()
        self.assertTrue(at <= got <= at + 15, got - at)
        self.assertIsNone(self.seen())

    def test_the_screen_says_when_it_pages_after_you_took_the_first(self):
        self.two()
        self.answer("1")
        self.go(20)
        self.t0 = self.t
        x = self.seen()
        self.assertTrue(x["with"]["answered"])
        at = self.st("2")["held"] + grouping.LONGEST
        self.assertTrue(at <= x["pages_by"] < at + 60)
        got = self.paged_at()
        self.assertTrue(at <= got <= at + 15, got - at)

    def test_the_screen_says_at_once_when_the_first_page_covers_nothing(self):
        self.two()
        self.answer("1")
        self.go(20)
        self.s.update("1", settled=self.t)
        self.assertIsNone(self.seen()["pages_by"])
        self.go(2)
        self.assertEqual(self.calls("2"), 1)
        self.s.update("2", paged=None, held=self.t, held_by="gone")
        x = self.seen()
        self.assertEqual((x["with"], x["pages_by"]), (None, None))

    # --- the others must still page
    def test_real_always_pages(self):
        self.two(first="real", second="real")
        self.assertEqual((self.calls("1"), self.calls("2")), (1, 1))

    def test_a_joined_alert_that_turns_real_pages(self):
        self.two()
        self.s.update("2", verdict="real")
        self.go(2)
        self.assertEqual(self.calls("2"), 1)

    def test_no_answer_to_the_first_page(self):
        self.two(gap=0)
        self.go(170 - 22)
        self.assertEqual(self.calls("2"), 0)
        self.go(40)
        self.assertEqual(self.calls("2"), 1)
        self.go(600)
        self.assertEqual(self.calls("2"), 1)

    def test_an_old_unanswered_page_covers_nothing(self):
        self.two(gap=200)
        self.assertEqual(self.calls("2"), 1)

    def test_the_first_alert_closes(self):
        self.two()
        self.answer("1")
        self.go(20)
        self.o.a["1"]["status"] = "closed"
        self.go(70)
        self.go(2)
        self.assertEqual(self.calls("2"), 1)

    def test_the_first_alert_is_said_to_be_over(self):
        self.two()
        self.answer("1")
        self.go(20)
        self.s.update("1", settled=self.t)
        self.go(2)
        self.assertEqual(self.calls("2"), 1)

    def test_the_first_page_fails(self):
        self.o.call_user = lambda u, i, w: False if i == "1" else (self.o.log.append(("call", i)), True)[1]
        self.two()
        self.assertEqual(self.calls("2"), 1)

    def test_the_first_page_never_reaches_the_phone(self):
        self.o.phone = False
        self.two(gap=0)
        self.go(30)
        self.go(12)
        self.go(40)
        self.assertEqual(self.calls("2"), 1)

    def test_a_long_outage_does_not_hide_the_second_alert(self):
        self.two()
        self.answer("1")
        self.go(20)
        self.go(1700)
        self.assertEqual(self.calls("2"), 0)
        self.go(120)
        self.assertEqual(self.calls("2"), 1)

    def test_it_is_held_once_only(self):
        """Another page of the same customer must not take over the hold, or it could go on for ever."""
        self.two(gap=0)
        self.t += 100
        self.o.add("3", "P1", "[Acme] third")
        self.go()
        self.verdict("3", "real")
        self.go(120)
        self.assertEqual(self.calls("2"), 1)

    def test_a_p1_does_not_wait_behind_a_p2(self):
        self.two("P2", "P1")
        self.assertEqual(self.calls("2"), 1)

    def test_another_customer_or_an_unknown_one(self):
        self.o.add("1", "P1", "RE: one")
        self.o.add("2", "P1", "RE: two")
        for i in "12":
            self.o.a[i]["integration"]["name"] = "Email"
        self.go()
        self.verdict("1", "unsure")
        self.verdict("2", "unsure")
        self.assertEqual((self.calls("1"), self.calls("2")), (1, 1))

    def test_after_ten_minutes_it_pages(self):
        self.two(gap=0)
        self.answer("1")
        self.go(20)
        self.t += 600
        self.o.add("3", "P1", "[Acme] third")
        self.go()
        self.verdict("3", "unsure")
        self.assertEqual(self.calls("3"), 1)

    def test_the_deadline_pages_when_nobody_answers_the_first(self):
        self.o.add("1", "P1", "[Acme] first")
        self.o.add("2", "P1", "[Acme] second")
        self.go()
        self.go(301)
        self.assertEqual(self.calls("1") + self.calls("2"), 1)
        self.go(170)
        self.assertEqual(self.calls("1") + self.calls("2"), 1)
        self.go(20)
        self.assertEqual((self.calls("1"), self.calls("2")), (1, 1))

    def test_switched_off_in_the_middle(self):
        self.two()
        self.v.cfg["group_pages"] = False
        self.go(2)
        self.assertEqual(self.calls("2"), 1)

    def test_switched_off(self):
        self.v.cfg["group_pages"] = False
        self.two()
        self.assertEqual(self.calls("2"), 1)

    # --- failures
    def test_a_failure_in_the_new_code_pages(self):
        for name in ("lead_of", "cover"):
            old = getattr(grouping, name)
            setattr(grouping, name, lambda *a: 1 / 0)
            try:
                self.setUp()
                self.two()
                self.assertEqual(self.calls("2"), 1, name)
            finally:
                setattr(grouping, name, old)

    def test_a_failure_while_it_is_held_pages(self):
        self.two()
        old = grouping.cover
        grouping.cover = lambda *a: 1 / 0
        try:
            self.go(2)
            self.assertEqual(self.calls("2"), 1)
        finally:
            grouping.cover = old

    def test_the_note_in_opsgenie_is_not_needed(self):
        def no(*a):
            raise service.OpsError("no")

        self.o.note = no
        self.two()
        self.assertEqual(self.calls("2"), 0)
        self.go(200)
        self.assertEqual(self.calls("2"), 1)

    def test_opsgenie_down_when_the_hold_ends(self):
        self.two()
        self.o.down = True
        self.go(200)
        self.assertEqual(self.st("2")["state"], "releasing")
        self.o.down = False
        self.go(5)
        self.assertIn(("unack", "2"), self.o.log)

    # --- the shift ends, or the service dies
    def test_held_alerts_are_handed_back_when_the_shift_ends(self):
        self.two()
        self.assertEqual(self.st("2")["state"], "done")
        self.s.set("enabled", {"on": False})
        self.go(5)
        self.assertIn(("unack", "2"), self.o.log)
        self.assertEqual(self.st("2")["state"], "released")

    def test_the_watchdog_hands_held_alerts_back(self):
        self.two()
        n = service.notify
        service.notify = lambda *a: None
        try:
            self.assertTrue(service.watchdog(self.s, self.o, self.t + 200))
        finally:
            service.notify = n
        self.assertIn(("unack", "2"), self.o.log)

    def test_a_restart_keeps_the_hold(self):
        self.two()
        self.v = service.Service(self.s, self.o, launch=lambda r: None, notifier=lambda *a: None, clock=lambda: self.t)
        self.v.cfg.update(group_pages=True, look_again=True)
        self.v.begin()
        self.go(200)
        self.assertEqual(self.calls("2"), 1)

    # --- the second look
    def test_a_closed_unsure_alert_does_not_page(self):
        self.o.add("1", "P1")
        self.go()
        self.o.a["1"]["status"] = "closed"
        self.verdict("1", "unsure")
        self.go(10)
        self.assertEqual(self.calls("1"), 0)
        self.assertEqual((self.st("1")["verdict"], self.st("1")["state"]), ("recovered", "done"))
        self.assertIn("closed", self.notes[-1][0].lower())

    def test_a_closed_real_alert_pages(self):
        self.o.add("1", "P1")
        self.go()
        self.o.a["1"]["status"] = "closed"
        self.verdict("1", "real")
        self.assertEqual(self.calls("1"), 1)

    def test_an_open_unsure_alert_pages_at_once(self):
        self.o.add("1", "P1")
        self.go()
        self.verdict("1", "unsure")
        self.assertEqual(self.calls("1"), 1)

    def test_the_look_fails(self):
        def no(*a):
            raise service.OpsError("down")

        for look in (no, lambda i: {}, lambda i: None):
            self.setUp()
            self.o.look = look
            self.o.add("1", "P1")
            self.go()
            self.verdict("1", "unsure")
            self.assertEqual(self.calls("1"), 1)

    def test_a_deadline_with_a_closed_alert(self):
        self.o.add("1", "P1")
        self.go()
        self.o.a["1"]["status"] = "closed"
        self.go(301)
        self.go(2)
        self.assertEqual(self.calls("1"), 0)
        self.s.update("1", verdict="real")
        self.go(2)
        self.assertEqual(self.calls("1"), 1)  # the investigation went on and found something

    def test_a_real_that_arrives_during_the_look_pages(self):
        self.o.add("1", "P1")
        self.go()
        self.go(290)
        self.o.look = lambda i: (self.s.update("1", verdict="real"), {"status": "closed"})[1]
        self.go(12)
        self.go(2)
        self.assertEqual(self.calls("1"), 1)

    def test_no_second_look_when_switched_off(self):
        self.v.cfg["look_again"] = False
        self.o.add("1", "P1")
        self.go()
        self.o.a["1"]["status"] = "closed"
        self.verdict("1", "unsure")
        self.assertEqual(self.calls("1"), 1)

    # --- the cost limit
    def test_the_cost_limit_ends_as_unsure_and_pages(self):
        for p in ("P1", "P2", "P3"):
            self.setUp()
            self.o.add("1", p)
            self.go()
            self.v.ended("1", grouping.BROKE)
            self.assertEqual(
                (self.calls("1"), self.started, self.st("1")["verdict"], self.st("1")["state"]),
                (1, ["1"], "unsure", "done"),
                p,
            )

    def test_a_verdict_before_the_cost_limit_stands(self):
        self.o.add("1", "P2")
        self.go()
        self.s.update("1", verdict="noise")
        self.v.ended("1", grouping.BROKE)
        self.assertEqual(self.calls("1"), 0)

    def test_the_answer_of_the_cli_at_the_cost_limit(self):
        """With and without is_error, because the CLI has changed this before."""
        for more in ({"is_error": True}, {"is_error": False}):
            self.setUp()
            self.o.add("1", "P1")
            self.go()

            class P:
                stdin = type("I", (), {"write": lambda *a: None, "close": lambda *a: None})()
                stdout = [
                    json.dumps({"type": "result", "subtype": "error_max_budget_usd", "total_cost_usd": 3.01, **more})
                ]

                def wait(self):
                    pass

            self.v.read_agent("1", P(), "x")
            self.assertEqual((self.calls("1"), self.st("1")["cost"], self.started), (1, 3.01, ["1"]))


for n in dir(test_service.T):  # the tests of the service run in their own file
    if n.startswith("test_") and n not in T.__dict__:
        setattr(T, n, None)

if __name__ == "__main__":
    unittest.main()
