"""python3 modules/github-prs/tests/test_prs.py: the list, one pull request, its changes, and every action. `gh` is a stand-in."""

import json, os, sys, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, f"{HERE}/../../kit/tests")
sys.dont_write_bytecode = True
from fakes import Fakes

URL, SHA = "https://github.com/acme/site/pull/7", "a" * 40


def row(n, **k):
    return {
        "number": n,
        "title": f"Change {n}",
        "url": f"https://github.com/acme/site/pull/{n}",
        "repository": {"nameWithOwner": "acme/site"},
        "author": {"login": "robin"},
        "createdAt": "2026-12-30T10:00:00Z",
        "updatedAt": "2026-12-31T10:00:00Z",
        "isDraft": False,
        **k,
    }


PR = {
    "body": "Why <!-- hidden --> it changes",
    "additions": 3,
    "deletions": 1,
    "changedFiles": 1,
    "reviewDecision": "REVIEW_REQUIRED",
    "statusCheckRollup": [{"name": "build", "conclusion": "FAILURE"}, {"context": "lint", "state": "SUCCESS"}],
    "baseRefName": "main",
    "state": "OPEN",
    "isDraft": False,
    "mergeable": "MERGEABLE",
    "mergeStateStatus": "CLEAN",
    "headRefOid": SHA,
    "author": {"login": "robin"},
    "comments": [{"author": {"login": "kim"}, "createdAt": "2026-12-31T09:00:00Z", "body": "password=hunter22 oops"}],
    "reviews": [{"author": {"login": "sam"}, "submittedAt": "2026-12-31T08:00:00Z", "body": "", "state": "APPROVED"}],
    "reviewRequests": [],
    "autoMergeRequest": None,
}
DIFF = "diff --git a/x.txt b/x.txt\n--- a/x.txt\n+++ b/x.txt\n@@ -1,2 +1,2 @@\n same\n-old\n+new\n"


