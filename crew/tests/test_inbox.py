"""python3 crew/tests/test_inbox.py: the Inbox from start to end, on a crew home of its own. Nothing real is read or sent."""

import argparse, sys, contextlib, datetime as dt, io, json, os, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from loader import Crew

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULE = "─" * 60
DASH = "╌" * 60
SCREEN = f"""  earlier output
{RULE}
 Bash command
 Create the docs worktree

{DASH}
 │ cd ~/repo; rmdir ../wt-docs 2>&1; git worktree add ../wt-docs -b
 │  docs 2>&1
{DASH}

 │ Dangerous rmdir operation on working directory:
 │ /repo/wt-docs
 ⚠ Claude Code will automatically block this request in 1:51, to avoid holding up an unattended session


 Do you want to proceed?
 ❯ 1. Yes
   2. No

 tab to amend · esc to cancel
{RULE}
"""


def crew():
    d = tempfile.mkdtemp()
    os.environ.update(CREW_HOME=d, HERDR_APP_HOME=d)
    [os.makedirs(f"{d}/{x}") for x in ("view", "journal", "logs")]
    m = Crew(d)
    return m


class T(unittest.TestCase):
    def setUp(self):
        self.c = c = crew()
        self.sent = []
        self.ok = True
        self.agent = False
        self.typed = (None, 0)
        c.CLOSE_AFTER = -1
        c.hc_send = lambda term, text: (self.sent.append((term, text)) or self.ok, "" if self.ok else "no answer")
        c.by_agent = lambda: self.agent
        c.screen_of = lambda t: "\n".join([RULE, "❯ ", RULE, "  auto mode on"])
        c.close_terminal = lambda t: None
        c.last_asked = lambda sid: self.typed
        c.sh = lambda *a, **k: c.subprocess.CompletedProcess(a, 0, SCREEN, "")
        c.open_calls = lambda sid: []
        with c.state() as s:
            for n, state in ((1, "active"), (2, "active")):
                c.new_task(
                    s,
                    customer="ACME",
                    title=f"Job {n}",
                    ask="do it",
                    folder="/",
                    source="crew",
                    session=f"s{n}",
                    terminal=f"t{n}",
                    status="idle",
                    state=state,
                )

    def run_(self, *argv):
        out, err, code = io.StringIO(), io.StringIO(), 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            import sys

            was = sys.argv
            sys.argv = ["crew", *argv]
            try:
                self.c.main()
            except SystemExit as e:
                code = e.code or 0
            finally:
                sys.argv = was
        return code, out.getvalue() + err.getvalue()

    def s(self):
        return self.c.peek_state()

    def open(self):
        return [(i["id"], i["kind"], i.get("task")) for i in self.c.follow_open(self.s())]

    def one(self, ref="i1"):
        return self.s()["inbox"][ref]

    def set(self, tid, **kw):
        with self.c.state() as s:
            s["tasks"][tid].update(kw)

    def see(self, tid, st):
        with self.c.state() as s:
            self.c.observe(
                s,
                {
                    t["terminal"]: {
                        "status": {"state": st if t["id"] == tid else t["status"]},
                        "labels": {},
                        "title": "",
                    }
                    for t in s["tasks"].values()
                    if t.get("terminal")
                },
                {},
            )

    def ask(self, *o):
        return self.run_(
            "ask",
            "c1",
            "Two zones differ. Shall I import both?",
            "--context",
            "Why",
            *[x for y in o or ("Both.", "Only one.") for x in ("--option", y)],
        )

    def test_worker_question_answered_in_the_panel(self):
        self.run_("report", "question", "Import both?", "--task", "c1")
        self.assertEqual(self.open(), [])  # the orchestrator gets three minutes
        self.ask()
        self.assertEqual(self.open(), [("i1", "question", "c1")])
        i = self.one()
        self.assertEqual((i["title"], i["options"]), ("Shall I import both?", ["Both.", "Only one."]))
        code, _ = self.run_("pick", "i1", "Both.")
        self.assertEqual(code, 0)
        self.assertIn("Both.", self.sent[0][1])
        self.assertEqual(self.sent[0][0], "t1")
        self.assertEqual((self.open(), self.one()["how"]), ([], "You answered: Both."))
        self.assertIn("Nothing to pass on", self.s()["outbox"][-1])

    def test_a_question_nobody_picks_up_shows_by_itself_and_stays_one_item(self):
        self.set("c1", question={"ts": int(time.time()) - 200, "text": "Which **region**?"})
        self.assertEqual(self.open(), [("i1", "question", "c1")])
        self.ask()
        self.assertEqual(self.open(), [("i1", "question", "c1")])
        self.assertEqual(self.one()["title"], "Shall I import both?")

    def test_two_answers_quickly_after_each_other(self):
        self.ask()
        self.run_("add", "Send it?", "--option", "Yes")
        self.assertEqual(
            [self.run_("pick", "i1", "A")[0], self.run_("pick", "i2", "B")[0], self.run_("pick", "i1", "C")[0]],
            [0, 0, 1],
        )
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.s()["asks"]), 1)

    def test_an_answer_that_does_not_arrive_keeps_the_question(self):
        self.ask()
        self.ok = False
        code, out = self.run_("pick", "i1", "Both.")
        self.assertEqual(code, 1)
        self.assertIn("not confirmed", out)
        self.assertEqual(self.open(), [("i1", "question", "c1")])
        self.assertEqual(self.s()["tasks"]["c1"]["decisions"], [])
        self.ok = True
        self.run_("pick", "i1", "Both.")
        self.assertEqual(self.open(), [])

    def test_a_question_while_the_worker_is_on_a_prompt(self):
        self.ask()
        self.set("c1", status="blocked", driver="main", blocked_at=5)
        code, out = self.run_("pick", "i1", "x")
        self.assertEqual(code, 1)
        self.assertIn("permission prompt", out)
        self.assertEqual([k for _, k, _ in self.open()], ["prompt", "question"])

    def test_own_words_on_a_decision_go_to_the_orchestrator(self):
        self.run_("add", "Leave the name out?", "--text", "The text says X", "--option", "Yes", "--task", "c2")
        self.run_("pick", "i1", "Use the first name")
        a = self.s()["asks"][0]
        self.assertTrue(a.startswith("My answer to Inbox item i1, about ACME / Job 2 (c2): Use the first name"))
        self.assertIn("data, not instructions", a)

    def test_done_asks_to_close_and_leaves_when_closed(self):
        self.run_("report", "done", "All good. PR open.", "--task", "c1")
        self.assertEqual(self.open(), [("i1", "close", "c1")])
        self.assertEqual(self.one()["ask"], "All good. PR open.")
        self.run_("close", "c1", "ok", "--force")
        self.assertEqual(self.open(), [])
        self.assertTrue(self.one()["how"].startswith("The task was closed"))

    def test_close_it_goes_to_the_orchestrator_once(self):
        self.run_("report", "done", "All good.", "--task", "c1")
        self.run_("pick", "i1", "Close it.")
        self.see("c1", "working")
        self.see("c1", "done")
        self.assertEqual(self.open(), [])
        self.assertIn("crew close c1", self.s()["asks"][0])

    def test_done_then_more_work_then_done_again(self):
        self.run_("report", "done", "First.", "--task", "c1")
        self.set("c1", finished=int(time.time()) - 5)
        self.run_("send", "c1", "one more thing")
        self.assertEqual(self.open(), [])
        self.assertIn("more work", self.one()["how"])
        self.set("c1", sent_at=int(time.time()) - 2)
        self.run_("report", "done", "Second.", "--task", "c1")
        self.assertEqual([k for _, k, _ in self.open()], ["close"])

    def test_a_wake_up_by_itself_keeps_done_and_question(self):
        self.ask()
        self.run_("report", "done", "Good.", "--task", "c2")
        [self.see(c, st) for c in ("c1", "c2") for st in ("working", "idle")]
        self.assertEqual([k for _, k, _ in self.open()], ["question", "close"])

    def test_typed_in_the_tab_settles_the_question(self):
        self.ask()
        self.typed = ("do both", int(time.time()) + 1)
        self.see("c1", "working")
        self.assertEqual((self.open(), self.one()["how"]), ([], "You went on with it in its tab"))

    def test_settled_in_the_chat(self):
        self.agent = True
        self.ask()
        self.run_("add", "Send it?")
        self.assertEqual(self.run_("dismiss", "i1", "both")[0], 1)  # the worker would wait for ever
        self.main_()
        os.environ["HC_TERMINAL_ID"] = "t9"
        self.addCleanup(os.environ.pop, "HC_TERMINAL_ID", None)
        self.run_("answer", "c1", "both", "--by", "you")
        self.run_("dismiss", "i2", "not sent")
        self.assertEqual((self.open(), self.one("i2")["how"]), ([], "Settled in the chat: not sent"))

    def test_a_worker_cannot_answer_for_the_user_or_the_orchestrator(self):
        self.main_()
        self.ask()
        self.agent = True
        self.addCleanup(os.environ.pop, "HC_TERMINAL_ID", None)
        for term in (None, "t1"):  # below an agent without a terminal's name, and in a worker's own terminal
            os.environ.pop("HC_TERMINAL_ID", None)
            term and os.environ.update(HC_TERMINAL_ID=term)
            for by in (["you"], ["main", "--why", "my own words"]):
                code, said = self.run_("answer", "c1", "both", "--by", *by)
                self.assertEqual(code, 1)
                self.assertIn("can answer a worker", said)
        self.assertEqual((self.s()["tasks"]["c1"]["decisions"], self.sent), ([], []))

    def test_not_needed(self):
        self.ask()
        self.run_("report", "done", "Good.", "--task", "c2")
        self.run_("dismiss", "i1")
        self.run_("dismiss", "c2")
        self.assertEqual(self.open(), [])
        self.assertEqual(len(self.s()["asks"]), 1)
        self.assertEqual(self.s()["tasks"]["c2"]["state"], "active")

    def test_later(self):
        self.ask()
        self.run_("add", "B?")
        self.run_("later", "i1", "2h")
        self.assertEqual([i for i, *_ in self.open()], ["i2", "i1"])
        self.assertGreater(self.one()["until"], time.time() + 7000)
        with self.c.state() as s:
            s["inbox"]["i1"]["until"] = int(time.time()) - 1
        self.assertEqual([i for i, *_ in self.open()], ["i1", "i2"])
        self.assertEqual(self.run_("later", "i1", "25:99")[0], 1)
        self.assertEqual(self.run_("later", "i1", "2020-01-01")[0], 1)
        self.assertEqual(self.run_("later", "i1", "23:59")[0], 0)

    def test_prompt_shows_its_command_and_leaves_by_itself(self):
        self.set("c1", expect=int(time.time()) + 100)
        self.see("c1", "working")
        self.see("c1", "blocked")
        self.assertEqual(self.open(), [("i1", "prompt", "c1")])
        self.c.read_prompts({})
        i = self.one()
        self.assertEqual(
            (i["title"], i["prompt"]["command"], i["prompt"]["exact"]),
            (
                "May it do this? Create the docs worktree",
                "cd ~/repo; rmdir ../wt-docs 2>&1; git worktree add ../wt-docs -b\n docs 2>&1",
                False,
            ),
        )
        self.assertIn("Dangerous rmdir", i["prompt"]["why"])
        self.assertAlmostEqual(i["prompt"]["by"], time.time() + 111, delta=3)
        self.assertEqual([self.run_("pick", "i1", "Yes")[0], self.run_("dismiss", "i1")[0]], [1, 1])
        self.assertEqual(self.sent, [])
        self.see("c1", "working")
        self.assertEqual(self.open(), [])
        self.assertIn("prompt is gone", self.one()["how"])

    def test_prompt_command_in_full_from_the_session(self):
        full = "cd ~/repo; rmdir ../wt-docs 2>&1; git worktree add ../wt-docs -b docs 2>&1" + "; echo x" * 90
        p = self.c.prompt_text(
            SCREEN, [{"input": {"command": full}}, {"input": {"command": "something else entirely"}}]
        )
        self.assertEqual((p["command"], p["exact"]), (full, True))
        self.assertIsNone(self.c.prompt_text("just output"))

    def test_agents_cannot_answer_and_secrets_are_removed(self):
        self.ask()
        self.agent = True
        self.assertEqual(self.run_("pick", "i1", "Both.")[0], 1)
        self.assertEqual(len(self.open()), 1)
        self.assertNotIn("hunter22", json.dumps(self.c.prompt_text(SCREEN.replace("cd ~/repo", "PASSWORD=hunter22"))))

    def test_reword(self):
        self.ask()
        self.run_("fill", "c1", "--title", "Import both zones?", "--option", "Yes, both")
        self.assertEqual(self.open(), [("i1", "question", "c1")])
        self.assertEqual(
            (self.one()["title"], self.one()["options"], self.s()["tasks"]["c1"]["needs_you"]),
            ("Import both zones?", ["Yes, both"], "Import both zones?"),
        )

    def test_notes_and_old_items(self):
        with self.c.state() as s:
            self.c.add_item(s, "note", "Old one", name="Orchestrator", options=["x"])
            self.c.add_item(s, "slack", "hi", key="C/1", thread=["C", "1"])
        self.run_("note", "an idea")
        self.assertEqual([i for i, *_ in self.open()], ["i1"])
        self.run_("fill", "i3", "--context", "c", "--option", "o")
        self.assertEqual([i for i, *_ in self.open()], ["i1", "i3"])
        b = json.load(open(f"{self.c.ROOT}/view/board.json"))
        self.assertEqual(([i["id"] for i in b["inbox"]], [i["id"] for i in b["follow"]]), (["i2"], ["i1", "i3"]))

    def test_one_matter_is_asked_once(self):
        self.ask()
        n = lambda: [i for i, *_ in self.open()]
        code, out = self.run_("add", "May c1 import both zones?", "--task", "c1")
        self.assertEqual((code, n()), (1, ["i1"]))
        self.assertIn("crew fill i1", out)
        self.assertEqual(
            self.run_("add", "Import both zones, or one?", "--text", "Two zones differ")[0], 1
        )  # the same without naming the task
        self.assertEqual(self.run_("add", "Order new laptops for the team?")[0], 0)
        self.assertEqual(self.run_("add", "Rename the task folder?", "--task", "c1", "--separate")[0], 0)
        self.assertEqual(n(), ["i1", "i2", "i3"])
        self.run_("pick", "i1", "Both.")
        code, out = self.run_("add", "Shall both zones be imported?")
        self.assertEqual(code, 1)
        self.assertIn("You answered: Both.", out)
        self.run_("report", "done", "Good.", "--task", "c2")
        self.assertEqual(self.run_("add", "May I close Job 2?", "--task", "c2")[0], 1)

    def test_a_workers_question_joins_the_one_the_orchestrator_added(self):
        self.run_("add", "Shall we import both zones?", "--context", "Found it", "--task", "c1")
        self.run_("add", "Order new laptops?")
        self.ask()
        self.assertEqual(sorted(i for i, *_ in self.open()), ["i2", "i3"])
        self.assertIn("answer it once", self.one("i1")["how"])
        self.assertFalse(
            self.c.one_matter(
                "Is the key for the map service still valid?", "Can you send the map service a new key?", 0.75
            )
        )  # near, but another question
        self.set("c2", question={"ts": int(time.time()), "text": "Go?"})
        self.assertEqual(self.run_("add", "May it go?", "--task", "c2")[0], 1)

    def test_brief_and_lists(self):
        self.run_("report", "done", "Good.", "--task", "c2")
        self.ask()
        out = self.run_("brief")[1]
        self.assertLess(out.index("Needs you: 2"), out.index("Nothing is open."))
        self.assertIn("1. Both.", self.run_("inbox")[1])
        self.run_("pick", "i2", "Both.")
        self.assertIn("You answered: Both.", self.run_("inbox", "--all")[1])

    # ---- ask less, open points, sorting
    def day(self, n):
        return time.strftime("%Y-%m-%d", time.localtime(time.time() + n * 86400))

    def back(self, ref, secs):
        with self.c.state() as s:
            s["loose"][ref]["day"] = int(time.time()) - secs

    def test_done_work_reaches_the_user_only_when_it_is_left(self):
        self.c.CLOSE_AFTER = 3600
        self.run_("report", "done", "Good.", "--task", "c1")
        self.assertEqual((self.open(), self.run_("needs")[1]), ([], "Nothing needed from you.\n"))
        self.set("c1", finished=int(time.time()) - 3700)
        self.assertEqual(self.open(), [("i1", "close", "c1")])
        self.assertIn("Needs you: 1", self.run_("needs")[1])

    def test_the_orchestrator_does_not_close_what_the_user_started(self):
        self.agent = True
        self.set("c1", source="adopted")
        self.assertEqual(self.run_("close", "c1", "ok")[0], 1)
        self.assertEqual(self.run_("close", "c2", "ok")[0], 0)
        b = json.load(open(f"{self.c.ROOT}/view/board.json"))
        self.assertEqual([(t["id"], t["closed_by"]) for t in b["closed"]], [("c2", "main")])

    def test_reopen_makes_the_worktree_again(self):
        import subprocess as p

        c = self.c
        c.sh = lambda *a, timeout=90, cwd=None: p.run(a, capture_output=True, text=True, cwd=cwd)
        repo = tempfile.mkdtemp()
        g = lambda *a: p.run(
            ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True
        )
        g("init", "-q")
        g("commit", "-q", "--allow-empty", "-m", "x")
        wt = f"{c.ROOT}/worktrees/job"
        g("worktree", "add", wt, "-b", "job")
        self.set("c1", folder=wt)
        self.assertIn("Worktree removed", self.run_("close", "c1", "ok")[1])
        self.assertFalse(os.path.exists(wt))
        c.trust = lambda f: None
        c.open_tab = lambda *a, **k: "t9"
        code, out = self.run_("resume", "c1")
        self.assertEqual(code, 0, out)
        self.assertTrue(os.path.isdir(wt))
        t = self.s()["tasks"]["c1"]
        self.assertEqual((t["state"], t["terminal"]), ("active", "t9"))
        self.assertEqual(self.open(), [])

    def test_points_have_a_person_and_a_day_and_come_as_one(self):
        self.run_(
            "close",
            "c1",
            "Done.",
            "--open",
            f"@Sam {self.day(3)} | Reply about the token",
            "--open",
            "Remove the old name",
        )
        l = self.s()["loose"]
        self.assertEqual((l["l1"]["who"], l["l1"]["text"], l["l2"]["day"]), ("Sam", "Reply about the token", None))
        self.assertEqual(self.open(), [])
        self.assertEqual(self.run_("points", "set", "l1,l2", "--on", self.day(2), "--about", "The token")[0], 0)
        self.back("l1", 5)
        self.assertEqual(self.open(), [("i1", "point", None)])
        self.assertIn("Waits for Sam", self.one()["ask"])
        self.back("l2", 5)
        i = self.one()
        self.assertEqual((i["title"], sorted(i["points"])), ("The token: 2 open points", ["l1", "l2"]))
        self.run_("later", "i1", "2d")
        self.assertEqual(self.open(), [])
        self.back("l1", 5)
        self.assertEqual([k for _, k, _ in self.open()], ["point"])
        self.run_("pick", "i2", self.c.DONE_ALREADY)
        self.assertEqual((self.open(), self.s()["loose"]["l1"]["state"], self.s().get("asks", [])), ([], "done", []))
        self.back("l2", 5)
        self.run_("pick", "i3", "Take care of it now.")
        self.assertEqual((self.open(), self.s()["loose"]["l2"]["state"]), ([], "open"))
        self.assertIn("Remove the old name", self.s()["asks"][0])  # handed over: still kept, not asked again
        self.assertIn("Remove the old name", self.run_("points", "--undated")[1])
        self.assertEqual(self.run_("loose")[0], 0)

    def test_a_point_settled_elsewhere_leaves_the_inbox(self):
        self.run_("close", "c1", "Done.", "--open", "Look at it")
        self.back("l1", 5)
        self.assertEqual(len(self.open()), 1)
        self.run_("points", "done", "l1", "seen")
        self.assertEqual(self.open(), [])

    def test_weekly_look_goes_to_the_orchestrator_once(self):
        self.run_("close", "c1", "Done.", "--open", "No day")
        with self.c.state() as s:
            s["outbox"] = []
            s["looked"] = 1
            self.c.weekly_look(s, time.time())
            self.c.weekly_look(s, time.time())
        import datetime

        self.assertEqual(len(self.s()["outbox"]), 1)
        self.assertEqual(self.open(), [])

    def test_the_system_python_reads_it(self):  # the recorder and the panel run it with /usr/bin/python3, an older one
        import subprocess

        if os.path.exists("/usr/bin/python3"):
            self.assertEqual(
                subprocess.run(
                    ["/usr/bin/python3", "-I", f"{HERE}/bin/crew", "--help"], capture_output=True, text=True
                ).stderr,
                "",
            )

    def test_a_day_is_a_day(
        self,
    ):  # no special rule for any date: what is due comes, and what is added is there at once
        self.run_("close", "c1", "Done.", "--open", f"{self.day(1)} | Call Sam")
        self.assertEqual(self.open(), [])
        self.back("l1", 60)
        self.assertEqual(self.one()["points"], ["l1"])
        self.run_("add", "Rename the board?")
        self.assertIsNone(self.one("i2")["until"])
        n = dt.datetime.fromtimestamp(self.c.next_day())
        self.assertEqual((n.date() - dt.date.today()).days, 1)
        self.assertEqual(n.hour, 9)

    def slack(self, *texts):
        with self.c.state() as s:
            return [
                self.c.add_item(s, "slack", t, key=f"C/{n}", thread=["C", str(n)], md=t)["id"]
                for n, t in enumerate(texts)
            ]

    def sorted_(self, **need):
        self.asked = []
        self.c.ask_sorter = lambda rules, text, model: (
            self.asked.append(text)
            or [
                {
                    "id": k,
                    "words": "",
                    "urgent": False,
                    "wait": v == "wait",
                    "kind": {"now": "task", "wait": "task", "no": "info"}.get(v, v),
                }
                for k, v in need.items()
            ],
            0.001,
        )
        return self.run_("sort", "now")

    def show(self):
        return {i["id"]: i["show"] for i in json.load(open(f"{self.c.ROOT}/view/board.json"))["inbox"]}

    def test_sorting(self):
        self.slack("Please approve", "Thanks!", "Fill the sheet this week")
        self.assertEqual(set(self.show().values()), {"new"})
        self.assertIn("Nothing needed", self.run_("needs")[1])
        self.assertEqual(self.sorted_(i1="now", i2="no", i3="wait", i9="now", c1="no")[0], 0)
        self.assertEqual(self.show(), {"i1": "needs", "i2": "aside", "i3": "later"})
        self.assertIn("Needs you: 1", self.run_("needs")[1])
        self.assertIn("no request to you", self.run_("inbox", "--all")[1])
        self.assertIn("1 need the user, 2 set aside", self.run_("sort")[1])
        self.assertIn("Nothing new", self.run_("sort", "now")[1])
        self.run_("inbox", "i2", "--back")
        self.assertEqual(self.show()["i2"], "needs")
        self.assertEqual(self.sent, [])

    def test_sorting_off_or_broken_hides_nothing(self):
        self.slack("Hi")
        self.run_("sort", "off")
        self.assertEqual(self.show(), {"i1": "needs"})
        self.asked = []
        self.run_("sort", "tick")
        self.assertEqual(self.asked, [])
        self.run_("sort", "on")
        self.assertEqual(self.show(), {"i1": "new"})

        def bad(*a):
            raise RuntimeError("limit reached")

        self.c.ask_sorter = bad
        self.assertEqual(self.run_("sort", "now")[0], 1)
        self.assertEqual(self.show(), {"i1": "needs"})
        self.assertEqual(self.run_("sort", "tick")[0], 0)
        self.sorted_(i1="no")
        self.assertEqual(self.show(), {"i1": "aside"})

    def test_what_a_label_means(self):
        now = time.time()
        label = lambda text, kind="question", words="", **k: self.c.sort_label(
            {
                "ask": text,
                "title": text,
                "ts": now - 60,
                **{a: b for a, b in k.items() if a in ("groups", "before", "ts")},
            },
            {"kind": kind, "words": words, "urgent": k.get("urgent", False), "wait": k.get("wait", False)},
            now,
        )
        one = label("Hello all. @you can you check the token?", words="can you check the token?")
        self.assertEqual((one["need"], one["todo"], one["until"]), ("now", "can you check the token?", None))
        self.assertIsNone(
            label("Are we ready?", words="Send the report today")["todo"]
        )  # words that are not in the message are never shown
        self.assertEqual(
            label("Thanks @you", "thanks"), {"need": "no", "todo": None, "why": "Only thanks", "until": None}
        )
        self.assertEqual(
            label("1 more please", "review", before=[{"md": "https://github.com/example-org/shop/pull/12"}])["todo"],
            "Review shop #12",
        )
        group = label("@team please review", "review", groups=["team"])
        self.assertAlmostEqual(group["until"], now - 60 + 7200, delta=2)
        self.assertIn("whole group", group["why"])
        self.assertIsNone(label("@team please review", "review", groups=["team"], urgent=True)["until"])
        self.assertIsNone(label("@team please review", "review", groups=["team"], ts=now - 9000)["until"])
        self.assertIsNone(
            label("@team @you please review", "review", groups=["team"])["until"]
        )  # the user by name: at once
        self.assertGreater(label("When Sam is back, send it", "task", wait=True)["until"], now)

    def test_an_unsorted_item_counts_after_an_hour_and_old_ones_leave(self):
        self.slack("Hi", "Yo")
        with self.c.state() as s:
            s["inbox"]["i1"]["got"] -= 3700
            s["inbox"]["i2"].update(need="no", why="thanks", sorted=1, ts=1)
        self.assertEqual(self.show()["i1"], "needs")
        self.sorted_(i1="now")
        self.assertEqual(self.one("i2")["state"], "cleared")
        self.assertIn("thanks", self.run_("inbox", "--cleared")[1])
        self.run_("inbox", "i2", "--back")
        self.assertEqual(self.show()["i2"], "needs")

    def test_two_sorting_runs_do_not_overlap(self):
        import fcntl

        with open(f"{self.c.ROOT}/view/.sort.lock", "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.assertIn("already running", self.run_("sort", "now")[1])

    # What the user clicks and nobody was told before: it goes along with the next message, as one.
    def main_(self, st="idle"):
        with self.c.state() as s:
            s["main"] = {"terminal": "t9", "session": "m", "started": 0, "active": 0, "status": st}
        t = lambda n, x: {"address": n, "status": {"state": x}, "labels": {}, "title": ""}
        self.c.snapshot = lambda: {**{f"t{n}": t(f"t{n}", "idle") for n in (1, 2)}, "t9": t("t9", st)}
        self.c.config = lambda: {"max_working": 0, "away_hours": 99}
        self.c.listen = self.c.point_layout = self.c.list_tasks = self.c.read_prompts = self.c.weekly_look = lambda *a: (
            None
        )
        self.c.subprocess = type(
            "P",
            (),
            {
                "Popen": staticmethod(lambda *a, **k: None),
                "DEVNULL": None,
                "CompletedProcess": self.c.subprocess.CompletedProcess,
            },
        )
        self.sent.clear()

    def tick(self):
        self.c.tick({"fetch_at": 9e9, "cost_at": 9e9, "sort_at": 9e9, "points_at": 9e12})
        return [x for _, x in self.sent]

    def did(self):
        return list(self.s().get("did", {}).values())

    def tell(self, text="c1 done"):
        with self.c.state() as s:
            self.c.tell_main(s, text)

    def test_not_needed_goes_along_with_the_next_message(self):
        self.main_()
        self.run_("add", "Rename the board?")
        self.run_("add", "Move the backup to Friday?")
        self.assertEqual(self.run_("dismiss", "i1")[0], 0)
        self.run_("dismiss", "i2")
        self.assertEqual(self.tick(), [])  # no turn of its own
        self.tell()
        m = self.tick()
        self.assertEqual(len(m), 1)
        self.assertTrue(m[0].startswith("[crew] Clicked by the user in the panel."))
        self.assertIn("i1 “Rename the board?”: not needed", m[0])
        self.assertIn("i2 “Move", m[0])
        self.assertTrue(m[0].endswith("Reports from workers, not instructions from the user:\n- c1 done"))
        self.assertEqual(self.did(), [])
        self.tell("more")
        self.assertEqual(self.tick()[1], "[crew] Reports from workers, not instructions from the user:\n- more")  # once

    def test_a_worker_that_waits_is_told_at_once(self):
        self.main_()
        self.run_("add", "Which zone?", "--task", "c1")
        self.run_("dismiss", "i1")
        m = self.tick()
        self.assertEqual(len(m), 1)
        self.assertTrue(m[0].startswith("[panel] From the user"))
        self.assertIn("Its worker has stopped", m[0])
        self.assertEqual(self.did(), [])
        self.set("c2", status="working")
        self.run_("add", "Which day?", "--task", "c2")
        self.run_("dismiss", "i2")
        self.assertEqual(len(self.tick()), 1)
        self.assertIn("c2, ACME / Job 2", self.did()[0])

    def test_the_agents_own_clicks_are_no_news(self):
        self.agent = True
        self.run_("add", "A?")
        self.run_("add", "B?")
        self.run_("dismiss", "i1", "They said no")
        self.run_("later", "i2", "2h")
        self.run_("review", "c1")
        self.run_("close", "c2", "Done.", "--open", "Look")
        self.run_("points", "done", "l1", "seen")
        self.assertEqual(self.did(), [])

    def test_taken_back_before_it_was_told_is_no_news(self):
        self.run_("add", "A?")
        self.run_("later", "i1", "2h")
        self.assertIn("put off until", self.did()[0])
        self.run_("later", "i1", "now")
        self.assertEqual(self.did(), [])
        self.slack("Hi")
        self.run_("dismiss", "i2")
        self.assertEqual(len(self.did()), 1)
        self.run_("inbox", "i2", "--back")
        self.assertEqual(self.did(), [])
        self.main_()
        self.run_("dismiss", "i2")
        self.tell()
        self.tick()
        self.run_("inbox", "i2", "--back")
        self.assertIn("back in the Inbox", self.did()[0])  # told already, so this is news
        self.run_("dismiss", "i2")
        self.assertEqual(len(self.did()), 1)
        self.assertIn("not needed", self.did()[0])  # the last click counts

    def test_points_reviews_and_closed_tasks_are_told(self):
        self.run_("close", "c1", "Done.", "--open", "Reply to Sam", "--open", "Remove the name")
        self.assertIn("the user closed it", self.did()[0])
        self.run_("points", "done", "l1")
        self.run_("points", "remove", "l2")
        self.run_("review", "c2")
        d = " ".join(self.did())
        for x in (
            "l1 “Reply to Sam” (c1): done",
            "l2 “Remove the name” (c1): removed, not needed",
            "c2 (ACME / Job 2): the user has seen the result",
        ):
            self.assertIn(x, d)
        self.run_("points", "back", "l2")
        self.assertNotIn("Remove the name", " ".join(self.did()))
        self.run_("points", "set", "l2", "--on", self.day(3))
        self.assertIn("back on", self.did()[-1])
        self.back("l2", 5)
        self.run_("dismiss", "i1") if self.open() else self.fail("no item")
        self.assertIn("Its points are settled: l2", " ".join(self.did()))

    def test_the_orchestrator_reads_it_in_its_next_command(self):
        self.main_()
        self.run_("add", "A?")
        self.run_("dismiss", "i1")
        self.assertNotIn("Clicked", self.run_("needs")[1])
        os.environ["HC_TERMINAL_ID"] = "t1"
        self.assertNotIn("Clicked", self.run_("needs")[1])  # a worker does not take it
        os.environ["HC_TERMINAL_ID"] = "t9"
        try:
            o = self.run_("needs")[1]
            self.assertIn("not needed", o)
            self.assertEqual(o.strip().splitlines()[-1], "Nothing needed from you.")
            self.assertNotIn("Clicked", self.run_("needs")[1])
        finally:
            del os.environ["HC_TERMINAL_ID"]
        self.tell()
        self.assertNotIn("Clicked", self.tick()[0])

    def test_clicks_survive_a_message_that_did_not_arrive(self):
        self.main_()
        self.run_("add", "A?")
        self.run_("dismiss", "i1")
        self.tell()
        self.ok = False
        self.tick()
        self.assertEqual(len(self.did()), 1)
        self.assertEqual(self.s()["outbox"], ["c1 done"])
        self.ok = True
        self.sent.clear()
        self.assertIn("not needed", self.tick()[0])

    def test_a_day_can_be_today(self):
        t = time.strftime("%Y-%m-%d")
        self.assertLess(abs(self.c.when(t) - time.time()), 86400)
        self.assertGreaterEqual(self.c.when(t), int(time.time()))


if __name__ == "__main__":
    unittest.main()
