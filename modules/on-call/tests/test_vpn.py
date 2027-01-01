import json, os, re, tempfile, unittest

D = tempfile.mkdtemp()
os.environ["ONCALL_DB"], os.environ["ONCALL_CUSTOMERS"] = os.path.join(D, "x.db"), os.path.join(D, "customers.json")
HOSTS = ["login.example.com/platform/d-acme"]
with open(os.environ["ONCALL_CUSTOMERS"], "w") as f:
    json.dump(
        {
            "acme": {
                "vpn": ["Acme - Prod", "Acme - NonProd"],
                "vpn_login_hosts": {"Acme - Prod": HOSTS},
                "vpn_keychain": "vpn-acme",
            },
            "globex": {
                "vpn": ["Globex - Prod"],
                "vpn_login_hosts": {"Globex - Prod": ["login.example.com/platform/d-globex"]},
                "vpn_probe": {"Globex - Prod": "192.0.2.1:443"},
            },
            "initech": {"vpn": ["Initech - Prod"]},
        },
        f,
    )
from oncall_agent import secret, vpn, vpn_login
from oncall_agent.store import Store

A, AN, G, I = "Acme - Prod", "Acme - NonProd", "Globex - Prod", "Initech - Prod"
OK = "https://login.example.com/platform/d-acme/login?state=1"
PASSWORD = "hunter2-very-secret"


class Cli:
    """A VPN client where Acme and Globex overlap. Certificate profiles connect at once, SAML ones wait for a login."""

    def __init__(self, saml=()):
        self.up, self.pending, self.saml, self.calls, self.hang, self.broken, self.clash, self.tabs = (
            set(),
            set(),
            set(saml),
            [],
            False,
            set(),
            {A: {G}, AN: {G}, G: {A, AN}},
            None,
        )

    link = None

    def __call__(self, *a, hidden=False):
        if self.hang:
            return None
        p = a[-1]
        if a[0] == "list-connections":
            return json.dumps([{"profile-name": x, "connection-status": "Connected"} for x in self.up])
        if a[0] == "list-profiles":
            return json.dumps(
                [{"profile-name": x, "auth-type": "saml" if x in self.saml else "ma"} for x in (A, AN, G, I)]
            )
        if a[0] == "get-connection-status":
            return "{}"
        self.calls.append((a[0], p))
        if a[0] == "disconnect":
            self.up.discard(p)
            self.pending.discard(p)
            return ""
        for o in self.up:
            if o in self.clash.get(p, ()):
                return f"Cannot connect because network routes conflict with another profile.\nDisconnect from '{o}' to connect to this profile."
        if p in self.broken:
            return "Connection failed: transport error"
        if p in self.pending:
            return "Already connected to profile"
        if p in self.saml:
            self.pending.add(p)
            if hidden:
                self.calls[-1] = ("hidden", p)
                return json.dumps(
                    {
                        "status": "Error",
                        "message": f'Failed to open browser: Launcher "/usr/bin/open" "{self.link or START}" failed',
                    }
                )
            if self.tabs is not None:
                self.tabs()
            return '{"status": "WaitingForIdentity"}'
        self.up.add(p)
        return '{"status": "Connecting"}'


class Manual:  # no browser: the login helper is not ready
    why = "automatic login is off"

    def __init__(self):
        self.results, self.n = [], 0

    def ready(self, p, manual=False):
        return self.why

    def check(self, p):
        return "checked"

    def login(self, prof, url, connected, abort):
        self.n += 1
        r = self.results.pop(0)
        return r() if callable(r) else r


