"""Repeats, mutes, feedback, the handover and its loose ends."""

import json, unittest
from tests import test_service  # first: it points the agent at the example customers
from oncall_agent import after, decide, handover, ops, repeats, service, store


class T(test_service.T):
    def setUp(self):
        super().setUp()
        self.v.cfg.update(group_pages=False, ask_repeats=True, loose_ends=True)

    def bug(self, i, v="known", p="P3", msg="[Acme] node-7 disk"):
        self.o.add(i, p, msg)
        self.o.a[i]["createdAt"] = service.time.strftime("%Y-%m-%dT%H:%M:%SZ", service.time.gmtime(self.t))
        self.go()
        if i in self.started:
            self.verdict(i, v)
        self.t += 2000

    def ask(self):
        return repeats.questions(self.s, self.t)

    def act(self, do, k=None):
        return repeats.act(self.s, {"key": k or self.ask()[0]["key"], "do": do}, self.t)

    def end(self):
        self.s.set("enabled", {"on": False})
        self.go(5)

    def points(self, live=False):
        return handover.view(self.s, self.o, self.t, live)

    def draft(self, i, kind="customer_message", text="Secret words of the alert"):
        self.s.x("INSERT INTO outbox(alert,ts,kind,text) VALUES(?,?,?,?)", i, self.t, kind, text)

    # --- repeats
    def test_the_third_time_asks_once(self):
        self.bug("1")
        self.bug("2")
        self.assertEqual(self.ask(), [])
        self.bug("3")
        q = self.ask()
        self.assertEqual((len(q), q[0]["n"], q[0]["tinies"], q[0]["alert"]), (1, 3, ["1", "2", "3"], "3"))
        self.bug("4")
        self.assertEqual([x["n"] for x in self.ask()], [4])
        self.assertEqual(self.started, ["1", "2", "3", "4"])  # nothing is muted by itself

    def test_only_the_same_known_bug_counts(self):
        self.bug("1")
        self.bug("2", "real")
        self.bug("3")
        self.bug("4", msg="[Acme] other")
        self.assertEqual(self.ask(), [])

    def test_a_week_is_the_limit(self):
        self.bug("1")
        self.bug("2")
        self.t += 8 * 86400
        self.bug("3")
        self.assertEqual(self.ask(), [])

    def test_leave_and_fix_end_the_question(self):
        for do in ("leave", "fix"):
            self.setUp()
            [self.bug(i) for i in "123"]
            self.assertEqual(self.act(do), {"ok": True})
            self.assertEqual(self.ask(), [])
            [self.bug(i) for i in "4567"]
            self.assertEqual((self.ask(), "7" in self.started), ([], True))
            self.assertIn("error", self.act(do, "nothing"))

    def test_a_mute_covers_only_this_bug_and_ends(self):
        [self.bug(i) for i in "123"]
        self.act("mute")
        self.bug("4")
        r = self.st("4")
        self.assertEqual((r["state"], r["verdict"], "4" in self.started), ("done", "known", False))
        self.assertEqual(repeats.mutes(self.s, self.t)[0]["n"], 1)
        self.bug("5", msg="[Acme] other")
        self.bug("6", p="P2")
        self.bug("7", p="P1")
        self.assertEqual(self.started[-3:], ["5", "6", "7"])
        self.t += 86400
        self.bug("8")
        self.assertIn("8", self.started)
        self.assertEqual(repeats.mutes(self.s, self.t), [])

    def test_a_p1_and_a_higher_priority_come_through_a_mute(self):
        [self.bug(i) for i in "123"]
        self.act("mute")
        self.bug("4")
        self.bug("5", p="P2")
        self.bug("6", p="P1")
        self.assertEqual(self.started[-2:], ["5", "6"])
        self.assertNotIn("4", self.started)

    def test_a_muted_alert_that_is_raised_later_is_investigated(self):
        for p in ("P2", "P1"):
            self.setUp()
            [self.bug(i) for i in "123"]
            self.act("mute")
            self.o.add("4", "P3", self.o.a["3"]["message"])
            self.go()
            self.assertEqual((self.st("4")["state"], "4" in self.started), ("done", False))
            self.go(3600)
            self.assertNotIn("4", self.started)
            self.o.a["4"]["priority"] = p
            self.go()
            r = self.st("4")
            self.assertIn("4", self.started)
            self.assertEqual((r["priority"], r["state"], r["paged"]), (p, "investigating", None))
            self.verdict("4", "real")
            self.go(2)
            self.assertTrue(self.st("4")["paged"])

    def test_an_investigated_alert_does_not_start_again_when_it_is_raised(self):
        self.bug("1")
        self.o.a["1"]["priority"] = "P1"
        self.go()
        self.assertEqual((self.started, self.st("1")["priority"]), (["1"], "P3"))

    def test_a_mute_can_be_ended(self):
        [self.bug(i) for i in "123"]
        k = self.ask()[0]["key"]
        self.act("mute")
        self.assertEqual(self.act("unmute", k), {"ok": True})
        self.bug("4")
        self.assertIn("4", self.started)
        self.assertIn("error", self.act("unmute", k))

    def test_the_hours_of_a_mute_can_be_typed(self):
        [self.bug(i) for i in "123"]
        k = self.ask()[0]["key"]
        do = lambda h: repeats.act(self.s, {"key": k, "do": "mute", "hours": h}, self.t)
        for h in (0, 169, "", "x", "1.5"):
            self.assertEqual(do(h), {"error": repeats.WRONG_HOURS})
        self.assertEqual(repeats.mutes(self.s, self.t), [])
        self.assertEqual(do("50"), {"ok": True})
        self.assertEqual(repeats.mutes(self.s, self.t)[0]["until"], self.t + 50 * 3600)

    def test_a_p1_is_never_muted(self):
        [self.bug(i, p="P1") for i in "123"]
        self.assertFalse(self.ask()[0]["can_mute"])
        self.assertIn("error", self.act("mute"))

    def test_a_mute_that_cannot_be_checked_investigates(self):
        [self.bug(i) for i in "123"]
        self.act("mute")
        old = repeats.key
        repeats.key = lambda r: 1 / 0
        try:
            self.bug("4")
        finally:
            repeats.key = old
        self.assertIn("4", self.started)

    def test_switching_the_question_off_ends_the_mutes(self):
        [self.bug(i) for i in "123"]
        self.act("mute")
        self.v.cfg["ask_repeats"] = False
        self.bug("4")
        self.assertIn("4", self.started)

    # --- feedback
    def test_closing_as_proposed_is_right(self):
        self.o.close = lambda i: True
        self.bug("1", "noise")
        self.draft("1", "close_alert")
        self.assertEqual(decide.close(self.s, self.o, 1), {"ok": True})
        self.assertEqual((self.st("1")["feedback"], self.st("1")["feedback_note"]), ("right", after.CLOSED))
        self.bug("2", "noise", msg="[Acme] b")
        self.s.update("2", feedback="wrong", feedback_note="no")
        self.draft("2", "close_alert")
        decide.close(self.s, self.o, 2)
        self.assertEqual(self.st("2")["feedback"], "wrong")

    def test_a_close_that_failed_is_no_opinion(self):
        self.o.close = lambda i: False
        self.bug("1", "noise")
        self.draft("1", "close_alert")
        decide.close(self.s, self.o, 1)
        self.assertIsNone(self.st("1")["feedback"])

    def test_an_opinion_is_asked_only_after_a_page(self):
        ids = lambda: [r["id"] for r in after.state(self.s, self.v.cfg, self.t, {})["opinions"]]
        self.bug("1", "noise")
        self.bug("2", "real", "P1", "[Acme] b")
        self.assertEqual(ids(), [])
        self.s.update("2", answered=self.t, settled=self.t)
        self.assertEqual(ids(), ["2"])
        after.agreed(self.s, "2")
        self.assertEqual(ids(), ["2"])
        self.s.update("2", feedback="right", feedback_note="")
        self.assertEqual(ids(), [])

    def test_a_failure_does_not_break_the_page(self):
        self.assertEqual(after.state(None, {}, 1, {})["grouped"], [])

    # --- the handover
    def test_open_alerts_and_drafts_become_loose_ends(self):
        self.bug("1", "real", "P1", "[Acme] Secret words")
        self.bug("2", "noise", msg="[Acme] quiet")
        self.draft("1")
        self.draft("1", "jira")
        self.draft("2", "knowledge")
        self.o.add("3", "P2", "[Acme] running")
        self.go()
        self.assertEqual(self.points(True), [])
        self.end()
        ps = {p["key"]: p for p in self.points()}
        text = json.dumps(list(ps.values()))
        self.assertEqual(sorted(k.split(":")[0] for k in ps), ["alert", "alert", "alert", "draft"])
        self.assertNotIn("Secret", text)
        self.assertIn("2 drafts", ps["alert:1"]["text"])
        self.assertIn("handed back", ps["alert:3"]["text"])
        self.assertTrue(ps["alert:2"]["text"].startswith("Alert #2: 1 draft without"))
        h = self.s.one("SELECT * FROM outbox WHERE kind='handover'")
        self.assertIn("#1 P1", h["text"])
        self.assertIn("#3 P2", h["text"])
        self.assertNotIn("#2 P3", h["text"])
        self.assertEqual(
            [p["key"] for p in self.points(True)], ["alert:3"]
        )  # while it runs, the others stand in the Inbox

    def test_loose_ends_leave_when_they_are_settled(self):
        self.bug("1", "real", "P1")
        self.o.add("3", "P2", "[Acme] running")
        self.go()
        self.draft("1")
        self.end()
        self.assertEqual(len(self.points()), 3)
        self.o.a["1"]["status"] = "closed"
        self.o.a["3"]["acknowledged"] = True
        self.assertEqual(len(self.points()), 3)
        self.t += 301
        self.assertEqual(
            [(p["text"][:18], p["drafts"]) for p in self.points() if p["alert"]], [("Alert #1: 1 draft ", 1)]
        )
        self.s.x("UPDATE outbox SET status='dismissed'")
        self.assertEqual(self.points(), [])

    def test_opsgenie_down_changes_nothing(self):
        self.bug("1", "real", "P1")
        self.end()
        self.o.down = True
        self.t += 301
        self.assertEqual(len(self.points()), 2)

    def test_your_tick_in_herdr_settles_it(self):
        self.bug("1", "real", "P1")
        self.draft("1")
        self.end()
        [self.assertTrue(handover.done(self.s, p["key"], self.t)) for p in self.points()]
        self.assertEqual(self.points(), [])
        self.assertFalse(handover.done(self.s, "draft:x"))

    def test_one_handover_for_a_shift(self):
        self.bug("1", "noise")
        self.end()
        self.go(5)
        n = lambda: self.s.one("SELECT COUNT(*) n FROM outbox WHERE kind='handover' AND status='waiting'")["n"]
        self.assertEqual(n(), 1)
        self.s.set("enabled", {"on": True})
        self.go(400)
        self.bug("2", "noise", msg="[Acme] b")
        self.end()
        self.assertEqual(n(), 1)
        self.t += 90000
        self.assertEqual(self.points(), [])

    def test_no_handover_without_alerts_or_without_a_shift_end(self):
        self.go()
        self.end()
        self.assertEqual(self.points(), [])
        self.setUp()
        self.bug("1", "noise")
        self.v.leave("shut down")
        self.assertEqual(self.points(), [])

    def test_a_failed_start_leaves_nothing(self):
        self.bug("1", "real", "P1")
        self.v.leave("could not go on duty")
        self.assertEqual(self.points(), [])

    def test_a_failure_never_stops_the_hand_back(self):
        old = handover.text
        handover.text = lambda *a: 1 / 0
        try:
            self.o.add("1", "P1")
            self.go()
            self.end()
        finally:
            handover.text = old
        self.assertEqual((self.o.rules, self.st("1")["state"], self.s.get("on_duty")), ("normal", "released", False))

    def test_switched_off(self):
        self.v.cfg["loose_ends"] = False
        self.bug("1", "real", "P1")
        self.end()
        self.assertEqual(self.points(), [])

    def test_the_view_has_no_alert_text_and_says_when_it_does_not_know(self):
        self.bug("1", "real", "P1", "[Acme] Secret words")
        self.draft("1")
        self.end()
        v = handover.view(self.s, self.o, self.t, False)
        self.assertNotIn("Secret", json.dumps(v))
        self.assertEqual(len(v), 2)
        old = handover.points
        handover.points = lambda *a: 1 / 0
        try:
            self.assertIsNone(handover.view(self.s, self.o, self.t, False))
        finally:
            handover.points = old

    def test_an_old_database_has_no_loose_ends(self):
        self.s.x(
            "INSERT INTO alerts(id,tiny,priority,customer,title,created,seen,state,verdict) VALUES('9','9','P1','Acme','x',0,0,'released','unsure')"
        )
        self.end()
        self.assertEqual(self.points(), [])


for n in dir(test_service.T):  # the tests of the service run in their own file
    if n.startswith("test_") and n not in T.__dict__:
        setattr(T, n, None)

if __name__ == "__main__":
    unittest.main()
