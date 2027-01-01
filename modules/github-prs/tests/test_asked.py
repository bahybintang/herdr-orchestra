"""python3 modules/github-prs/tests/test_asked.py: pull requests that a Slack message asks for. `slackcli` and `gh` are stand-ins."""

import json, os, re, subprocess, sys, time, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, f"{HERE}/../../kit/tests")
sys.dont_write_bytecode = True
from fakes import PY, Fakes

URL = "https://github.com/acme/site/pull/7"
OLD = "2026-12-01T10:00:00Z"


class T(unittest.TestCase):
    def setUp(self):
        f = self.f = Fakes(f"{HERE}/mods/orchestra-prs/asked.py", "github-prs")
        os.makedirs(f"{f.home}/.crew")
        self.ts = f"{time.time() - 5000:.4f}"
        self.conf({"slack_workspace": "T1", "pr_worker": False})
        with open(f"{f.home}/.crew/state.json", "w") as h:
            json.dump({"slack_me": "U1"}, h)
        f.say("gh", "auth status", "  ✓ Logged in to github.com account robin (keyring)")
        f.say("gh", "auth token", "t")
        self.text(f"Please review {URL}")
        self.pr()

    def conf(self, d):
        with open(f"{self.f.home}/.crew/config.json", "w") as h:
            json.dump(d, h)

    def text(self, t):
        self.ask = t
        self.f.say("slackcli", "conversations read", {"messages": [{"ts": self.ts, "user": "U2", "text": t}]})

    def pr(self, state="OPEN", reviews=(), by="kim"):
        self.f.say(
            "gh",
            "api graphql",
            {
                "data": {
                    "p0": {
                        "pullRequest": {
                            "state": state,
                            "isDraft": False,
                            "headRefOid": "h1",
                            "author": {"login": by},
                            "reviews": {"nodes": list(reviews)},
                        }
                    }
                }
            },
        )

    def mine(self, oid="h1"):
        return {"author": {"login": "robin"}, "state": "APPROVED", "submittedAt": OLD, "commit": {"oid": oid}}

    def item(self, **k):
        return {
            "id": "i1",
            "source": "slack",
            "key": f"C1/{self.ts}",
            "thread": ["C1", self.ts],
            "ts": float(self.ts),
            "title": "t",
            "ask": self.ask,
            "links": ["https://x/1"],
            "keep": False,
            "taken": None,
            "taken_key": None,
            **k,
        }

    def run_(self, *a, **body):
        r = subprocess.run(
            [PY, "-I", self.f.program, *a], input=json.dumps(body), env=self.f.env, capture_output=True, text=True
        )
        return json.loads(r.stdout) if not r.returncode else r.stderr.strip()

    def check(self, *more, tasks=(), **k):
        return self.run_("check", *more, items=[self.item(**k)], tasks=list(tasks), points=[])

    def test_it_goes_when_all_is_handled(self):
        self.assertEqual(self.check()["clear"], {})
        self.pr("MERGED")
        self.assertEqual(self.check()["clear"], {"i1": "site#7 merged (PRs in the message)"})
        self.pr(reviews=[self.mine()])
        self.assertIn("approved by you", self.check()["clear"]["i1"])
        self.pr(reviews=[self.mine("older")])
        self.assertEqual(self.check()["clear"], {}, "a new commit after the approval")
        self.pr("MERGED")
        self.assertEqual(self.check(keep=True)["clear"], {})
        self.text(f"Thanks for the review {URL}")
        self.assertEqual(self.check()["clear"], {})
        self.text(f"Please review {URL} and the change request")
        self.assertEqual(self.check()["clear"], {})
        self.conf({"pr_clear": False})
        os.remove(f"{self.f.dir}/config.json")
        self.assertEqual(self.check(), {})

    def test_a_worker_only_when_switched_on_and_never_two(self):
        self.assertNotIn("start", self.check())
        os.remove(f"{self.f.dir}/config.json")
        self.conf({"pr_worker": True, "pr_folder": "~/w"})
        w = self.check()["start"]
        self.assertEqual(
            (w["items"], w["prs"], w["folder"], w["title"]),
            ({"i1": self.item()["key"]}, [URL], "~/w", "Review PRs: Inbox i1"),
        )
        self.assertIn(f"- i1: https://x/1\n  PRs in the message that are not handled yet: {URL}", w["brief"])
        t = {"id": "c1", "title": "x", "kind": "prs", "prs": [], "waits": False}
        self.assertNotIn("start", self.check(tasks=[t]))
        self.assertIn("start", self.check(tasks=[{**t, "waits": True}]))
        self.assertNotIn("start", self.check(tasks=[{**t, "waits": True, "prs": [URL]}]))
        self.assertNotIn("start", self.check(taken_key=self.item()["key"]))
        self.pr(by="robin")
        self.assertNotIn("start", self.check(), "the user's own")
        self.assertIsNone(re.search(r"\b(19|20)\d\d\b|asked for these", w["ask"] + w["brief"]))
        self.assertIn("switched on", w["brief"])

    def test_a_deleted_message_is_no_error(self):
        self.f.say("slackcli", "conversations read", code=1, err='{"error": "thread_not_found"}')
        d = self.check("--all")
        self.assertEqual((d["clear"], d["error"]), ({}, ""))
        self.assertIn("no longer in Slack", d["say"])
        self.f.say("slackcli", "conversations read", code=1, err="no network")
        self.assertIn("i1:", self.check()["error"])

    def test_what_it_would_do(self):
        s = self.check("--all")["say"]
        self.assertIn("i1   needs a review: t", s)
        self.assertIn("(Settings, GitHub PRs): off", s)

    def test_done_adds_the_mark_only_for_the_users_approval(self):
        done = lambda *a: self.run_("done", *a, item=self.item())
        self.assertIn("not handled yet", done())
        self.pr("MERGED")
        self.assertEqual(done()["note"], "")
        self.assertEqual(self.f.calls("react"), [])
        self.pr(reviews=[self.mine()])
        self.assertIn("add the check mark", done("--dry-run")["say"])
        self.assertEqual(self.f.calls("react"), [])
        self.f.say("slackcli", "conversations get", {"message": {}})
        self.f.say("slackcli", "messages react", {})
        self.assertIn("could not be confirmed", done())
        self.f.say(
            "slackcli", "conversations get", {"message": {"reactions": [{"name": "white_check_mark", "users": ["U1"]}]}}
        )
        self.assertEqual(done()["say"], "Check mark confirmed.")
        self.assertIn("Not in the message", done("--pr", "https://github.com/acme/site/pull/8"))

    def test_words_for_documents(self):
        self.pr("MERGED")
        self.text(f"Please review {URL} and wiki.acme.example/x")
        self.assertIn("i1", self.check()["clear"])
        os.remove(f"{self.f.dir}/config.json")
        self.conf({"not_pr": ["Wiki.acme"]})
        self.assertEqual(self.check()["clear"], {})

    def test_settings(self):
        form = lambda: {x["key"]: x for g in json.loads(self.f.run("form")[1])["groups"] for x in g["fields"]}
        save = lambda **v: self.f.click("act", "--text=" + json.dumps({"values": v}), "--", "-", "settings")
        self.assertEqual([form()[k]["value"] for k in ("clear", "worker")], ["true", "false"])
        self.assertEqual(form()["worker"]["ask"][0], "true")
        self.conf({"trusted_folders": ["~/Work"]})
        for k, x in (
            ("worker", "x"),
            ("folder", ""),
            ("folder", "/etc"),
            ("folder", "~/Work/../x"),
            ("folder", "~/Downloads"),
        ):
            self.assertEqual(save(**{k: x})[0], 1, (k, x))
        self.assertEqual(save(worker="true", folder="~/Work/PRs")[0], 0)
        d = self.f.file("config.json")
        self.assertEqual((d["worker"], d["folder"]), (True, "~/Work/PRs"))
        self.assertIn("Only the user", self.f.run("act", "--text={}", "--", "-", "settings", HC_TERMINAL_ID="t1")[2])


if __name__ == "__main__":
    unittest.main()