class Base(unittest.TestCase):
    def setUp(self):
        self.t, self.logs, self.notes, self.jobs, self.probe = 1000.0, [], [], None, True
        self.net, self.cuts = True, set()
        self.s = Store(os.path.join(tempfile.mkdtemp(), "t.db"))
        self.cli, self.h = Cli(), Manual()
        self.v = self.make()

    def make(self, helper=None):
        def sleep(n):
            self.t += n
            self.on_sleep()

        return vpn.Vpn(
            self.s,
            self.logs.append,
            lambda k, v: self.notes.append((k, v)) if v else None,
            lambda *a: self.notes.append(a),
            lambda: self.t,
            {},
            self.cli,
            helper or self.h,
            sleep,
            lambda f: self.jobs.append(f) if self.jobs is not None else f(),
            probe=lambda t: self.probe,
            reach=lambda: self.net and not self.cli.up & self.cuts,
        )

    def on_sleep(self):
        pass

    def alert(self, i, cust, p="P2"):
        self.s.x(
            "INSERT INTO alerts(id,tiny,priority,customer,title,state,started) VALUES(?,?,?,?,?,'investigating',?)",
            i,
            i,
            p,
            cust,
            "t",
            self.t,
        )

    def req(self, i, prof):
        return vpn.ask(self.s, i, prof, wait=0, now=lambda: self.t)

    def st(self, i, prof):
        return self.s.one("SELECT * FROM vpn_req WHERE alert=? AND profile=?", i, prof)["status"]

    def end(self, i):
        self.s.update(i, state="done")

    def go(self, n=1):
        for _ in range(n):
            self.t += 11
            self.v.step()

    def verbs(self, v):
        return [p for k, p in self.cli.calls if k == v]


