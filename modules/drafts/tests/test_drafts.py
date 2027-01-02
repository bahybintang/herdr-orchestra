"""python3 modules/drafts/tests/test_drafts.py: a draft is found, sent, gone or unknown. `slackcli` and `gws` are stand-ins."""

import json, os, subprocess, sys, time, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, f"{HERE}/../../kit/tests")
sys.dont_write_bytecode = True
from fakes import PY, Fakes

TEXT = "Hello Sam, the import is fixed and runs every night again."


class T(unittest.TestCase):
    def setUp(self):
        f = self.f = Fakes(f"{HERE}/mods/orchestra-drafts/drafts.py", "drafts")
        os.makedirs(f"{f.home}/.crew")
        self.now = int(time.time())
        with open(f"{f.home}/.crew/config.json", "w") as h:
            json.dump({"slack_workspace": "T1", "slack_host": "x.slack.com"}, h)
        with open(f"{f.home}/.crew/state.json", "w") as h:
            json.dump({"slack_me": "U1"}, h)
        f.say(
            "slackcli",
            "list-drafts",
            {"drafts": [{"draft_id": "Dr0AAAAAAAA", "channel_id": "C1", "thread_ts": "5.5", "text": TEXT}]},
        )
        f.say("gws", "drafts list", {"drafts": []})

    def check(self, *points):
        r = subprocess.run(
            [PY, "-I", self.f.program, "check"],
            input=json.dumps({"points": list(points)}),
            env=self.f.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_found_by_its_id(self):
        d = self.check(
            {"id": "l1", "text": "Unsent Slack draft to Sam", "unsent": True, "said": "Left draft Dr0AAAAAAAA"},
            {"id": "l2", "text": "No draft"},
            {"id": "l3", "text": "Unsent mail draft", "unsent": True, "said": ""},
        )
        self.assertEqual((d["error"], list(d["points"])), ("", ["l1"]))
        x = d["points"]["l1"]
        self.assertEqual(x["link"], "https://x.slack.com/archives/C1/p55?thread_ts=5.5&cid=C1")
        self.assertEqual(x["draft"]["text"], TEXT)
        self.assertNotIn("sent", x)

    def test_sent_or_only_gone(self):
        draft = {
            "kind": "slack",
            "id": "Dr0GONE0000",
            "at": self.now - 50,
            "channel": "C1",
            "thread": None,
            "text": TEXT,
        }
        p = {"id": "l1", "text": "Unsent", "unsent": True, "draft": draft}
        said = lambda *m: self.f.say("slackcli", "conversations read", {"messages": list(m)})
        said({"ts": str(self.now), "user": "U1", "text": TEXT + "!"})
        self.assertEqual(self.check(p)["points"]["l1"]["sent"], self.now)
        said(
            {"ts": str(self.now), "user": "U2", "text": TEXT},
            {"ts": str(self.now), "user": "U1", "text": "Something else here entirely"},
        )
        x = self.check(p)["points"]["l1"]
        self.assertNotIn("sent", x)
        self.assertIn("gone", x["draft"])

    def test_a_program_that_is_missing_is_named_and_changes_nothing(self):
        os.remove(f"{self.f.home}/bin/gws")
        d = self.check({"id": "l1", "text": "Unsent mail draft r1234567890123456", "unsent": True})
        self.assertEqual(d["points"], {})
        self.assertIn("Gmail: gws is not installed", d["error"])
        self.assertEqual(self.check(), {})

    def test_proof(self):
        mail, here, gone = "r-1234567890123456", "Dr0AAAAAAAA", "Dr0BBBBBBBB"
        self.f.say("gws", "drafts list", {"drafts": [{"id": mail}]})
        got = self.f.prove(here, (here, "sent"), gone, (gone, "sent"), mail, "ACME-1")
        self.assertEqual([x and x[0] for x in got], ["holds", "fails", "fails", "unread", "holds", None])
        self.f.say("slackcli", "list-drafts", "", code=1, err="signed out")
        self.assertEqual(self.f.prove(here)[0][0], "wait")


if __name__ == "__main__":
    unittest.main()
