import io, json, os, sqlite3, subprocess, sys, tempfile, threading, time, unittest

TMP = tempfile.mkdtemp()
os.environ["ONCALL_DB"], os.environ["ONCALL_CONFIG"] = os.path.join(TMP, "x.db"), os.path.join(TMP, "config.json")
from oncall_agent import service, slack, web
from oncall_agent.slack import READ, SEND, WHO, Retry, Slack
from oncall_agent.store import Store

service.REPORTS, service.customer_of = tempfile.mkdtemp(), lambda a: "acme"
slack.CUSTOMERS = {"acme": {}, "globex": {}}
A, B, OTHER, ME = "C0AAAAAAA1", "C0BBBBBBB2", "C0CUSTOMER3", "U0ENGINEER"
GOOD = "Cause: the node ran out of memory at 12:01 UTC, 40 of 40 failures are on x-1. Please raise the limit."


def conf(mode="on", **slack_cfg):
    with open(os.environ["ONCALL_CONFIG"], "w") as f:
        json.dump({"slack_post": mode, "slack": {"team": "T0TEAM001", "user": ME, "channels": [A, B], **slack_cfg}}, f)


def created(tiny, aid, ts="1798373319.253939", user="U1", **kw):
    return {
        "ts": ts,
        "user": user,
        "bot_id": "B1",
        "text": "",
        "attachments": [{"title": f'#{tiny}: [Acme] down on "x-1"', "title_link": f"https://opsg.in/a/i/org/{aid}"}],
        **kw,
    }


class Fake:
    """Opsgenie."""

    def __init__(self):
        self.a, self.log, self.oncall = {}, [], True

    def add(self, i, p, msg):
        self.a[i] = dict(
            id=i, tinyId=i, priority=p, message=msg, status="open", acknowledged=False, createdAt="2026-12-27T12:08:39Z"
        )

    def key(self, w):
        return "k"

    def on_call_ids(self, s):
        return ["me"] if self.oncall else []

    def alerts(self, q):
        return [dict(x) for x in self.a.values()]

    def alert(self, i):
        return dict(self.a[i])

    def ack(self, i):
        self.a[i]["acknowledged"] = True
        self.log.append(("ack", i))
        return True

    def unack(self, i, w):
        self.a[i]["acknowledged"] = False
        return True

    def received(self, u, i, t):
        return True

    def call_user(self, u, i, w):
        self.a[i]["acknowledged"] = False
        self.log.append(("call", i))
        return True

    def enter_duty(self, u, d):
        pass

    def leave_duty(self, u):
        return True


class FakeCli:
    """slackcli: channels hold alert messages, a send posts every time it is called."""

    def __init__(self):
        self.runs, self.msgs, self.sent, self.mode, self.who, self.calls = (
            0,
            {A: [], B: []},
            [],
            "ok",
            ("T0TEAM001", ME),
            [],
        )

    def __call__(self, cmd, *a, text=None):
        self.runs += 1
        self.calls.append((cmd, a))
        o = dict(zip(a[1::2], a[2::2])) if cmd == READ else dict(zip(a[::2], a[1::2]))
        if self.mode == "hang":
            time.sleep(30)
        if self.mode == "closed":
            raise Retry("slackcli read: not signed in")
        if cmd == WHO:
            return {"workspace_id": self.who[0], "user_id": self.who[1]}
        if cmd == READ:
            c, t = a[0], o.get("--thread-ts", "")
            assert c[0] in "CD"
            if t or c[0] == "D":
                return {
                    "messages": [
                        {"ts": x[3], "user": ME, "text": x[2]}
                        for x in self.sent
                        if x[:2] == (ME if c[0] == "D" else c, t)
                    ]
                }
            return {
                "messages": self.msgs[c],
                "users": [{"id": "U1", "real_name": "Opsgenie"}, {"id": "U2", "real_name": "Mallory"}],
            }
        assert cmd == SEND and "--no-unfurl" in a
        with open(o["--blocks"][1:]) as f:
            self.rich = json.load(f)
        assert os.stat(o["--blocks"][1:]).st_mode & 0o077 == 0
        c, t = o["--recipient-id"], o.get("--thread-ts", "")
        self.sent.append((c, t, text.replace("a.example", "<http://a.example|a.example>"), "1798373400.000100"))
        if self.mode == "crash":
            self.mode = "ok"
            raise Retry("lost after the send")
        r = "D0MYSELF1" if c == ME else c
        return {
            "channel_id": r,
            "ts": "1798373400.000100",
            "permalink": f"https://example.slack.com/archives/{r}/p1798373400000100"
            + (f"?thread_ts={t}&cid={r}" if t else ""),
        }