class Switching(Base):
    def test_certificate_profile_connects(self):
        self.alert("1", "initech")
        self.req("1", I)
        self.go()
        self.assertEqual((self.st("1", I), self.verbs("disconnect")), ("connected", []))

    def test_conflict_switches_and_original_comes_back(self):
        self.cli.up = {A, I}
        self.alert("1", "globex")
        self.req("1", G)
        self.go()
        self.assertEqual((self.st("1", G), self.cli.up), ("connected", {G, I}))
        self.go(5)
        self.assertIn(G, self.cli.up)
        self.end("1")
        self.go(2)
        self.assertEqual(self.cli.up, {A, I})
        self.go(10)
        self.assertEqual(self.verbs("connect"), [G, G, A, A])

    def test_both_profiles_of_the_original_come_back(self):
        self.cli.up = {A, AN}
        self.alert("1", "globex")
        self.req("1", G)
        self.go()
        self.assertEqual(self.cli.up, {G})
        self.end("1")
        self.go(15)
        self.assertEqual(self.cli.up, {A, AN})

    def test_failed_switch_restores_at_once(self):
        self.cli.up = {A}
        self.cli.broken = {G}
        self.alert("1", "globex")
        self.req("1", G)
        self.go()
        self.assertEqual((self.st("1", G), self.cli.up), ("failed", set()))
        self.go(2)
        self.assertEqual(self.cli.up, {A})

    def test_hold(self):
        self.s.set("hold_vpn", True)
        self.cli.up = {A}
        self.alert("1", "globex")
        self.req("1", G)
        self.alert("2", "acme")
        self.req("2", A)
        self.go()
        self.assertEqual((self.st("1", G), self.st("2", A), self.cli.calls), ("refused", "connected", []))

    def test_hold_cancels_the_restore(self):
        self.cli.up = {A}
        self.alert("1", "globex")
        self.req("1", G)
        self.go()
        self.s.set("hold_vpn", True)
        self.end("1")
        self.go(3)
        self.s.set("hold_vpn", False)
        self.go(10)
        self.assertEqual(self.cli.up, {G})

    def test_never_during_another_investigation(self):
        self.alert("1", "acme", "P3")
        self.req("1", A)
        self.go()
        self.alert("2", "globex", "P1")
        self.req("2", G)
        self.go(5)
        self.assertEqual((self.st("2", G), self.cli.up), ("waiting", {A}))
        self.assertIn("P1 waits for a VPN", [n[0] for n in self.notes])
        self.end("1")
        self.go()
        self.assertEqual((self.st("2", G), self.cli.up), ("connected", {G}))

    def test_same_customer_lease_is_respected(self):
        self.cli.clash = {A: {AN}, AN: {A}}
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.alert("2", "acme")
        self.req("2", AN)
        self.go(3)
        self.assertEqual((self.st("2", AN), self.cli.up), ("waiting", {A}))

    def test_newcomers_do_not_starve_a_waiting_p1(self):
        self.alert("1", "acme", "P3")
        self.req("1", A)
        self.go()
        self.alert("2", "globex", "P1")
        self.req("2", G)
        self.go()
        self.alert("3", "acme", "P3")
        self.req("3", A)
        self.go(3)
        self.assertEqual(self.st("3", A), "waiting")
        self.end("1")
        self.go()
        self.assertEqual(self.st("2", G), "connected")

    def test_blocked_request_does_not_block_others(self):
        self.alert("1", "acme", "P3")
        self.req("1", A)
        self.go()
        self.alert("2", "globex", "P1")
        self.req("2", G)
        self.alert("3", "initech", "P3")
        self.req("3", I)
        self.go(2)
        self.assertEqual(self.st("3", I), "connected")

    def test_priority_order(self):
        for i, c, p, prof in (("1", "acme", "P3", A), ("2", "globex", "P1", G)):
            self.alert(i, c, p)
            self.req(i, prof)
            self.t += 1
        self.go()
        self.assertEqual(self.verbs("connect")[0], G)

    def test_second_profile_keeps_the_first(self):
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.req("1", AN)
        self.go()
        self.assertEqual((self.st("1", A), self.st("1", AN), self.cli.up), ("connected", "connected", {A, AN}))

    def test_foreign_and_unknown_profiles_refused(self):
        self.alert("1", "acme")
        self.req("1", G)
        self.req("1", "Home")
        self.go()
        self.assertEqual((self.st("1", G), self.st("1", "Home"), self.cli.calls), ("refused", "refused", []))

    def test_unlisted_vpn_is_never_disconnected(self):
        self.cli.up = {"Home"}
        self.cli.clash[A] = {"Home"}
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.assertEqual((self.st("1", A), self.cli.up, self.verbs("disconnect")), ("refused", {"Home"}, []))

    def test_dropped_outside(self):
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.cli.up.clear()
        self.go(2)
        self.assertEqual(self.st("1", A), "connected")
        self.go()
        self.assertEqual(self.st("1", A), "dropped")
        self.assertEqual(self.verbs("connect"), [A])

    def test_lease_ends_with_the_attempt(self):
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.t += 5
        self.s.update("1", started=self.t)
        self.alert("2", "globex")
        self.req("2", G)
        self.go()
        self.assertEqual(self.st("2", G), "connected")

    def test_request_of_an_ended_investigation(self):
        self.alert("1", "acme")
        self.req("1", A)
        self.end("1")
        self.go()
        self.assertEqual((self.st("1", A), self.cli.calls), ("ended", []))

    def test_cli_hang(self):
        self.cli.up = {A}
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.cli.hang = True
        self.alert("2", "globex")
        self.req("2", G)
        self.go(4)
        self.assertEqual((self.st("1", A), self.st("2", G)), ("connected", "failed"))
        self.assertIn("VPN client", [n[0] for n in self.notes])

    def test_no_traffic_is_told(self):
        self.probe = False
        self.alert("1", "globex")
        self.req("1", G)
        self.go()
        self.assertIn(
            "test address does not answer",
            self.req("1", G) and self.s.one("SELECT text FROM events WHERE text LIKE '%WARNING%'")["text"],
        )

    def test_a_login_does_not_block_others(self):
        self.jobs = []
        self.cli.up = {I}
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.alert("2", "initech")
        self.req("2", I)
        self.go()
        self.assertEqual((self.st("1", A), self.st("2", I)), ("working", "connected"))
        self.assertIn("still waiting", self.req("1", A))
        self.assertEqual(self.st("1", A), "working")
        self.jobs.pop()()
        self.assertEqual(self.st("1", A), "connected")

    def test_grant_while_switching(self):
        self.jobs = []
        self.cli.up = {A}
        self.alert("1", "globex")
        self.req("1", G)
        self.go()
        self.alert("2", "acme")
        self.req("2", A)
        self.go()
        self.assertEqual(self.st("2", A), "connected")
        self.jobs.pop()()
        self.assertEqual((self.st("1", G), self.cli.up), ("waiting", {A}))


