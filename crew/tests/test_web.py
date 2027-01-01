"""python3 crew/tests/test_web.py: tasks that the user starts on the on-call web page, on a crew home of its own."""

import contextlib, fcntl, io, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from loader import Crew

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def crew():
    d = tempfile.mkdtemp()
    os.environ["CREW_HOME"] = d
    [os.makedirs(f"{d}/{x}") for x in ("view", "journal", "logs")]
    m = Crew(d)
    return m


SPACES = {
    "work": "~/Documents/Work/AcmeOps",
    "own": "AcmeOps",
    "groups": ["Tasks", "Projects", "Repositories", "Etc"],
    "loose": ["Etc"],
    "shared": ["Costs"],
    "inside": ["Inhouse"],
    "personal": "~/Documents/Personal",
}


class T(unittest.TestCase):
    def setUp(self):
        self.c = c = crew()
        self.opened = []
        c.HOME = tempfile.mkdtemp()
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.agent = False
        with open(f"{c.ROOT}/config.json", "w") as f:
            json.dump({"max_working": 10, "worker_model": "m", "spaces": SPACES}, f)
        c.by_agent = lambda: self.agent
        c.trust = lambda f: None
        c.repo_of = lambda f: None
        c.close_terminal = lambda t: self.opened.append(("closed", t))
        c.app_spaces = lambda timeout=90: [{"id": "s1", "name": "AcmeShop", "tabs": []}]
        c.recording = lambda: True
        c.open_tab = lambda customer, tab, folder, argv, first=None: (
            self.opened.append((customer, tab, folder, argv, first)) or "t1"
        )

    def run_(self, *argv, stdin=""):
        out, err, code = io.StringIO(), io.StringIO(), 0
        old = sys.argv, sys.stdin
        sys.argv, sys.stdin = ["crew", *argv], io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.c.main()
        except SystemExit as e:
            code = e.code
        finally:
            sys.argv, sys.stdin = old
        return code, out.getvalue(), err.getvalue()

    def start(self, text="Do it", title="Do it", customer="-", *more):
        return self.run_(
            "start",
            "--web",
            f"--customer={customer}",
            f"--title={title}",
            f"--folder={self.dir}",
            "--ask=-",
            "--brief=note",
            *more,
            stdin=text,
        )

    def web(self, *ids):
        return json.loads(self.run_("web", *ids)[1])

    def test_a_click_becomes_a_normal_task(self):
        code, out, _ = self.start("--model evil; $(id)\nline 2", "Alert: disk #7", "acmeshop")
        self.assertEqual(code, 0)
        self.assertIn("Started: c1", out)
        customer, tab, folder, argv, first = self.opened[0]
        self.assertEqual((customer, tab, folder), ("AcmeShop", "Alert: disk #7", self.dir))
        self.assertIn("--model evil; $(id)\nline 2", first)
        self.assertNotIn("evil", " ".join(argv))
        self.assertFalse([x for x in argv if "permission" in x or "dangerous" in x])
        self.assertIn("The user started you on the on-call web page", first)
        self.assertNotIn("Brief from the orchestrator", first)
        s = self.c.peek_state()
        self.assertEqual((s["tasks"]["c1"]["source"], s["tasks"]["c1"]["state"]), ("crew", "active"))
        self.assertIn("on-call web page", s["did"]["c1"])
        self.assertIn("c1", self.c.board_text(s))

    def test_an_ordinary_start_is_as_before(self):
        self.run_(
            "start", "--customer=acmeshop", "--title=x", f"--folder={self.dir}", "--ask=a", "--brief=-", stdin="b"
        )
        s = self.c.peek_state()
        self.assertEqual(self.opened[0][0], "acmeshop")
        self.assertIn("Brief from the orchestrator (main agent):\nb", self.opened[0][4])
        self.assertNotIn("web", s["tasks"]["c1"])
        self.assertFalse(s.get("did"))

    def test_an_agent_cannot_use_it(self):
        self.agent = True
        self.assertEqual(self.start()[0], 1)
        self.assertEqual((self.opened, self.c.peek_state()["tasks"]), ([], {}))

    def test_without_herdr_or_recorder_nothing_is_left_behind(self):
        self.c.recording = lambda: False
        self.assertIn("recorder", self.start()[2])
        self.assertIn("recorder", self.web()["problem"])
        self.c.app_spaces = lambda timeout=90: None
        self.assertIn("Herdr is not open", self.start()[2])
        self.assertIn("Herdr is not open", self.web()["problem"])
        self.assertEqual(self.c.peek_state()["tasks"], {})

    def test_a_failed_start_is_not_in_the_way_of_the_next(self):
        ok = self.c.open_tab

        def bad(*a, **k):
            raise RuntimeError("no terminal")

        self.c.open_tab = bad
        code, _, err = self.start()
        self.assertEqual(code, 1)
        self.assertIn("no terminal", err)
        s = self.c.peek_state()
        self.assertEqual((s["tasks"]["c1"]["state"], s["did"]), ("closed", {}))
        self.c.open_tab = ok
        self.assertEqual(self.start()[0], 0)

    def test_twice_names_the_first(self):
        self.start()
        code, _, err = self.start()
        self.assertEqual(code, 4)
        self.assertIn("c1 (", err)
        self.assertEqual(len(self.opened), 1)

    def test_the_limit_queues(self):
        self.c.config = lambda: {**self.c.DEFAULTS, "max_working": 0, "worker_model": "m"}
        self.assertIn("Queued: c1", self.start()[1])
        self.assertEqual(self.opened, [])
        self.assertEqual(self.web("c1")["tasks"][0]["state"], "queued")

    def test_state_link_and_close(self):
        self.start()
        self.run_("start", "--customer=X", "--title=other", f"--folder={self.dir}", "--ask=a", "--brief=b")
        sid = self.c.peek_state()["tasks"]["c1"]["session"]
        os.makedirs(f"{self.c.HOME}/.claude/sessions")
        put = lambda bridge: open(f"{self.c.HOME}/.claude/sessions/1.json", "w").write(
            json.dumps({"sessionId": sid, "bridgeSessionId": bridge})
        )
        put("session_01Ab")
        r = self.web("c1", "c2", "c9")
        self.assertEqual(
            [(t["id"], t["state"], t["link"]) for t in r["tasks"]],
            [("c1", "working", "https://claude.ai/code/session_01Ab")],
        )
        self.assertIsNone(r["problem"])  # c2 was not started there
        put("session_x/../evil")
        self.assertIsNone(self.web("c1")["tasks"][0]["link"])
        self.assertEqual(self.run_("close", "c1", "Stopped", "--force")[0], 0)
        self.assertEqual(self.opened[-1], ("closed", "t1"))
        t = self.web("c1")["tasks"][0]
        self.assertEqual((t["state"], t["last"], t["link"]), ("closed", "Stopped", None))
        self.assertEqual(self.c.peek_state()["tasks"]["c1"]["closed_by"], "you")

    def test_without_folder_rules_no_name_is_guessed(self):
        self.c.config = lambda: {}
        h = self.c.HOME
        s = {"tasks": {"c1": {"customer": "Shop", "folder": f"{h}/shop"}}}
        for folder, want in ((f"{h}/shop", "Shop"), (f"{h}/other", "Home"), (f"{h}/.kube", "Tools"), (h, "Home")):
            self.assertEqual(self.c.space_of(s, folder), want, folder)

    def test_the_space_of_a_folder(self):
        h, w = self.c.HOME, f"{self.c.HOME}/Documents/Work/AcmeOps"
        s = {
            "tasks": {
                "c1": {"customer": "ACME", "folder": f"{w}"},
                "c2": {"customer": "Tools", "folder": f"{h}/Documents/Personal/Repositories/crew"},
            }
        }
        for folder, want in (
            (w, "AcmeOps"),
            (f"{w}/Tasks", "AcmeOps"),
            (f"{w}/Tasks/acme/T-1", "ACME"),
            (f"{w}/Tasks/Costs/Acme/F-1", "ACME"),
            (f"{w}/Tasks/Costs", "Costs"),
            (f"{w}/Tasks/Inhouse/x", "AcmeOps"),
            (f"{w}/Repositories/Newco", "Newco"),
            (f"{w}/Etc/some-note", "AcmeOps"),
            (f"{w}/Etc/Newco/x", "Newco"),
            (f"{h}/Documents/Personal/Repositories/crew", "Tools"),
            (f"{h}/Documents/Personal/Repositories/car", "Personal"),
            (f"{h}/.kube", "Tools"),
            (f"{h}/Downloads", "AcmeOps"),
        ):
            self.assertEqual(self.c.space_of(s, folder), want, folder)

    def test_the_recorders_lock(self):
        c = crew()
        self.assertFalse(c.recording())
        own = open(f"{c.ROOT}/.recorder", "w")
        fcntl.flock(own, fcntl.LOCK_EX)
        self.assertTrue(c.recording())
        own.close()
        self.assertFalse(c.recording())


if __name__ == "__main__":
    unittest.main()
