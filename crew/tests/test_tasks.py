"""python3 crew/tests/test_tasks.py: the life of a task as the command line has it: start, queue, report, close, open again. With a real git repository; Herdr and the chats are stand-ins."""

import contextlib, io, json, os, subprocess, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_inbox import crew

git = lambda *a: subprocess.run(
    ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True, text=True
).stdout.strip()


class T(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.json = f"{self.home}/claude.json"
        os.environ["CREW_CLAUDE_JSON"] = self.json
        with open(self.json, "w") as f:
            f.write("{}")
        self.c = c = crew()
        self.calls = []
        self.open = ["Other"]
        self.n = 0
        self.agent = False
        self.broken = None
        c.by_agent = lambda: self.agent
        c.needs_line = lambda: None
        c.check = lambda only=None: {}
        c.app_spaces = lambda *a: [{"id": n, "name": n} for n in self.open]
        c.app = self.app
        c.close_terminal = lambda t: self.calls.append(("end", t))
        self.repo = f"{self.home}/repo"
        os.makedirs(self.repo)
        git("init", "-q", "-b", "main", self.repo)
        git("-C", self.repo, "commit", "-q", "--allow-empty", "-m", "one")

    def app(self, what, **a):
        self.calls.append((what, a))
        if self.broken:
            raise RuntimeError(self.broken)
        if what in ("tab.new", "space.new"):
            self.n += 1
            if what == "space.new":
                self.open.append(a["name"])
            return {"terminal": f"t{self.n}", "tab": {"terminal": f"t{self.n}"}}
        return {}

    def run_(self, *a, ok=True):
        was, sys.argv = sys.argv, ["crew", *a]
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                self.c.main()
            code = 0
        except SystemExit as e:
            code = e.code or 0
        finally:
            sys.argv = was
        self.assertEqual(code == 0, ok, out.getvalue())
        return out.getvalue()

    def start(self, title="ACME-1 Look", *more, ok=True, customer="Acme", folder=None):
        return self.run_(
            "start",
            "--customer",
            customer,
            "--title",
            title,
            "--folder",
            folder or self.repo,
            "--ask",
            "Please look",
            "--brief",
            "Read only",
            *more,
            ok=ok,
        )

    def task(self, tid="c1"):
        return self.c.peek_state()["tasks"][tid]

    def set(self, tid, **kw):
        with self.c.state() as s:
            s["tasks"][tid].update(kw)

    def kinds(self, tid):
        return [e["kind"] for e in self.c.events_of({tid}).get(tid, [])]

    def opened(self):
        return [a for w, a in self.calls if w in ("tab.new", "space.new")]

    def test_start(self):
        said = self.start()
        t = self.task()
        a = self.opened()[0]
        self.assertIn("Started: c1", said)
        self.assertEqual(
            (t["state"], t["terminal"], t["customer"], t["ask"], t["brief"], t["source"]),
            ("active", "t1", "Acme", "Please look", "Read only", "crew"),
        )
        self.assertEqual(self.calls[0][0], "space.new", "a space that is not there is made")
        self.assertEqual((a["name"], a["folder"], a["focus"]), ("Acme", self.repo, False))
        self.assertEqual(a["argv"][0], "claude")
        self.assertIn(t["session"], a["argv"])
        self.assertIn("--remote-control=ACME-1 Look", a["argv"])
        for part in ("Please look", "Read only", "only for Acme", "crew report done"):
            self.assertIn(part, a["task"])
        self.assertEqual(self.kinds("c1"), ["asked", "started"])
        self.assertEqual(json.load(open(f"{self.c.ROOT}/view/board.json"))["tasks"][0]["id"], "c1")
        self.assertEqual(json.load(open(self.json)), {}, "a folder that is not trusted is left to the user")

    def test_the_same_work_twice_is_refused(self):
        self.start()
        self.assertIn("Overlaps with", self.start("ACME-1 Again", ok=False))
        self.assertEqual(len(self.opened()), 1)
        self.start("ACME-1 Again", "--overlap-ok")
        self.assertEqual(len(self.c.peek_state()["tasks"]), 2)

    def test_a_folder_that_is_not_there(self):
        self.assertIn("does not exist", self.start(folder=f"{self.home}/no", ok=False))
        self.start("New", "--mkdir", folder=f"{self.home}/no/new")
        self.assertTrue(os.path.isdir(f"{self.home}/no/new"))

    def test_when_all_slots_work_it_waits_and_then_starts(self):
        self.c.save(self.c.CONFIG, {"max_working": 1})
        self.start()
        self.assertIn("Queued: c2", self.start("B-2 Next"))
        self.assertEqual((self.task("c2")["state"], self.task("c2")["terminal"]), ("queued", None))
        self.start("C-3 Now", "--urgent")
        self.assertEqual(self.task("c3")["state"], "active", "an urgent one does not wait")
        self.set("c1", launching=0, status="idle")
        self.set("c3", launching=0, status="idle")
        self.c.snapshot = lambda: {
            t: {"address": t, "status": {"state": "idle"}, "labels": {}, "title": ""} for t in ("t1", "t2")
        }
        self.c.screen_of = lambda n: None
        self.c.show_pages = self.c.place_pages = lambda: None
        quiet = {f"{x}_at": 9e12 for x in ("fetch", "cost", "sort", "points")}
        with contextlib.redirect_stdout(io.StringIO()):
            self.c.tick(quiet)
        self.assertEqual((self.task("c2")["state"], self.task("c2")["terminal"]), ("active", "t3"))
        self.assertEqual(self.kinds("c2"), ["asked", "queued", "started"])

    def test_a_start_that_fails_asks_the_user(self):
        self.broken = "Herdr said no"
        self.assertIn("did not start", self.start(ok=False))
        self.assertIn("Herdr said no", self.task()["needs_you"])
        self.assertEqual(self.kinds("c1"), ["asked", "error"])

    def test_a_second_worker_in_one_repository_gets_its_own_worktree(self):
        self.start()
        self.start("B-2 Other")
        t = self.task("c2")
        self.assertEqual(os.path.realpath(t["folder"]), f"{os.path.realpath(self.c.ROOT)}/worktrees/repo-c2")
        self.assertEqual(git("-C", t["folder"], "branch", "--show-current"), "b-2-other-c2")
        self.set("c2", status="idle", launching=0)
        self.assertIn("Worktree removed, branch kept", self.run_("close", "c2", "Good"))
        self.assertFalse(os.path.exists(t["folder"]))
        self.assertIn("b-2-other-c2", git("-C", self.repo, "branch"))
        self.run_("resume", "c2")
        self.assertTrue(os.path.isdir(t["folder"]))
        self.assertEqual(self.task("c2")["state"], "active")
        with open(f"{t['folder']}/new", "w") as f:
            f.write("not committed")
        self.assertIn("Worktree kept", self.run_("close", "c2", "Good", "--force"))
        self.assertTrue(os.path.exists(f"{t['folder']}/new"))

    def test_report_then_close_then_open_again(self):
        self.start()
        self.set("c1", status="idle", launching=0)
        os.environ["HC_TERMINAL_ID"] = "t1"
        self.addCleanup(os.environ.pop, "HC_TERMINAL_ID", None)
        self.agent = True
        self.run_("report", "update", "Half way")
        self.assertEqual(self.task()["now"], "Half way")
        self.run_("report", "question", "Which one?")
        self.assertEqual(self.task()["question"]["text"], "Which one?")
        self.run_("report", "done", "All good, token=" + "abcdefgh" * 2, "--link", "https://example.com/1")
        t = self.task()
        self.assertEqual((t["review"], t["question"], t["links"]), (True, None, ["https://example.com/1"]))
        self.assertNotIn("abcdefgh", t["outcome"], "no secret stays")
        self.assertEqual(
            len(self.c.peek_state()["outbox"]), 2, "the orchestrator hears the question and the result, not each step"
        )
        self.assertIn("Closed c1", self.run_("close", "c1", "Fine"))
        t = self.task()
        self.assertEqual(
            (t["state"], t["terminal"], t["outcome"], t["closed_by"], t["outbox"]), ("closed", None, "Fine", "main", [])
        )
        self.assertIn(("end", "t1"), self.calls)
        self.assertIn("already closed", self.run_("close", "c1", "x", ok=False))
        self.agent = False
        session = t["session"]
        self.run_("resume", "c1", "--focus")
        t = self.task()
        self.assertEqual((t["state"], t["terminal"], t["ended"], t["session"]), ("active", "t2", None, session))
        self.assertIn("--resume", self.opened()[-1]["argv"])
        self.assertIn(("agent.focus", {"terminal": "t2"}), self.calls)
        self.assertIn("still open", self.run_("resume", "c1"))
        self.assertEqual(
            self.kinds("c1"), ["asked", "started", "update", "question", "done", "proof", "closed", "resumed"]
        )

    def test_what_may_not_be_closed(self):
        self.start()
        self.set("c1", launching=0, status="working")
        self.assertIn("Let it finish", self.run_("close", "c1", "x", ok=False))
        self.set("c1", status="idle", driver="you", user_end=time.time())
        self.assertIn("just using it", self.run_("close", "c1", "x", ok=False))
        self.set("c1", driver=None)
        self.assertIn("Say how it ended", self.run_("close", "c1", ok=False))
        self.set("c1", source="adopted")
        self.agent = True
        self.assertIn("started by the user", self.run_("close", "c1", "x", ok=False))
        self.assertEqual(self.task()["state"], "active")
        self.run_("close", "c1", "x", "--force", "--keep-open")
        self.assertNotIn(("end", "t1"), self.calls)

    def test_a_tab_that_is_gone_closes_its_task(self):
        self.start()
        self.set("c1", launching=0)
        with self.c.state() as s:
            self.c.observe(s, {}, {})
        self.assertEqual((self.task()["state"], self.task()["terminal"]), ("closed", None))
        self.assertIn("closed before it reported", self.c.peek_state()["outbox"][-1])


if __name__ == "__main__":
    unittest.main()
