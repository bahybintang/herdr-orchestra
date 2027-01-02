"""python3 modules/jira/tests/test_jira.py: the list, one ticket, its settings, and every action. `acli` is a stand-in."""

import json, os, sys, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, f"{HERE}/../../kit/tests")
sys.dont_write_bytecode = True
from fakes import Fakes


def row(key, title, status="To Do"):
    return {
        "key": key,
        "fields": {
            "summary": title,
            "status": {"name": status, "statusCategory": {"name": status}},
            "priority": {"name": "High"},
        },
    }


DOC = lambda *c: {"type": "doc", "content": [{"type": "paragraph", "content": list(c)}]}
TICKET = {
    "fields": {
        "summary": "Rotate keys",
        "description": DOC(
            {"type": "text", "text": "Every "}, {"type": "text", "text": "month", "marks": [{"type": "strong"}]}
        ),
        "created": "2026-12-01T10:00:00.000+0300",
        "updated": "2026-12-02T10:00:00.000+0300",
        "reporter": {"displayName": "Kim"},
        "assignee": None,
        "priority": {"name": "High"},
        "status": {"name": "To Do"},
        "issuetype": {"name": "Task"},
        "comment": {
            "comments": [
                {
                    "author": {"displayName": "Robin"},
                    "created": "2026-12-02T10:00:00.000+0300",
                    "body": DOC({"type": "text", "text": "Done soon"}),
                    "jsdPublic": False,
                }
            ]
        },
    }
}


