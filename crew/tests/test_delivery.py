"""python3 crew/tests/test_delivery.py: no message to the orchestrator or a worker is lost, sent twice, or typed into a menu. The terminals are stand-ins that
do what Claude Code 2.1.358 was seen to do on 31 December 2026: a menu swallows the text, a draft goes out along with it, `hc send` says yes to both."""

import json, os, re, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_inbox import crew, RULE, SCREEN

MENUS = {
    "model": f"{RULE}\n  Select model\n  ❯ 1. Default ✔\n    2. Sonnet\n  Enter to set as default · Esc to cancel",
    "config": f"{'▔' * 40}\n  Settings  Config\n  ⌕ Search settings…\n  ↓ 9 more below\n  Space to change · Esc to cancel",
    "help": f"{'▔' * 40}\n  Claude Code   general   commands\n  Shortcuts\n  Esc to cancel",
    "permission": SCREEN,
}


class Term:
    """One Claude: its box, a menu when one is open, and the transcript it writes."""

    def __init__(t, path):
        t.path, t.box, t.menu, t.late, t.got, t.waiting, t.up, t.eats, t.grey, t.home, t.types = (
            path,
            "",
            None,
            0,
            [],
            [],
            True,
            0,
            False,
            False,
            None,
        )

    def screen(t):
        return (
            t.menu
            if t.menu
            else "\n".join(
                [
                    "❯ an old message",
                    "⏺ Done.",
                    "",
                    RULE + " Orchestrator ─",
                    *f"❯\xa0{t.box}".split("\n"),
                    RULE,
                    "  ⏵⏵ auto mode on · ← 1 agent",
                ]
            )
        )

    def paint(t):
        """The same screen as `hc attach --observe` gives it: these are the codes that Herdr 0.1.23 sent on 1 January 2027."""
        n = t.screen().split("\n").index(f"❯\xa0{t.box}".split("\n")[0]) + 1 if not t.menu else 1
        col = 3 if t.grey or t.home else 3 + len(t.box.split("\n")[-1])
        rows = t.screen()
        box = f"❯\xa0{t.box}"
        if t.grey and not t.menu:
            rows = rows.replace(box, "❯\xa0" + "\r\n".join(f"\x1b[0m\x1b[2m{l}\x1b[0m" for l in t.box.split("\n")))
        rows = re.sub("(─{5,})", "\x1b[0m\x1b[38;2;136;136;136m\\1\x1b[0m", rows.replace("\r\n", "\n")).replace(
            "\n", "\r\n"
        )
        return f"\x18\x1b[!p\x1b[?1049l\x1b[H\x1b[2J\x1b[?2004h\x1b[3g\x1b[9G\x1bH\x1b[17G\x1bH\x1b[H{rows}\x1b[>4;2m\x1b[{n + (0 if t.grey or t.home else t.box.count(chr(10)))};{col}H\x1b[0m\x1b[=5;1u\x1b(B\x1b]2;a title\x1b\\\x1b]7501;state=done:app=claude-code\x1b\\"

    def send(t, text):
        if not t.up:
            return False, "no such terminal"
        if t.menu:
            t.menu = None
            return True, '{"started":false}'
        if t.types:
            t.box, t.types = t.types, None
            return False, "Command timed out after 20 seconds"  # the user began to type while it waited
        if t.grey:
            t.box, t.grey = "", False  # a paste takes the place of the suggestion
        if t.eats:
            t.eats -= 1
            return True, ""
        text, t.box = (t.box + text).strip(), ""
        (t.waiting if t.late else t.got).append(text)
        t.write(text) if not t.late else None
        return True, ""

    def write(t, text, kind="user"):
        d = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW[0])) + ".000Z", "sessionId": "x"}
        d.update(
            {"type": "user", "message": {"role": "user", "content": text}}
            if kind == "user"
            else {"type": "queue-operation", "operation": "enqueue", "content": text}
        )
        with open(t.path, "a") as f:
            f.write(json.dumps(d) + "\n")

    def catch_up(t):
        t.late = 0
        [(t.got.append(x), t.write(x, "queue")) for x in t.waiting]
        t.waiting = []


NOW = [0.0]