class NetworkGuard(Base):
    """A VPN that takes the network away: no page can go out while it is up."""

    def look(self, n=1):
        for _ in range(n):
            self.t += 5
            self.v.guard()

    def lease(self, i, cust, prof, p="P1"):
        self.alert(i, cust, p)
        self.req(i, prof)
        self.go()
        self.look()
        self.assertEqual(self.st(i, prof), "connected")

    def told(self):
        return [v for k, v in self.notes if k == "VPN network"]

    def test_a_vpn_that_cuts_the_network_later_goes_down_at_once(self):
        self.lease("1", "initech", I)
        self.look(24)
        self.assertEqual(self.cli.up, {I})
        self.cuts = {I}
        t = self.t
        self.look(2)
        self.assertEqual((self.cli.up, self.st("1", I)), (set(), "dropped"))
        self.assertLess(self.t - t, 20)
        self.assertIn("Initech - Prod cut this computer off", self.told()[0])
        self.assertIn("say nothing about the customer", self.s.one("SELECT detail FROM vpn_req")["detail"])

    def test_one_miss_is_not_enough(self):
        self.lease("1", "initech", I)
        self.net = False
        self.look()
        self.net = True
        self.look()
        self.net = False
        self.look()
        self.assertEqual(self.cli.up, {I})

    def test_it_stays_off_for_a_while(self):
        self.lease("1", "initech", I)
        self.cuts = {I}
        self.look(2)
        self.cuts = set()
        self.req("1", I)
        self.go()
        self.assertEqual((self.st("1", I), self.cli.up), ("refused", set()))
        self.t += 1800
        self.look()
        self.assertEqual(self.s.get("vpn_cut"), {})
        self.req("1", I)
        self.go()
        self.assertEqual(self.st("1", I), "connected")

    def test_the_engineer_may_connect_it_again(self):
        self.lease("1", "initech", I)
        self.cuts = {I}
        self.look(2)
        self.cuts = set()
        self.v.by_hand(I, True)
        self.go()
        self.assertEqual((self.cli.up, self.s.get("vpn_cut")), ({I}, {}))

    def test_an_outage_is_not_blamed_on_the_vpn(self):
        self.lease("1", "initech", I)
        self.net = False
        self.look(2)
        self.assertEqual((self.cli.up, self.told(), self.s.get("vpn_cut")), (set(), [], {}))
        self.req("1", I)
        self.go()
        self.look(6)
        self.assertEqual(
            (self.st("1", I), self.verbs("disconnect")), ("connected", [I])
        )  # not down and up again all night
        self.net = True
        self.look()
        self.cuts = {I}
        self.look(2)
        self.assertEqual(self.cli.up, set())  # and guarded again after Opsgenie answered

    def test_only_the_guilty_one_stays_off(self):
        self.lease("1", "acme", A)
        self.lease("2", "initech", I)
        self.cuts = {A}
        self.look(2)
        self.assertEqual((self.cli.up, self.st("1", A), list(self.s.get("vpn_cut"))), (set(), "dropped", [A]))
        self.assertIn(A, self.told()[-1])

    def test_a_vpn_of_the_engineer_is_never_touched(self):
        self.cli.up = {I}
        self.lease("1", "initech", I)
        self.cuts = {I}
        self.look(5)
        self.assertEqual((self.cli.up, self.verbs("disconnect")), ({I}, []))

    def test_the_engineers_vpn_comes_back_after_the_guilty_one_is_gone(self):
        self.cli.up = {A}
        self.lease("1", "globex", G)
        self.cuts = {G}
        self.look(2)
        self.assertEqual(self.cli.up, set())
        self.end("1")
        self.go(8)
        self.assertEqual(self.cli.up, {A})

    def test_a_restored_vpn_that_cuts_is_not_restored_again(self):
        self.cli.up = {A}
        self.lease("1", "globex", G)
        self.end("1")
        self.go(8)
        self.assertEqual(self.cli.up, {A})
        self.look()
        self.cuts = {A}
        self.look(2)
        self.go(10)
        self.assertEqual(self.cli.up, set())
        self.assertIn("yourself", self.told()[-1])

    def test_by_hand_is_watched_for_ten_minutes_only(self):
        self.v.by_hand(I, True)
        self.go()
        self.look(130)
        self.cuts = {I}
        self.look(5)
        self.assertEqual(self.cli.up, {I})
        self.v.by_hand(I, False)
        self.go()
        self.cuts = set()
        self.v.by_hand(I, True)
        self.go()
        self.look()
        self.cuts = {I}
        self.look(2)
        self.assertEqual(self.cli.up, set())

    def test_waking_up_is_not_a_cut(self):
        self.lease("1", "initech", I)
        self.net = False
        self.t += 3600
        self.v.guard()
        self.look()
        self.net = True
        self.look()
        self.assertEqual(self.cli.up, {I})

    def test_after_a_restart_of_the_service(self):
        self.lease("1", "initech", I)
        self.v = self.make()
        self.look()
        self.cuts = {I}
        self.look(2)
        self.assertEqual(self.cli.up, set())

    def test_a_client_that_hangs_is_told(self):
        self.lease("1", "initech", I)
        self.cuts = {I}
        real = self.cli.__class__.__call__
        self.v.cli = lambda *a, **k: None if a[0] == "disconnect" else self.cli(*a, **k)
        self.look(2)
        self.assertIn("could not be disconnected", self.told()[-1])
        self.assertEqual((self.cli.up, list(self.s.get("vpn_cut"))), ({I}, [I]))
        self.v.cli = self.cli
        self.look()
        self.assertEqual(self.cli.up, set())

    def test_nothing_is_asked_without_a_vpn(self):
        self.v.reach = lambda: self.fail("asked")
        self.look(5)

    def test_a_hanging_name_lookup_ends(self):
        import time
        from unittest import mock

        with mock.patch("socket.create_connection", lambda *a, **k: time.sleep(5)):
            t = time.time()
            self.assertFalse(vpn.reach(0.2))
            self.assertLess(time.time() - t, 2)


