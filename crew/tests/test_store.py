"""python3 crew/tests/test_store.py: what a save costs and keeps, with a long history. Only in a folder of its own."""

import json, os, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_fetch import crew

NOW = int(time.time())


def task(n, **k):
    return {
        "id": f"c{n}",
        "title": f"Task {n}",
        "customer": "Acme",
        "ask": "a",
        "brief": "b",
        "state": "closed",
        "created": NOW - 1000,
        "ended": NOW - 10,
        "outcome": "Good",
        "decisions": [],
        "links": [],
        "source": "crew",
        "session": f"s{n}",
        "terminal": None,
        "since": NOW,
        "outbox": [],
        **k,
    }


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        [os.makedirs(f"{self.d}/{x}") for x in ("view", "journal", "logs")]
        self.c = crew(self.d)
        self.put({f"c{n}": task(n) for n in (1, 2)})

    def put(self, tasks, indent=None):
        open(self.c.STATE, "w").write(
            json.dumps({"next": 9, "tasks": tasks, "main": None, "mains": [], "outbox": []}, indent=indent)
        )

    def journal(self, events):
        open(self.c.EVENTS, "w").write("".join(json.dumps(e) + "\n" for e in events))

    def history(self):
        return {t["id"]: t for t in json.load(open(f"{self.d}/view/history.json"))["tasks"]}

    def change(self, **k):
        with self.c.state() as s:
            s["tasks"]["c1"].update(k)

    def test_a_state_of_an_older_crew_is_read_and_nothing_is_lost(self):
        self.put({"c1": task(1, title="Ümlaut “x”", odd={"kept": [1, 2.5, None]})}, indent=1)
        was = json.load(open(self.c.STATE))["tasks"]["c1"]
        self.change(outcome="Better")
        text = open(self.c.STATE).read()
        self.assertEqual(text.count("\n"), 0)
        self.assertEqual(json.loads(text)["tasks"]["c1"], {**was, "outcome": "Better"})
        self.assertEqual(os.stat(self.c.STATE).st_mode & 0o777, 0o600)

    def test_nothing_new_writes_nothing(self):
        self.change(outcome="x")
        files = [self.c.STATE, f"{self.d}/view/board.json", f"{self.d}/view/history.json"]
        was = [os.stat(f).st_ino for f in files]
        self.change(outcome="x")
        self.assertEqual([os.stat(f).st_ino for f in files], was)
        with self.c.state() as s:
            s["zz"] = 1  # what the window does not show
        now = [os.stat(f).st_ino for f in files]
        self.assertNotEqual(now[0], was[0])
        self.assertEqual(now[1:], was[1:])

    def test_only_the_end_of_a_long_journal_is_read(self):
        day = 86400
        old = [{"ts": NOW - 400 * day + n, "task": "c1", "kind": "report", "text": "x" * 300} for n in range(12000)]
        new = [
            {"ts": NOW - 3 * day, "task": "c2", "kind": "working"},
            {"ts": NOW - 3 * day + 60, "task": "c2", "kind": "stopped"},
        ]
        self.journal(old + new)
        self.put({"c1": task(1, created=NOW - 401 * day, ended=NOW - 399 * day), "c2": task(2, created=NOW - 4 * day)})
        self.change(outcome="y")
        h = self.history()
        self.assertEqual((h["c1"]["events"], h["c1"]["light"], h["c1"]["outcome"]), ([], True, "y"))
        self.assertEqual(
            ([e["kind"] for e in h["c2"]["events"]], h["c2"]["spans"], "light" in h["c2"]),
            (["working", "stopped"], [[NOW - 3 * day, NOW - 3 * day + 60]], False),
        )
        got, start = self.c.last_events(NOW - 16 * day)
        self.assertGreater(start, 0)
        self.assertLess(len(got["c1"]), 8000)
        self.assertEqual(self.c.last_events(NOW - 500 * day)[1], 0)
        self.assertEqual(
            len(self.c.last_events(NOW - 500 * day)[0]["c1"]), 12000, "asked for longer ago, it reads back to there"
        )
        self.assertEqual(len(self.c.events_of({"c1"})["c1"]), 12000)

    def test_every_line_is_read_once_wherever_the_reading_starts(self):
        self.journal([{"ts": NOW + n, "task": "c1", "kind": "k", "text": "é" * (n % 7)} for n in range(300)])
        size = os.path.getsize(self.c.EVENTS)
        for room in (1, 50, 333, size // 2, size - 1, size, size + 9):
            with self.subTest(room):
                got, start = self.c.last_events(NOW, room=room)
                t = [e["ts"] for e in got["c1"]]
                self.assertEqual(t, list(range(t[0], NOW + 300)))
                self.assertEqual(t[0], NOW)

    def test_a_damaged_line_is_left_out(self):
        self.journal([{"ts": NOW, "task": "c1", "kind": "a"}])
        open(self.c.EVENTS, "a").write('{"ts": 5, "ta\n\n' + json.dumps({"ts": NOW, "task": "c1", "kind": "b"}) + "\n")
        self.assertEqual([e["kind"] for e in self.c.last_events(0)[0]["c1"]], ["a", "b"])
        os.remove(self.c.EVENTS)
        self.assertEqual(self.c.last_events(0), ({}, 0))

    def test_a_long_log_keeps_its_end(self):
        p = f"{self.d}/logs/recorder.log"
        open(p, "w").write("".join(f"line {n}\n" for n in range(200000)))
        held = open(p, "a")
        self.c.shorten(p)
        held.write("next\n")
        held.flush()
        t = open(p).read().splitlines()
        self.assertLess(os.path.getsize(p), 210_000)
        self.assertEqual(t[-2:], ["line 199999", "next"])
        self.assertRegex(t[0], r"^line \d+$")
        n = os.path.getsize(p)
        self.c.shorten(p)
        self.assertEqual(os.path.getsize(p), n)


if __name__ == "__main__":
    unittest.main(warnings="ignore")
