import os, subprocess, tempfile, unittest

T = tempfile.mkdtemp()
os.environ["ONCALL_DB"], os.environ["ONCALL_CONFIG"] = os.path.join(T, "x.db"), os.path.join(T, "c.json")
from oncall_agent import knowledge as k, web
from oncall_agent.store import Store

NOW = 1798376400  # 2026-12-27 13:00 UTC
SYNC = """#!/bin/bash
echo "$*" >> "$(dirname "$0")/calls"
[ -f "$(dirname "$0")/fail" ] && { echo "2026-12-27 13:00:00 [ERROR] [x.sh] secret found" >&2; exit 1; }
case "$*" in *--apply*) cd "$2"; git add customers; git commit -qm x; git push -q origin HEAD:main;; esac
"""


def sh(*a, cwd=None):
    return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout


class K(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.o, self.kb = os.path.join(d, "o.git"), os.path.join(d, "kb")
        sh("git", "init", "-q", "--bare", "-b", "main", self.o)
        sh("git", "clone", "-q", self.o, self.kb)
        for c, v in (("user.name", "t"), ("user.email", "t@example.com")):
            sh("git", "config", c, v, cwd=self.kb)
        for p, t in (
            ("customers/acme/issues/a.md", "# A\n\nBody.\n"),
            ("customers/acme/log.md", "## 2026-12-26\n* **Update**: old\n"),
            ("customers/globex/issues/b.md", "# B\n"),
            ("scripts/customer-knowledge-sync.sh", SYNC),
            (".gitignore", "scripts/calls\nscripts/fail\n"),
        ):
            p = os.path.join(self.kb, p)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w").write(t)
        sh("git", "add", ".", cwd=self.kb)
        sh("git", "commit", "-qm", "1", cwd=self.kb)
        sh("git", "push", "-q", "origin", "HEAD:main", cwd=self.kb)
        self.s = Store(os.path.join(d, "t.db"))
        self.s.x(
            "INSERT INTO alerts(id,tiny,priority,customer,title,created,state) VALUES('i','7','P3','acme','t',1,'done')"
        )
        k.CUSTOMERS = {"acme": {"bundle": "acme"}}

    def add(self, t="issues/a: again on 2026-12-27, 5 errors", **kw):
        return k.add("acme", t, "7", now=NOW, kb=self.kb, **kw)

    def far(self, p):
        return sh("git", "show", "main:" + p, cwd=self.o)

    def clean(self):
        return sh("git", "status", "--porcelain", cwd=self.kb) == ""

    def draft(self, kind="knowledge", text="issues/a: x y"):
        self.s.x("INSERT INTO outbox(alert,ts,kind,text) VALUES('i',1,?,?)", kind, text)
        return self.s.one("SELECT MAX(n) n FROM outbox")["n"]

    def test_adds_and_pushes(self):
        self.assertEqual(self.add(), "issues/a")
        self.assertEqual(
            self.far("customers/acme/issues/a.md"),
            "# A\n\nBody.\n\n## Added from alerts\n\n* 2026-12-27: again on 2026-12-27, 5 errors\n",
        )
        self.assertTrue(
            self.far("customers/acme/log.md").startswith(
                "## 2026-12-27\n* **Update** [2026-12-27T13:00:00Z]: Updated concept `issues/a.md` (again"
            )
        )
        self.assertIn("old", self.far("customers/acme/log.md"))
        self.assertTrue(self.clean())
        self.add("issues/a: second")
        t = self.far("customers/acme/issues/a.md")
        self.assertEqual(t.count(k.HEAD), 1)
        self.assertLess(t.index("second"), t.index("again"))
        self.assertEqual(self.far("customers/acme/log.md").count("## 2026-12-27"), 1)
        n = sh("git", "rev-list", "--count", "main", cwd=self.o)
        self.add("issues/a: second")
        self.assertEqual(sh("git", "rev-list", "--count", "main", cwd=self.o), n)  # not twice

    def test_rehearsal_shares_nothing(self):
        self.add(apply=False)
        self.assertNotIn("again", self.far("customers/acme/issues/a.md"))
        self.assertTrue(self.clean())

    def test_failure_leaves_no_trace(self):
        open(os.path.join(self.kb, "scripts/fail"), "w").close()
        self.assertRaisesRegex(k.Problem, "^\\[?x?.*secret found$", self.add)
        self.assertTrue(self.clean())
        self.assertNotIn("again", self.far("customers/acme/issues/a.md"))

    def test_bad_pages(self):
        for t in (
            "no page here",
            "issues/none: x",
            "../globex/issues/b: x",
            "issues/../../globex/issues/b: x",
            "/etc/passwd: x",
        ):
            self.assertRaises(k.Problem, self.add, t)
        self.assertTrue(self.clean())
        open(os.path.join(self.kb, "customers/acme/new.md"), "w").close()
        self.assertRaisesRegex(k.Problem, "unfinished", self.add)

    def test_accept(self):
        now = lambda f: f()
        n = self.draft()
        self.assertEqual(k.accept(self.s, n, now, lambda *a: "issues/a"), {"ok": True})
        self.assertEqual(self.s.one("SELECT status FROM outbox WHERE n=?", n)["status"], "saved")
        self.assertIn("error", k.accept(self.s, n, now))

        def bad(*a):
            raise k.Problem("why")

        n = self.draft()
        k.accept(self.s, n, now, bad)
        self.assertEqual(
            self.s.one("SELECT status,detail FROM outbox WHERE n=?", n), {"status": "failed", "detail": "why"}
        )
        self.assertEqual(k.accept(self.s, n, lambda f: None), {"ok": True})
        k.resume(self.s)
        self.assertEqual(self.s.one("SELECT status FROM outbox WHERE n=?", n)["status"], "failed")
        self.assertIn("error", k.accept(self.s, self.draft("command"), now))
        k.CUSTOMERS = {}
        self.assertIn("error", k.accept(self.s, self.draft(), now))

    def test_done_never_looks_saved(self):
        web.SVC = type("V", (), {"s": self.s})()
        n = self.draft()
        self.assertIn("error", web.act("/api/outbox", {"n": n, "done": True}))
        self.assertEqual(self.s.one("SELECT status FROM outbox WHERE n=?", n)["status"], "waiting")
        self.assertEqual(web.act("/api/outbox", {"n": n}), {"ok": True})
        self.assertIn("error", web.act("/api/outbox", {"n": n}))
        c = self.draft("command")
        self.assertEqual(web.act("/api/outbox", {"n": c, "done": True}), {"ok": True})


if __name__ == "__main__":
    unittest.main()