class ByHand(Base):
    def do(self, p, on=True, force=False):
        i = self.v.by_hand(p, on, force)["id"]
        self.go()
        x = self.s.get("vpn_manual_result")
        self.assertEqual(x["id"], i)
        return x["status"]

    def row(self, p):
        return next(x for x in self.v.overview()["profiles"] if x["name"] == p)

    def test_connect_and_disconnect(self):
        self.cli.up = {G}
        self.v.learn(A, G)
        self.assertEqual((self.row(A)["takes"], self.row(G)["status"]), ([G], "Connected"))
        self.assertEqual((self.do(A), self.cli.up), ("connected", {A}))
        self.assertEqual((self.do(A, False), self.cli.up), ("disconnected", set()))
        self.assertEqual(self.do(A, False), "disconnected")
        self.go(5)
        self.assertEqual(self.cli.up, set())  # nothing puts it back

    def test_an_investigation_loses_its_vpn_only_when_the_engineer_insists(self):
        self.v.learn(A, G)
        for target, on in ((G, True), (A, False)):
            self.alert("n" + target, "acme")
            self.req("n" + target, A)
            self.go()
            self.assertEqual(self.st("n" + target, A), "connected")
            self.assertEqual(self.row(target)["drops"][-1:], ["n" + target])
            self.assertEqual((self.do(target, on), self.cli.up), ("refused", {A}))
            self.assertEqual(self.do(target, on, True), "connected" if on else "disconnected")
            self.assertEqual(self.st("n" + target, A), "dropped")
            self.assertEqual(self.cli.up, {G} if on else set())
            self.end("n" + target)
            self.do(G, False)

    def test_a_switch_does_not_wait_when_the_other_vpn_is_down(self):
        self.cli.up = {G}
        t = self.t
        self.assertEqual(self.do(A), "connected")
        self.assertLess(self.t - t, 14)

    def test_the_hold_does_not_stop_the_engineer(self):
        self.s.set("hold_vpn", True)
        self.assertEqual(self.do(A), "connected")

    def test_refusals(self):
        self.assertIn("error", self.v.by_hand("Home", True))
        self.v.by_hand(A, True)
        self.assertIn("still running", self.v.by_hand(G, True)["error"])
        self.cli.hang = True
        self.assertIn("error", self.v.overview())


