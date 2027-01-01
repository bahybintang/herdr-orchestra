"""Investigators in a Herdr tab. Herdr and Claude are small stand-ins here; the service, the tools server and the processes are real."""

import json, os, signal, subprocess, sys, tempfile, time, unittest, uuid
from unittest import mock
from tests import EXAMPLE

os.environ["ONCALL_CUSTOMERS"] = EXAMPLE
os.environ.setdefault("ONCALL_DB", os.path.join(tempfile.mkdtemp(), "x.db"))
from oncall_agent import service, system, terminal
from oncall_agent.store import Store
from tests.test_service import Fake

CLAUDE = """#!%s
import json, os, subprocess, sys, time
a, mode = sys.argv, %r
arg = lambda n: a[a.index(n) + 1]
mcp = json.load(open(arg("--mcp-config")))["mcpServers"]["oncall"]; stop = json.load(open(arg("--settings")))["hooks"]["Stop"][0]["hooks"][0]["command"]; d = mcp["env"]["ONCALL_TAB"]
if mode == "dies": sys.exit(1)
if mode == "hangs": time.sleep(60)
p = subprocess.Popen([mcp["command"], *mcp["args"]], env={**os.environ, **mcp["env"]}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
def ask(m, **k):
    p.stdin.write(json.dumps({"id": 1, "method": m, "params": k}) + "\\n"); p.stdin.flush(); return json.loads(p.stdout.readline())["result"]
tool = lambda n, **k: ask("tools/call", name=n, arguments=k)["content"][0]["text"]
ask("tools/list")
while not os.path.exists(d + "/typed"): time.sleep(.02)
assert "alert_data" in tool("get_alert")
tool("active")
if mode == "expensive": open(d + "/cost", "w").write('{"cost": {"total_cost_usd": 9}}'); time.sleep(60)
if mode == "slow": time.sleep(60)
if mode != "silent": tool("submit_verdict", verdict=mode, severity="SEV2", confidence="high", summary="s", cause="c", impact="i", recommendation="r", evidence="e")
subprocess.run(stop, shell=True)
time.sleep(60)
"""


