"""python3 crew/tests/test_corrections.py: what the user corrected again and again becomes one question each, never a rule by itself. The model is a stand-in."""

import contextlib, io, json, os, sys, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_inbox import crew

WEEK = 7 * 86400


class T(unittest.TestCase):
    def setUp(self):
        self.c = c = crew()
        self.asked = []
        self.answer = []
        self.agent = False
        c.by_agent = lambda: self.agent
        c.rule_files = lambda: []
        c.ask_sorter = self.model
        with c.state() as s:
            for n in range(1, 11):
                c.new_task(
                    s, customer="Acme", title=f"Job {n}", ask="Write to them", folder="/", source="crew", brief=""
                )
        for n in range(1, 11):
            c.event(f"c{n}", "you asked", f"Shorter please, draft {n}")

    def model(self, rules, text, model, **k):
        self.asked.append(text)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer, 0.25

    def lines(self, *tasks):
        """The numbers that the model saw for these tasks."""
        return [
            int(l.split(" ", 1)[0])
            for l in self.asked[-1].splitlines()
            for t in tasks
            if f" {t} " in l and "Shorter" in l
        ]

    def found(self, *tasks, **k):
        """An answer about these tasks; what it sees is numbered the same way each time."""
        self.c.cmd_corrections(self.a("now", dry=True)) if not self.asked else None
        return {
            "about": "Drafts are too long",
            "lines": self.lines(*tasks),
            "rule": "Keep a draft under 80 words.",
            "check": "Refuse a draft of more than 80 words.",
            "place": "all",
            "has": "",
            **k,
        }

    def a(self, do="now", dry=False):
        import argparse

        return argparse.Namespace(do=do, dry_run=dry)

    def go(self, do="now", dry=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            with contextlib.suppress(SystemExit):
                self.c.cmd_corrections(self.a(do, dry))
        return out.getvalue()

    def box(self):
        return [i for i in self.c.peek_state().get("inbox", {}).values() if i.get("correction")]

    def start(self, *tasks, **k):
        self.answer = []
        self.go(dry=True)
        self.answer = [self.found(*tasks, **k)]

    def test_three_tasks_make_one_question_with_the_evidence(self):
        self.start("c1", "c2", "c3")
        self.go()
        (i,) = self.box()
        self.assertEqual((i["kind"], i["state"]), ("decision", "open"))
        self.assertIn("3 tasks", i["ask"])
        for t in ("c1", "c2", "c3", "Shorter please, draft 1"):
            self.assertIn(t, i["ask"])
        self.assertIn("check", i["options"][0], "a check that cannot be forgotten is the first choice")
        self.assertIn("Keep a draft under 80 words.", i["options"][1])
        self.assertTrue(i["options"][-1].startswith("No"))
        self.assertEqual(
            self.c.peek_state()["asks"] if "asks" in self.c.peek_state() else [], [], "nothing is done yet"
        )

    def test_two_tasks_or_one_task_three_times_are_not_enough(self):
        self.c.event("c1", "you asked", "Shorter again")
        self.c.event("c1", "you asked", "Shorter still")
        self.start("c1", "c2")
        self.go()
        self.assertEqual(self.box(), [])

    def test_lines_that_do_not_exist_count_for_nothing(self):
        self.start("c1", "c2")
        self.answer[0]["lines"] += [998, 999, -1]
        self.go()
        self.assertEqual(self.box(), [])

    def test_without_a_possible_check_it_is_a_rule(self):
        self.start("c1", "c2", "c3", check="", place="orchestrator")
        self.go()
        (i,) = self.box()
        self.assertEqual(len(i["options"]), 2)
        self.assertIn("CLAUDE.local.md", i["options"][0])

    def test_only_the_users_own_words_are_read(self):
        self.c.event("c1", "sent", "Please restart the build", by="main")
        self.c.event("c1", "sent", "From the user: make it shorter", by="main")
        self.c.event("c1", "done", "Worker says something", by="worker")
        self.c.event("c2", "decision", "Main decided this", by="main")
        self.c.event("c2", "decision", "Use bullets", by="you")
        self.go(dry=True)
        self.assertIn("make it shorter", self.asked[0])
        self.assertIn("Use bullets", self.asked[0])
        for x in ("restart the build", "Worker says", "Main decided"):
            self.assertNotIn(x, self.asked[0])

    def test_asked_once_while_it_is_open(self):
        self.start("c1", "c2", "c3")
        self.go()
        self.go()
        self.assertEqual(len(self.box()), 1)

    def test_a_no_is_never_asked_again(self):
        self.start("c1", "c2", "c3")
        self.go()
        i = self.box()[0]
        with self.c.state() as s:
            self.c.follow_end(s["inbox"][i["id"]], "answered", "x")
            s["inbox"][i["id"]]["answer"] = i["options"][-1]
        for n in (4, 5, 6):
            self.c.event(f"c{n}", "you asked", f"Shorter please, later {n}")
        self.start("c1", "c2", "c3", "c4", "c5", "c6")
        self.go()
        with self.c.state() as s:
            del s["inbox"][i["id"]]  # settled items leave after two months
        self.go()
        self.assertEqual(self.box(), [])

    def test_a_rule_that_did_not_help_comes_back_as_a_check(self):
        self.start("c1", "c2", "c3")
        self.go()
        i = self.box()[0]
        with self.c.state() as s:
            self.c.follow_end(s["inbox"][i["id"]], "answered", "x")
            s["inbox"][i["id"]].update(answer=i["options"][1], ended=int(time.time()) - 5)
        self.start("c1", "c2", "c3", "c4")
        self.answer[0]["lines"] = self.lines("c1", "c2")
        self.go()
        self.assertEqual(len(self.box()), 1, "what was said before the rule does not count")
        self.start("c1", "c2", "c3", "c4")
        self.go()
        self.assertEqual(len(self.box()), 2)
        self.assertIn("did not help", self.box()[1]["context"])

    def test_at_most_three_at_a_time(self):
        self.start("c1", "c2", "c3")
        words = ["alpha beta", "gamma delta", "kappa lambda", "sigma omega"]
        self.answer = [{**self.answer[0], "about": w, "rule": f"{w} rule"} for w in words]
        self.go()
        self.assertEqual(len(self.box()), 3)

    def test_a_dry_run_changes_nothing(self):
        self.start("c1", "c2", "c3")
        before = self.c.raw(self.c.STATE)
        self.assertIn("Drafts are too long", self.go(dry=True))
        self.assertEqual(self.c.raw(self.c.STATE), before)

    def test_once_each_time_and_again_the_next_day_after_a_failure(self):
        self.go("tick")
        self.go("tick")
        self.assertEqual(len(self.asked), 1)
        with self.c.state() as s:
            s["corrections"]["at"] -= WEEK
            s["corrections"]["tried"] -= WEEK
        self.answer = RuntimeError("no login, token=abcdefgh")
        said = self.go("tick")
        self.assertIn("no login", said)
        self.assertNotIn("abcdefgh", json.dumps(self.c.peek_state()))
        self.go("tick")
        self.assertEqual(len(self.asked), 2, "not every minute")
        with self.c.state() as s:
            s["corrections"]["tried"] -= 86400
        self.answer = []
        self.go("tick")
        self.assertEqual(len(self.asked), 3)

    def test_monday_and_thursday_from_nine(self):
        at = lambda *d: __import__("datetime").datetime(2027, 1, *d).timestamp()
        last = self.c.last_turn
        self.assertEqual(last(at(4, 8, 59)), at(1, 9) - 86400, "Monday before nine: Thursday's")
        self.assertEqual(last(at(4, 9)), at(4, 9))
        self.assertEqual(last(at(6, 23)), at(4, 9), "Wednesday")
        self.assertEqual(last(at(7, 9, 1)), at(7, 9), "Thursday")
        self.assertEqual(last(at(10, 12)), at(7, 9), "Sunday")

    def test_little_to_read_asks_nobody(self):
        self.c = crew()
        self.c.ask_sorter = self.model
        self.go("tick")
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