class SamlSwitching(Base):
    def setUp(self):
        super().setUp()
        self.cli.saml = {A, AN, G}

    def ok(self, p):
        self.cli.pending.discard(p)
        self.cli.up.add(p)
        return "ok", ""

    def test_nothing_is_taken_down_when_nobody_can_log_in(self):
        self.cli.up = {A}
        self.alert("1", "globex")
        self.req("1", G)
        self.go()
        self.assertEqual((self.st("1", G), self.cli.up, self.verbs("disconnect")), ("needs login", {A}, []))
        self.assertIn("oncall vpn-login", str(self.notes))

    def test_a_clash_that_shows_only_after_the_login(self):
        self.cli.clash, self.cli.up, self.h.why = {}, {G}, None
        self.h.results = [("fail", vpn_login.NOT_UP), lambda: self.ok(A)]
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.assertEqual((self.st("1", A), self.cli.up), ("connected", {A}))
        self.assertEqual(self.v.clashes(G), {A})
        self.cli.up, self.cli.calls = {G}, []
        self.h.results = [lambda: self.ok(A)]
        self.s.set("vpn_manual", {"id": "m", "profile": A})
        self.go()
        self.assertEqual(self.cli.calls[0], ("disconnect", G))
        self.assertEqual(self.cli.up, {A})

    def test_login_by_hand(self):
        self.on_sleep = lambda: self.ok(A) if A in self.cli.pending else None
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.assertEqual(self.st("1", A), "connected")

    def test_pending_login_is_cancelled(self):
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.assertEqual((self.st("1", A), self.cli.pending), ("needs login", set()))

    def test_two_failures_then_stop(self):
        self.h.why, self.h.results = None, [("fail", "x"), ("fail", "x")]
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.assertEqual((self.st("1", A), self.h.n), ("needs login", 2))
        for _ in range(3):
            self.req("1", A)
            self.go()
        self.assertEqual(self.h.n, 2)
        self.assertEqual(self.cli.pending, set())
        self.h.results = [lambda: self.ok(A)]
        self.s.set("vpn_manual", {"id": "m", "profile": A})
        self.go()
        self.assertEqual(self.s.get("vpn_manual_result")["status"], "connected")
        self.assertEqual(self.s.get("vpn_login_fails"), {})

    def test_wrong_host_is_not_tried_twice(self):
        self.h.why, self.h.results = None, [("final", "bad host")]
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.req("1", A)
        self.go()
        self.assertEqual(self.h.n, 1)

    def test_restore_needs_a_login(self):
        self.h.why = None
        self.h.results = [lambda: self.ok(G)]
        self.cli.up = {A}
        self.alert("1", "globex")
        self.req("1", G)
        self.go()
        self.assertEqual(self.cli.up, {G})
        self.h.why = "you are using the computer"
        self.end("1")
        self.go(8)
        self.assertEqual(self.cli.up, {G})
        self.assertIn("VPN restore", [n[0] for n in self.notes])
        self.h.why, self.h.results = None, [lambda: self.ok(A)]
        self.go(8)
        self.assertEqual(self.cli.up, {A})

    def test_p1_interrupts_a_p3_login(self):
        self.h.why = None

        def p1():
            self.alert("2", "initech", "P1")
            self.req("2", I)
            return ("aborted", "") if self.v.outranked() else ("fail", "not interrupted")

        self.h.results = [p1]
        self.alert("1", "acme", "P3")
        self.req("1", A)
        self.go()
        self.assertEqual(self.st("1", A), "waiting")
        self.h.results = [lambda: self.ok(A)]
        self.go(2)
        self.assertEqual((self.verbs("connect")[0], self.st("2", I), self.st("1", A)), (I, "connected", "connected"))

    def test_manual_respects_a_running_investigation(self):
        self.cli.saml = set()
        self.alert("1", "acme")
        self.req("1", A)
        self.go()
        self.s.set("vpn_manual", {"id": "m", "profile": G})
        self.go()
        self.assertEqual((self.s.get("vpn_manual_result")["status"], self.cli.up), ("failed", {A}))
        self.s.set("vpn_manual", {"id": "n", "profile": "Home"})
        self.go()
        self.assertEqual(self.s.get("vpn_manual_result")["status"], "refused")


KEY = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # the test key of RFC 6238
START = "https://portal.sso.eu-west-1.amazonaws.com/saml/assertion/abc?SAMLRequest=x"


