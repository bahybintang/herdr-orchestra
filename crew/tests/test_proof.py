"""python3 crew/tests/test_proof.py: the proof behind a done report. What crew reads itself, what stays the worker's word, and what happens when it does not hold."""

import json, os, subprocess, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_tasks
from test_tasks import git

PR = "https://github.com/acme/site/pull/7"


def put(path, text):
    with open(path, "w") as f:
        f.write(text)


class T(test_tasks.T):
    """Its helpers; its own tests run in test_tasks.py."""

    def setUp(self):
        super().setUp()
        self.says = {}
        self.asked = []
        self.c.ask_proof = self.ask_proof
        self.c.look_up = lambda url: (200, url)
        self.start()

    def ask_proof(self, rows):
        self.asked.append([(r["ref"], r["want"]) for r in rows])
        return {n: self.says[r["ref"]] for n, r in enumerate(rows) if r["ref"] in self.says}

    def done(self, *more, text="All set"):
        return self.run_("report", "done", text, "--task", "c1", *more)

    def told(self):
        return self.c.peek_state()["outbox"]

    def rows(self):
        return self.task()["proof"]["rows"]

    def test_the_workers_word_has_claim_way_and_what_it_showed(self):
        self.done(
            "--proof", "Rollout is healthy | kubectl rollout status, 10:02 UTC | 3 of 3 ready", "--unchecked", "Load"
        )
        r = self.rows()[0]
        self.assertEqual(
            (r["what"], r["how"], r["shows"], r["state"]),
            ("Rollout is healthy", "kubectl rollout status, 10:02 UTC", "3 of 3 ready", "said"),
        )
        self.assertEqual(self.task()["proof"]["unchecked"], ["Load"])
        self.assertEqual(len(self.told()), 1, "one message, not one for each part")
        self.assertIn("worker's word: Rollout is healthy", self.told()[0])
        self.assertIn("Not checked: Load", self.told()[0])

    def test_a_claim_alone_is_no_proof(self):
        said = self.run_("report", "done", "x", "--task", "c1", "--proof", "It works", ok=False)
        self.assertIn("<claim> | <how you checked> | <what it showed>", said)
        self.assertIsNone(self.task()["outcome"], "nothing is half recorded")

    def test_done_without_proof_is_kept_and_marked(self):
        said = self.done()
        self.assertEqual(self.task()["outcome"], "All set")
        self.assertIn("without proof", said)
        self.assertIn("NO PROOF", self.told()[0])
        self.assertTrue(self.card()["none"])

    def card(self):
        return json.loads(self.c.raw(f"{self.c.ROOT}/view/board.json"))["tasks"][0]["proof"]

    def test_crew_reads_it_and_says_what_does_not_hold(self):
        self.says[PR] = {"state": "fails", "says": "open, 2 checks failed: build, lint"}
        said = self.done("--check", f"{PR} = merged")
        self.assertEqual(self.asked, [[(PR, ["merged"])]])
        self.assertIn("DOES NOT HOLD", said)
        self.assertIn("2 checks failed", said)
        self.assertIn("DOES NOT HOLD", self.told()[0])
        self.assertEqual(self.card()["rows"][0]["state"], "fails")

    def test_a_link_is_read_without_being_asked_to(self):
        self.says[PR] = {"state": "fails", "says": "1 check failed"}
        self.done("--link", PR, "--link", "https://docs.example.com/a")
        self.assertEqual([(r["ref"], r["state"]) for r in self.rows()], [(PR, "fails")], "only what a module knows")
        self.assertFalse(self.card()["none"])

    def test_a_link_with_its_own_check_is_read_once(self):
        self.says[PR] = {"state": "holds", "says": "open"}
        self.done("--link", PR, "--check", f"{PR} = open")
        self.assertEqual(len(self.rows()), 1)

    def test_what_still_runs_is_read_again_until_it_ends(self):
        self.says[PR] = {"state": "wait", "says": "2 checks running"}
        self.done("--check", PR)
        self.assertIn("not settled yet", self.told()[0])
        self.c.proof_again(time.time())
        self.assertEqual(len(self.told()), 1, "nothing new, nothing said")
        self.says[PR] = {"state": "fails", "says": "1 check failed"}
        self.c.proof_again(time.time())
        self.c.proof_again(time.time())
        self.assertEqual(len(self.told()), 2)
        self.assertIn("DOES NOT HOLD", self.told()[1])

    def test_also_after_the_task_was_closed(self):
        self.says[PR] = {"state": "wait", "says": "running"}
        self.done("--check", PR)
        self.assertIn("not settled yet", self.run_("close", "c1"))
        self.says[PR] = {"state": "fails", "says": "1 check failed"}
        self.c.proof_again(time.time())
        self.assertIn("closed", self.told()[-1])

    def test_it_stops_asking_after_a_day(self):
        self.says[PR] = {"state": "wait", "says": "running"}
        self.done("--check", PR)
        self.c.proof_again(time.time() + 90000)
        self.assertEqual(self.rows()[0]["state"], "unread")
        n = len(self.asked)
        self.c.proof_again(time.time() + 90000)
        self.assertEqual(len(self.asked), n)

    def test_a_report_that_was_cut_off_still_reaches_the_orchestrator(self):
        def cut(rows):
            raise KeyboardInterrupt

        self.c.ask_proof = cut
        with self.assertRaises(KeyboardInterrupt):
            self.done("--check", PR)
        self.assertEqual((self.task()["outcome"], self.told()), ("All set", []))
        self.c.ask_proof = self.ask_proof
        self.c.proof_again(time.time() + 10)
        self.assertEqual(self.told(), [], "the worker may still be reading")
        self.c.proof_again(time.time() + 300)
        self.assertEqual(len(self.told()), 1)
        self.assertIn("All set", self.told()[0])

    def test_closing_what_does_not_hold_needs_a_reason(self):
        self.says[PR] = {"state": "fails", "says": "1 check failed"}
        self.done("--check", PR)
        self.agent = True
        self.assertIn("--unproven", self.run_("close", "c1", ok=False))
        self.assertEqual(self.task()["state"], "active")
        self.run_("close", "c1", "--unproven", "The failed check is a flaky one")
        self.assertEqual(self.task()["proof"]["why"], "The failed check is a flaky one")

    def test_a_close_reads_it_again_first(self):
        self.says[PR] = {"state": "fails", "says": "1 check failed"}
        self.done("--check", PR)
        self.says[PR] = {"state": "holds", "says": "5 checks passed"}
        self.agent = True
        self.run_("close", "c1")
        self.assertEqual(self.rows()[0]["state"], "holds")

    def test_the_user_closes_whatever_they_like(self):
        self.says[PR] = {"state": "fails", "says": "1 check failed"}
        self.done("--check", PR)
        self.run_("close", "c1")
        self.assertEqual(self.task()["state"], "closed")

    def test_a_new_report_takes_the_place_of_the_old_one(self):
        self.done()
        self.done("--proof", "a | b | c")
        self.assertEqual(len(self.rows()), 1)

    def test_no_secret_gets_in(self):
        pw = "hunter2" + "hunter2"
        self.done(
            "--proof",
            f"Login works | curl -H 'Authorization: Bearer abcdef{pw}' https://me:{pw}@x.example.com | password={pw}",
            "--unchecked",
            f"mysql --password {pw}",
        )
        self.assertNotIn(pw, json.dumps(self.c.peek_state()))
        self.assertNotIn(pw, self.c.raw(self.c.EVENTS))

    def test_a_file_and_a_commit_on_the_remote(self):
        bare = f"{self.home}/far.git"
        git("init", "-q", "--bare", bare)
        git("-C", self.repo, "remote", "add", "origin", bare)
        git("-C", self.repo, "push", "-q", "origin", "main")
        up = git("-C", self.repo, "rev-parse", "HEAD")
        git("-C", self.repo, "commit", "-q", "--allow-empty", "-m", "two")
        here = git("-C", self.repo, "rev-parse", "HEAD")
        f = f"{self.home}/a report.pdf"
        put(f, "x")
        self.done(
            *(x for r in (f, f"{self.home}/no.pdf", f"{self.repo}@{up}", f"{self.repo}@{here}") for x in ("--check", r))
        )
        self.assertEqual([r["state"] for r in self.rows()], ["holds", "fails", "holds", "fails"])

    def test_a_page(self):
        got = {
            "a": (200, ""),
            "b": (404, ""),
            "c": (403, ""),
            "d": (200, "https://x.example.com/login?next=d"),
            "e": (0, ""),
        }
        url = lambda k: f"https://docs.example.com/{k}"
        self.c.look_up = lambda u: (got[u[-1]][0], got[u[-1]][1] or u)
        self.done(*(x for k in got for x in ("--check", url(k))))
        self.assertEqual([r["state"] for r in self.rows()], ["holds", "fails", "unread", "unread", "wait"])

    def test_github_without_its_module_is_not_called_wrong(self):
        self.c.look_up = lambda u: (404, u)
        self.done("--check", PR)
        self.assertEqual(self.rows()[0]["state"], "unread")

    def test_an_answer_that_means_nothing_counts_for_nothing(self):
        self.says[PR] = {"state": "nonsense", "says": ""}
        self.done("--check", PR)
        self.assertEqual(self.rows()[0]["state"], "unread")

    def test_work_that_a_module_started_has_its_own_check(self):
        self.set("c1", kind="prs")
        self.done()
        self.assertNotIn("NO PROOF", self.told()[0])

    def test_the_worker_is_told_how(self):
        text = self.c.first_message(self.task())
        for x in ("--proof", "--check", "--unchecked"):
            self.assertIn(x, text)


class Modules(unittest.TestCase):
    """The real way to the modules: a command that gets the references on standard input."""

    def test_it_asks_each_module(self):
        c = test_tasks.crew()
        d = tempfile.mkdtemp()
        p = f"{d}/p.py"
        put(
            p,
            "import json,sys\nd=json.load(sys.stdin)\nprint(json.dumps({'proof':{x['id']:{'state':'holds','says':'token=abcdefgh ok'} for x in d['proof'] if x['ref']=='A-1'}}))",
        )
        bad = f"{d}/bad.py"
        put(bad, "import sys\nsys.exit('down')")
        c.pages = lambda: [
            {"id": "x", "title": "X", "proof": [sys.executable, p]},
            {"id": "y", "title": "Y", "proof": [sys.executable, bad]},
            {"id": "z"},
        ]
        got = c.ask_proof([{"ref": "A-1", "want": []}, {"ref": "B-1", "want": []}])
        self.assertEqual(got, {0: {"state": "holds", "says": "token=[removed] ok"}})


for name in [n for n in dir(test_tasks.T) if n.startswith("test_")]:
    setattr(T, name, None)
if __name__ == "__main__":
    unittest.main()
