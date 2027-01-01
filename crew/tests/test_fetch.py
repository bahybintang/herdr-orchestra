"""python3 crew/tests/test_fetch.py: one read at a time, what the panel can see of it, and how it ends. Nothing real is read."""

import contextlib, io, json, os, signal, subprocess, sys, tempfile, threading, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from loader import Crew

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def crew(d):
    os.environ.update(CREW_HOME=d, HERDR_APP_HOME=d)
    m = Crew(d)
    return m


# The real command in a process of its own, with stand-ins for what it reads. HANG names the source that does not
# answer.
RUN = """
import sys, os, time; sys.path.insert(0, %r); import test_fetch as T
c = T.crew(os.environ["CREW_HOME"]); c.FETCH_MAX = int(os.environ.get("MAX", 170))
def one(name, value):
    def f(*a):
        open(os.environ["CREW_HOME"] + "/read.log", "a").write(name + "\\n"); time.sleep(60 if os.environ.get("HANG") == name else float(os.environ.get("SLOW", 0)))
        if os.environ.get("FAIL") == name: raise RuntimeError(name + " is down")
        return value
    return f
c.pages = lambda: [{"id": "jira", "title": "Jira", "read": ["x"]}, {"id": "prs", "title": "PRs", "read": ["x"]}, *([{"id": "slack", "title": "Slack", "read": ["x"]}] if "NOSLACK" not in os.environ else [])]; c.read_module = lambda p, fresh=False: one(p["id"], None)(); c.check = lambda only=None: {}
sys.argv = ["crew", "fetch", *sys.argv[1:]]; c.main()
""" % os.path.join(HERE, "tests")


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        [os.makedirs(f"{self.d}/{x}") for x in ("view", "journal", "logs")]

    def go(self, *a, **env):
        return subprocess.Popen(
            [sys.executable, "-c", RUN, *a],
            env={**os.environ, "CREW_HOME": self.d, "HERDR_APP_HOME": self.d, **{k: str(v) for k, v in env.items()}},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def end(self, p):
        out, err = p.communicate(timeout=30)
        return p.returncode, err

    def view(self, n):
        try:
            return json.load(open(f"{self.d}/view/{n}.json"))
        except FileNotFoundError:
            return {}

    def log(self):
        return open(f"{self.d}/read.log").read().split()

    def until(self, ok):
        t = time.time() + 10
        while not ok() and time.time() < t:
            time.sleep(0.02)
        self.assertTrue(ok())

    def test_without_slack_nothing_asks_for_it(self):
        self.assertEqual(self.end(self.go()), (0, ""))
        self.assertIn("slack", self.view("sources")["at"])
        self.assertEqual(self.end(self.go(NOSLACK=1)), (0, ""))
        self.assertEqual(self.log().count("slack"), 1)
        self.assertEqual(set(self.view("sources")["at"]), {"jira", "prs"})

    def test_it_says_what_it_reads_and_that_it_ended(self):
        p = self.go(SLOW=0.3)
        self.until(lambda: self.view("fetch").get("now") == "prs")
        self.assertIsNone(self.view("fetch")["end"])
        self.assertIn("jira", self.view("sources")["at"])  # the first page has its news already
        self.assertEqual(self.end(p), (0, ""))
        f = self.view("fetch")
        self.assertEqual((f["now"], f["failed"]), (None, {}))
        self.assertGreater(f["end"], f["start"])
        self.assertEqual(set(self.view("sources")["at"]), {"jira", "prs", "slack"})

    def test_a_second_one_waits_for_the_first_and_reads_nothing(self):
        a = self.go(SLOW=0.3)
        self.until(lambda: self.view("fetch").get("now"))
        b = self.go()
        self.assertEqual([self.end(a)[0], self.end(b)[0]], [0, 0])
        self.assertEqual(self.log(), ["jira", "prs", "slack"])

    def test_the_second_one_gets_the_failure_too(self):
        a = self.go(SLOW=0.3, FAIL="slack")
        self.until(lambda: self.view("fetch").get("now"))
        b = self.go()
        self.assertEqual(self.end(a), (1, "Could not read Slack: slack is down\n"))
        self.assertEqual(self.end(b), (1, "Could not read Slack: slack is down\n"))

    def test_after_an_action_it_reads_again_even_when_one_runs(
        self,
    ):  # the running one may have read it before the action
        a = self.go(SLOW=0.3)
        self.until(lambda: self.view("fetch").get("now") == "slack")
        b = self.go("prs")
        self.end(a)
        self.assertEqual(self.end(b)[0], 0)
        self.assertEqual(self.log().count("prs"), 2)

    def test_a_part_does_not_count_as_everything(self):
        a = self.go("prs", SLOW=0.5)
        self.until(lambda: self.view("fetch").get("now"))
        b = self.go()
        self.end(a)
        self.end(b)
        self.assertEqual(self.log(), ["prs", "jira", "prs", "slack"])

    def test_one_source_down_the_rest_is_fresh(self):
        self.assertEqual(self.end(self.go(FAIL="prs"))[0], 1)
        s = self.view("sources")
        self.assertEqual(s["errors"], {"prs": "prs is down"})
        self.assertEqual(set(s["at"]), {"jira", "slack"})
        self.assertEqual(self.end(self.go()), (0, ""))
        self.assertEqual(self.view("sources")["errors"], {})

    def test_a_read_that_hangs_ends(self):
        t = time.time()
        code, err = self.end(self.go(HANG="prs", MAX=1))
        self.assertLess(time.time() - t, 10)
        self.assertEqual(code, 1)
        self.assertIn("Could not read PRs: no answer", err)
        f = self.view("fetch")
        self.assertTrue(f["end"])
        self.assertEqual(set(f["failed"]), {"prs", "slack"})
        self.assertIn("jira", self.view("sources")["at"])
        self.assertEqual(set(self.view("sources")["errors"]), {"prs", "slack"})

    def test_a_read_that_is_stopped_says_so(self):
        p = self.go(HANG="jira")
        self.until(lambda: self.view("fetch").get("now"))
        p.send_signal(signal.SIGTERM)
        self.assertEqual(self.end(p)[0], 1)
        self.assertTrue(self.view("fetch")["end"])

    def test_a_read_that_was_killed_blocks_nobody(self):
        p = self.go(HANG="jira")
        self.until(lambda: self.view("fetch").get("now"))
        p.kill()
        self.end(p)
        self.assertIsNone(self.view("fetch")["end"])
        self.assertEqual(self.end(self.go())[0], 0)
        self.assertTrue(self.view("fetch")["end"])


if __name__ == "__main__":
    unittest.main(warnings="ignore")
