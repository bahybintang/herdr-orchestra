import json, os, tempfile, unittest
from unittest import mock
from oncall_agent import customers, secret, settings, store
from oncall_agent.ops import OpsError

ACME = {"aws": ["acme-"], "title": [r"\[Acme"], "vpn": ["Acme - Prod"], "own": 1}


class Ops:
    def __init__(self):
        self._keys = {"a": "b"}

    def on_call_ids(self, n):
        if n != "SRE Schedule" and n != "Other":
            raise OpsError("no such schedule")


class Svc:
    def __init__(self):
        self.s, self.o, self.cfg = store.Store(os.path.join(tempfile.mkdtemp(), "t.db")), Ops(), store.config()


class T(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.c, self.cu = os.path.join(d, "config.json"), os.path.join(d, "customers.json")
        old = (
            os.environ.get("ONCALL_CONFIG"),
            customers.PATH,
            settings.ROOT,
            dict(customers.CUSTOMERS),
            dict(customers.VPN_GROUPS),
            secret.read,
        )

        def back():
            os.environ.pop("ONCALL_CONFIG") if old[0] is None else os.environ.update(ONCALL_CONFIG=old[0])
            customers.PATH, settings.ROOT, secret.read = old[1], old[2], old[5]
            settings.swap(customers.CUSTOMERS, old[3])
            settings.swap(customers.VPN_GROUPS, old[4])

        self.addCleanup(back)
        os.environ["ONCALL_CONFIG"], customers.PATH, settings.ROOT = self.c, self.cu, d
        self.put(self.c, {"team_id": "x", "slack_post": "off"})
        self.put(self.cu, {"acme": ACME})
        self.v = Svc()
        self.d = d

    def put(self, p, d):
        with open(p, "w") as f:
            json.dump(d, f)

    def get(self, p):
        with open(p) as f:
            return json.load(f)

    def save(self, group, values=None, **k):
        return settings.save(self.v, {"group": group, "values": values or {}, "rev": settings.rev(), **k})

    def bad(self, *a, **k):
        before = self.get(self.c), self.get(self.cu)
        try:
            r = self.save(*a, **k)
        except (ValueError, OSError, OpsError) as e:
            r = {"error": str(e)}
        self.assertIn("error", r)
        self.assertEqual((self.get(self.c), self.get(self.cu)), before)
        return r["error"]

    def test_every_key_has_a_field(self):
        keys = {x["key"].split(".")[0] for g in settings.GROUPS for x in g["fields"]}
        self.assertEqual(set(store.DEFAULTS) - keys, set())

    def test_saving_what_is_shown_changes_nothing(self):
        for g in settings.page()["groups"]:
            if g["id"] in ("slack", "guidance"):
                continue
            a = {k: v for k, v in store.config().items()}, self.get(self.cu)
            self.assertTrue(self.save(g["id"], {f["key"]: f["value"] for f in g["fields"]}).get("ok"), g["id"]) if g[
                "id"
            ] != "computer" else None
            self.assertEqual((store.config(), self.get(self.cu)), a)

    def test_used_at_once_and_backed_up(self):
        cfg = self.v.cfg
        self.save("work", {"deadline_minutes.P1": "7", "model.P3": "haiku"})
        self.assertEqual((cfg["deadline_minutes"], cfg["model"]["P3"]), ({"P1": 7, "P2": 15, "P3": 20}, "haiku"))
        self.assertEqual(self.get(self.c)["team_id"], "x")
        self.save("vpn", {"vpn_auto_login": "true"})
        self.assertIs(cfg["vpn_auto_login"], True)
        self.save("vpn", {"vpn_auto_login": "false"})
        self.assertIs(self.get(self.c)["vpn_auto_login"], False)
        self.assertEqual(len(os.listdir(os.path.join(self.d, "backup", "settings"))), 3)
        self.assertEqual(os.stat(self.c).st_mode & 0o777, 0o600)

    def test_settings_of_missing_programs_are_left_out(self):
        ids = lambda p: {g["id"] for g in p["groups"]}
        every = settings.page()
        some = settings.page(without=["vpn", "aws", "slack", "investigator"])
        self.assertEqual(ids(every) - ids(some), {"vpn", "aws", "slack"})
        self.assertNotIn("investigator", [f["key"] for g in some["groups"] for f in g["fields"]])
        gone = {f["key"] for f in every["blank"]} - {f["key"] for f in some["blank"]}
        self.assertTrue(gone)
        self.assertTrue(all(k.startswith(("vpn", "slack")) for k in gone), gone)
        self.assertIn("aws", [f["key"] for f in some["blank"]])
        with mock.patch.object(settings, "find", lambda n: None):
            self.assertEqual(settings.absent(), ["vpn", "aws", "slack", "investigator"])

    def test_numbers_carry_their_limits_and_unit(self):
        f = {x["key"]: x for g in settings.page()["groups"] for x in g["fields"]}
        self.assertEqual([f["hard_limit_minutes"].get(k) for k in ("low", "high", "unit")], [2, 1440, "min"])
        self.assertEqual(
            (
                f["budget_usd"]["unit"],
                f["poll_seconds"]["unit"],
                f["poll_seconds"]["step"],
                "unit" in f["max_parallel"],
            ),
            ("$", "sec", 5, False),
        )
        self.assertEqual(
            {k: (x["low"], x["high"]) for k, x in f.items() if x["kind"] == "number"},
            {
                **{f"deadline_minutes.{p}": (1, 120) for p in settings.P},
                "hard_limit_minutes": (2, 1440),
                "max_parallel": (1, 99),
                "budget_usd": (0.1, 1000),
                "poll_seconds": (10, 60),
                "delay_minutes": (1, 15),
                "port": (1024, 65535),
            },
        )

    def test_typed_numbers(self):
        for text, want in (("2,5", 2.5), ("2.50", 2.5), (" 12 ", 12), ("0.1", 0.1)):
            self.assertTrue(self.save("work", {"budget_usd": text})["ok"])
            self.assertEqual(self.v.cfg["budget_usd"], want)
        self.assertTrue(self.save("work", {"hard_limit_minutes": "47"})["ok"])
        self.assertTrue(self.save("duty", {"poll_seconds": "23"})["ok"])
        self.assertEqual((self.v.cfg["hard_limit_minutes"], self.v.cfg["poll_seconds"]), (47, 23))
        for g, v in (
            ("work", {"budget_usd": "0"}),
            ("work", {"budget_usd": "1.234"}),
            ("work", {"budget_usd": "1,000.5"}),
            ("work", {"max_parallel": "2.5"}),
            ("work", {"max_parallel": "100"}),
            ("work", {"deadline_minutes.P1": "0"}),
            ("work", {"deadline_minutes.P3": "121"}),
            ("duty", {"poll_seconds": "9"}),
            ("duty", {"poll_seconds": "61"}),
            ("duty", {"delay_minutes": "16"}),
            ("duty", {"delay_minutes": ""}),
            ("duty", {"poll_seconds": "٣٠"}),
        ):
            self.assertIn("number from", self.bad(g, v))

    def test_model_and_effort(self):
        self.put(self.c, {"model": {"P1": "opus", "P2": "claude-haiku-4-5", "P3": "claude-opus-4-6"}})
        w = {f["key"]: f for f in settings.page()["groups"][0]["fields"]}
        keys = lambda k: [o[0] for o in w[k]["options"]]
        self.assertEqual(
            (
                w["model.P1"]["value"],
                dict(w["model.P1"]["options"])["opus"],
                dict(w["model.P1"]["options"])["claude-opus-5-6"],
            ),
            ("opus", "Newest Opus (now 5.6)", "Opus 5.6"),
        )
        self.assertEqual(
            (w["effort.P1"]["value"], w["effort.P1"]["beside"], w["effort.P1"]["options"][0]),
            ("auto", "model.P1", ["auto", "Standard (medium)"]),
        )
        self.assertEqual(
            [keys(f"effort.{p}") for p in settings.P],
            [["auto", "low", "medium", "high", "xhigh", "max"], ["auto"], ["auto", "low", "medium", "high", "max"]],
        )
        self.assertIn("claude-haiku-4-5", keys("model.P2"))
        self.assertTrue(self.save("work", {"effort.P1": "max", "model.P1": "claude-fable-5-2"})["ok"])
        self.assertEqual(
            (self.v.cfg["effort"], self.v.cfg["model"]["P1"], self.v.cfg["model"]["P2"]),
            ({"P1": "max", "P2": "auto", "P3": "auto"}, "claude-fable-5-2", "claude-haiku-4-5"),
        )
        for v, why in (
            ({"effort.P2": "low"}, "does not have"),
            ({"effort.P3": "xhigh"}, "does not have the level Extra high"),
            ({"model.P1": "claude-haiku-4-5"}, "does not have"),
            ({"effort.P1": "huge"}, "choose one"),
            ({"effort.P1": ""}, "choose one"),
        ):
            self.assertIn(why, self.bad("work", v))
        self.assertTrue(self.save("work", {"effort.P1": "auto"})["ok"])

    def test_the_start_of_claude(self):
        s = settings.claude_models.start
        d = store.DEFAULTS
        self.assertEqual(
            [s(d, p) for p in settings.P], [["--model", "opus"], ["--model", "opus"], ["--model", "sonnet"]]
        )  # as before the setting existed
        self.assertEqual(s({"model": d["model"]}, "P1"), ["--model", "opus"])
        self.assertEqual(s({**d, "effort": {"P1": "low"}}, "P1"), ["--model", "opus", "--effort", "low"])
        self.assertEqual(s({**d, "effort": {"P1": "low"}}, "P2"), ["--model", "opus"])

    def test_refusals(self):
        for g, v in (
            ("work", {"max_parallel": "0"}),
            ("work", {"max_parallel": "x"}),
            ("work", {"hard_limit_minutes": "20"}),
            ("duty", {"schedule": "Nope"}),
            ("duty", {"schedule": ""}),
            ("duty", {"team": 'a" OR b'}),
            ("slack", {"slack_post": "on"}),
            ("slack", {"slack.channels": "C1234567\nC1234568\nC1234569\nC1234560"}),
            ("vpn", {"vpn_auto_login": "maybe"}),
            ("nope", {}),
        ):
            self.bad(g, v)

        def none(*a):
            raise secret.SecretError("not readable")

        secret.read = none
        self.assertIn("not readable", self.bad("computer", {"opsgenie_keychain": "other"}))
        self.assertIn("in the meantime", self.bad("work", rev="old"))

    def test_port_waits_for_a_restart(self):
        p = self.v.cfg["port"]
        self.assertTrue(self.save("computer", {"port": "9001"})["restart"])
        self.assertEqual((self.v.cfg["port"], store.config()["port"]), (p, 9001))

    def test_customer(self):
        held = customers.CUSTOMERS
        self.assertTrue(
            self.save(
                "customer:globex",
                {
                    "title": r"\[Globex",
                    "vpn": "Globex - Prod",
                    "vpn_login_hosts": "Globex - Prod = sso.example.com/start",
                    "instana.url": "https://g.example.com",
                    "instana.keychain": "g",
                },
                add=True,
            )["ok"]
        )
        self.assertEqual(
            (held["globex"]["vpn_login_hosts"], customers.VPN_GROUPS["Globex - Prod"]),
            ({"Globex - Prod": ["sso.example.com/start"]}, "globex"),
        )
        self.save("customer:acme", {"jira": "Acme"})
        self.assertEqual(self.get(self.cu)["acme"]["own"], 1)
        for v in (
            {"title": "["},
            {"title": ".*"},
            {"title": ""},
            {"kube": "../x"},
            {"vpn": "Globex - Prod"},
            {"slack.channel": "C1234567"},
            {"vpn_probe": "Other = a:1"},
            {"vpn_login_hosts": "Acme - Prod = localhost"},
        ):
            self.bad("customer:acme", v)
        self.bad("customer:acme", {"title": "x"}, add=True)
        self.bad("customer:Bad Name", {"title": "x"}, add=True)
        self.save("customer:globex", remove=True)
        self.assertNotIn("globex", held)
        self.assertNotIn("Globex - Prod", customers.VPN_GROUPS)


if __name__ == "__main__":
    unittest.main()