class Browser:
    """A login page with a user name, a password and a code step."""

    def __init__(self):
        (
            self.url,
            self.stage,
            self.typed,
            self.opened,
            self.closed,
            self.good,
            self.hook,
            self.done,
            self.field,
            self.start,
        ) = OK, 0, [], [], 0, True, None, None, "", 0

    def __call__(self, folder):
        self.folder = folder
        self.stage = self.start
        self.field = ""
        return self

    def open(self, url):
        self.opened.append(url)

    def state(self):
        return {
            "url": self.url,
            "ready": True,
            "kind": ("user", "password", "code", "none")[self.stage],
            "title": "Sign in",
        }

    def fill(self, allowed, kind, value):
        if self.hook:
            self.hook(kind)
        if not any(self.url.startswith(a) for a in allowed):
            return "wrong-host"
        self.typed.append((kind, value, self.url))
        self.field = value
        return "ok"

    def enter(self):
        if self.good or self.stage == 0:
            self.stage += 1
        if self.stage == 3:
            self.url = "http://127.0.0.1:35001/"
            self.done()

    def close(self):
        self.closed += 1


class Login(Base):
    def setUp(self):
        super().setUp()
        self.b, self.conf, self.store = (
            Browser(),
            {"vpn_auto_login": True},
            {"username": "me", "password": PASSWORD, "totp": KEY},
        )
        self.cli.saml = {A, G}

        def sleep(n):
            self.t += n
            self.on_sleep()

        def read(service, account):
            self.asked.add(service)
            if account not in self.store:
                raise secret.SecretError(f"Keychain item {service}/{account} not readable (exit 44)")
            return self.store[account]

        self.asked = set()
        self.helper = vpn_login.Helper(
            self.conf, self.logs.append, read=read, browser=self.b, now=lambda: self.t, sleep=sleep
        )
        self.v = self.make(self.helper)
        self.b.done = lambda: self.cli.up.add(A)
        self.alert("1", "acme")

    def tearDown(self):
        everything = " ".join(
            map(
                str,
                self.logs
                + self.notes
                + self.s.q("SELECT * FROM events")
                + self.s.q("SELECT * FROM kv")
                + self.s.q("SELECT * FROM vpn_req"),
            )
        )
        for x in (PASSWORD, KEY, "SAMLRequest", *(v for k, v, _ in self.b.typed if k == "code")):
            self.assertNotIn(x, everything)
        for _, _, u in self.b.typed:
            self.assertTrue(u.startswith("https://login.example.com/platform/d-acme/"), u)
        self.assertEqual(self.b.closed, len(self.b.opened))

    def run1(self):
        self.req("1", A)
        self.go()
        return self.s.one("SELECT status,detail FROM vpn_req")

    def kinds(self):
        return [k for k, _, _ in self.b.typed]

    def test_full_login(self):
        self.assertEqual(self.run1()["status"], "connected")
        self.assertEqual(self.kinds(), ["user", "password", "code"])
        self.assertEqual((self.b.opened, self.asked), ([START], {"vpn-acme"}))
        self.assertTrue(self.b.folder.endswith("/acme"))
        self.assertIn(("hidden", A), self.cli.calls)

    def test_still_signed_in(self):
        self.b.url = "http://127.0.0.1:35001/"
        self.on_sleep = lambda: self.cli.up.add(A)
        self.assertEqual((self.run1()["status"], self.b.typed), ("connected", []))

    def test_codes(self):
        for t, want in ((59, "94287082"), (1111111109, "07081804"), (20000000000, "65353130")):
            self.assertEqual(vpn_login.totp(f"otpauth://totp/x?secret={KEY}&digits=8", t)[0], want)
        self.assertEqual(vpn_login.totp("gezd gnbv gy3t qojq gezd gnbv gy3t qojq", 59)[0], "287082")

    def test_a_code_is_never_sent_twice(self):
        self.t = 3000
        a = self.helper.value("s", "code")
        b = self.helper.value("s", "code")
        self.assertNotEqual(a, b)
        self.t = 3088.5
        self.helper.value("s", "code")
        self.assertGreaterEqual(self.t, 3090)

    def test_wrong_pages_get_nothing(self):
        for u in (
            "https://other.example.net/platform/d-acme/login",
            "https://login.example.com.evil.test/platform/d-acme/",
            "https://login.example.com/platform/d-acmex/",
            "https://login.example.com/platform/d-globex/",
            "https://login.example.com@evil.test/platform/d-acme/",
            OK.replace("https", "http"),
            "chrome-error://chromewebdata/",
        ):
            self.b.url = u
            self.s.set("vpn_login_fails", {})
            self.assertEqual(self.run1()["status"], "needs login", u)
            self.assertEqual(self.b.typed, [])

    def test_host_changes_before_the_typing(self):
        self.b.hook = lambda k: setattr(self.b, "url", "https://evil.test/") if k == "password" else None
        self.assertIn("not allowed", self.run1()["detail"])
        self.assertEqual(self.kinds(), ["user"])

    def test_a_strange_address_from_the_client_is_not_opened(self):
        self.cli.link = "https://evil.test/saml/assertion/"
        self.assertIn("evil.test", self.run1()["detail"])
        self.assertEqual(self.b.opened, [])

    def test_a_refused_password_is_sent_once(self):
        self.b.good = False
        self.assertIn("did not accept the password", self.run1()["detail"])
        self.req("1", A)
        self.go(3)
        self.assertEqual(self.kinds().count("password"), 1)

    def test_a_refused_code_is_tried_once_more_with_a_new_code(self):
        self.b.start, self.b.good = 2, False
        self.run1()
        c = [v for k, v, _ in self.b.typed if k == "code"]
        self.assertEqual((len(c), len(set(c))), (2, 2))

    def test_an_unknown_page_stops(self):
        self.b.start = 3
        self.assertIn("no field that is known: Sign in", self.run1()["detail"])

    def test_not_ready(self):
        self.cli.up = {G}
        for k in list(self.store):
            v = self.store.pop(k)
            self.assertIn(f"no {k} is stored: run oncall vpn-store acme", self.helper.ready(A))
            self.run1()
            self.assertEqual(self.cli.up, {G})
            self.store[k] = v
        self.conf["vpn_auto_login"] = False
        self.assertEqual(self.helper.ready(A), "automatic login is off")
        self.assertIsNone(self.helper.ready(A, True))
        self.assertIn("no valid login host", self.helper.ready(AN, True))
        self.assertIn("vpn_keychain", self.helper.ready(G, True))
        self.assertEqual(self.b.opened, [])
        for bad in (["https://login.example.com"], ["*.example.com"], ["login.example.com/"], "login.example.com"):
            self.assertEqual(vpn_login.prefixes(bad), [])

    def test_check_opens_nothing(self):
        self.assertIn("ready: yes", self.helper.check(A))
        self.assertEqual(self.b.opened, [])