class T(unittest.TestCase):
    def setUp(self):
        f = self.f = Fakes(f"{HERE}/mods/orchestra-prs/prs.py", "github-prs")
        f.say(
            "gh",
            "auth status",
            "  Logged in to github.com account me (keyring)\n  Logged in to github.com account work (keyring)",
        )
        f.say("gh", "auth token --user me", "T-me")
        f.say("gh", "auth token --user work", "T-work")
        f.say(
            "gh", "search prs --review-requested=@me", [row(7), row(8, createdAt="2026-01-01T00:00:00Z", isDraft=True)]
        )
        f.say("gh", "search prs --author=@me", [row(9)])
        f.say("gh", "pr view", PR)
        f.say(
            "gh",
            "api repos/acme/site",
            {"permissions": {"push": True}, "allow_squash_merge": True, "allow_rebase_merge": True},
        )
        f.say("gh", "api repos/acme/site/pulls/7/comments?per_page=100", [])
        f.say("gh", "pr diff", DIFF)

    def test_read_then_list_and_what_crew_gets(self):
        self.assertEqual(self.f.run("read"), (0, "", ""))
        d = self.f.file("data.json")
        self.assertEqual(([p["n"] for p in d["review"]], [p["n"] for p in d["mine"]], d["error"]), ([7, 8], [9], None))
        self.assertTrue(d["run"]["end"])
        out = self.f.run("list")[1]
        self.assertIn("2 open pull requests waiting for the user's review", out)
        self.assertIn(URL, out)
        self.assertNotIn("pull/9", out)
        self.assertIn("pull/9", self.f.run("list", "--mine")[1])
        self.assertNotIn(URL + "\n", self.f.run("list", "--old")[1] + "\n")
        self.assertIn("0 open", self.f.run("list", "--search=nothing")[1])
        r = self.f.file("rows.json")
        self.assertEqual(
            (r["brief"], [x["id"] for x in r["find"]], r["find"][0]["group"]),
            (
                "2 pull requests to review",
                [f"https://github.com/acme/site/pull/{n}" for n in (7, 8, 9)],
                "Pull requests",
            ),
        )
        self.assertNotIn("open", r)

    def test_a_failure_keeps_the_old_list(self):
        self.f.run("read")
        self.f.say("gh", "search prs", code=1, err="rate limited")
        self.assertEqual(self.f.run("read"), (1, "", "rate limited"))
        d = self.f.file("data.json")
        self.assertEqual((d["error"], len(d["review"])), ("rate limited", 2))
        self.assertIn("Last try failed: rate limited", self.f.run("list")[1])

    def test_what_is_missing_is_named(self):
        os.remove(f"{self.f.home}/bin/gh")
        self.assertIn("brew install gh", self.f.run("read")[2])
        self.f.say("gh", "auth status", "You are not logged in", code=1)
        self.assertIn("gh auth login", self.f.run("read")[2])

    def test_one_read_at_a_time(self):
        self.f.say("gh", "search prs --review-requested=@me", [row(7)], wait=0.6)
        a = self.f.start("read")
        self.assertTrue(self.f.until(lambda: self.f.file("data.json")["run"]["end"] is None))
        b = self.f.start("read")
        [p.communicate(timeout=30) for p in (a, b)]
        self.assertEqual(
            (a.returncode, b.returncode, len(self.f.calls("--review-requested=@me"))), (0, 0, 2)
        )  # two accounts, one round
        a = self.f.start("read")
        self.assertTrue(self.f.until(lambda: self.f.file("data.json")["run"]["end"] is None))
        b = self.f.start("read", "--fresh")
        [p.communicate(timeout=30) for p in (a, b)]
        self.assertEqual(len(self.f.calls("--review-requested=@me")), 6)

    def test_one_pull_request(self):
        code, out, _ = self.f.run("show", "--json", "--", URL)
        d = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(
            (d["md"], d["head"], d["methods"], d["own"], d["write"], d["account"]),
            ("Why  it changes", SHA, ["squash", "rebase"], False, True, "me"),
        )
        self.assertIn(["Checks", "1 failed: build"], d["facts"])
        self.assertEqual([c.get("tag") for c in d["talk"]], ["Approved", None])
        self.assertNotIn("hunter22", out)
        self.assertIn("kim", self.f.run("show", URL)[1])
        self.assertEqual(self.f.run("show", "https://example.com/x")[0], 1)

    def test_the_changes(self):
        self.assertEqual(
            json.loads(self.f.run("diff", URL)[1])["files"][0],
            {
                "path": "x.txt",
                "add": 1,
                "del": 1,
                "more": 0,
                "rows": [["@", None, "@@ -1,2 +1,2 @@"], [" ", 1, "same"], ["-", 2, "old"], ["+", 2, "new"]],
            },
        )

    def test_an_agent_is_refused(self):
        for env in ({"HC_TERMINAL_ID": "t1"},):
            code, _, err = self.f.run("act", "--text=x", "--", URL, "comment", **env)
            self.assertEqual(code, 1)
            self.assertIn("Only the user", err)
            self.assertEqual(self.f.calls("comment"), [])

    def test_the_user_clicks(self):
        self.assertEqual(self.f.click("act", "--text=Looks good", "--", URL, "comment")[0], 1)
        self.f.say("gh", "pr comment", "ok")
        self.assertEqual(
            self.f.click("act", "--text=Looks good", "--account=work", "--", URL, "comment"), (0, "Done.", "")
        )
        c = self.f.calls("comment")[-1]
        self.assertEqual((c[1:4], c[-1]["in"], c[-1]["token"]), (["pr", "comment", URL], "Looks good", "T-work"))
        with open(f"{self.f.dir}/actions.log") as l:
            self.assertIn(f"comment {URL} as work", l.read())

    def test_each_action_is_the_right_command(self):
        def cmd(action, *more):
            code, out, err = self.f.run("act", "--dry-run", *more, "--", URL, action)
            return json.loads(out)["cmd"][1:] if code == 0 else err

        h = f"--head={SHA}"
        self.assertEqual(
            cmd("merge", h, "--value=squash"), ["pr", "merge", URL, "--squash", "--match-head-commit", SHA]
        )
        self.assertEqual(
            cmd("auto", h, "--value=rebase"), ["pr", "merge", URL, "--auto", "--rebase", "--match-head-commit", SHA]
        )
        self.assertEqual(cmd("close"), ["pr", "close", URL])
        self.assertEqual(cmd("draft"), ["pr", "ready", URL, "--undo"])
        self.assertEqual(cmd("reviewer", "--value=kim"), ["pr", "edit", URL, "--add-reviewer", "kim"])
        for a in ("approve", "merge", "line"):
            self.assertIn(
                "commit you looked at", cmd(a, "--value=squash", "--text=x")
            )  # never an approval of something that was not on screen
        self.assertIn("Unknown way", cmd("merge", h, "--value=yolo"))
        self.assertIn("Write something", cmd("changes", h))
        self.assertIn("Unknown action", cmd("delete"))
        body = json.loads(
            json.loads(self.f.run("act", "--dry-run", h, "--text=Hm", "--value=a:b.txt:RIGHT:4", "--", URL, "line")[1])[
                "stdin"
            ]
        )
        self.assertEqual(body, {"body": "Hm", "commit_id": SHA, "path": "a:b.txt", "side": "RIGHT", "line": 4})

    def pr(self, **k):
        f = self.f
        f.say("gh", "auth status", "account robin (keyring)")
        f.say("gh", "auth token", "t0")
        f.say("gh", "pr view", {**PR, **k})

    def test_proof_of_a_pull_request(self):
        good = [{"name": "build", "conclusion": "SUCCESS"}]
        self.pr()
        bad, seen, merged = self.f.prove(URL, (URL, "open", "red"), (URL, "merged"))
        self.assertEqual(bad, ("fails", "open, review still needed, checks: 1 failed: build"))
        self.assertEqual(seen[0], "holds", "the worker said that they are red")
        self.assertEqual(merged[0], "fails")
        self.assertEqual(self.f.prove((URL, "open"))[0][0], "fails", "open and red is not fine by itself")
        self.pr(statusCheckRollup=[{"name": "build", "status": "IN_PROGRESS", "conclusion": ""}])
        self.assertEqual(self.f.prove((URL, "open"))[0], ("wait", "open, review still needed, checks: 1 running"))
        self.pr(state="MERGED", statusCheckRollup=good, reviewDecision="APPROVED")
        self.assertEqual(self.f.prove((URL + "/files", "merged", "approved"))[0][0], "holds")
        mine = [{"author": {"login": "robin"}, "state": "APPROVED"}]
        self.pr(reviews=mine, statusCheckRollup=good)
        self.assertEqual(self.f.prove((URL, "approved"))[0][0], "holds", "the user's own approval counts")
        self.pr(reviews=[*mine, {"author": {"login": "robin"}, "state": "DISMISSED"}], statusCheckRollup=good)
        self.assertEqual(self.f.prove((URL, "approved"))[0][0], "fails", "until it is dismissed")

    def test_proof_of_a_commit_a_run_and_a_release(self):
        at = "https://github.com/acme/site"
        self.pr()
        api = lambda path, out, **k: self.f.say("gh", f"api repos/acme/site/{path}", out, **k)
        one = lambda **k: {"check_runs": [{"name": "test", **k}]}
        runs = f"commits/{SHA}/check-runs?per_page=100"
        api(f"commits/{SHA}", {"commit": {"committer": {"date": "2026-12-30T10:00:00Z"}}})
        api(runs, one(status="completed", conclusion="failure"))
        api(f"commits/{SHA}/status", {"statuses": []})
        self.assertEqual(self.f.prove(f"{at}/commit/{SHA}")[0], ("fails", "on github, checks: 1 failed: test"))
        api(runs, one(status="queued", conclusion=None))
        self.assertEqual(self.f.prove(f"{at}/commit/{SHA}")[0][0], "wait")
        api(f"commits/{SHA}", "", code=1, err="gh: No commit found for SHA (HTTP 422)")
        self.assertEqual(self.f.prove(f"{at}/commit/{SHA}")[0], ("fails", "this commit is not on GitHub"))
        api("actions/runs/5", {"name": "Apply", "status": "completed", "conclusion": "failure"})
        run = f"{at}/actions/runs/5"
        got = self.f.prove(run, (run, "red"), (run, "failure"), (run, "green"))
        self.assertEqual([x[0] for x in got], ["fails", "holds", "holds", "fails"])
        api("actions/runs/5", {"name": "Apply", "status": "in_progress", "conclusion": None})
        self.assertEqual(self.f.prove(run)[0], ("wait", "Apply: in progress"))
        api("releases/tags/v1", {"draft": False})
        self.assertEqual(self.f.prove(f"{at}/releases/tag/v1")[0], ("holds", "published"))

    def test_proof_leaves_the_rest_alone_and_does_not_guess(self):
        self.pr()
        self.assertEqual(self.f.prove("ACME-1", "https://github.com/acme/site"), [None, None])
        self.f.say("gh", "pr view", "", code=1, err="error connecting to api.github.com")
        self.assertEqual(self.f.prove(URL)[0][0], "wait", "GitHub down is not a false claim")


if __name__ == "__main__":
    unittest.main()
