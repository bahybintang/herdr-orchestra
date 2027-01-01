"""python3 modules/claude-usage/tests/test_usage.py: the limits, and the costs of invented chats. `claude` is a stand-in."""

import datetime as dt, json, os, subprocess, sys, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, f"{HERE}/../../kit/tests")
sys.dont_write_bytecode = True
from fakes import PY, Fakes

SAID = "You are on a plan\nCurrent session: 31% used · resets 3pm (UTC)\nCurrent week (all models): 62% used · resets Jan 5 at 9am (UTC)\nCurrent week (Opus): 4% used"
NOW = dt.datetime.now(dt.timezone.utc)


def line(rid, out, days=0, model="claude-opus-5-6", **more):
    at = (NOW - dt.timedelta(days=days)).isoformat().replace("+00:00", "Z")
    return (
        json.dumps(
            {
                "type": "assistant",
                "timestamp": at,
                "requestId": rid,
                "message": {"model": model, "usage": {"input_tokens": 0, "output_tokens": out, **more}},
            }
        )
        + "\n"
    )


M = 10**6


class T(unittest.TestCase):
    def setUp(self):
        self.f = Fakes(f"{HERE}/mods/orchestra-usage/usage.py", "claude-usage")
        self.chats = f"{self.f.home}/.claude/projects/-work"
        os.makedirs(self.chats)

    def chat(self, name, *lines, mode="w"):
        p = f"{self.chats}/{name}.jsonl"
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, mode) as f:
            f.write("".join(lines))

    def days(self):
        code, out, err = self.f.run("days")
        self.assertEqual((code, err), (0, ""))
        return json.loads(out)

    def cost(self, items, more=0):
        r = subprocess.run(
            [PY, "-I", self.f.program, "cost"],
            input=json.dumps({"items": items, "more": more}),
            env=self.f.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.stderr, "")
        return json.loads(r.stdout)

    def test_limits(self):
        self.f.say("claude", "/usage", {"result": SAID})
        self.assertEqual(self.f.run("read"), (0, "", ""))
        l = self.f.file("rows.json")["limits"]
        self.assertEqual([(x["name"], x["used"]) for x in l], [("5h", 31), ("Week", 62), ("Opus", 4)])
        self.assertEqual(l[0]["resets"], "3pm")
        self.assertIn("Claude Week limit: 62% used", self.f.run("show")[1])

    def test_what_is_missing_is_named_and_the_old_numbers_stay(self):
        self.assertIn("not installed", self.f.run("read")[2])
        self.f.say("claude", "/usage", {"result": SAID})
        self.f.run("read")
        self.f.say("claude", "/usage", {"result": "You pay by use"})
        code, _, err = self.f.run("read", "--fresh")
        self.assertEqual(code, 1)
        self.assertIn("only with a Claude subscription", err)
        d = self.f.file("data.json")
        self.assertEqual((len(d["limits"]), d["error"]), (3, err))

    def test_days_count_every_answer_once(self):
        self.chat(
            "aaaaaaaa",
            line("r1", M // 2),
            line("r1", M),
            line("r2", M, days=3),
            line("r3", M, days=12),
            line("r4", M, days=45),
        )
        self.chat(
            "bbbbbbbb", line("r1", M), line("r5", M, model="claude-haiku-5-5")
        )  # the second goes on from the first
        d = self.days()
        self.assertEqual((d["today"], d["week"], d["month"]), (20.5, 40.5, 60.5))
        self.assertEqual(d["models"], [["Opus 5.6", 60.0], ["Haiku 5.5", 0.5]])

    def test_it_reads_only_what_was_added(self):
        self.chat("aaaaaaaa", line("r1", M), line("r2", M)[:40])
        self.assertEqual(self.days()["today"], 20)
        self.chat("aaaaaaaa", line("r2", M)[40:], "not json \"usage\" \"assistant\"\n", mode="a")
        self.assertEqual(self.days()["today"], 40)
        self.chat("aaaaaaaa", line("r9", M))
        self.assertEqual(self.days()["today"], 20)  # written anew, and shorter

    def test_cache_and_fast_prices(self):
        self.chat(
            "aaaaaaaa",
            line(
                "r1",
                0,
                cache_read_input_tokens=M,
                cache_creation_input_tokens=2 * M,
                cache_creation={"ephemeral_1h_input_tokens": M},
            ),
            line("r2", M, speed="fast"),
            line("r3", M, model="other-model"),
        )
        self.assertEqual(self.days()["today"], 0.2 + 5 + 8 + 40)

    def test_damaged_costs_are_made_again(self):
        self.chat("aaaaaaaa", line("r1", M))
        self.days()
        p = f"{self.f.dir}/costs.db"
        with open(p, "w") as f:
            f.write("no database" * 100)
        self.assertEqual(self.days()["today"], 20)
        self.assertEqual(os.stat(p).st_mode & 0o777, 0o600)

    def test_cost_for_crew(self):
        self.chat("aaaaaaaa", line("r1", M), line("r2", M, days=2))
        self.chat("aaaaaaaa/subagents/x/one", line("s1", M))
        self.chat("bbbbbbbb", line("r3", M))
        self.chat("cccccccc", line("r4", M))
        d = self.cost(
            [
                {
                    "id": "c1",
                    "sessions": ["aaaaaaaa"],
                    "group": "Open tasks",
                    "name": "Import",
                    "sub": "Acme, c1",
                    "space": "Acme",
                },
                {"id": "c2", "sessions": ["bbbbbbbb"]},
                {"id": "c3", "sessions": ["../../x", "zzzzzzzz"], "group": "Open tasks", "name": "None"},
            ],
            more=0.5,
        )
        self.assertEqual(d, {"items": {"c1": 60.0, "c2": 20.0}, "today": 60.5})
        kept = self.f.file("items.json")
        self.assertEqual((kept["today"], [(x["id"], x["usd"]) for x in kept["items"]]), (60.5, [("c1", 60.0)]))

    def test_nothing_of_a_chat_is_kept(self):
        self.chat("aaaaaaaa", line("r1", M).replace('"usage"', '"content": "my secret words", "usage"'))
        self.days()
        with open(f"{self.f.dir}/costs.db", "rb") as f:
            self.assertNotIn(b"secret words", f.read())


if __name__ == "__main__":
    unittest.main()