@unittest.skipUnless(os.path.exists(vpn_login.CHROME), "needs Google Chrome on a Mac")
class RealChrome(unittest.TestCase):
    PAGE = (
        """<h1>Sign in</h1><form id=f><label for=i>Username</label><input id=i name=x></form><script>
    const want = ['me "\\\\ü', '%s'], got = []; f.onsubmit = e => { e.preventDefault(); got.push(i.value);
      if (got.length === 1) { f.innerHTML = '<label for=i>Password</label><input id=i type=password>'; }
      else if (got.length === 2) { f.innerHTML = '<label for=i>MFA code</label><input id=i>'; }
      else fetch('/done', {method: 'POST', body: JSON.stringify(got)}); };</script>"""
        % PASSWORD
    )

    def test_login(self):
        import threading, time
        from http.server import BaseHTTPRequestHandler, HTTPServer

        got = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(RealChrome.PAGE.encode())

            def do_POST(self):
                got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}/"
        logs, user = [], 'me "\\ü'
        h = vpn_login.Helper(
            {}, logs.append, read=lambda s, a: {"username": user, "password": PASSWORD, "totp": KEY}[a]
        )
        b = vpn_login.Chrome(os.path.join(tempfile.mkdtemp(), "p"))
        try:
            b.open(base + "login")
            h.connected, h.abort, h.start = lambda: bool(got), lambda: False, time.time()
            self.assertEqual(b.fill(["https://login.example.com/"], "user", "x"), "wrong-host")
            self.assertEqual(b.fill([base], "password", "x"), "changed")
            h.run(b, [base], "s")
        finally:
            b.close()
            srv.shutdown()
            srv.server_close()
        self.assertEqual(got[0][:2], [user, PASSWORD])
        self.assertRegex(got[0][2], r"^\d{6}$")
        self.assertEqual(logs, ["VPN login: user name sent", "VPN login: password sent", "VPN login: code sent"])
        self.assertIsNotNone(b.p.poll())


if __name__ == "__main__":
    unittest.main()