class T(unittest.TestCase):
    def setUp(self):
        f = self.f = Fakes(f"{HERE}/mods/orchestra-jira/jira.py", "jira")
        f.say("acli", "jira auth status", "✓ Authenticated\n  Site: acme.atlassian.net\n  Email: x@example.com")
        f.say("acli", "workitem search", [row("ACME-1", "Rotate keys"), row("DESK-2", "Login fails", "In Progress")])
        f.say("acli", "project view --key ACME", {"projectTypeKey": "software"})
        f.say("acli", "project view --key DESK", {"projectTypeKey": "service_desk"})
        f.say("acli", "workitem view", TICKET)

    def test_read_then_list_and_what_crew_gets(self):
        self.assertEqual(self.f.run("read"), (0, "", ""))
        d = self.f.file("data.json")
        self.assertEqual(
            ([r["url"] for r in d["rows"]], d["projects"]),
            (["https://acme.atlassian.net/browse/ACME-1", "https://acme.atlassian.net/browse/DESK-2"], ["ACME"]),
        )  # no new tickets on a service desk
        self.assertIn("ACME-1  [To Do]  Rotate keys  (High)", self.f.run("list")[1])
        self.assertNotIn("ACME-1", self.f.run("list", "--search=login")[1])
        r = self.f.file("rows.json")
        self.assertEqual(
            (r["brief"], r["open"][0]),
            (
                "2 open Jira tickets",
                {
                    "key": "ACME-1",
                    "title": "ACME-1 Rotate keys",
                    "ask": "Rotate keys",
                    "who": "Assigned to you, To Do",
                    "link": "https://acme.atlassian.net/browse/ACME-1",
                },
            ),
        )
        self.assertEqual([x["id"] for x in r["find"]], ["ACME-1", "DESK-2"])

    def test_what_is_missing_is_named(self):
        os.remove(f"{self.f.home}/bin/acli")
        self.assertIn("brew install acli", self.f.run("read")[2])
        self.f.say("acli", "jira auth status", "✗ unauthorized", code=1)
        self.assertIn("acli jira auth login", self.f.run("read")[2])

    def test_one_ticket(self):
        d = json.loads(self.f.run("show", "--json", "--", "ACME-1")[1])
        self.assertEqual(
            (d["md"], d["statuses"], d["desk"], d["talk"][0]["tag"]), ("Every **month**", ["In Progress"], False, None)
        )
        self.assertIn(["Assignee", "Nobody"], d["facts"])
        d = json.loads(self.f.run("show", "--json", "--", "DESK-2")[1])
        self.assertEqual((d["desk"], d["talk"][0]["tag"]), (True, "Internal"))
        self.assertEqual(self.f.run("show", "--", "nope")[0], 1)

    def test_a_project_it_cannot_read_counts_as_a_service_desk(
        self,
    ):  # so the page warns that a customer may read along
        self.f.say("acli", "project view --key ACME", code=1, err="no")
        d = json.loads(self.f.run("show", "--json", "--", "ACME-1")[1])
        self.assertEqual((d["desk"], d["statuses"]), (True, []))

    def test_settings(self):
        g = json.loads(self.f.run("form")[1])
        self.assertEqual((g["groups"][0]["fields"][0]["value"], g["rev"]), ("acme.atlassian.net", ""))
        save = lambda v, rev: self.f.click(
            "act", "--text=" + json.dumps({"values": {"site": v}, "rev": rev}), "--", "-", "settings"
        )
        self.assertIn("does not look right", save("nodot", "")[2])
        self.assertEqual(save("https://B.example.net/", "")[0], 0)
        self.assertEqual(self.f.file("config.json"), {"site": "b.example.net"})
        self.assertIn("changed in the meantime", save("c.example.net", "")[2])
        g = json.loads(self.f.run("form")[1])
        self.assertEqual(save("c.example.net", g["rev"])[0], 0)
        self.f.run("read")
        self.assertEqual(self.f.file("data.json")["rows"][0]["url"], "https://c.example.net/browse/ACME-1")

    def test_an_agent_is_refused(self):
        for a in (["ACME-1", "comment"], ["-", "settings"]):
            code, _, err = self.f.run("act", "--text=x", "--", *a, HC_TERMINAL_ID="t1")
            self.assertEqual(code, 1)
            self.assertIn("Only the user", err)
        self.assertEqual(self.f.calls("comment"), [])

    def test_the_user_clicks(self):
        self.f.say("acli", "workitem comment create", "✓ ok")
        self.assertEqual(self.f.click("act", "--text=Hello", "--", "ACME-1", "comment"), (0, "Done.", ""))
        self.assertEqual(self.f.calls("comment")[-1][-1]["files"], ["Hello"])
        self.f.say("acli", "workitem create", {"key": "ACME-9"})
        self.assertEqual(self.f.click("act", "--text=Title\nMore", "--value=Bug", "--", "ACME", "create")[1], "ACME-9")
        c = self.f.calls("create", "--project")[-1]
        self.assertEqual(
            (c[c.index("--summary") + 1], c[c.index("--type") + 1], c[-1]["files"]), ("Title", "Bug", ["More"])
        )
        self.f.say("acli", "workitem transition", "✗ Error: no such status", code=0)
        self.assertEqual(
            self.f.click("act", "--value=Gone", "--", "ACME-1", "status")[2], "no such status"
        )  # acli says 0 for some failures

    def test_proof(self):
        say = lambda name, group, **k: self.f.say(
            "acli", "workitem view", {"fields": {"status": {"name": name, "statusCategory": {"name": group}}, **k}}
        )
        say("In Progress", "In Progress", assignee={"displayName": "Kim"})
        at = "https://acme.atlassian.net/browse/ACME-1"
        got = self.f.prove(("ACME-1", "done"), at, at.replace("acme.", "other."), "Dr0AAAAAAAA")
        self.assertEqual(got[0], ("fails", "In Progress, assigned to Kim"))
        self.assertEqual((got[1][0], got[2], got[3]), ("holds", None, None))
        say("Resolved", "Done", assignee=None, resolution=None)
        self.assertEqual(
            self.f.prove(("ACME-1", "done"), ("ACME-1", "resolved")),
            [("holds", "Resolved, assigned to nobody, no resolution set")] * 2,
        )
        self.f.say(
            "acli", "workitem view", "", code=1, err="✗ Error: Issue does not exist or you do not have permission"
        )
        self.assertEqual(self.f.prove("ACME-9")[0][0], "fails")
        self.f.say("acli", "workitem view", "", code=1, err="no network")
        self.assertEqual(self.f.prove("ACME-1")[0][0], "wait")


if __name__ == "__main__":
    unittest.main()
