"""What another program shows of the agent, and the clicks it may pass on."""

import contextlib, io, json, os, tempfile, unittest
from types import SimpleNamespace
from unittest import mock
from tests import REPO

os.environ["ONCALL_DB"] = os.path.join(tempfile.mkdtemp(), "x.db")
from oncall_agent import click, desk, feed, power
from tests import test_power

NOW = 1.8e9
REFS = [
    {"source": "opsgenie", "name": "Opsgenie", "link": "https://og.example/a1"},
    {"source": "x", "name": "X", "link": "javascript:alert(1)"},
]


def alert(**k):
    return {
        "id": "a1",
        "tiny": "7",
        "priority": "P1",
        "customer": "acme",
        "title": "Payment API",
        "created": NOW - 60,
        "paged": NOW,
        "answered": None,
        "settled": None,
        "released": None,
        "page_failed": None,
        "page_reason": "It is **down**",
        "summary": "All calls fail",
        "refs": REFS,
        **k,
    }


def state(**k):
    return {
        "enabled": {"on": True},
        "on_duty": True,
        "ready": True,
        "heartbeat": NOW,
        "health": {},
        "active": [],
        "outbox": [],
        "grouped": [],
        "repeats": [],
        "opinions": [],
        "who": "Opsgenie",
        "sources": [{}],
        **k,
    }


def draft(**k):
    return {
        "n": 3,
        "kind": "customer_message",
        "goes": "#acme",
        "status": "waiting",
        "text": "Hello\nall",
        "ts": NOW,
        "customer": "acme",
        "tiny": "7",
        "changes": 0,
        "detail": "",
        **k,
    }


ON = {"managed": True, "power": {"on": True}}


class Feed(unittest.TestCase):
    def test_typed_hours_and_times(self):
        out = lambda: {"outbox": [draft(n=1, kind="mute", goes="6 h"), draft(n=2, kind="close_alert", goes=None)]}
        from oncall_agent import desk

        self.assertEqual(click.plan("1", "yes", "mute|6 h", "12", out), ("post", "/api/mute", {"n": 1, "hours": "12"}))
        self.assertEqual(click.plan("1", "yes", "mute|6 h", "", out)[2], {"n": 1})
        self.assertEqual(click.plan("2", "yes", "close_alert|", "12", out)[2], {"n": 2})
        self.assertEqual(
            click.plan("0" * 16, "repeat", "mute", "48")[2], {"key": "0" * 16, "do": "mute", "hours": "48"}
        )
        self.assertEqual(click.plan("0" * 16, "repeat", "leave", "48")[2], {"key": "0" * 16, "do": "leave"})
        for v in ("90m", "3h", "2 d", "18:00", "2027-01-06 09:00", "1799046000"):
            self.assertEqual(click.plan("-", "on", f"until {v}"), ("power", ["on", "--until", v]))
        for v in ("soon", "3h --stay", "3w", "--stay"):
            self.assertRaises(desk.Failed, click.plan, "-", "off", f"until {v}")

    def test_a_page_comes_first_with_its_button(self):
        f = feed.make(state(active=[alert()], outbox=[draft()]), ON, True, NOW)
        self.assertEqual([r["id"] for r in f["items"]], ["a-a1", "d-3"])
        self.assertEqual(
            (f["word"], f["tone"], f["count"], f["rest"]), ("needed", "blocked", 2, "1 decision waits in On-call")
        )
        r = f["items"][0]
        self.assertEqual((r["title"], r["buttons"][0]["args"], r["open"]), ("It is down", ["a1", "answer"], "alert:a1"))
        self.assertEqual(r["links"], [["Open in Opsgenie", "https://og.example/a1"]])  # never another kind of address
        self.assertEqual([c["id"] for c in f["cards"]], ["a-a1"])

    def test_a_draft_carries_what_was_on_screen(self):
        b = {x["label"]: x for x in feed.make(state(outbox=[draft()]), ON, True, NOW)["items"][0]["buttons"]}
        self.assertEqual(
            (b["Send to #acme"]["args"], b["Send to #acme"]["value"]), (["3", "yes"], "customer_message|#acme")
        )
        b = feed.make(state(outbox=[draft(goes=None)]), ON, True, NOW)["items"][0]["buttons"]
        self.assertEqual(
            [(x["label"], x.get("args")) for x in b],
            [("Copy", None), ("I sent it", ["3", "ran"]), ("Do not send", ["3", "no"])],
        )

    def test_every_action_button_asks_twice(self):
        rep = {
            "key": "0" * 16,
            "alert": "a1",
            "tinies": ["7"],
            "customer": "acme",
            "title": "T",
            "priority": "P2",
            "last": NOW,
            "first": NOW - 9e4,
            "n": 3,
            "cost": 1.5,
            "mute_hours": 24,
            "rest_days": 7,
            "can_mute": True,
        }
        s = state(
            active=[alert()],
            outbox=[
                draft(n=i, kind=k, goes=None)
                for i, k in enumerate(["customer_message", "jira", "mute", "command", "new_kind", *feed.ASK])
            ],
            repeats=[rep],
            opinions=[alert(id="a2")],
            grouped=[alert(id="a3", pages_by=NOW + 600, **{"with": {"tiny": "7"}})],
        )
        items = feed.make(s, ON, True, NOW)["items"]
        self.assertEqual(len(items), 14)
        for b in (b for r in items for b in r["buttons"] if "copy" not in b):
            self.assertTrue(b["sure"], b["label"])
            click.plan(*b["args"], b["value"], "", lambda: {"outbox": s["outbox"]}) if b["args"][1] != "yes" or s[
                "outbox"
            ][int(b["args"][0])]["kind"] in click.YES else None  # the agent knows each of them

    def test_no_picture_from_an_alert(self):
        self.assertNotIn(
            "![",
            json.dumps(
                feed.make(
                    state(active=[alert(title="![x](https://bad.example/p.png)", summary="![y](https://bad.example)")]),
                    ON,
                    True,
                    NOW,
                )["items"]
            ),
        )

    def test_off(self):
        off = {"managed": True, "power": {"on": False}, "enabled": {"on": False}}
        f = feed.make(state(active=[alert()], outbox=[draft()]), off, False, NOW)
        self.assertEqual((f["word"], f["tone"], f["items"], f["on"]), ("off", "dim", [], False))
        f = feed.make(state(), {**off, "due": True, "shift": {"from": NOW + 600, "to": NOW + 9e3}}, False, NOW)
        self.assertEqual(
            (f["items"][0]["id"], [b["args"][1] for b in f["items"][0]["buttons"]], f["tone"]),
            ("due", ["on", "on", "skip"], "working"),
        )

    def test_a_dead_agent_says_so(self):
        self.assertEqual(feed.make(state(heartbeat=NOW - 999), ON, True, NOW)["title"], "The agent has stopped working")
        f = feed.make(state(), ON, False, NOW)
        self.assertEqual((f["word"], f["stuck"][1]), ("problem", "blocked"))

    def test_the_page_in_herdr_has_the_same_words(self):
        p = os.path.join(REPO, "mods", "orchestra-oncall", "oncall.js")
        with open(p) as h:
            js = h.read()
        for k, words in feed.ASK.items():
            for w in words[:5]:
                self.assertIn(json.dumps(w, ensure_ascii=False), js, k)


