"""python3 modules/slack/tests/test_slack.py: what it reads, what it takes over from an older crew, and its settings. `slackcli` is a stand-in."""

import json, os, sys, time, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, f"{HERE}/../../kit/tests")
sys.dont_write_bytecode = True
from fakes import Fakes

NOW = time.time()


def msg(n, text="<@U0ME00001> hello", thread=None, **k):
    ts = f"{NOW - 1000 + n:.4f}"
    return {
        "ts": ts,
        "channel": {"id": "C1", "name": "team"},
        "permalink": f"https://x.slack.com/p{n}" + (f"?thread_ts={thread}" if thread else ""),
        "text": text,
        "user": "U0SAM0001",
        **k,
    }


class T(unittest.TestCase):
    def setUp(self):
        f = self.f = Fakes(f"{HERE}/mods/orchestra-slack/slack.py", "slack")
        os.makedirs(f"{f.home}/.crew/view")
        os.makedirs(f.dir)
        self.put(
            ".crew/config.json",
            {
                "slack_workspace": "T0AAAAAAA",
                "slack_host": "x.slack.com",
                "slack_skip": ["bot hub", "U0KIM0001"],
                "slack_groups_skip": [],
                "max_working": 3,
            },
        )
        self.put(
            ".crew/state.json",
            {
                "slack_me": "U0ME00001",
                "slack_names": {"U0ME00001": "Me", "U0KIM0001": "Kim Park", "U0SAM0001": "Sam Lee"},
                "slack_bots": {"U0SAM0001": False},
                "seen": {"slack": NOW - 1000, "slack_groups": {"S0OPS0001": NOW - 1000}},
                "inbox": {"i1": {"source": "slack", "key": "C1/1", "name": "Sam Lee"}},
            },
        )
        self.put(
            ".crew/view/.slack-groups.json",
            {
                "at": int(NOW),
                "groups": {
                    "S0OPS0001": {"handle": "ops-team", "mine": True, "read": NOW, "was": [1, 2], "is": [1, 2]},
                    "S0HR00001": {"handle": "hr", "mine": False, "read": NOW, "was": [1, 2], "is": [1, 2]},
                },
            },
        )
        f.say("slackcli", "search messages", {"matches": []})

    def put(self, path, d):
        with open(f"{self.f.home}/{path}", "w") as f:
            json.dump(d, f)

    def found(self, *ms, who="<@U0ME00001>"):
        day = time.strftime("%Y-%m-%d", time.localtime(time.time() - 3 * 86400))
        self.f.say("slackcli", "search", {"matches": []})
        self.f.answers["slackcli"].insert(0, [f"search", 0, {"matches": []}, "", 0])
        self.q = {**getattr(self, "q", {}), f"{who} after:{day}": list(ms)}
        self.stand_in()

    def stand_in(self):  # the query is one argument with spaces, so this one looks at it itself
        p = f"{self.f.home}/bin/slackcli"
        with open(p) as f:
            text = f.read()
        mark = "files = ["
        extra = f"Q = {json.dumps(self.q)!r}\nif 'search' in args: print(json.dumps({{'matches': json.loads(Q).get(args[2], [])}})); sys.exit(0)\n"
        with open(p, "w") as f:
            f.write(text.replace(mark, extra + mark, 1))

    def rows(self):
        return self.f.file("rows.json")

    def read(self):
        self.assertEqual(self.f.run("read"), (0, "", ""))
        return [(r["name"], r["title"]) for r in self.rows()["news"]]

    def test_it_goes_on_where_crew_stopped(self):
        self.found(
            msg(-5, "<@U0ME00001> old"),
            msg(1, "<@U0ME00001> Please *look* at <https://a.b/c|this>"),
            msg(2, username="Bot Hub", user=None),
            msg(3, user="U0KIM0001"),
            msg(4, username="Other App", user=None),
        )
        self.assertEqual(self.read(), [("Sam Lee", "Please *look* at this"), ("Other App", "hello")])
        r = self.rows()["news"][0]
        self.assertEqual(
            (r["place"], r["who"], r["groups"], r["link"]), ("#team", "Sam Lee in #team", [], "https://x.slack.com/p1")
        )
        self.assertEqual(r["md"], "**@you** Please **look** at [this](https://a.b/c)")
        self.assertEqual(self.f.calls("whoami"), [])
        self.assertEqual(self.f.file("config.json")["skip"], ["bot hub", "U0KIM0001"])
        self.assertEqual(
            json.load(open(f"{self.f.home}/.crew/config.json"))["slack_skip"],
            ["bot hub", "U0KIM0001"],
            "crew's own file is only read",
        )
        self.put(".crew/state.json", {})
        self.assertEqual(len(self.read()), 2, "what it knows is its own now")
        self.assertIn("Other App in #team", self.f.run("list")[1])
        self.assertIn("**@you** Please", self.f.run("show", r["key"])[1])

    def test_groups_and_answers(self):
        g = "<!subteam^S0OPS0001> who can look?"
        self.found(msg(1, g), msg(2, g, user=None, username="Alerts"), msg(3, g + " <@U0ME00001>"), who="S0OPS0001")
        self.found(msg(9, "done", thread="5.5", user="U0ME00001"), who="from:<@U0ME00001>")
        self.assertEqual(self.read(), [("Sam Lee", "who can look?")])
        d = self.rows()
        self.assertEqual(
            (d["news"][0]["groups"], d["ended"][0]["thread"], d["ended"][0]["how"]),
            (["ops-team"], ["C1", "5.5"], "you replied"),
        )
        self.assertEqual(len(self.read()), 1)

    def test_what_is_missing_is_named(self):
        self.put(".crew/state.json", {})
        self.f.say("slackcli", "auth whoami", "{}")
        self.assertIn("Slack login has ended", self.f.run("read")[2])
        os.remove(f"{self.f.home}/.crew/config.json")
        os.remove(f"{self.f.dir}/config.json")
        self.assertIn("workspace ID is missing", self.f.run("read")[2])

    def form(self):
        return {x["key"]: x for g in json.loads(self.f.run("form")[1])["groups"] for x in g["fields"]}

    def save(self, was=None, **v):
        return self.f.click("act", "--text=" + json.dumps({"values": v, "was": was or {}}), "--", "-", "settings")

    def test_settings(self):
        f = self.form()
        self.assertEqual(
            (f["workspace"]["value"], f["skip"]["value"], f["groups_bots"]["value"]),
            ("T0AAAAAAA", "bot hub\nU0KIM0001", "false"),
        )
        self.assertEqual(
            (f["skip"]["names"]["U0KIM0001"], f["skip"]["known"][0], f["skip"]["kinds"]["bot hub"]),
            ("Kim Park", "U0SAM0001", "App"),
        )
        self.assertNotIn("U0ME00001", f["skip"]["known"])
        self.assertEqual(
            (f["groups_skip"]["known"], f["groups_skip"]["names"]["S0OPS0001"]), (["S0OPS0001"], "@ops-team")
        )
        for k, text, want in (
            ("skip", "bot hub\nSam Lee\nNew App", ["bot hub", "U0SAM0001", "new app"]),
            ("groups_skip", "@ops-team", ["S0OPS0001"]),
            ("groups_bots", "true", True),
            ("workspace", "T0BBBBBBB", "T0BBBBBBB"),
            ("host", "https://B.slack.com/", "b.slack.com"),
        ):
            with self.subTest(k):
                was = self.form()[k]["value"]
                self.assertEqual(self.save({k: was}, **{k: text})[0], 0)
                self.assertEqual(self.f.file("config.json")[k], want)
        for k, text in (
            ("skip", "x" * 81),
            ("groups_skip", "nobody"),
            ("groups_bots", "maybe"),
            ("workspace", "acme"),
            ("host", ""),
            ("other", "1"),
        ):
            with self.subTest(k, text=text):
                before = self.f.file("config.json")
                self.assertEqual(self.save(**{k: text})[0], 1)
                self.assertEqual(self.f.file("config.json"), before)
        self.assertIn("changed in the meantime", self.save({"host": "old"}, host="c.slack.com")[2])
        self.assertIn("Only the user", self.f.run("act", "--text={}", "--", "-", "settings", HC_TERMINAL_ID="t1")[2])

    def test_another_workspace_is_read_afresh(self):
        self.read()
        self.save(workspace="T0BBBBBBB")
        self.f.say("slackcli", "whoami", '{"user_id": "U0ME00002"}')
        self.f.say("slackcli", "usergroups list", {"usergroups": []})
        self.assertEqual(self.f.run("read")[0], 0)
        k = self.f.file("known.json")
        self.assertEqual((k["me"], k["groups"]["groups"]), ("U0ME00002", {}))

    def test_proof_never_has_the_text(self):
        link = "https://x.slack.com/archives/C1/p1767239000000100"
        say = lambda *a, **k: self.f.say("slackcli", "conversations get", *a, **k)
        say({"message": {"user": "U0ME00001", "text": "private words", "ts": "1"}})
        got = self.f.prove(link, "https://example.com/a")
        self.assertEqual(got, [("holds", "the message is there, from you"), None])
        say("", code=1, err='{"error":{"code":"not_found"}}')
        self.assertEqual(self.f.prove(link)[0][0], "fails")
        say("", code=1, err="signed out")
        self.assertEqual(self.f.prove(link)[0][0], "wait")


if __name__ == "__main__":
    unittest.main()
