"""python3 crew/tests/test_oncall_loose.py: the open points of another module (the on-call agent) as crew's own, on a crew home of its own."""

import argparse, sys, json, os, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from loader import Crew

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def crew():
    d = tempfile.mkdtemp()
    os.environ["CREW_HOME"] = d
    [os.makedirs(f"{d}/{x}") for x in ("view", "journal", "logs")]
    m = Crew(d)
    with m.state() as st:
        st["tasks"]["c1"] = {
            "id": "c1",
            "customer": "ACME",
            "title": "t",
            "state": "closed",
            "created": 1,
            "links": [],
            "source": "crew",
        }
    return m


P = lambda key="alert:1", text="Alert #1 (P1) was handed back to Opsgenie and is still open.", ts=100, customer="acme": {
    "key": key,
    "text": text,
    "ts": ts,
    "customer": customer,
    "link": "https://example.com/1",
}


class T(unittest.TestCase):
    def setUp(self):
        self.c = crew()
        self.told = []
        self.c.sync_oncall = lambda p: self.c.sync_points("oncall", p)
        self.page = {
            "id": "oncall",
            "title": "On-call",
            "feed": {"file": f"{self.c.ROOT}/feed.json"},
            "points": ["agent", "done"],
        }
        self.c.pages = lambda: [self.page]
        self.c.program = lambda argv, *more, **k: (
            self.told.append((argv[-1], *more)),
            self.c.subprocess.CompletedProcess(argv, 0, "Noted.", ""),
        )[1]

    def open(self):
        return [(l["id"], l["oncall"]) for l in self.c.loose_open(self.c.peek_state())]

    def loose(self, do, ref, agent=False):
        self.c.by_agent = lambda: agent
        self.c.cmd_points(
            argparse.Namespace(
                do=do,
                ref=ref,
                why="",
                task=None,
                link=[],
                all=False,
                on=None,
                who=None,
                about=None,
                fixed=False,
                undated=False,
            )
        )

    def test_once_for_each_key_with_the_customers_space(self):
        self.c.sync_oncall([P()])
        self.c.sync_oncall([P(text="Alert #1: 2 drafts")])
        s = self.c.peek_state()
        self.assertEqual(len(s["loose"]), 1)
        self.assertEqual((s["loose"]["l1"]["customer"], s["loose"]["l1"]["text"]), ("ACME", "Alert #1: 2 drafts"))
        self.assertIn("Alert #1", self.c.loose_line(s["loose"]["l1"]))
        self.assertEqual(json.load(open(f"{self.c.ROOT}/view/board.json"))["loose"][0]["oncall"], "alert:1")

    def test_the_board_knows_the_drafts_that_done_drops(self):
        self.c.sync_oncall([P() | {"drafts": 2, "tiny": "1"}])
        l = json.load(open(f"{self.c.ROOT}/view/board.json"))["loose"][0]
        self.assertEqual((l["drafts"], l["tiny"]), (2, "1"))

    def test_it_leaves_and_comes_back_by_itself(self):
        self.c.sync_oncall([P()])
        self.c.sync_oncall([])
        self.assertEqual(self.open(), [])
        self.c.sync_oncall([P()])
        self.assertEqual(self.open(), [("l1", "alert:1")])

    def test_what_you_settled_stays_settled_until_a_later_shift(self):
        self.c.sync_oncall([P()])
        self.loose("done", "l1")
        self.assertEqual(self.told, [("done", "alert:1")])
        self.c.sync_oncall([P()])
        self.assertEqual(self.open(), [])
        self.c.sync_oncall([P(ts=9e9)])
        self.assertEqual(len(self.open()), 1)

    def test_an_agent_does_not_answer_a_draft(self):
        self.c.sync_oncall([P("draft:4")])
        self.loose("done", "l1", agent=True)
        self.assertEqual((self.told, self.open()), ([], []))

    def test_put_back_stays(self):
        self.c.sync_oncall([P()])
        self.loose("done", "l1")
        self.loose("back", "l1")
        self.c.sync_oncall([])
        self.assertEqual(len(self.open()), 1)

    def test_other_loose_ends_are_not_touched(self):
        with self.c.state() as s:
            self.c.add_loose(s, s["tasks"]["c1"] | {"ended": 1}, "A point of a task")
        self.c.sync_oncall([])
        self.assertEqual(len(self.c.loose_open(self.c.peek_state())), 1)

    def feed(self, text):
        with open(self.page["feed"]["file"], "w") as f:
            f.write(text)
        self.c.feed_points()

    def test_a_failed_or_unknown_read_changes_nothing(self):
        self.feed(json.dumps({"points": [P()]}))
        self.assertEqual(len(self.open()), 1)
        for text in ("", "no json", "[]", '{"points": null}', "{}"):
            self.feed(text)
            self.assertEqual(len(self.open()), 1, text)
        os.remove(self.page["feed"]["file"])
        self.c.feed_points()
        self.assertEqual(len(self.open()), 1)
        self.feed('{"points": []}')
        self.assertEqual(self.open(), [])

    def test_points_of_before_the_modules_belong_to_on_call(self):
        self.c.sync_oncall([P()])
        with self.c.state() as s:
            s["loose"]["l1"].pop("page")
        self.c.sync_oncall([P(text="New words")])
        s = self.c.peek_state()
        self.assertEqual((len(s["loose"]), s["loose"]["l1"]["text"]), (1, "New words"))

    def test_another_module_settles_only_its_own(self):
        self.c.sync_oncall([P()])
        self.c.sync_points("other", [P("x")])
        self.c.sync_points("other", [])
        self.assertEqual(self.open(), [("l1", "alert:1")])

    def test_on_duty_the_module_shows_them_itself(self):
        for on, n in ((False, 1), (True, 0)):
            self.feed(json.dumps({"on": on, "points": [P()]}))
            with self.c.state() as s:
                self.c.points_sync(s, 1000)
                self.assertEqual(
                    len([i for i in s["inbox"].values() if i["kind"] == "point" and i["state"] == "open"]), n
                )


if __name__ == "__main__":
    unittest.main()
