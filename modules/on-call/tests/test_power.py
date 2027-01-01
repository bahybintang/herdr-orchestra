"""The switch. What must hold: no page is lost, no acknowledged alert stays silent, and the jobs go only after the rules are back."""

import json, os, tempfile, unittest
from tests import EXAMPLE

os.environ["ONCALL_CUSTOMERS"] = EXAMPLE
from oncall_agent import ops, power, service
from oncall_agent.store import Store
from tests.test_service import Fake

service.REPORTS = tempfile.mkdtemp()
H = 3600


class Jobs:
    """launchd. The service lives while its job is loaded; a pass of time runs both."""

    def __init__(self, t):
        self.t, self.up, self.log = t, set(), []

    def loaded(self, j):
        return j in self.up

    def load(self, j):
        if j not in self.up:
            self.up.add(j)
            self.log.append(("load", j))
            if j == power.LABEL:
                self.t.boot()
        return True

    def unload(self, j):
        if j in self.up:
            self.log.append(("unload", j, self.t.o.rules, self.t.silent()))
            if j == power.LABEL:
                self.t.term()
            self.up.discard(j)
        return True


class T(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.t = service.ts("2026-12-27T12:00:10Z")
        self.s, self.o, self.notes = Store(os.path.join(d, "t.db")), Fake(), []
        self.o.oncall, self.o.sh = False, {"from": self.t + H, "to": self.t + 9 * H}
        self.o.shift = lambda *a: (self.o._d(), self.o.sh)[1]
        self.backup, ops.BACKUP = ops.BACKUP, os.path.join(d, "b.json")
        self.addCleanup(setattr, ops, "BACKUP", self.backup)

        def enter(u, n):
            self.o._d()
            self.o.rules = "delayed"
            open(ops.BACKUP, "w").close()

        def leave(u):
            self.o._d()
            if os.path.exists(ops.BACKUP):
                os.remove(ops.BACKUP)
            self.o.rules = "normal"
            return True

        self.o.enter_duty, self.o.leave_duty = enter, leave
        self.s.set("uid", "me")
        self.v = None
        self.jobs = Jobs(self)
        self.p = power.Power(self.s, self.o, self.jobs, lambda: self.t, self.wait, lambda *a: self.notes.append(a))
        self.p.managed = lambda: True

    def boot(self):
        self.v = service.Service(self.s, self.o, launch=lambda r: None, notifier=lambda *a: None, clock=lambda: self.t)
        self.v.begin()

    def term(self, tries=5):  # SIGTERM: what run() does at its end
        if self.v:
            self.v.finish(sleep=lambda n: setattr(self, "t", self.t + n), tries=tries)
        self.v = None

    def kill(self):
        self.v = None
        self.jobs.up.clear()  # power loss

    def wait(self, n=1):
        self.t += max(n, 2)
        if self.v:
            self.v.prim.clear()
            self.v.beat()
            self.v.tick()
            self.v.step()
        elif power.JOBS[1] in self.jobs.up:
            service.watchdog(self.s, self.o, self.t)

    def run_for(self, sec):
        for _ in range(int(sec // 60)):
            self.wait(60)
            self.p.tick()

    def silent(self):
        return [i for i, a in self.o.a.items() if a["acknowledged"]]

    def duty(self, *alerts):
        self.assertEqual(self.p.on(), {"ok": True})
        self.t = self.o.sh["from"] + 60
        self.o.oncall = True
        self.wait()
        for i in alerts:
            self.o.add(i)
        self.wait()
        self.assertEqual((self.o.rules, self.silent()), ("delayed", list(alerts)))

    def off_and_clean(self):
        self.assertEqual(
            (self.jobs.up, self.o.rules, self.silent(), self.p.get()["on"], self.p.left()),
            (set(), "normal", [], False, []),
        )
        for x in self.jobs.log:  # never before everything was back
            if x[0] == "unload":
                self.assertEqual(x[2:], ("normal", []))

    def test_nothing_runs_unless_it_is_on(self):
        self.run_for(600)
        self.assertEqual((self.jobs.log, self.o.log), ([], []))

    def test_on_until_the_end_of_the_shift(self):
        self.duty()
        self.run_for(7 * H)
        self.assertEqual(self.jobs.up, set(power.JOBS))
        self.o.oncall = False
        self.run_for(H + 300)
        self.off_and_clean()
        self.assertIn("Your shift is over", self.notes[-1][1])

    def test_on_until_i_turn_it_off(self):
        self.p.on(stay=True)
        self.run_for(30 * H)
        self.assertEqual(self.jobs.up, set(power.JOBS))
        self.assertTrue(self.p.off()["done"])
        self.off_and_clean()

    def test_off_with_unfinished_alerts(self):
        self.duty("1", "2")
        self.assertTrue(self.p.off()["done"])
        self.off_and_clean()
        self.assertEqual(sorted(self.o.log[-2:]), [("unack", "1"), ("unack", "2")])

    def test_off_while_opsgenie_cannot_be_reached(self):
        self.duty("1")
        self.o.down = True
        r = self.p.off()
        self.assertFalse(r["done"])
        self.assertEqual(r["left"], ["1 alert", "your Opsgenie rules"])
        self.run_for(H)
        self.assertEqual(self.jobs.up, set(power.JOBS))
        self.o.down = False
        self.run_for(120)
        self.off_and_clean()

    def test_a_hand_back_that_is_interrupted(self):
        """Opsgenie fails half way, then the Mac loses its power."""
        self.duty("1", "2")
        n, real = [], self.o.unack

        def once(i, w):
            n.append(i)
            if len(n) > 1:
                raise ops.OpsError("down")
            return real(i, w)

        self.o.unack = once
        self.assertFalse(self.p.off(wait=5)["done"])
        self.assertEqual(len(self.silent()), 1)
        self.kill()
        self.o.unack = real
        self.t += H
        self.p.tick()
        self.run_for(120)
        self.off_and_clean()

    def test_the_rules_are_back_but_an_alert_is_not_and_the_service_dies(self):
        self.duty("1")
        self.o.unack = lambda i, w: (_ for _ in ()).throw(ops.OpsError("down"))
        self.wait()
        self.s.set("enabled", {"on": False})
        self.wait()
        self.assertEqual((self.o.rules, self.silent(), self.s.get("on_duty")), ("normal", ["1"], False))
        self.v = None
        del self.o.unack
        self.wait(200)
        self.assertEqual(self.silent(), [])  # the watchdog alone

    def test_the_service_hangs_during_the_stop(self):
        self.duty("1")
        self.v = None
        self.assertFalse(self.p.off(wait=20)["done"])
        self.assertEqual(self.silent(), ["1"])
        self.run_for(300)
        self.off_and_clean()

    def test_logout_or_shutdown_hands_back_and_it_is_on_again_afterwards(self):
        self.duty("1")
        self.term()
        self.kill()
        self.assertEqual((self.o.rules, self.silent()), ("normal", []))
        self.t += 600
        self.p.tick()
        self.wait()
        self.assertEqual((self.jobs.up, self.o.rules), (set(power.JOBS), "delayed"))

    def test_power_loss_in_the_shift(self):
        self.duty("1")
        self.kill()
        self.t += H
        self.p.tick()
        self.assertEqual(self.jobs.log[-2:], [("load", j) for j in power.JOBS])
        self.wait()
        self.wait()
        self.assertEqual((self.silent(), self.o.log[-1]), ([], ("call", "1")))  # long overdue, so it pages at once
        self.assertGreaterEqual(self.s.get("gap")["to"] - self.s.get("gap")["from"], H)

    def test_power_loss_until_after_the_shift(self):
        self.duty("1")
        self.kill()
        self.t += 12 * H
        self.o.oncall = False
        self.p.tick()
        self.run_for(300)
        self.off_and_clean()

    def test_power_loss_after_a_clean_stop_starts_nothing(self):
        self.duty()
        self.p.off()
        self.jobs.log.clear()
        self.t += 60
        self.run_for(600)
        self.assertEqual(self.jobs.log, [])

    def test_jobs_that_should_not_run_are_cleaned_up(self):
        self.duty("1")
        self.s.set("power", {"on": False})
        self.run_for(180)
        self.off_and_clean()

    def test_rules_left_behind(self):
        open(ops.BACKUP, "w").close()
        self.o.rules = "delayed"
        self.p.tick()
        self.run_for(120)
        self.off_and_clean()

    def test_an_override_that_ends_during_the_stop_does_not_switch_it_on(self):
        self.duty()
        self.o.down = True
        self.p.off(wait=3)
        self.s.set("enabled", {"on": True})
        self.o.down = False
        self.run_for(180)
        self.off_and_clean()

    def test_the_shift_gets_longer(self):
        self.duty()
        end = self.o.sh["to"]
        self.o.sh = {**self.o.sh, "to": end + 2 * H}
        self.t = end - 60
        self.run_for(H)
        self.assertEqual(self.jobs.up, set(power.JOBS))
        self.assertEqual(self.p.get()["until"], end + 2 * H)
        self.o.oncall = False
        self.run_for(H + 300)
        self.off_and_clean()

    def test_on_for_some_hours_keeps_it_on(self):
        self.duty()
        end = self.o.sh["to"]
        self.o.oncall = False
        self.s.set("enabled", {"on": True, "force": True, "until": end + H, "then": "auto"})
        self.t = end - 60
        self.run_for(1800)
        self.assertEqual(self.jobs.up, set(power.JOBS))
        self.run_for(H)
        self.off_and_clean()

    def test_on_while_the_shift_cannot_be_read(self):
        self.o.down = True
        self.assertEqual(self.p.on(), {"ok": True})
        self.assertIsNone(self.p.get()["until"])
        self.o.down = False
        self.run_for(900)
        self.assertEqual(self.p.get()["until"], self.o.sh["to"])

    def test_no_shift(self):
        self.o.sh = None
        self.assertIn("no shift", self.p.on()["error"])
        self.assertEqual(self.jobs.log, [])
        self.assertEqual(self.p.on(stay=True), {"ok": True})

    def test_a_start_that_fails_is_told(self):
        self.jobs.load = lambda j: False
        self.assertIn("did not start", self.p.on()["error"])

    def test_no_false_gap(self):
        self.s.set("heartbeat", self.t - 50 * H)
        self.p.on()
        self.wait()
        self.assertIsNone(self.s.get("gap"))

    def test_the_last_posts_go_out_first(self):
        self.duty()
        self.s.x("INSERT INTO outbox(ts,kind,text,status) VALUES(0,'shift_summary','x','posting')")
        self.assertFalse(self.p.off(wait=10)["done"])
        self.assertTrue(self.jobs.up)
        self.s.x("UPDATE outbox SET status='posted'")
        self.run_for(60)
        self.off_and_clean()
        self.duty()
        self.s.x("UPDATE outbox SET status='posting'")
        self.p.off(wait=1)
        self.run_for(420)
        self.off_and_clean()  # Slack is down: not for ever

    def test_reminders(self):
        self.run_for(40 * 60)
        self.assertEqual(self.notes, [])
        self.run_for(15 * 60)
        self.assertEqual(len(self.notes), 1)
        self.assertIn("begins at", self.notes[0][1])
        self.assertTrue(self.p.view()["due"])
        self.run_for(H)
        self.assertEqual(len(self.notes), 2)
        self.assertIn("began at", self.notes[1][1])
        self.p.skip()
        self.assertFalse(self.p.view()["due"])
        self.run_for(H)
        self.assertEqual((len(self.notes), self.jobs.log), (2, []))

    def test_no_reminder_after_turning_it_off_in_the_shift(self):
        self.duty()
        self.p.off()
        self.notes.clear()
        self.run_for(H)
        self.assertEqual(self.notes, [])

    def test_no_reminder_for_a_swapped_shift(self):
        self.p.tick()
        self.o.sh = {"from": self.t + 90 * H, "to": self.t + 99 * H}
        self.run_for(H + 600)
        self.assertEqual(self.notes, [])

    def test_a_new_version_does_not_hand_back(self):
        from unittest import mock

        self.duty("1")
        self.s.set("restarting", self.t)
        self.v.stopping = True
        with (
            mock.patch.object(self.v, "begin"),
            mock.patch("threading.Thread"),
            mock.patch("oncall_agent.knowledge.resume"),
        ):
            self.v.run()
        self.assertEqual(self.silent(), ["1"])
        self.t += 100
        self.v.stopping = True
        with (
            mock.patch.object(self.v, "begin"),
            mock.patch("threading.Thread"),
            mock.patch("oncall_agent.knowledge.resume"),
        ):
            self.v.run()
        self.assertEqual((self.silent(), self.o.rules), ([], "normal"))

    def test_a_logout_soon_after_a_new_version_hands_back(self):
        from unittest import mock

        self.duty("1")
        self.s.set("restarting", self.t)
        self.boot()
        self.t += 20
        self.v.stopping = True
        with (
            mock.patch.object(self.v, "begin"),
            mock.patch("threading.Thread"),
            mock.patch("oncall_agent.knowledge.resume"),
            mock.patch("time.sleep"),
        ):
            self.v.run()
        self.assertEqual((self.silent(), self.o.rules), ([], "normal"))

    def test_the_shift_after_the_calendar_week_is_seen(self):
        from datetime import datetime, timedelta, timezone

        now, week = (
            datetime(2027, 1, 3, 20, 55, tzinfo=timezone.utc),
            datetime(2026, 12, 27, 21, tzinfo=timezone.utc),
        )  # five minutes before Opsgenie's week ends
        mine = [
            (datetime(2027, 1, 3, 13, tzinfo=timezone.utc), datetime(2027, 1, 3, 15, tzinfo=timezone.utc)),
            (datetime(2027, 1, 3, 21, tzinfo=timezone.utc), datetime(2027, 1, 4, 5, tzinfo=timezone.utc)),
        ]
        o = ops.Ops.__new__(ops.Ops)
        o.call = lambda m, p, q: {
            "data": {
                "finalTimeline": {
                    "rotations": [
                        {
                            "periods": [
                                {"startDate": a.isoformat(), "endDate": b.isoformat(), "recipient": {"id": "me"}}
                                for a, b in mine
                                if a < week + timedelta(weeks=q["interval"])
                            ]
                        }
                    ]
                }
            }
        }
        self.assertEqual(
            o.shift("me", "x", now.timestamp()), {"from": mine[1][0].timestamp(), "to": mine[1][1].timestamp()}
        )

    # ------------------------------------------------------------ on now, and off until a time
    def web(self, **b):
        from types import SimpleNamespace
        from unittest import mock
        from oncall_agent import web

        web.SVC = SimpleNamespace(s=self.s)
        with mock.patch("time.time", lambda: self.t):
            self.assertEqual(web.act("/api/duty", b), {"ok": True})

    def test_on_now_without_any_shift_and_off_again_at_the_end(self):
        self.o.sh = None
        end = self.t + 3 * H
        self.assertEqual(self.p.on(until=end), {"ok": True})
        self.o.add("1")
        self.wait()
        self.wait()
        self.assertEqual((self.o.rules, self.silent()), ("delayed", ["1"]))
        self.run_for(3 * H - 300)
        self.assertEqual((self.jobs.up, self.o.rules), (set(power.JOBS), "delayed"))
        self.o.add("2")
        self.wait()
        self.assertIn("2", self.silent())
        self.run_for(480)
        self.off_and_clean()
        self.assertIn("The time you set is over", self.notes[-1][1])
        self.run_for(H)
        self.off_and_clean()

    def test_on_now_needs_an_end_within_a_week(self):
        for u in (self.t - 1, self.t + 8 * 24 * H):
            self.assertIn("7 days", self.p.on(until=u)["error"])
            self.assertIn("7 days", self.p.off(until=u)["error"])
        self.assertEqual(self.jobs.log, [])

    def test_on_now_from_the_schedule_goes_back_to_it(self):
        self.p.on(stay=True)
        self.wait()
        self.assertEqual(self.o.rules, "normal")
        self.p.on(until=self.t + H)
        self.wait()
        self.assertEqual(self.o.rules, "delayed")
        self.run_for(H + 180)
        self.assertEqual((self.jobs.up, self.o.rules, self.p.get()["stay"]), (set(power.JOBS), "normal", True))
        self.o.oncall = True
        self.wait()
        self.assertEqual(self.o.rules, "delayed")

    def test_on_now_in_a_shift_choice_outlives_the_shift_and_then_ends(self):
        self.duty()
        end = self.o.sh["to"]
        self.p.on(until=end + H)
        self.o.oncall = False
        self.t = end - 60
        self.run_for(H - 300)
        self.assertEqual((self.jobs.up, self.o.rules), (set(power.JOBS), "delayed"))
        self.run_for(600)
        self.off_and_clean()

    def test_from_on_now_to_the_schedule_in_one_step(self):
        self.p.on(until=self.t + 5 * H)
        self.o.add("1")
        self.wait()
        self.wait()
        self.assertEqual(self.silent(), ["1"])
        self.assertEqual(self.p.on(), {"ok": True})
        self.wait()
        self.assertEqual((self.silent(), self.o.rules), ([], "normal"))
        self.assertEqual(
            (self.jobs.up, self.p.get()["until"], self.p.get().get("period")), (set(power.JOBS), self.o.sh["to"], None)
        )
        self.run_for(6 * H)
        self.assertEqual(self.jobs.up, set(power.JOBS))

    def test_on_now_through_a_restart_of_the_mac(self):
        end = self.t + 5 * H
        self.o.sh = None
        self.p.on(until=end)
        self.o.add("1")
        self.wait()
        self.wait()
        self.kill()
        self.t += H
        self.p.tick()
        self.wait()
        self.wait()
        self.assertEqual((self.jobs.up, self.o.rules, self.silent()), (set(power.JOBS), "delayed", []))
        self.t = end - 60
        self.run_for(300)
        self.off_and_clean()

    def test_on_now_and_the_mac_is_down_until_after_the_end(self):
        self.o.sh = None
        self.p.on(until=self.t + H)
        self.o.add("1")
        self.wait()
        self.wait()
        self.assertEqual(self.silent(), ["1"])
        self.kill()
        self.t += 5 * H
        self.p.tick()
        self.run_for(300)
        self.off_and_clean()

    def test_on_now_ends_while_opsgenie_cannot_be_reached(self):
        self.o.sh = None
        self.p.on(until=self.t + H)
        self.wait()
        self.o.down = True
        self.run_for(2 * H)
        self.assertEqual(self.jobs.up, set(power.JOBS))
        self.o.down = False
        self.run_for(180)
        self.off_and_clean()

    def test_the_web_page_changes_it_during_on_now(self):
        end = self.t + 2 * H
        self.p.on(until=end)
        self.wait()
        self.web(mode="on", until=end + 2 * H)
        self.run_for(3 * H)
        self.assertEqual(self.o.rules, "delayed")
        self.run_for(H + 300)
        self.off_and_clean()
        self.o.sh = {"from": self.t + 5 * H, "to": self.t + 9 * H}
        self.p.on(until=self.t + H)
        self.wait()
        self.web(mode="auto")
        self.run_for(3 * H)
        self.assertEqual((self.jobs.up, self.o.rules), (set(power.JOBS), "normal"))

    def test_off_until_a_time(self):
        self.p.on(stay=True)
        at = self.t + 2 * H
        self.assertTrue(self.p.off(until=at)["done"])
        self.off_and_clean()
        self.assertFalse(self.p.view()["due"])
        self.run_for(2 * H - 300)
        self.off_and_clean()
        self.run_for(600)
        self.assertEqual((self.jobs.up, self.p.get()["stay"]), (set(power.JOBS), True))

    def test_off_until_a_time_with_open_alerts_and_opsgenie_down(self):
        self.duty("1")
        self.o.down = True
        self.assertFalse(self.p.off(wait=3, until=self.t + H)["done"])
        self.run_for(600)
        self.o.down = False
        self.run_for(180)
        self.assertEqual((self.jobs.up, self.o.rules, self.silent()), (set(), "normal", []))
        self.run_for(H)
        self.assertEqual((self.jobs.up, self.o.rules), (set(power.JOBS), "delayed"))

    def test_off_until_a_time_without_a_shift_ahead_stays_off(self):
        self.o.sh = None
        self.p.off(until=self.t + H)
        self.run_for(2 * H)
        self.off_and_clean()
        self.assertIsNone(self.p.get().get("again"))

    def test_off_until_then_on_now_then_what_was_before(self):
        at = self.t + 4 * H
        self.p.on(stay=True)
        self.p.off(until=at)
        self.p.on(until=self.t + H)
        self.wait()
        self.run_for(H + 300)
        self.off_and_clean()
        self.run_for(3 * H)
        self.assertEqual((self.jobs.up, self.p.get()["stay"]), (set(power.JOBS), True))
        self.p.off(until=self.t + H)
        self.p.on(until=self.t + 2 * H)
        self.run_for(2 * H + 300)
        self.assertEqual(
            (self.jobs.up, self.p.get()["stay"], self.p.get().get("period")), (set(power.JOBS), True, None)
        )

    def test_times(self):
        from datetime import datetime

        now = datetime(2027, 1, 4, 20, 0).timestamp()
        w = lambda x: datetime.fromtimestamp(power.when(x, now)).strftime("%F %H:%M")
        self.assertEqual(
            (w("22:30"), w("08:00"), w("2027-01-06 09:15"), power.when("12.5", now)),
            ("2027-01-04 22:30", "2027-01-05 08:00", "2027-01-06 09:15", 12.5),
        )
        self.assertEqual((w("90m"), w("3h"), w("2 d")), ("2027-01-04 21:30", "2027-01-04 23:00", "2027-01-06 20:00"))
        for bad in ("", "25:00", "later", "3x", "h", "-3h", "1.5h"):
            self.assertRaises(ValueError, power.when, bad, now)

    def test_aws_login_remembers_between_runs(self):
        from oncall_agent.sso import Sso
        from oncall_agent.vpn_login import Stop

        n, cfg = [], {"sso_session": "acme", "sso_auto_login": True}

        def bad(s):
            n.append(self.t)
            raise Stop("fail", "x")

        def make():
            return Sso(
                lambda t: None,
                lambda k, v: None,
                cfg,
                lambda: self.t,
                login=bad,
                ends=lambda s: 0,
                portal=lambda s: "https://x",
                window=lambda: None,
                chrome=lambda: True,
            )

        from unittest import mock

        with mock.patch("oncall_agent.sso.find", lambda x: x):
            for _ in range(10):
                self.p.sso = make()
                self.p.aws()
                self.t += 60
        self.assertEqual(len(n), 3)  # after 1, 5 and 15 minutes, not every minute

    def test_view_is_json_and_shows_the_past(self):
        self.duty("1")
        self.p.off()
        v = json.loads(json.dumps(self.p.view()))
        self.assertEqual((v["running"], v["power"]["on"], len(self.s.q("SELECT 1 x FROM alerts"))), (False, False, 1))
        self.assertIn("timeline", v["state"])


if __name__ == "__main__":
    unittest.main()
