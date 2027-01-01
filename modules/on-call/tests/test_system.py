import json, os, subprocess, sys, tempfile, time, unittest
from unittest import mock
from tests import EXAMPLE, HOME, REPO

os.environ["ONCALL_CUSTOMERS"] = EXAMPLE
from oncall_agent import __main__ as cli, ops, secret, service, system, triage, vpn, web
from oncall_agent.store import DATA, Store


def put(d, name, text, mode=0o600):
    p = os.path.join(d, name)
    with open(p, "w") as f:
        f.write(text)
    os.chmod(p, mode)
    return p


class Quiet:
    """An Opsgenie that is reachable from the second call on."""

    def __init__(self, fails=0):
        self.fails, self.left = fails, 0

    def leave_duty(self, uid):
        if self.fails:
            self.fails -= 1
            raise ops.OpsError("slow")
        self.left += 1
        return True


class Layout(unittest.TestCase):
    def test_everything_lives_under_oncall_home(self):
        self.assertEqual((system.ROOT, DATA), (HOME, os.path.join(HOME, "data")))

    def test_the_callers_path_does_not_choose_a_program(self):
        d = tempfile.mkdtemp()
        put(d, "claude-not-real", "#!/bin/sh\n", 0o755)
        with mock.patch.dict(os.environ, PATH=d):
            self.assertIsNone(system.find("claude-not-real"))
            self.assertTrue(system.find("sh"))
        self.assertRaises(OSError, system.need, "claude-not-real")

    def test_tools_server_answers_when_started_as_a_file(self):
        env = {
            "HOME": tempfile.mkdtemp(),
            "PATH": system.PATH,
            "ONCALL_HOME": tempfile.mkdtemp(),
            "ONCALL_ALERT": "x",
            "ONCALL_CUSTOMER": "acme",
            "ONCALL_CUSTOMERS": EXAMPLE,
        }
        ask = [
            {"id": 1, "method": "initialize"},
            {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "note", "arguments": {"text": "hello"}}},
            {
                "id": 4,
                "method": "tools/call",
                "params": {"name": "run_readonly", "arguments": {"argv": ["aws", "s3", "rm", "x"]}},
            },
        ]
        p = subprocess.run(
            [sys.executable, service.TOOLS],
            input="\n".join(map(json.dumps, ask)),
            capture_output=True,
            text=True,
            env=env,
            cwd=env["HOME"],
            timeout=30,
        )
        r = [json.loads(x)["result"] for x in p.stdout.splitlines()]
        self.assertEqual(p.stderr, "")
        self.assertIn("submit_verdict", [t["name"] for t in r[1]["tools"]])
        self.assertEqual(r[2]["content"][0]["text"], "logged")
        self.assertIn("REFUSED", r[3]["content"][0]["text"])
        self.assertTrue(os.path.exists(os.path.join(env["ONCALL_HOME"], "data", "oncall.db")))

    def test_the_investigator_gets_file_locations_and_no_secret(self):
        s, seen = Store(os.path.join(tempfile.mkdtemp(), "t.db")), {}
        s.x(
            "INSERT INTO alerts(id,tiny,priority,customer,title,payload,state) VALUES('a','1','P3','unknown','t','{}','investigating')"
        )

        class P:
            pid = 1

            def __init__(self, argv, **kw):
                seen.update(argv=argv, env=kw["env"])
                self.stdin, self.stdout = open(os.devnull, "w"), []

            def wait(self):
                pass

        with (
            mock.patch.object(service.subprocess, "Popen", P),
            mock.patch.object(service, "need", lambda n: "/x/" + n),
            mock.patch.dict(
                os.environ, ONCALL_SECRETS_DIR="/run/secrets", ANTHROPIC_API_KEY="sk-secret", OPSGENIE_KEY="secret"
            ),
        ):
            v = service.Service(s, Quiet(), notifier=lambda *a: None)
            v.ended = lambda *a: None
            v.start_agent(s.one("SELECT * FROM alerts"))
        self.assertLessEqual(
            set(seen["env"]), {"HOME", "USER", "LANG", "TMPDIR", "PATH", "MCP_TOOL_TIMEOUT", "MCP_TIMEOUT"}
        )
        m = json.loads(seen["argv"][seen["argv"].index("--mcp-config") + 1])["mcpServers"]["oncall"]
        self.assertEqual(m["env"]["ONCALL_SECRETS_DIR"], "/run/secrets")
        self.assertNotIn("sk-secret", json.dumps(seen))
        self.assertTrue(os.path.isfile(m["args"][0]))

    def test_a_second_service_on_the_same_data_is_refused(self):
        d = tempfile.mkdtemp()
        a = system.only_one(d)
        self.assertTrue(a)
        self.assertIsNone(system.only_one(d))
        a.close()
        self.assertTrue(system.only_one(d))

    def test_command_of(self):
        self.assertIn("python", system.command_of(os.getpid()).lower())
        self.assertEqual(system.command_of(99999999).strip(), "")

    def test_one_version(self):
        import oncall_agent

        with open(os.path.join(REPO, "pyproject.toml")) as f:
            self.assertIn(f'version = "{oncall_agent.__version__}"', f.read())

    def test_commands(self):
        for a in (["nope"], ["watchdog", "--what"], ["set-user"]):
            self.assertRaises(SystemExit, cli.main, a)
        self.assertRaises(SystemExit, cli.main, ["health", "1"])  # nothing listens there