class Click(unittest.TestCase):
    def run_(self, argv, mine=False, posts=None):
        d = SimpleNamespace(
            p=None,
            get=lambda p: state(outbox=[draft(), draft(n=4, status="done")]),
            post=lambda *a: (posts if posts is not None else []).append(a) or {"ok": True},
        )
        out, folder = io.StringIO(), tempfile.mkdtemp()
        with mock.patch.object(click, "DATA", folder), contextlib.redirect_stdout(out):
            click.main(argv, lambda: mine, d)
        with open(os.path.join(folder, "clicks.log")) as h:
            return out.getvalue(), h.read()

    def test_an_agent_is_refused(self):
        posts = []
        with self.assertRaises(SystemExit) as e:
            self.run_(["a1", "answer"], True, posts)
        self.assertIn("Only the user's own click", str(e.exception))
        self.assertEqual(posts, [])
        ps = lambda name: lambda *a, **k: SimpleNamespace(stdout=f"{os.getppid()} 1 {name}\n")
        self.assertTrue(click.by_agent({"HC_TERMINAL_ID": "x"}))
        self.assertTrue(click.by_agent({}, ps("/opt/bin/claude")))
        self.assertFalse(click.by_agent({}, ps("/Applications/Herdr.app/Herdr")))

    def test_a_click(self):
        posts = []
        out, log = self.run_(["--value=customer_message|#acme", "--", "3", "yes"], posts=posts)
        self.assertEqual((posts, out), ([("/api/slack", {"n": 3})], "Done.\n"))
        self.assertIn("yes 3", log)

    def test_what_changed_since_is_refused(self):
        for argv, why in (
            (["3", "yes", "--value", "customer_message|#other"], "changed since"),
            (["4", "yes", "--value", "customer_message|#acme"], "not waiting"),
            (["a/../b", "answer"], "Not an alert"),
            (["a1", "dance"], "Unknown action"),
            (["-", "on", "--value", "now"], "Give the time"),
        ):
            with self.assertRaises(SystemExit) as e:
                self.run_(argv)
            self.assertIn(why, str(e.exception))

    def test_a_log_has_no_text_and_no_password(self):
        _, log = self.run_(["-", "settings", "--text", '{"group": "work", "values": {"x": "hidden"}}'])
        self.assertIn("settings - work", log)
        self.assertNotIn("hidden", log)


class Published(unittest.TestCase):
    """The minute job leaves both files for the pages in Herdr."""

    def test_files(self):
        t = test_power.T()
        t.setUp()
        self.addCleanup(t.doCleanups)
        self.p = t.p
        self.p.folder = tempfile.mkdtemp()
        with (
            contextlib.redirect_stdout(io.StringIO()),
            mock.patch.object(power, "lock", lambda *a: contextlib.nullcontext(False)),
        ):
            power.main(["tick"], self.p)
        for n in ("view.json", "feed.json"):
            self.assertEqual(os.stat(os.path.join(self.p.folder, n)).st_mode & 0o777, 0o600)
        with open(os.path.join(self.p.folder, "feed.json")) as h:
            f = json.load(h)
        self.assertEqual((f["word"], f["items"], f["points"]), ("off", [], []))


if __name__ == "__main__":
    unittest.main()