class T(unittest.TestCase):
    def setUp(self):
        self.d, self.terms, self.sent, self.back, self.down = tempfile.mkdtemp(), {}, [], [], False
        self.s, self.o = Store(os.path.join(self.d, "t.db")), Fake()
        self.s.set("uid", "me")
        self.s.set("enabled", {"on": True})
        self.v = service.Service(self.s, self.o, notifier=lambda *a: None)
        self.v.cfg = {**self.v.cfg, "investigator": "herdr"}
        self.tabs = self.v.tabs
        self.v.headless = lambda r, text=None: (self.s.update(r["id"], run="background"), self.back.append(r["id"]))
        self.tabs.hc, self.tabs.pause, self.tabs.first = (
            self.hc,
            0.02,
            20,
        )  # the real limit: a slow computer needs more than a few seconds to start the faked one
        self.tabs.folder = lambda: self.d
        real = system.need
        for p in (
            mock.patch.object(terminal, "need", lambda n: os.path.join(self.d, "claude") if n == "claude" else real(n)),
            mock.patch.object(terminal, "find", lambda n: n == "hc" or system.find(n)),
            mock.patch.object(terminal, "DATA", self.d),
            mock.patch.object(terminal.remote, "CLAUDE", self.d),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: [t["p"].kill() for t in self.terms.values() if t["p"].poll() is None])

    def hc(self, *a, tool="hc"):
        if self.down:
            raise OSError("Herdr does not answer")
        if tool == "herdr-app":
            return json.dumps({"spaces": [{"name": "Acme", "id": "sp1"}]})
        if a[0] == "run":
            n = f"t{len(self.terms) + 1}"
            p = subprocess.Popen(a[a.index("--") + 1 :], start_new_session=True, stderr=subprocess.DEVNULL)
            self.terms[n] = {
                "p": p,
                "labels": dict(a[i + 1].split("=", 1) for i, x in enumerate(a) if x == "--label"),
                "argv": a,
            }
            return json.dumps({"address": n})
        if a[0] == "ls":
            return json.dumps({"terminals": [{"address": n} for n, t in self.terms.items() if t["p"].poll() is None]})
        t = self.terms[a[1]]
        if a[0] == "get":
            return json.dumps({"address": a[1], "pid": t["p"].pid, "labels": t["labels"], "state": "live"})
        if a[0] == "send":
            self.sent.append(a[2])
            open(os.path.join(self.d, "run", t["labels"]["oncall.run"], "typed"), "w").close()
        if a[0] == "kill":
            os.killpg(t["p"].pid, signal.SIGTERM)
        return ""

    def st(self, i="1"):
        return self.s.one("SELECT * FROM alerts WHERE id=?", i)

    def begin(self, mode, p="P3"):
        f = os.path.join(self.d, "claude")
        with open(f, "w") as h:
            h.write(CLAUDE % (sys.executable, mode))
        os.chmod(f, 0o755)
        self.o.add("1", p)
        self.v.tick()
        self.v.step()

    def until(self, ok, sec=45):
        end = time.time() + sec
        while time.time() < end:
            for t in self.terms.values():
                t["p"].poll()
            if ok():
                return
            time.sleep(0.02)
        self.fail(f"not reached: {self.st()} {self.s.q('SELECT kind,text FROM events')}")

    gone = lambda self: all(t["p"].poll() is not None for t in self.terms.values())

    def test_a_quiet_verdict_closes_the_tab(self):
        saved = os.path.join(self.d, "projects", "x")
        os.makedirs(saved)
        self.begin("noise")
        run = self.st()["run"]
        open(os.path.join(saved, run + ".jsonl"), "w").close()
        self.until(lambda: self.st()["state"] == "done" and self.gone() and not self.st()["tab"])
        self.assertEqual((self.st()["verdict"], self.back), ("noise", []))
        self.assertEqual(self.sent, [terminal.BEGIN])
        self.assertEqual(os.listdir(saved), [])
        self.assertFalse(os.path.exists(os.path.join(self.d, "run", run)))
        self.assertEqual(self.terms["t1"]["labels"]["herdr.space"], "sp1")
        self.assertIn("tool", [e["kind"] for e in self.s.q("SELECT kind FROM events")])

    def test_a_real_one_pages_and_its_tab_stays_until_it_is_over(self):
        self.begin("real")
        self.until(lambda: self.st()["state"] == "done")
        self.assertIn(("call", "1"), self.o.log)
        self.tabs.tidy()
        self.assertFalse(self.gone())
        self.s.update("1", settled=time.time())
        self.tabs.tidy()
        self.until(self.gone)
        self.assertIsNone(self.st()["tab"])

    def test_the_page_goes_out_when_herdr_is_gone(self):
        self.begin("real")
        self.until(lambda: self.st()["tab"] and self.sent)
        self.down = True
        self.until(lambda: ("call", "1") in self.o.log)
        self.assertTrue(self.st()["paged"])
        self.assertEqual(self.o.log.count(("call", "1")), 1)

    def test_the_same_rights_as_in_the_background(self):
        self.begin("noise")
        self.until(lambda: self.st()["state"] == "done")
        a = list(self.terms["t1"]["argv"])
        get = lambda n: a[a.index(n) + 1]
        self.assertEqual(
            (get("--tools"), get("--allowedTools"), get("--setting-sources"), get("--permission-mode")),
            ("", "mcp__oncall", "", "dontAsk"),
        )
        for x in ("--strict-mcp-config", "--no-chrome", "--disable-slash-commands", "-i", "--no-parent"):
            self.assertIn(x, a)
        self.assertFalse([x for x in a if x.startswith("--remote-control") or x == "--keep"])
        self.assertNotIn("alert_data", " ".join(a))
        self.assertFalse([x for x in a if x.startswith("HC_")])

    def test_the_effort_goes_with_the_tab_and_with_the_background(self):
        self.v.cfg["model"], self.v.cfg["effort"] = {**self.v.cfg["model"], "P3": "claude-sonnet-5-6"}, {"P3": "low"}
        self.begin("noise")
        self.until(lambda: self.st()["state"] == "done")
        a = list(self.terms["t1"]["argv"])
        self.assertEqual(a[a.index("--model") :][:4], ["--model", "claude-sonnet-5-6", "--effort", "low"])
        ran = []

        class P:
            pid, stdin, stdout = 1, mock.Mock(), []

            def __init__(self, a, **k):
                ran.append(a)

            def wait(self, *a, **k):
                return 0

            def poll(self):
                return 0

        r = self.st()
        with (
            mock.patch.object(service, "subprocess", mock.Mock(Popen=P)),
            mock.patch.object(service, "need", lambda n: n),
            mock.patch.object(service.Service, "read_agent", lambda *a: None),
        ):
            for e in ({"P3": "max"}, {"P3": "auto"}, {}):
                self.v.cfg["effort"] = e
                service.Service.headless(self.v, r, "x")
        self.assertEqual(
            [x[x.index("--model") :][:4] for x in ran],
            [
                ["--model", "claude-sonnet-5-6", "--effort", "max"],
                *[["--model", "claude-sonnet-5-6", "--output-format", "stream-json"]] * 2,
            ],
        )

    def test_failures_fall_back_without_using_up_an_attempt(self):
        for mode in ("dies", "hangs"):
            with self.subTest(mode):
                self.setUp()
                self.tabs.first = 0.6
                self.begin(mode)
                self.until(lambda: self.back == ["1"])
                r = self.st()
                self.assertEqual((r["attempts"], r["state"], r["run"]), (1, "investigating", "background"))
                self.until(self.gone)
                self.until(lambda: "Investigators in Herdr" in (self.s.get("health") or {}))
                self.assertFalse(self.tabs.wanted({"priority": "P1", "attempts": 0}))

    def test_herdr_not_there(self):
        self.down = True
        self.begin("noise")
        self.until(lambda: self.back == ["1"])
        self.assertEqual(self.terms, {})

    def test_the_core_stops_in_the_middle(self):
        self.begin("slow")
        self.until(lambda: self.sent)
        os.killpg(self.terms["t1"]["p"].pid, signal.SIGKILL)
        self.down = True
        self.until(lambda: self.back == ["1"])

    def test_ends_without_a_verdict(self):
        self.begin("silent")
        self.until(lambda: self.st()["state"] == "queued" and self.gone())
        self.v.step()
        self.assertEqual((self.back, self.st()["attempts"]), (["1"], 2))

    def test_the_budget_ends_in_a_page_and_no_second_start(self):
        self.begin("expensive")
        self.until(lambda: self.st()["state"] == "done" and self.gone())
        r = self.st()
        self.assertEqual((r["cost"], r["verdict"], r["attempts"]), (9, "unsure", 1))
        self.assertTrue(r["paged"])

    def test_a_stop_ends_the_tab_and_hands_back(self):
        self.begin("slow")
        self.until(lambda: self.sent)
        self.s.set("enabled", {"on": False})
        self.v.tick()
        self.until(self.gone)
        self.until(lambda: not self.v.procs)
        self.assertIn(("unack", "1"), self.o.log)
        self.assertEqual((self.st()["state"], self.back, self.o.rules), ("released", [], "normal"))

    def test_the_end_of_the_shift_closes_the_tabs(self):
        self.begin("real")
        self.until(lambda: self.st()["state"] == "done")
        self.o.oncall = False
        self.v.prim.clear()
        self.v.tick()
        self.until(self.gone)
        self.assertIsNone(self.st()["tab"])

    def test_the_deadline_pages_while_the_tab_hangs(self):
        self.begin("slow", "P1")
        self.until(lambda: self.sent)
        self.s.update("1", acked=time.time() - 301)
        self.v.step()
        self.assertEqual(self.o.log.count(("call", "1")), 1)
        self.s.update("1", acked=time.time() - 1801)
        self.v.step()
        self.until(self.gone)

    def test_a_replaced_investigator_cannot_submit(self):
        self.begin("slow")
        self.until(lambda: self.sent)
        r = self.st()
        self.s.update("1", run="newer")
        env = {
            **os.environ,
            "ONCALL_ALERT": "1",
            "ONCALL_CUSTOMER": "acme",
            "ONCALL_DB": self.s.path,
            "ONCALL_CUSTOMERS": EXAMPLE,
        }
        args = {
            k: "x" for k in ("severity", "confidence", "summary", "cause", "impact", "recommendation", "evidence")
        } | {"verdict": "noise"}
        for run, ok in ((r["run"], False), ("newer", True)):
            p = subprocess.run(
                [sys.executable, service.TOOLS],
                input=json.dumps(
                    {"id": 1, "method": "tools/call", "params": {"name": "submit_verdict", "arguments": args}}
                ),
                capture_output=True,
                text=True,
                env={**env, "ONCALL_RUN": run},
            )
            self.assertEqual("REFUSED" not in p.stdout, ok)
            self.assertEqual(bool(self.st()["verdict"]), ok)

    def test_a_new_service_removes_what_a_crash_left(self):
        self.begin("slow")
        self.until(lambda: self.sent)
        self.s.update("1", tab=None, pid=None)
        self.v.procs["1"].killed = None
        self.v.procs.clear()
        self.tabs.sweep()
        self.until(self.gone)

    def test_another_terminal_with_the_same_address_is_left_alone(self):
        p = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
        self.terms["t1"] = {"p": p, "labels": {}}
        self.tabs.close("1", {"address": "t1", "run": str(uuid.uuid4()), "pid": p.pid})
        self.assertIsNone(p.poll())

    def test_which_alerts_go_to_herdr(self):
        want = lambda mode, p, n=0: (
            self.v.cfg.update(investigator=mode),
            self.tabs.wanted({"priority": p, "attempts": n}),
        )[1]
        self.assertEqual(
            [
                want("p3", "P3"),
                want("p3", "P1"),
                want("herdr", "P1"),
                want("headless", "P3"),
                want("typo", "P3"),
                want("herdr", "P3", 2),
            ],
            [True, False, True, False, False, False],
        )


if __name__ == "__main__":
    unittest.main()