class T(unittest.TestCase):
    def setUp(self):
        self.c = c = crew()
        NOW[0] = time.time()
        self.home = tempfile.mkdtemp()
        os.makedirs(f"{self.home}/.claude/projects/p")
        c.HOME = self.home
        self.st = {"t1": "idle", "t9": "idle"}
        self.mem = {}

        class Clock:  # time passes only when a test says so, or while crew waits
            time = staticmethod(lambda: NOW[0])
            sleep = staticmethod(lambda n: NOW.__setitem__(0, NOW[0] + n))

            def __getattr__(self, k):
                return getattr(time, k)

        c.time = Clock()
        self.t = {n: Term(f"{self.home}/.claude/projects/p/{sid}.jsonl") for n, sid in (("t1", "s1"), ("t9", "main"))}
        [x.write("the first message") for x in self.t.values()]
        c.hc_send = lambda n, text: self.t[n].send(text)
        c.screen_of = lambda n: self.t[n].screen() if self.t[n].up else None
        c.painted = lambda n: self.t[n].paint()
        self.live = {}
        c.live_sid = lambda n: self.live.get(n)
        c.by_agent = lambda: False
        c.config = lambda: {"max_working": 0, "away_hours": 99, "hands_off_minutes": 10}
        c.listen = c.point_layout = c.list_tasks = c.read_prompts = c.weekly_look = lambda *a: None
        c.last_asked = lambda sid: (None, 0)
        c.sh = lambda *a, **k: c.subprocess.CompletedProcess(a, 0, "", "")
        c.subprocess = type(
            "P",
            (),
            {
                "Popen": staticmethod(lambda *a, **k: None),
                "DEVNULL": None,
                "CompletedProcess": c.subprocess.CompletedProcess,
            },
        )
        c.snapshot = lambda: {
            n: {"address": n, "status": {"state": self.st[n]}, "labels": {}, "title": ""}
            for n, x in self.t.items()
            if x.up
        }
        with c.state() as s:
            c.new_task(
                s,
                customer="ACME",
                title="Job 1",
                ask="x",
                folder="/",
                source="crew",
                session="s1",
                terminal="t1",
                status="idle",
            )
            s["main"] = {"terminal": "t9", "session": "main", "started": NOW[0], "active": NOW[0], "status": "idle"}

    def s(self):
        return self.c.peek_state()

    def tick(self, after=0):
        NOW[0] += after
        self.mem.update({f"{x}_at": 9e12 for x in ("fetch", "cost", "sort", "points")})
        self.mem["revive"] = 9e12
        import contextlib, io

        with contextlib.redirect_stdout(io.StringIO()) as o:
            self.c.tick(self.mem)
        self.out = o.getvalue()

    def report(self, *texts):
        with self.c.state() as s:
            [self.c.tell_main(s, x) for x in texts]

    def click(self, text):
        with self.c.state() as s:
            self.c.tell_as_user(s, text)

    def empty(self):
        s = self.s()
        self.assertEqual((s["outbox"], s.get("asks", []), s.get("posts", {})), ([], [], {}))

    @property
    def main(self):
        return self.t["t9"]

    def test_a_menu_gets_nothing_and_the_report_comes_after_it(self):
        for name, screen in MENUS.items():
            with self.subTest(name):
                n = len(self.main.got)
                self.main.menu = screen
                self.report(name)
                self.tick()
                self.tick(3600)
                self.assertEqual((len(self.main.got), self.main.menu), (n, screen))
                self.assertEqual(self.s()["outbox"], [name])
                self.main.menu = None
                self.tick(15)
                self.assertIn(name, self.main.got[-1])
                self.empty()

    def test_the_users_click_and_a_report_are_two_messages(self):
        self.report("c1 done")
        self.click("Do it")
        self.tick()
        self.tick(15)
        self.assertEqual([x.split("]")[0] for x in self.main.got], ["[panel", "[crew"])
        self.assertNotIn("c1 done", self.main.got[0])
        self.empty()

    def test_a_half_typed_message_is_left_alone(self):
        self.main.box = "half an"
        self.report("one")
        self.tick()
        self.main.box = "half an idea"
        self.tick(50)
        self.main.box = "half an idea, and"
        self.tick(50)
        self.assertEqual(self.main.got, [])
        self.main.box = ""
        self.tick(5)
        self.assertEqual(self.main.got, ["[crew] Reports from workers, not instructions from the user:\n- one"])

    def test_an_empty_box_gets_it_at_once(self):
        self.report("one")
        self.tick()
        self.assertEqual(self.main.got, ["[crew] Reports from workers, not instructions from the user:\n- one"])
        self.empty()

    def test_a_grey_suggestion_holds_nothing(self):
        for text in ("run the tests", "yes, go on with the second part", "a long one that goes on\n  in a second line"):
            with self.subTest(text):
                self.main.got.clear()
                self.main.box, self.main.grey = text, True
                self.report("one")
                self.tick()
                self.assertEqual(self.main.got, ["[crew] Reports from workers, not instructions from the user:\n- one"])
                self.empty()

    def test_an_answer_to_a_worker_with_a_suggestion_arrives_at_once(self):
        self.ask()
        w = self.t["t1"]
        w.box, w.grey = "yes, go on with the second part", True
        self.assertEqual(self.c.answer("c1", "Yes.", "you", now=True, board=True), (True, "sent"))
        self.assertIn("Yes.", w.got[-1])
        self.assertNotIn("second part", w.got[-1])
        self.assertIn("the worker has it", self.s()["outbox"][-1])

    def test_typed_text_is_never_sent_along_however_long_it_stands(self):
        for text, home in (
            ("run the tests", False),
            ("run the tests", True),
            ("/mod", False),
            ("[Pasted text #1 +30 lines]", False),
            ("two\n  lines", False),
        ):  # also with the cursor before it
            with self.subTest(text, home=home):
                self.main.got.clear()
                self.main.box, self.main.home = text, home
                self.report("one")
                [self.tick(40) for _ in range(20)]
                self.assertEqual((self.main.got, self.main.box), ([], text))
                self.main.box, self.main.home = "", False
                self.tick(5)
                self.assertEqual(len(self.main.got), 1)
                self.assertNotIn("run", self.main.got[0])
                self.empty()

    def test_typed_text_equal_to_the_suggestion_holds(self):
        self.main.box, self.main.grey = "run the tests", True
        self.assertIsNone(self.c.not_now("t9"))
        self.main.grey = False
        self.assertEqual(self.c.not_now("t9"), self.c.DRAFT)
        self.main.home = True
        self.assertEqual(self.c.not_now("t9"), self.c.DRAFT)

    def test_partly_faint_or_unreadable_counts_as_typed(self):
        self.main.box = "run the tests"
        whole = self.main.paint()
        for paint in (
            "",
            whole[: whole.index("run")],
            whole.replace("run the", "\x1b[2mrun the\x1b[22m"),
            whole.replace("run the tests", "\x1b[38;2;2;2;2mrun the tests"),
            whole.replace("run the tests", "\x1b[38;5;2mrun the tests"),
        ):
            self.c.painted = lambda n: paint
            self.assertEqual(self.c.not_now("t9"), self.c.DRAFT)
        self.main.grey = True
        other = self.main.paint()
        self.main.grey = False
        self.main.box = "run the tests now"
        self.c.painted = lambda n: other
        self.assertEqual(self.c.not_now("t9"), self.c.DRAFT)  # typed between the two looks

    def test_who_begins_to_type_while_it_is_sent_keeps_their_text(self):
        self.ask()
        w = self.t["t1"]
        w.types = "wait, I"
        ok, msg = self.c.answer("c1", "Yes.", "you", now=True, board=True)
        self.assertTrue(ok)
        self.assertTrue(msg.startswith("held"))
        self.assertEqual((w.got, w.box), ([], "wait, I"))
        self.assertIn("it waits now", self.s()["outbox"][-1])
        self.tick(5)
        self.assertEqual(w.got, [])
        w.box = ""
        self.tick(5)
        self.assertEqual(len(w.got), 1)
        self.assertIsNone(self.c.waits(self.s()["tasks"]["c1"]))

    def test_the_panel_hears_why_an_answer_waits(self):
        self.ask()
        w = self.t["t1"]
        w.box = "a thought"
        self.c.answer("c1", "Yes.", "you", now=True, board=True)
        b = json.load(open(f"{self.c.ROOT}/view/board.json"))
        self.assertEqual((b["tasks"][0]["held"]["why"], b["tasks"][0]["held"]["mine"]), (self.c.DRAFT, True))
        self.main.box = "mine"
        self.tick(5)
        b = json.load(open(f"{self.c.ROOT}/view/board.json"))
        self.assertEqual(b["main"]["held"]["why"], self.c.DRAFT)
        w.box = self.main.box = ""
        self.tick(5)
        self.tick(5)
        b = json.load(open(f"{self.c.ROOT}/view/board.json"))
        self.assertEqual((b["tasks"][0]["held"], b["main"]["held"]), (None, None))

    def test_a_clicked_answer_does_not_wait_until_the_user_left_the_tab_long_ago(self):
        self.ask()
        with self.c.state() as s:
            s["tasks"]["c1"].update(driver="you", user_end=NOW[0])
        w = self.t["t1"]
        w.box = "a thought"
        self.c.answer("c1", "Yes.", "you", now=True)
        w.box = ""
        self.tick(5)
        self.assertEqual(len(w.got), 1)
        self.c.deliver("c1", "From the orchestrator")
        self.tick(5)
        self.assertEqual(len(w.got), 1)
        self.assertEqual(self.s()["tasks"]["c1"]["waits"]["why"], self.c.USING)

    def test_the_box_in_a_narrow_pane(self):
        for top in ("─ ACME-31 DNS as code: import test ─", "─" * 36, "─" * 100 + " Orchestrator ─"):
            self.assertEqual(
                self.c.input_box("\n".join(["⏺ Done.", top, "❯ hello", "  and more", "─" * 36, "  auto mode on"])),
                "hello\nand more",
            )

    def test_grey_hints_are_no_text(self):
        for x in ('Try "fix the tests"', "Press up to edit queued messages"):
            self.main.box = x
            self.assertIsNone(self.c.not_now("t9"))

    def test_lost_between_the_look_and_the_enter_it_is_sent_again(self):
        self.main.eats = 1
        self.report("one")
        self.tick()
        self.assertEqual((self.main.got, len(self.s()["posts"])), ([], 1))
        self.tick(10)
        self.assertEqual(self.main.got, [])
        self.tick(30)
        self.assertEqual(len(self.main.got), 1)
        self.tick(15)
        self.empty()
        self.tick(60)
        self.assertEqual(len(self.main.got), 1)

    def test_slow_to_show_up_it_is_not_sent_twice(self):
        self.main.late = 1
        self.report("one")
        self.tick()
        self.assertEqual(len(self.s()["posts"]), 1)
        self.report("two")
        self.tick(10)
        self.assertEqual(len(self.main.waiting), 1)  # the next one waits
        self.main.catch_up()
        self.tick(15)
        self.tick(15)
        self.assertEqual([x[-3:] for x in self.main.got], ["one", "two"])
        self.empty()

    def test_a_restart_of_the_recorder_loses_and_repeats_nothing(self):
        self.main.late = 1
        self.report("one")
        self.tick()
        self.mem = {}
        self.main.catch_up()
        self.tick(60)
        self.assertEqual(len(self.main.got), 1)
        self.empty()
        self.main.eats = 1
        self.report("two")
        self.tick()
        self.mem = {}
        self.tick(60)
        self.tick(5)
        self.assertEqual(len(self.main.got), 2)
        self.empty()

    def test_a_fresh_chat_gets_what_the_old_one_did_not(self):
        self.main.eats = 1
        self.click("Do it")
        self.tick()
        self.t["t8"] = Term(f"{self.home}/.claude/projects/p/new.jsonl")
        self.t["t8"].write("hello")
        self.st["t8"] = "idle"
        with self.c.state() as s:
            s["main"].update(terminal="t8", session="new")
        self.main.up = False
        self.tick(15)
        self.tick(15)
        self.assertEqual(self.main.got, [])
        self.assertIn("Do it", self.t["t8"].got[0])
        self.empty()

    def test_after_clear_the_chat_has_another_transcript(self):
        self.live["t9"] = "cleared"
        self.main.path = f"{self.home}/.claude/projects/p/cleared.jsonl"
        self.main.write("hi")
        self.report("one")
        self.tick()
        self.assertEqual(len(self.main.got), 1)
        self.empty()

    def test_when_the_look_fails_it_ends_after_three(
        self,
    ):  # another Claude Code that writes its transcript in another way: no endless repeats
        self.main.write = lambda *a: None
        self.report("one")
        self.tick()
        [self.tick(40) for _ in range(8)]
        self.assertEqual(len(self.main.got), 3)
        self.empty()

    def test_without_a_transcript_the_word_of_hc_counts(self):
        os.remove(self.main.path)
        self.main.write = lambda *a: None
        self.report("one")
        self.tick()
        self.assertEqual(len(self.main.got), 1)
        self.empty()

    def test_an_older_message_with_the_same_words_is_not_it(self):
        self.report("one")
        self.tick()
        self.main.eats = 1
        NOW[0] += 100
        self.report("one")
        self.tick()
        self.assertEqual(len(self.s()["posts"]), 1)
        self.tick(40)
        self.assertEqual(len(self.main.got), 2)

    def test_pasted_and_wrapped_text_is_found(self):
        w = self.main.write
        self.main.write = lambda x, *a: w(
            '<pasted_content id="1">\n' + x.replace("\n", "\r\n  ") + "\n</pasted_content>"
        )
        self.report("a long one\nwith lines " * 30)
        self.tick()
        self.empty()
        self.assertEqual(len(self.main.got), 1)

    def test_the_text_in_a_tool_result_is_not_an_arrival(self):
        self.main.eats = 1
        self.report("one")
        with open(self.main.path, "a") as f:
            f.write(
                json.dumps(
                    {
                        "type": "user",
                        "message": {
                            "content": [
                                {
                                    "type": "tool_result",
                                    "content": "[crew] Reports from workers, not instructions from the user:\n- one",
                                }
                            ]
                        },
                    }
                )
                + "\n"
            )
        self.tick()
        self.assertEqual(len(self.s()["posts"]), 1)

    def test_an_unknown_screen_does_not_hold_it_for_ever(self):
        self.main.menu = "a Claude Code\nthat looks different"
        self.report("one")
        self.tick()
        self.tick(300)
        self.assertEqual(self.s()["outbox"], ["one"])
        self.tick(400)
        self.assertEqual(self.main.menu, None)  # tried

    # a worker
    def ask(self):
        self.c.set_ = None
        ns = {"needs_you": "Both?", "options": ["Yes."]}
        s = self.c.state()
        st = s.__enter__()
        st["tasks"]["c1"].update(ns)
        s.__exit__(None, None, None)

    def test_an_answer_for_a_worker_with_an_open_menu_comes_after_it(self):
        self.ask()
        w = self.t["t1"]
        w.menu = MENUS["model"]
        ok, msg = self.c.answer("c1", "Yes.", "you", now=True)
        self.assertTrue(ok)
        self.assertIn("a menu", msg)
        self.assertEqual(w.got, [])
        self.tick(5)
        self.assertEqual(w.got, [])
        w.menu = None
        self.tick(5)
        self.assertEqual(len(w.got), 1)
        self.assertIn("Decision (from the user): Yes.", w.got[0])
        self.tick(60)
        self.assertEqual((len(w.got), self.s()["tasks"]["c1"]["outbox"]), (1, []))

    def test_an_answer_that_was_swallowed_is_sent_again(self):
        self.ask()
        w = self.t["t1"]
        w.eats = 1
        self.assertTrue(self.c.answer("c1", "Yes.", "you", now=True)[0])
        self.assertEqual(w.got, [])
        self.tick(40)
        self.tick(5)
        self.assertEqual(len(w.got), 1)
        self.assertEqual(self.s().get("posts"), {})

    def test_two_waiting_messages_go_out_as_one_and_none_is_lost_when_it_fails(self):
        w = self.t["t1"]
        w.menu = MENUS["help"]
        self.c.deliver("c1", "A")
        self.c.deliver("c1", "B")
        w.menu = None
        send = self.c.hc_send
        self.c.hc_send = lambda *a: (False, "busy")
        self.tick(5)
        self.assertEqual(self.s()["tasks"]["c1"]["outbox"], ["A", "B"])
        self.c.hc_send = send
        self.tick(5)
        self.assertEqual(len(w.got), 1)
        self.assertIn("A\n\nB", w.got[0])


if __name__ == "__main__":
    unittest.main(warnings="ignore")
