"""python3 crew/tests/test_wrong_tab.py: a message typed to a worker by mistake goes to the orchestrator, and the worker goes on without it."""

import contextlib, io, json, os, sys, tempfile, time, unittest
from types import SimpleNamespace as A

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_inbox import crew


class T(unittest.TestCase):
    def setUp(self):
        self.c = c = crew()
        c.HOME = tempfile.mkdtemp()
        os.makedirs(f"{c.HOME}/.claude/projects/p")
        self.path = f"{c.HOME}/.claude/projects/p/s1.jsonl"
        self.sent = []
        c.by_agent = lambda: False
        c.deliver = lambda tid, text, force=False, **k: (self.sent.append((tid, text, force)), (True, "sent"))[1]
        with c.state() as s:
            c.new_task(
                s,
                customer="ACME",
                title="Job 1",
                ask="Please import the DNS zone",
                brief="The user's words: Please import the DNS zone. Read first.",
                folder="/",
                source="crew",
                session="s1",
                terminal="t1",
                status="working",
            )
        self.line("The user's words: Please import the DNS zone. Read first.")

    def line(self, text, **k):
        d = (
            {"type": "user", "message": {"content": text}}
            if not k.get("queued")
            else {"type": "queue-operation", "operation": "enqueue", "content": text}
        )
        with open(self.path, "a") as f:
            f.write(
                json.dumps(
                    {
                        **d,
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + k.get("at", 0))),
                        **({"isMeta": True} if k.get("meta") else {}),
                    }
                )
                + "\n"
            )
        os.utime(self.path, (time.time() + k.get("at", 0) + 1,) * 2)

    def listen(self):
        with self.c.state() as s:
            self.c.listen(s)
        return self.c.peek_state()["tasks"]["c1"].get("typed")

    def move(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.c.cmd_wrong_tab(A(task="c1"))

    def test_the_brief_and_what_crew_sends_are_not_the_users_words(self):
        self.assertIsNone(self.listen())
        self.line("[from the orchestrator (main agent), task c1] go on")
        self.line("<system-reminder>x</system-reminder>")
        self.line("/model")
        self.line("a hook", meta=True)
        self.assertIsNone(self.listen())

    def test_it_goes_there_in_full_and_the_worker_is_told_once(self):
        long = "run the report for today " * 60
        self.line(long, queued=True)
        self.assertEqual(len(self.listen()["text"]), 300)
        self.move()
        asks = self.c.peek_state()["asks"]
        self.assertEqual(len(asks), 1)
        self.assertIn(long.strip(), asks[0])
        self.assertIn("by mistake", asks[0])
        ((tid, text, force),) = self.sent
        self.assertEqual((tid, force), ("c1", True))
        self.assertIn("go on with your task", text)
        self.assertRaises(SystemExit, self.move)
        self.line(long, at=5)
        self.assertTrue(self.listen()["moved"])  # the same one, read from the queue
        self.line("another one", at=9)
        self.assertNotIn("moved", self.listen())
        self.move()
        self.assertEqual(len(self.c.peek_state()["asks"]), 2)

    def test_a_worker_on_a_prompt_hears_it_after_that(self):
        self.line("for the other one")
        with self.c.state() as s:
            s["tasks"]["c1"]["status"] = "blocked"
        self.move()
        self.assertEqual(self.sent, [])
        self.assertEqual(len(self.c.peek_state()["tasks"]["c1"]["outbox"]), 1)

    def test_only_the_users_panel_can_do_it(self):
        self.line("x y")
        self.c.by_agent = lambda: True
        self.assertRaises(SystemExit, self.move)

    def test_the_chat_goes_back_between_its_header_and_the_line(self):
        self.c.LAYOUT = f"{self.c.HOME}/l.json"
        json.dump({"id": "crew-chat", "children": [{"id": "chat-head"}, {"id": "chat-line"}]}, open(self.c.LAYOUT, "w"))
        self.c.point_layout("t7")
        self.assertEqual(
            [x["id"] for x in json.load(open(self.c.LAYOUT))["children"]], ["chat-head", "chat", "chat-line"]
        )


if __name__ == "__main__":
    unittest.main(warnings="ignore")