class Secrets(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        p = mock.patch.dict(os.environ, ONCALL_SECRETS_DIR=self.d)
        p.start()
        self.addCleanup(p.stop)

    def test_reads_a_private_file(self):
        put(self.d, "opsgenie.api_key", "k1\n")
        self.assertEqual(secret.read("opsgenie", "api_key"), "k1")
        self.assertEqual(ops.Ops().key(False), "k1")

    def test_refuses_and_never_tells_the_value(self):
        for name, text, mode in (("a.open", "hunter2", 0o644), ("a.write", "hunter2", 0o602), ("a.empty", " ", 0o600)):
            put(self.d, name, text, mode)
            with self.assertRaises(secret.SecretError) as e:
                secret.read("a", name[2:])
            self.assertNotIn("hunter2", str(e.exception))
        for s, a in (("a", "missing"), ("../a", "open"), ("a/b", "c"), ("", "x"), ("my key", "x")):
            self.assertRaises(secret.SecretError, secret.read, s, a)
        self.assertRaises(ops.OpsError, ops.Ops().key, True)  # the service handles this one

    def test_where_it_looks(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("ONCALL_SECRETS_DIR")
            self.assertEqual(secret.folder(), None if system.MAC else "/run/secrets")


class Degrade(unittest.TestCase):
    def setUp(self):
        self.s = Store(os.path.join(tempfile.mkdtemp(), "t.db"))
        self.notes = []

    def service(self, o=None):
        return service.Service(self.s, o or Quiet(), launch=lambda r: None, notifier=lambda *a: self.notes.append(a))

    def test_start_says_what_is_missing(self):
        with mock.patch.object(service, "find", lambda n: None), mock.patch.object(system, "find", lambda n: None):
            self.service().begin()
        h = self.s.get("health")
        self.assertIn("claude", h["Investigator"])
        self.assertIn("set-user", h["Opsgenie user"])
        self.assertIn("VPN switching", " ".join(e["text"] for e in self.s.q("SELECT text FROM events")))

    def test_no_vpn_client_answers_at_once(self):
        self.s.x(
            "INSERT INTO alerts(id,tiny,priority,customer,state,started) VALUES('a','1','P1','acme','investigating',1)"
        )
        health = []
        v = vpn.Vpn(self.s, print, lambda *a: health.append(a), print, present=lambda: False)
        self.s.x("INSERT INTO vpn_req VALUES('a','Acme - Prod',?,'waiting','')", time.time())
        self.s.set("vpn_manual", {"id": "m", "profile": "Acme - Prod"})
        v.step()
        self.assertEqual(self.s.one("SELECT status FROM vpn_req")["status"], "refused")
        self.assertEqual(self.s.get("vpn_manual_result")["status"], "refused")
        self.assertEqual(health, [])

    def test_no_aws_config_is_not_a_crash(self):
        with mock.patch.object(triage.os.path, "expanduser", lambda p: "/nonexistent" + p[1:]):
            self.assertIn("none is set up", triage.access_notes("acme"))

    def test_stop_hands_everything_back_and_tries_again(self):
        o = Quiet(fails=2)
        v = self.service(o)
        self.s.set("on_duty", True)
        self.assertTrue(v.finish(sleep=lambda s: None))
        self.assertFalse(self.s.get("on_duty"))
        self.assertEqual(o.left, 1)
        o.fails = 99
        self.s.set("on_duty", True)
        self.assertFalse(v.finish(sleep=lambda s: None))
        self.assertTrue(self.s.get("on_duty"))  # the watchdog still sees it

    def test_watchdog_loop_leaves_a_sign_and_survives(self):
        n = []
        with mock.patch.object(service, "watchdog", lambda s: n.append(1) or 1 / 0), mock.patch("builtins.print"):
            service.watch(sleep=lambda s: None, rounds=2)
        self.assertEqual(len(n), 2)
        self.assertEqual(cli.health("watchdog"), 0)

    def test_rules_that_already_wait_give_a_warning(self):
        def rule(kind, wait):
            return {
                "id": kind,
                "actionType": kind,
                "enabled": True,
                "steps": [
                    {"contact": {"method": "mobile", "to": "x"}, "sendAfter": {"timeAmount": wait}, "enabled": True}
                ],
            }

        for before, warned in ((3, True), (0, False)):
            now = {"create-alert": rule("create-alert", before), "assigned-alert": rule("assigned-alert", 0)}
            o = ops.Ops()
            o.rules = lambda uid: json.loads(json.dumps(list(now.values())))
            o._patch_steps = lambda uid, r, st: now[r["id"]].update(steps=st)
            with mock.patch.object(ops, "BACKUP", os.path.join(tempfile.mkdtemp(), "b.json")):
                self.assertEqual(bool(o.enter_duty("me", 3)), warned)
                self.assertIsNone(o.enter_duty("me", 3))


class Bind(unittest.TestCase):
    def test_loopback_unless_told(self):
        self.assertEqual(web.bind(mac=False), "127.0.0.1")
        self.assertEqual(web.bind(mac=True), "127.0.0.1")
        with mock.patch("builtins.print"):
            self.assertEqual(web.bind("0.0.0.0", mac=False), "0.0.0.0")
        for want, mac in (("0.0.0.0", True), ("192.0.2.4", True), ("everywhere", False)):
            self.assertRaises(SystemExit, web.bind, want, mac)

    def test_host_check_stays_on_every_address(self):
        import http.client

        class V:
            s, last_primary, cfg = Store(os.path.join(tempfile.mkdtemp(), "t.db")), True, {"port": 0}

        with mock.patch.object(web, "bind", lambda: "127.0.0.1" if system.MAC else "0.0.0.0"):
            srv = web.start(V())
        port = V.cfg["port"] = srv.server_address[1]

        def get(host):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("GET", "/api/state", headers={"Host": host})
            r = c.getresponse()
            r.read()
            c.close()
            return r.status

        self.assertEqual(
            (
                get(f"127.0.0.1:{port}"),
                get(f"localhost:{port}"),
                get(f"0.0.0.0:{port}"),
                get(f"agent:{port}"),
                get("evil.example"),
            ),
            (200, 200, 403, 403, 403),
        )
        srv.shutdown()
        srv.server_close()


class Received(unittest.TestCase):
    def test_only_my_own_phone_counts(self):
        from oncall_agent.ops import Ops

        o, log = Ops(), []
        o.call = lambda m, p, *a, **k: (
            {"data": [{"method": "mobile", "to": "mine"}, {"method": "email", "to": "x"}]}
            if "contacts" in p
            else {"data": log}
        )
        add = lambda at, t: log.append({"createdAt": at, "log": t})
        add("2026-12-27T12:00:00Z", "Received [mobile] notification on [mine]")
        add("2026-12-27T13:00:01Z", "Received [mobile] notification on [other]")
        add("2026-12-27T13:00:01Z", "Sent [mobile] notification to [mine]")
        t = 1798376400
        self.assertFalse(o.received("u", "a", t))
        add("2026-12-27T13:00:09Z", "Received [mobile] notification on [mine]")
        self.assertTrue(o.received("u", "a", t))


if __name__ == "__main__":
    unittest.main()
