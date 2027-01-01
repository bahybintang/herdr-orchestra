import json, os, tempfile, unittest

T = tempfile.mkdtemp()
C = os.path.join(T, "config.json")
os.environ["ONCALL_CONFIG"] = C
os.environ["ONCALL_DB"] = os.path.join(T, "x.db")
from oncall_agent import guidance as g


def put(p, t):
    p = os.path.join(T, p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write(t)
    return p


class G(unittest.TestCase):
    def setUp(self):
        g.COPY = tempfile.mkdtemp()
        self.a = put("rules/a.md", "Rule A")
        put("rules/skipme.md", "Hidden")
        put("memory/f.md", "---\nname: f\n---\nNote F")
        put("memory/MEMORY.md", "index")
        put("skills/check/SKILL.md", "---\nname: check\ndescription: Checks things\n---\nCheck body")
        put("skills/other/SKILL.md", "---\nname: other\ndescription: >-\n  Does other\n  work\n---\nOther body")
        put("skills/other/references/x.md", "Extra")
        put("secret.md", "SECRET")
        open(C, "w").write(
            json.dumps(
                {
                    "guidance": {
                        "notes": [T + "/rules", T + "/memory"],
                        "skills": [T + "/skills"],
                        "inline": ["check"],
                        "skip": ["skipme.md"],
                    }
                }
            )
        )

    def tearDown(self):
        os.chmod(self.a, 0o600)

    def test_text(self):
        self.assertEqual(g.sync(), [])
        t = g.text()
        for w in ("Rule A", "Note F", "Check body", "- other: Does other work", "read-only"):
            self.assertIn(w, t)
        for w in ("Hidden", "Other body", "name: f"):
            self.assertNotIn(w, t)

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_edit_is_picked_up_and_unreadable_keeps_the_last_copy(self):
        g.sync()
        put("rules/a.md", "Rule A2")
        g.sync()
        self.assertIn("Rule A2", g.text())
        os.chmod(self.a, 0)
        self.assertEqual(g.sync(), ["a.md"])
        self.assertIn("Rule A2", g.text())

    def test_nothing_configured(self):
        open(C, "w").write("{}")
        g.sync()
        self.assertEqual(g.text(), "")

    def test_skill_files_stay_inside(self):
        self.assertIn("Extra", g.show("other", "references/x.md"))
        self.assertNotIn("SECRET", g.show("other", "../../secret.md"))
        self.assertNotIn("SECRET", g.show("other", T + "/secret.md"))
        self.assertIn("no such skill", g.show("../rules"))


if __name__ == "__main__":
    unittest.main()
