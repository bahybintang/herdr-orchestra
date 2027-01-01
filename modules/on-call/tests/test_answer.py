"""I have it, at any moment. What must hold: a hand-back never takes a confirmed answer away, nothing counts as answered that Opsgenie did not confirm,
and an alert that nobody answered never stays acknowledged."""

import os, threading, unittest
from unittest import mock
from tests import test_service
from oncall_agent import answer, desk, handover, power, service, web
from oncall_agent.ops import OpsError


class T(unittest.TestCase):
    setUp, go, verdict, st = test_service.T.setUp, test_service.T.go, test_service.T.verdict, test_service.T.st

    def paged(self):
        """Paged at its deadline, while the investigation goes on."""
        self.o.add("1")
        self.go()
        self.go(301)
        self.assertEqual(
            (self.st("1")["state"], bool(self.st("1")["paged"]), self.o.a["1"]["acknowledged"]),
            ("investigating", True, False),
        )

    def off(self):
        self.s.set("enabled", {"on": False})
        self.v.duty()

    def acked(self):
        return self.o.a["1"]["acknowledged"]

    def take(self):
        return answer.take(self.s, self.o, "1")

    def active(self):
        with mock.patch.object(web, "SVC", self.v):
            return [a["id"] for a in web.state()["active"]]

    def test_an_answer_just_before_the_hand_back_stays(self):
        self.paged()
        old = self.st("1")
        self.assertEqual(self.take(), {"ok": True})
        self.v.release(old, "stopped")
        self.assertTrue(self.acked())
        self.assertNotIn(("unack", "1"), self.o.log)
        self.assertTrue(self.st("1")["answered"])
        self.assertEqual(self.active(), ["1"])

    def test_an_answer_on_the_phone_just_before_the_hand_back_stays(self):
        self.paged()
        self.o.a["1"]["acknowledged"] = True
        self.off()
        self.assertTrue(self.acked())
        self.assertTrue(self.st("1")["answered"])

    def test_an_answer_during_the_hand_back_comes_after_it(self):
        """The alert was joined, so the agent's own acknowledgement is on it. The click comes while Opsgenie takes that away."""
        self.o.add("1")
        self.go()
        real, t = self.o.unack, []

        def slow(i, w):
            t.append(threading.Thread(target=self.take))
            t[0].start()
            t[0].join(0.3)
            self.assertTrue(t[0].is_alive())
            return real(i, w)

        self.o.unack = slow
        self.off()
        t[0].join(5)
        self.assertEqual(self.o.log[-2:], [("unack", "1"), ("ack", "1")])
        self.assertTrue(self.acked())
        self.assertTrue(self.st("1")["answered"])

    def test_an_answer_during_the_page_comes_after_it(self):
        self.o.add("1")
        self.go()
        real, t = self.o.call_user, []

        def slow(*a):
            t.append(threading.Thread(target=self.take))
            t[0].start()
            t[0].join(0.3)
            return real(*a)

        self.o.call_user = slow
        self.go(301)
        t[0].join(5)
        self.assertTrue(self.acked())
        self.go(20)
        self.off()
        self.assertTrue(self.acked())

    def test_no_page_for_an_alert_that_was_taken_just_now(self):
        self.o.add("1")
        self.go()
        old = self.st("1")
        self.take()
        self.v.page(old, "x")
        self.assertNotIn(("call", "1"), self.o.log)
        self.assertTrue(self.acked())

    def test_a_page_that_nobody_answered_can_be_answered_after_the_hand_back(self):
        self.paged()
        self.off()
        self.assertEqual((self.st("1")["state"], self.acked(), self.active()), ("released", False, ["1"]))
        self.assertIn("nobody answered", handover.points(self.s, False)[0]["text"])
        self.assertEqual(self.take(), {"ok": True})
        self.assertTrue(self.acked())
        self.go(20)
        self.assertTrue(self.acked())
        self.assertEqual(self.active(), ["1"])

    def test_an_answer_on_the_phone_after_the_shift_takes_the_page_off_the_list(self):
        self.o.add("1")
        self.go()
        self.verdict("1", "real")
        self.off()
        self.assertEqual(self.active(), ["1"])
        handover.refresh(self.s, self.o, self.t)
        self.assertEqual(self.active(), ["1"])
        self.o.a["1"]["acknowledged"] = True
        handover.refresh(self.s, self.o, self.t + 400)
        self.assertEqual((self.active(), [p["key"] for p in handover.points(self.s, False)]), ([], ["draft:1"]))

    def test_not_confirmed_is_not_answered(self):
        self.paged()
        real = self.o.ack
        self.o.ack = lambda i: False
        self.assertEqual(self.take(), {"error": answer.NOT_ACKED})
        self.o.down, self.o.ack = True, real
        with self.assertRaises(OpsError):
            self.take()
        self.o.down = False
        self.assertIsNone(self.st("1")["answered"])
        self.off()
        self.assertFalse(self.acked())

    def test_a_hand_back_that_opsgenie_did_not_confirm_is_tried_again(self):
        self.o.add("1")
        self.go()
        real = self.o.unack
        self.o.unack = lambda *a: False
        self.off()
        self.assertEqual(self.st("1")["state"], "releasing")
        self.o.unack = real
        self.v.deadlines()
        self.assertEqual((self.st("1")["state"], self.acked()), ("released", False))

    def test_an_answer_while_a_hand_back_waits_for_its_next_try(self):
        self.o.add("1")
        self.go()
        self.o.unack = lambda *a: False
        self.off()
        self.take()
        self.v.deadlines()
        self.assertEqual(self.st("1")["state"], "released")
        self.assertTrue(self.acked())

    def test_a_stop_in_the_middle_of_a_page_does_not_leave_it_silent(self):
        for end in ("restart", "watchdog"):
            self.setUp()
            self.o.add("1")
            self.go()
            self.s.update("1", paged=self.t, page_reason="x")
            self.assertTrue(self.acked())  # the process died before call_user
            if end == "restart":
                self.v = service.Service(
                    self.s, self.o, launch=lambda r: None, notifier=lambda *a: None, clock=lambda: self.t
                )
                self.v.recover()
                self.v.deadlines()
            else:
                service.watchdog(self.s, self.o, self.t + 1000)
            self.assertFalse(self.acked(), end)
            self.assertIsNone(self.st("1")["answered"])

    def test_stop_i_take_it_over_after_the_hand_back(self):
        self.o.add("1")
        self.go()
        self.off()
        with mock.patch.object(web, "SVC", self.v):
            self.assertEqual(web.act("/api/kill", {"id": "1"}), {"error": "it is not running"})
        self.assertEqual(self.st("1")["state"], "released")

    def desk(self, call, loaded=True):
        with mock.patch.object(web, "SVC", None):
            return desk.Desk(mock.Mock(s=self.s, o=self.o, jobs=mock.Mock(loaded=lambda j: loaded)), call=call).post(
                "/api/answer", {"id": "1"}
            )

    def test_the_desk_answers_while_the_service_starts_stops_or_hangs(self):
        def hangs(*a):
            raise desk.Silent("no answer")

        for call, loaded, want in (
            (lambda *a: None, True, {"ok": True}),
            (hangs, True, {"ok": True}),
            (lambda *a: None, False, {"ok": True, "off": True}),
        ):
            self.setUp()
            self.paged()
            with power.lock("power.lock", 1):
                self.assertEqual(self.desk(call, loaded), want)  # the switch works at the same time
            self.assertTrue(self.acked())
            self.assertTrue(self.st("1")["answered"])

    def test_the_desk_says_when_opsgenie_did_not_confirm(self):
        self.paged()
        self.o.ack = lambda i: False
        with self.assertRaisesRegex(desk.Failed, "Opsgenie app"):
            self.desk(lambda *a: None)

        def refused(*a):
            raise desk.Failed(answer.NOT_ACKED)

        with self.assertRaisesRegex(desk.Failed, "Opsgenie app"):
            self.desk(refused)
        self.assertIsNone(self.st("1")["answered"])


if __name__ == "__main__":
    unittest.main()
