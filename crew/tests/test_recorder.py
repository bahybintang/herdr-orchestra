"""python3 crew/tests/test_recorder.py: what crew does when something broke: a start that was cut off, a damaged file, a recorder that stopped. No real terminal is used."""

import contextlib, io, json, os, sys, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_inbox import crew


class T(unittest.TestCase):
    def setUp(self):
        self.c = crew()
        self.c.app_spaces = lambda *a: []

    def task(self, **kw):
        with self.c.state() as s:
            t = self.c.new_task(
                s, **{**dict(customer="ACME", title="Job", ask="x", folder="/", source="crew", session="s1"), **kw}
            )
            return t["id"]

    def one(self, tid):
        return self.c.peek_state()["tasks"][tid]

    def again(self, terms, now):
        with self.c.state() as s:
            return self.c.start_again(s, terms, now)

    def quiet(self, f, *a):
        with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()) as e:
            f(*a)
        return o.getvalue() + e.getvalue()

    def test_a_start_that_was_cut_off_is_tried_once_more_then_told(self):
        now = time.time()
        tid = self.task(launching=int(now))
        self.assertEqual(self.again({}, now + 60), [], "it may still be starting")
        self.assertEqual(self.again({}, now + 200), [tid])
        self.assertEqual(self.again({}, now + 210), [])
        self.assertEqual(self.again({}, now + 500), [])
        self.assertIn("twice", self.one(tid)["needs_you"])
        self.assertEqual(self.c.group(self.one(tid)), "needs")

    def test_its_tab_is_there_already(self):
        now = time.time()
        tid = self.task(launching=int(now))
        self.c.session_of = lambda x: (x["sid"], "", "")
        self.assertEqual(self.again({"t7": {"sid": "s1"}}, now + 200), [])
        self.assertEqual(self.one(tid)["terminal"], "t7")

    def test_others_are_left_alone(self):
        now = time.time()
        self.task(launching=1, terminal="t1")
        self.task(launching=0)
        self.task(launching=1, state="queued")
        self.task(launching=1, source="adopted")
        self.task(launching=1, state="closed")
        self.assertEqual(self.again({}, now), [])

    def test_a_damaged_state_goes_on_from_the_last_good_one(self):
        a = self.task(title="One")
        self.task(title="Two")
        whole = open(self.c.STATE).read()
        open(self.c.STATE, "w").write(whole[:200])
        said = self.quiet(lambda: self.assertIn(a, self.c.peek_state()["tasks"]))
        self.assertIn("state.json cannot be read", said)
        self.quiet(lambda: self.task(title="Three"))
        self.assertEqual({t["title"] for t in json.load(open(self.c.STATE))["tasks"].values()}, {"One", "Three"})
        self.assertEqual(self.c.WARNED, {})
        self.assertEqual(
            [
                open(f"{self.c.ROOT}/backup/{f}").read()
                for f in os.listdir(f"{self.c.ROOT}/backup")
                if f.startswith("broken-state")
            ],
            [whole[:200]],
            "the damaged file is kept",
        )

    def test_no_good_copy_says_which_file(self):
        open(self.c.STATE, "w").write("{")
        self.assertIn("state.json cannot be read", self.quiet(lambda: self.assertRaises(SystemExit, self.c.peek_state)))
        self.assertEqual(open(self.c.STATE).read(), "{", "nothing was written over it")

    def test_a_typo_in_the_settings_keeps_the_last_ones(self):
        c = self.c
        c.save(c.CONFIG, {"max_working": 3})
        c.snapshot = lambda: {}
        c.subprocess = type("P", (), {"Popen": staticmethod(lambda *a, **k: None), "DEVNULL": None})
        self.quiet(c.tick, {})
        open(c.CONFIG, "w").write('{"max_working": 3,}')
        self.assertIn("config.json", self.quiet(lambda: self.assertEqual(c.config()["max_working"], 3)))
        self.assertIn("config.json cannot be read", "".join(c.WARNED.values()))
        open(c.CONFIG, "w").write('{"max_working": 4}')
        self.assertEqual((c.config()["max_working"], c.WARNED), (4, {}))

    def test_history_has_every_task(self):
        with self.c.state() as s:
            for n in range(400):
                self.c.new_task(
                    s,
                    customer="ACME",
                    title=f"Job {n}",
                    ask="a" * 3000,
                    folder="/",
                    source="crew",
                    state="closed",
                    ended=1000 + n,
                    outcome="b" * 3000,
                )
        h = json.load(open(f"{self.c.ROOT}/view/history.json"))["tasks"]
        self.assertEqual(len(h), 400)
        self.assertLess(os.path.getsize(f"{self.c.ROOT}/view/history.json"), 1_500_000)
        self.assertEqual(
            (h[0]["title"], h[0].get("light"), h[-1]["title"], h[-1]["light"]), ("Job 399", None, "Job 0", True)
        )
        import argparse

        d = json.loads(self.quiet(self.c.cmd_show, argparse.Namespace(task=h[-1]["id"], json=True)))
        self.assertEqual((len(d["ask"]), len(d["outcome"])), (3000, 3000))

    def test_status_says_when_the_recorder_stopped(self):
        import argparse, fcntl

        c = self.c
        self.assertIn("NOT running", self.quiet(c.cmd_status, argparse.Namespace()))
        own = open(f"{c.ROOT}/.recorder", "w")
        fcntl.flock(own, fcntl.LOCK_EX)
        own.write(json.dumps({"at": int(time.time()) - 900, "bad": "KeyError: 'x'"}))
        own.flush()
        said = self.quiet(c.cmd_status, argparse.Namespace())
        self.assertIn("last good look was 15", said)
        self.assertIn("KeyError", said)
        own.seek(0)
        own.truncate()
        own.write(json.dumps({"at": int(time.time()), "bad": None}))
        own.flush()
        self.assertIn("recorder: running\n", self.quiet(c.cmd_status, argparse.Namespace()))
        own.close()


if __name__ == "__main__":
    unittest.main()