class T(unittest.TestCase):
    def setUp(self):
        conf()
        self.t = 1798373319.0
        self.s, self.o, self.p = Store(os.path.join(tempfile.mkdtemp(), "t.db")), Fake(), FakeCli()
        self.s.set("uid", "me")
        self.s.set("enabled", {"on": True})
        self.v = service.Service(self.s, self.o, launch=lambda r: None, notifier=lambda *a: None, clock=lambda: self.t)
        self.v.slack = Slack(self.s, lambda: self.t, self.p)
        self.k = self.v.slack

    def tick(self, sec=0):
        self.t += sec
        self.v.tick()
        self.v.step()

    def alert(self, i="1", p="P2", msg='[Acme] ALARM: "x-1"'):
        self.o.add(i, p, msg)
        self.tick()
        self.s.update(i, created=self.t)
        self.p.msgs[A].append(created(i, i))
        self.p.msgs[B].append(created(i, i, "1798373319.111111"))

    def finish(self, i="1", verdict="known", finding="root_cause", text=GOOD, conf_="high", kind="internal_thread"):
        self.s.x("INSERT INTO outbox(alert,ts,kind,text,finding) VALUES(?,?,?,?,?)", i, self.t, kind, text, finding)
        self.s.update(
            i, verdict=verdict, summary="s", severity="SEV2", confidence=conf_, recommendation="raise the limit"
        )
        self.v.ended(i)

    def drain(self, n=8):
        for _ in range(n):
            self.k.step()
            self.t += 1000

    def row(self):
        return self.s.one("SELECT * FROM outbox ORDER BY n DESC")

    def test_posts_once_in_both_threads(self):
        self.alert()
        self.finish()
        self.v.ended("1")
        self.k.verdict("1")
        self.drain()
        self.k.verdict("1")
        self.drain()
        self.assertEqual([x[:2] for x in self.p.sent], [(A, "1798373319.253939"), (B, "1798373319.111111")])
        r = self.row()
        self.assertEqual(r["status"], "posted")
        self.assertEqual(
            json.loads(r["links"])[0],
            f"https://example.slack.com/archives/{A}/p1798373400000100?thread_ts=1798373319.253939&cid={A}",
        )
        self.assertIn("error", self.k.request(r["n"]))

    def test_allowlist(self):
        cfg = service.config()
        th = "1798373319.253939"
        self.assertTrue(slack.allowed(cfg, A, th))
        self.assertTrue(slack.allowed(cfg, ME, ""))
        for c, t in ((OTHER, th), (A, ""), (ME, th), ("D0SOMEBODY", ""), ("U0COLLEAGUE", "")):
            self.assertFalse(slack.allowed(cfg, c, t), (c, t))
        self.alert()
        self.finish()
        n = self.row()["n"]  # even a forced destination is stopped
        self.s.x("UPDATE outbox SET dest=? WHERE n=?", json.dumps({OTHER: {"thread": th}}), n)
        self.drain()
        self.assertEqual((self.p.runs, self.row()["status"]), (0, "failed"))

    def test_missing_config_sends_nothing(self):
        for bad in ({"channels": []}, {"team": ""}, {"user": None}):
            conf(**bad)
            self.assertFalse(slack.allowed(service.config(), A, "1798373319.253939"))
        with open(os.environ["ONCALL_CONFIG"], "w") as f:
            f.write('{"slack_post": "on"}')
        self.alert()
        self.finish()
        self.v.leave("stopped")
        self.drain()
        self.assertEqual(self.p.runs, 0)

    def test_customer_message_never(self):
        self.alert()
        self.finish(kind="customer_message")
        r = self.row()
        self.assertEqual(r["status"], "waiting")
        self.assertIn("error", self.k.request(r["n"]))
        self.s.x("UPDATE outbox SET status='posting'")
        self.drain()
        self.assertEqual((self.p.runs, self.row()["status"]), (0, "failed"))

    def test_customer_message_only_after_a_yes_and_only_to_its_channel(self):
        slack.CUSTOMERS["acme"] = {"slack": {"channel": OTHER, "name": "shared-acme"}}
        self.addCleanup(slack.CUSTOMERS.__setitem__, "acme", {})
        self.p.msgs[OTHER] = []
        self.alert()
        self.finish(kind="customer_message")
        self.drain()
        self.assertEqual((self.p.sent, self.row()["status"]), ([], "waiting"))  # never by itself
        n = self.row()["n"]
        self.assertEqual(self.k.request(n), {"ok": True})
        self.drain()
        self.assertEqual([x[:2] for x in self.p.sent], [(OTHER, "")])
        self.assertEqual(self.row()["status"], "posted")
        self.assertIn("error", self.k.request(n))
        self.assertIsNone(self.s.get("slack_dm"))
        for text in (
            GOOD + " Globex has it too.",
            GOOD + " @channel",
            "The on-call agent found it, please have a look.",
        ):
            self.s.x("UPDATE outbox SET status='waiting',text=? WHERE n=?", text, n)
            self.assertIn("error", self.k.request(n), text)
        self.s.x("UPDATE outbox SET text=?,dest=? WHERE n=?", GOOD, None, n)
        for m in ("dm_only", "off"):
            conf(m)
            self.assertIn("error", self.k.request(n))
        conf()
        self.assertEqual(self.k.request(n), {"ok": True})
        slack.CUSTOMERS["acme"] = {"slack": {"channel": "bad"}}
        self.drain()
        self.assertEqual((len(self.p.sent), self.row()["status"]), (1, "failed"))

    def test_customer_message_retry_does_not_duplicate(self):
        slack.CUSTOMERS["acme"] = {"slack": {"channel": OTHER, "name": "shared-acme"}}
        self.addCleanup(slack.CUSTOMERS.__setitem__, "acme", {})
        self.p.msgs[OTHER] = []
        run = self.p.__call__

        def cli(cmd, *a, text=None):
            if cmd == READ and a[0] == OTHER:
                return {"messages": [{"ts": x[3], "user": ME, "text": x[2]} for x in self.p.sent if x[0] == OTHER]}
            return run(cmd, *a, text=text)

        self.k.run = cli
        self.p.mode = "crash"
        self.alert()
        self.finish(kind="customer_message")
        self.k.request(self.row()["n"])
        self.drain()
        self.assertEqual((len(self.p.sent), self.row()["status"]), (1, "posted"))

    def test_noise_and_guesses_not_posted(self):
        for i, kw in enumerate(
            ({"verdict": "noise"}, {"finding": None}, {"verdict": "recovered", "finding": ""}, {"conf_": "low"})
        ):
            self.alert(str(i), msg=f"[Acme] {'abcd'[i]}")
            self.finish(str(i), **kw)
        self.drain()
        self.assertEqual(self.p.sent, [])
        self.assertEqual({x["status"] for x in self.s.q("SELECT status FROM outbox")}, {"waiting"})

    def test_burst_posts_once(self):
        for i in "123":
            self.alert(i, "P3", f'[Acme] ALARM: "node-{i}"')
        self.assertEqual(self.s.one("SELECT COUNT(*) n FROM alerts WHERE lead='1'")["n"], 2)
        self.finish("1")
        self.drain()
        self.assertEqual(len(self.p.sent), 2)
        self.assertIn("*Same cause:* #2, #3", self.p.sent[0][2])

    def test_retry_does_not_duplicate(self):
        self.alert()
        self.finish()
        self.p.mode = "crash"
        self.drain()
        self.assertEqual((len(self.p.sent), self.row()["status"], self.row()["attempts"]), (2, "posted", 2))

    def test_crash_of_the_service_waits_for_the_old_poster(self):
        self.alert()
        self.finish()

        def die(*a):
            raise SystemExit

        self.k.run = die
        with self.assertRaises(SystemExit):
            self.k.step()
        again = Slack(self.s, lambda: self.t, self.p)
        self.t += 100
        self.assertFalse(again.step())
        self.t += 30
        self.assertTrue(again.step())

    def test_failed_after_retries_and_visible(self):
        self.alert()
        self.finish()
        self.p.mode = "closed"
        self.drain(12)
        r = self.row()
        self.assertEqual((r["status"], r["attempts"], self.p.runs), ("failed", 4, 4))
        self.assertTrue(r["detail"])
        web.SVC = self.v
        self.assertEqual([x["status"] for x in web.state()["outbox"]], ["failed"])
        self.p.mode = "ok"
        self.assertEqual(web.act("/api/slack", {"n": r["n"]}), {"ok": True})
        self.drain()
        self.assertEqual(self.row()["status"], "posted")

    def test_no_confident_match_no_post(self):
        self.alert()
        self.finish()
        self.p.msgs = {A: [created("1", "another-id")], B: [created("1", "1", user="U2")]}
        self.drain()
        self.assertEqual((self.p.sent, self.row()["status"]), ([], "failed"))
        self.assertIn("no message of this alert", self.row()["detail"])

    def test_find_thread(self):
        f = lambda *m: slack.find_thread(
            {"messages": list(m), "users": [{"id": "U1", "real_name": "Opsgenie"}]}, "12", "id-1"
        )
        ok = created("12", "id-1")
        self.assertEqual(f(ok, created("13", "id-2")), "1798373319.253939")
        for bad in (
            (ok, ok),
            (created("123", "id-1"),),
            (created("12", "id-12"),),
            (created("12", "id-1", user="U2"),),
            (created("12", "id-1", bot_id=None),),
            (
                {
                    **ok,
                    "attachments": [
                        {"title": "API acknowledged alert #12", "title_link": ok["attachments"][0]["title_link"]}
                    ],
                },
            ),
            (),
        ):
            self.assertIsNone(f(*bad))

    def test_other_identity_sends_nothing(self):
        self.alert()
        self.finish()
        self.p.who = ("T0TEAM001", "U0COLLEAGUE")
        self.drain()
        self.assertEqual((self.p.sent, self.row()["status"]), ([], "failed"))

    def test_dismissed_while_running_stays_dismissed(self):
        self.alert()
        self.finish()
        n = self.row()["n"]

        def run(*a, **k):
            self.s.x("UPDATE outbox SET status='dismissed' WHERE n=?", n)
            raise Retry("x")

        self.k.run = run
        self.k.step()
        self.assertEqual(self.row()["status"], "dismissed")
        self.k.run = self.p
        self.drain()
        self.assertEqual(self.p.sent, [])

    def test_mrkdwn(self):
        self.assertEqual(
            slack.mrkdwn("**Acme #1 (P3): ok.**\n\n- **Cause:** `a**b**` & [PR #2](https://x.y/z?a=1&b=2) <3"),
            "*Acme #1 (P3): ok.*\n\n- *Cause:* `a**b**` &amp; <https://x.y/z?a=1&amp;b=2|PR #2> &lt;3",
        )
        self.assertEqual(
            slack.digest("see a.example now & x"), slack.digest("see <http://a.example|a.example> now &amp; x")
        )
        self.assertNotEqual(slack.digest("a"), slack.digest("b"))

    def test_real_command(self):
        d = tempfile.mkdtemp()
        cli = os.path.join(d, "cli")
        old, slack.need = slack.need, lambda name: cli

        def fake(body):
            with open(cli, "w") as f:
                f.write("#!/bin/sh\n" + body)
            os.chmod(cli, 0o755)

        try:
            fake('t=$(cat); printf \'{"args":"%s","text":"%s"}\' "$*" "$t"')
            r = slack.slackcli(SEND, "--recipient-id", ME, text="hi")
            self.assertEqual(r, {"args": f"messages send --recipient-id {ME} --json", "text": "hi"})
            fake('echo \'{"error":{"code":"auth","message":"Session expired"}}\' >&2; exit 1')
            self.assertRaisesRegex(Retry, "Session expired", slack.slackcli, WHO)
            self.assertRaises(slack.Refused, slack.slackcli, ("messages", "delete"))
            cli = d + "/none"
            self.assertRaisesRegex(Retry, "not installed", slack.slackcli, WHO)
        finally:
            slack.need = old

    def test_off_and_dm_only(self):
        conf("off")
        self.alert()
        self.finish()
        self.assertIn("error", self.k.request(self.row()["n"]))
        self.v.leave("stopped")
        self.drain()
        self.assertEqual(self.p.runs, 0)
        conf("dm_only")
        self.assertIn("error", self.k.request(self.row()["n"]))
        self.v.leave("stopped")
        self.drain()
        self.assertEqual([x[0] for x in self.p.sent], [ME])

    def test_switched_off_while_queued(self):
        self.alert()
        self.finish()
        conf("off")
        self.drain()
        self.assertEqual((self.p.sent, self.row()["status"]), ([], "failed"))

    def test_lists_are_real_lists(self):
        b = slack.blocks(
            "## Acme #1\nIt is `down` & <b>, see https://a.b/c.\n\n- **Cause:** a `x-1` [PR](https://x.y/z)\n  - deep\n- next\n  goes on\n\n1. one\n2. two\n\nThe end"
        )
        self.assertEqual([x["type"] for x in b], ["rich_text"])
        es = b[0]["elements"]
        t = lambda x, **k: {"type": "text", "text": x, **({"style": k} if k else {})}
        self.assertEqual(
            [(x["type"][10:], x.get("style"), x.get("indent"), len(x["elements"])) for x in es],
            [
                ("section", None, None, 6),
                ("list", "bullet", 0, 1),
                ("list", "bullet", 1, 1),
                ("list", "bullet", 0, 1),
                ("list", "ordered", 0, 2),
                ("section", None, None, 1),
            ],
        )
        self.assertEqual(
            es[1]["elements"][0]["elements"],
            [
                t("Cause:", bold=True),
                t(" a "),
                t("x-1", code=True),
                t(" "),
                {"type": "link", "url": "https://x.y/z", "text": "PR"},
            ],
        )
        self.assertEqual(es[0]["elements"][0], t("Acme #1", bold=True))
        self.assertEqual(es[0]["elements"][4]["url"], "https://a.b/c")
        self.assertEqual(es[3]["elements"][0]["elements"], [t("next"), t("\n"), t("goes on")])
        self.assertEqual(es[5]["elements"], [t("\nThe end")])
        for x in ("- a\n- **b** [c](https://d.e)\n\ntext https://f.g/h", "3. a\n4) b", "• old draft"):
            self.assertEqual(slack.digest(slack.plain(slack.blocks(x))), slack.digest(slack.mrkdwn(slack.tidy(x))), x)
        self.assertEqual(slack.blocks("3. a")[0]["elements"][0]["offset"], 2)
        self.assertNotIn("\u2022", json.dumps(slack.blocks("• old draft"), ensure_ascii=False))

    def test_a_sent_reply_and_the_summary_have_lists(self):
        self.alert()
        self.finish("1", "real", text="**Found it.**\n\n- first thing\n- second thing")
        self.drain()
        self.assertEqual([x["type"] for x in self.p.rich[0]["elements"]], ["rich_text_section", "rich_text_list"])
        self.o.oncall = False
        self.tick(60)
        self.drain()
        self.assertEqual(self.p.sent[-1][0], ME)
        self.assertIn("rich_text_list", json.dumps(self.p.rich))
        self.assertNotIn("\u2022", json.dumps(self.p.rich, ensure_ascii=False) + self.p.sent[-1][2])

    def test_text_rules(self):
        c = lambda t: slack.check_text(t, "acme")
        for t in (
            "We could not access the cluster, VPN not connected",
            "Found by the on-call agent, all fine",
            "Same fault as Globex last week, fine",
            "<!channel> please look at this",
            "@here please look at this",
            "The SSO token has expired for the check",
            "short",
        ):
            self.assertTrue(c(t), t)
        for t in (GOOD, "Acme site-to-site VPN tunnel 2 has been down since 12:01 UTC. Please check the peer."):
            self.assertIsNone(c(t), t)
        self.assertEqual(slack.tidy("a \u2014 b 1\u20132"), "a, b 1-2")
        self.assertEqual(slack.tidy("1. a \u26a0\ufe0f\n2) b"), "1. a \n2) b")
        self.assertEqual(slack.digest("see https://a.b/c"), slack.digest("see a.b/c"))
        self.alert()
        self.finish(text="Same fault as Globex last week, please check")
        self.drain()
        self.assertEqual((self.p.runs, self.row()["status"]), (0, "failed"))

    def test_summary(self):
        self.alert("1")
        self.finish("1", "real")
        self.alert("2", msg="[Acme] other")
        self.finish("2", "noise", kind="customer_message")
        self.o.oncall = False
        self.t += 60
        self.tick()
        o = self.s.one("SELECT * FROM outbox WHERE kind='shift_summary'")
        x = o["text"]
        for w in (
            "Alerts: 2 (",
            "1 real",
            "1 noise",
            "Paged: 1",
            "SEV2 s",
            "Open or needs follow-up",
            "raise the limit",
            "1 customer message",
        ):
            self.assertIn(w, x)
        self.assertNotRegex(x, "[\u2013\u2014]")
        self.v.leave("stopped")
        self.drain()
        self.assertEqual(sum(c == ME for c, *_ in self.p.sent), 1)

    def test_no_summary_when_quiet_or_crashed(self):
        self.tick()
        self.v.leave("shift ended")
        self.assertIsNone(self.row())
        self.s.set("on_duty", False)
        self.alert()
        self.v.leave("stopped responding")
        self.assertIsNone(self.row())

    def test_hanging_poster_does_not_block(self):
        self.alert()
        self.finish()
        self.p.mode = "hang"
        threading.Thread(target=self.k.loop, daemon=True).start()
        time.sleep(0.3)
        self.assertEqual(self.p.runs, 1)
        a = time.time()
        self.alert("2", "P1", "[Acme] second")
        self.finish("2", "real")
        self.assertLess(time.time() - a, 15)
        self.assertIn(("ack", "2"), self.o.log)
        self.assertIn(("call", "2"), self.o.log)

    def test_queue_error_does_not_reach_the_service(self):
        self.alert()
        self.k.s = type(
            "Bad",
            (),
            {"one": lambda *a: 1 / 0, "q": lambda *a: 1 / 0, "get": lambda *a: 1 / 0, "event": lambda *a: None},
        )()
        self.k.shift_end()
        self.finish()
        self.assertEqual(self.s.one("SELECT state FROM alerts")["state"], "done")

    def test_old_database_is_upgraded(self):
        p = os.path.join(tempfile.mkdtemp(), "old.db")
        c = sqlite3.connect(p)
        c.execute(
            "CREATE TABLE outbox(n INTEGER PRIMARY KEY AUTOINCREMENT, alert TEXT, ts REAL, kind TEXT, text TEXT, status TEXT DEFAULT 'waiting')"
        )
        c.execute("INSERT INTO outbox(text) VALUES('x')")
        c.commit()
        c.close()
        Store(p)
        self.assertEqual(
            Store(p).one("SELECT text,status,attempts FROM outbox"), {"text": "x", "status": "waiting", "attempts": 0}
        )


if __name__ == "__main__":
    unittest.main()
