"""The dashboard with invented alerts, for design work and screenshots: python3 -m oncall_agent demo calm|busy|alarm|mine|off [port] [small]

It uses a database of its own in a temporary folder. Every action is faked, so no click reaches Opsgenie, PagerDuty, Slack, the VPN or the team knowledge.
small: a computer with PagerDuty and nothing else, so no crew, VPN, AWS login, phone access or screen."""

import os, random, sys, tempfile, threading, time

SMALL = "small" in sys.argv[3:]
MODE, PORT = (sys.argv[1:] or ["busy"])[0], int((sys.argv[2:] or ["8801"])[0])
if MODE not in ("calm", "busy", "alarm", "mine", "off"):
    sys.exit(__doc__)
TMP = tempfile.mkdtemp(prefix="oncall-demo-")
os.environ.update(
    ONCALL_HOME=TMP,
    ONCALL_DB=os.path.join(TMP, "demo.db"),
    ONCALL_CONFIG=os.path.join(TMP, "none.json"),
    ONCALL_CUSTOMERS=os.path.join(TMP, "customers.json"),
)
with open(os.environ["ONCALL_CONFIG"], "w") as h:
    h.write('{"pagerduty_on": true, "opsgenie_on": %s}' % str(not SMALL).lower())
from . import repeats, web
from .store import Store

NOW, R = time.time(), random.Random(7)
s = Store()
KEYS = (
    "id",
    "tiny",
    "priority",
    "customer",
    "title",
    "resource",
    "created",
    "seen",
    "acked",
    "started",
    "state",
    "verdict",
    "severity",
    "confidence",
    "summary",
    "cause",
    "impact",
    "recommendation",
    "evidence",
    "finished",
    "paged",
    "page_reason",
    "answered",
    "lead",
    "cost",
    "feedback",
    "settled",
    "shape",
    "held",
    "held_by",
    "handover",
    "released",
)


def alert(n, ago, pri, cust, title, res, verdict=None, state="done", **kw):
    t = NOW - ago * 60
    r = dict(
        id=f"demo-{n}",
        tiny=str(n),
        shape=title.lower(),
        priority=pri,
        customer=cust,
        title=title,
        resource=res,
        created=t,
        seen=t + 6,
        acked=t + 9,
        started=t + 11,
        state=state,
        verdict=verdict,
        confidence="high" if verdict else None,
        finished=t + R.randint(70, 400) if state == "done" else None,
        cost=round(R.uniform(0.2, 1.6), 2) if state == "done" else None,
    )
    r.update(kw)
    s.x(f"INSERT INTO alerts({','.join(KEYS)}) VALUES({','.join('?' * len(KEYS))})", *(r.get(k) for k in KEYS))
    return r["id"]


def also(aid, n, waits=None):
    """The same alert in PagerDuty."""
    a = s.one("SELECT tiny,created FROM alerts WHERE id=?", aid)
    s.x(
        "INSERT INTO refs(id,alert,source,tiny,link,created) VALUES(?,?,'opsgenie',?,?,?)",
        aid,
        aid,
        a["tiny"],
        f"https://example.com/opsgenie/{a['tiny']}",
        a["created"],
    )
    s.x(
        "INSERT INTO refs(id,alert,source,tiny,link,created,todo) VALUES(?,?,'pagerduty',?,?,?,?)",
        f"pd-DEMO{n}",
        aid,
        f"PD{n}",
        f"https://example.com/pagerduty/{n}",
        a["created"] + 20,
        waits,
    )


def only_pd(aid, n):
    """An alert that only PagerDuty has."""
    s.x("UPDATE alerts SET tiny=? WHERE id=?", f"PD{n}", aid)
    s.x(
        "INSERT INTO refs(id,alert,source,tiny,link) VALUES(?,?,'pagerduty',?,?)",
        aid,
        aid,
        f"PD{n}",
        f"https://example.com/pagerduty/{n}",
    )


def log(aid, start, *rows):
    for i, (kind, text) in enumerate(rows):
        s.x("INSERT INTO events(alert,ts,kind,text) VALUES(?,?,?,?)", aid, NOW - start * 60 + i * 7, kind, text)


def draft(aid, kind, text, status="waiting", detail="", changes=0):
    s.x(
        "INSERT INTO outbox(alert,ts,kind,text,status,detail,changes) VALUES(?,?,?,?,?,?,?)",
        aid,
        NOW - 60,
        kind,
        text,
        status,
        detail,
        changes,
    )


LONG = '[Globex-Prod] CloudWatch: ALARM: "globex-prod-lambda-photo-service-thumbnails--ResizeUploadedPictureFunction-Ab12cDe-duration-above-usual" in EU (Frankfurt)'
if MODE != "off":
    past = [
        (
            190,
            "P3",
            "acme",
            '[Acme-Prod] CloudWatch: ALARM: "website-search-requests-high" in EU (Frankfurt)',
            "website-search",
            "noise",
            "One search robot (203.0.113.16) read the whole catalogue in 25 minutes. Every page answered in time.",
        ),
        (
            190.2,
            "P3",
            "acme",
            "[Acme-Prod] Search cache hit rate below 60%",
            "website-search",
            "known",
            "Same robot as the alert before it.",
        ),
        (
            190.4,
            "P3",
            "acme",
            "[Acme-Prod] Search CPU above 70%",
            "search",
            "known",
            "Same robot as the alert before it.",
        ),
        (
            260,
            "P3",
            "globex",
            LONG,
            "ResizeUploadedPictureFunction",
            "known",
            "Known noisy alarm: a few very large pictures take longer to resize. All of them were finished.",
        ),
        (
            420,
            "P2",
            "initech",
            "[Initech-Prod] Kubernetes: node ip-10-20-7-141 NotReady",
            "ip-10-20-7-141",
            "recovered",
            "The node ran out of memory and was replaced. All pods run on healthy nodes since 04:19 UTC.",
        ),
        (
            610,
            "P1",
            "acme",
            "[Acme-Prod] VPN tunnel to the warehouse is down",
            "vpn-0123456789abcdef0",
            "real",
            "Both tunnels are down. New orders do not reach the warehouse.",
        ),
        (
            615,
            "P2",
            "acme",
            "[Acme-Prod] Transit gateway packet drops above 500 per minute",
            "tgw-0123456789abcdef0",
            "known",
            "Same cause as the tunnel alert.",
        ),
        (
            900,
            "P3",
            "umbrella",
            "[Umbrella-Prod] Certificate of umbrella.example expires in 45 days",
            "umbrella.example",
            "noise",
            "AWS renews this certificate by itself.",
        ),
        (
            1100,
            "P2",
            "globex",
            "[Globex-Prod] API latency p95 above 2 s for 10 minutes",
            "checkout-api",
            "unsure",
            "Latency came back to normal, but the cause is not confirmed.",
        ),
        (
            1300,
            "P3",
            "initech",
            "[Initech-Stage] Disk usage above 85% on ci-runner-3",
            "ci-runner-3",
            "noise",
            "Staging build runner. The nightly cleanup frees the space.",
        ),
    ]
    for i, (ago, p, c, t, res, v, su) in enumerate(past):
        kw = (
            dict(
                paged=NOW - ago * 60 + 95,
                page_reason=su,
                answered=NOW - ago * 60 + 160,
                settled=NOW - ago * 60 + 1100,
                severity="SEV1",
                impact="Orders waited from 06:10 to 06:32 UTC. None was lost.",
            )
            if v == "real"
            else dict(paged=NOW - ago * 60 + 160, answered=NOW - ago * 60 + 200, settled=NOW - ago * 60 + 900)
            if v == "unsure"
            else {}
        )
        a = alert(
            4100 - i,
            ago,
            p,
            c,
            t,
            res,
            v,
            summary=su,
            cause=su,
            recommendation="No action now."
            if v != "real"
            else "Ask the network team of the warehouse to check the firewall at 192.0.2.10.",
            evidence="- CloudWatch, 08:30 to 11:00 UTC: usually about 200 per 5 minutes, peak 1,500.\n- Access log: 6,000 requests from one address, all answered with 200.\nnot verified: who runs the robot.",
            **kw,
        )
        log(
            a,
            ago,
            ("step", "acknowledged"),
            ("tool", "history {\"text\": \"" + res + "\", \"days\": 60}"),
            ("result", "3 earlier alerts\n#3988 noise\n#3921 noise"),
            ("tool", "run_readonly aws cloudwatch get-metric-data --region eu-west-1"),
            ("note", "The peak started at 10:05 UTC and has one source."),
            ("verdict", v + ": " + su),
            ("step", "investigation finished"),
        )
    for i in range(60):
        ago = 1500 + i * 190
        alert(
            3900 - i,
            ago,
            R.choice(("P2", "P3", "P3")),
            R.choice(("acme", "globex", "initech", "umbrella")),
            R.choice(
                (
                    "[Prod] CPU above 90% on worker-12",
                    "[Prod] Queue depth above 10,000 on orders-dlq",
                    "[Prod] Synthetic check failed: login page",
                    "[Prod] Pod restarts above 5 in 10 minutes: search-indexer",
                )
            ),
            "r",
            R.choice(("noise", "known", "known", "recovered", "real", "unsure")),
            summary="Checked against live state. No customer impact was found.",
        )
    s.x(
        "INSERT INTO repeats(k,answer,at,until,priority) VALUES(?,'mute',?,?,'P3')",
        repeats.key(s.one("SELECT * FROM alerts WHERE id='demo-4091'")),
        NOW - 7200,
        NOW + 79200,
    )
    draft(
        "demo-4100",
        "knowledge",
        "platform/search-robots: #4100 (2026-12-27 10:12Z). New robot 203.0.113.16 on the website search, 10:05-10:30Z: 6,000 requests, peak 1,500 per 5 minutes where about 200 are usual. No errors, no slow pages.",
    )
    draft(
        "demo-4095",
        "knowledge",
        "issues/vpn-tunnel-redundancy: both tunnels were down on 2026-12-27 from 06:10 to 06:32 UTC (#4095). The second tunnel was switched off for a test in autumn, so there was no backup.",
    )
if MODE != "off":
    for n, ago in ((4101, 95), (4102, 60), (4103, 22)):
        alert(
            n,
            ago,
            "P3",
            "umbrella",
            "[Umbrella-Prod] Nightly export job finished with exit code 2",
            "export-job",
            "known",
            summary="Known bug: the export counts an empty file as a failure. All files were delivered.",
            cause="The job treats an empty partition as an error.",
            recommendation="Fix the exit code in the export job.",
            evidence="- Job log, 11:05 UTC: 0 of 214 files missing.",
        )
if MODE == "off":  # the evening after a shift
    alert(
        4120,
        700,
        "P1",
        "acme",
        "[Acme-Prod] VPN tunnel to the warehouse is down",
        "vpn",
        "real",
        summary="Both tunnels are down.",
        recommendation="Ask the network team to check the firewall.",
        paged=NOW - 41000,
        answered=NOW - 40900,
        page_reason="Both tunnels are down.",
        handover=NOW - 3600,
    )
    alert(
        4121,
        65,
        "P2",
        "globex",
        "[Globex-Prod] Checkout error rate above 5%",
        "checkout-api",
        state="released",
        released=NOW - 3600,
        handover=NOW - 3600,
    )
    for a, k, t in (
        (
            "demo-4120",
            "customer_message",
            "Hello team, the connection to your warehouse was down from 06:10 to 06:32 UTC.",
        ),
        ("demo-4120", "jira", "Second VPN tunnel is switched off\nThere was no backup."),
        (
            None,
            "handover",
            "On-call handover, 29 Dec 07:00 to 29 Dec 15:00 UTC\n14 alerts, 1 paged.\n\nStill open\n- #4120 P1 acme: [Acme-Prod] VPN tunnel to the warehouse is down\n  Ask the network team to check the firewall.\n- #4121 P2 globex: [Globex-Prod] Checkout error rate above 5%\n  not investigated to the end",
        ),
    ):
        s.x("INSERT INTO outbox(alert,ts,kind,text,handover) VALUES(?,?,?,?,?)", a, NOW - 3600, k, t, NOW - 3600)
if MODE in ("busy", "alarm", "mine"):
    a = alert(
        4110,
        3.4,
        "P2",
        "globex",
        "[Globex-Prod] Checkout error rate above 5% for 5 minutes",
        "checkout-api",
        state="investigating",
    )
    log(
        a,
        3.2,
        ("step", "acknowledged"),
        ("tool", "history {\"text\": \"checkout\", \"days\": 90}"),
        ("result", "no earlier alerts"),
        ("tool", "kb_search {\"query\": \"checkout-api 5xx\"}"),
        ("result", "issues/checkout-db-pool: connection pool exhaustion after deploys"),
        ("note", "Errors started at 13:02 UTC, two minutes after release 2026.12.27-3."),
        ("tool", "run_readonly kubectl logs deploy/checkout-api -n shop --since 15m"),
        ("result", "ERROR pool timeout: 40 of 40 connections in use\n" * 30),
        ("note", "40 of 40 database connections are in use. It fits the known pool problem."),
    )
    also(a, 812)
    only_pd("demo-4113", 815)
    s.update(a, tab='{"address": "demo", "run": "demo", "pid": 0}')  # as if it ran in Herdr
    b = alert(
        4111,
        1.1,
        "P3",
        "initech",
        "[Initech-Prod] Queue depth above 10,000 on invoices",
        "invoices",
        state="investigating",
    )
    log(b, 1, ("step", "acknowledged"), ("tool", "active {}"))
    alert(
        4112,
        0.9,
        "P3",
        "initech",
        "[Initech-Prod] Consumer lag above 5 minutes on invoices",
        "invoices",
        state="investigating",
        lead=b,
    )
    alert(
        4113,
        0.3,
        "P3",
        "umbrella",
        "[Umbrella-Prod] Synthetic check failed: login page",
        "login",
        state="queued",
        started=None,
    )
    draft(
        "demo-4096",
        "command",
        "# Why: did the replaced node lose any uploads?\naws s3api list-objects-v2 \\\n  --profile initech-prod --region eu-west-1 \\\n  --bucket initech-uploads --prefix 2026/12/27/ \\\n  --query 'length(Contents)'\n# Then: fewer than 1,200 files means uploads were lost, so tell the application team.",
    )
    draft(
        "demo-4095",
        "customer_message",
        "Hello team, the connection to your warehouse was down from 06:10 to 06:32 UTC. Orders arrive normally again. Please ask your network team to switch the second tunnel on again.",
    )
    draft("demo-4111", "mute", "The queue drains by itself after the nightly import. This is the third time this week.")
    draft(
        "demo-4100",
        "jira",
        "Raise the limit of the search request alarm\nRobots reach it about twice a week, with no impact.\nProposal: alarm on slow pages instead.",
    )
    draft("demo-4100", "close_alert", "The alarm is back to OK. One search robot, no impact.")
    draft(
        "demo-4092",
        "internal_thread",
        "**Globex #4092 (P2): latency is back to normal.**\n\n- **Cause:** not confirmed.\n- **Now:** p95 is 310 ms at 13:05 UTC.",
        "failed",
        "slackcli send: the session has expired",
    )
    s.set(
        "health",
        {
            "VPN": "The Acme VPN is not connected, so its private clusters cannot be checked.",
            "AWS login": "accounts.google.com asks you to sign in. Do that under AWS login, on the laptop. Investigations go on without AWS",
        }
        if MODE == "busy"
        else {},
    )
if MODE in ("alarm", "mine"):
    began = time.strftime("%H:%M", time.gmtime(NOW - 420))
    c = alert(
        4114,
        6,
        "P1",
        "acme",
        "[Acme-Prod] Payment API returns 5xx for every request",
        "payment-api",
        "real",
        state="investigating",
        severity="SEV1",
        summary=f"The payment API has failed every request since {began} UTC.",
        cause="The primary database refuses connections.",
        impact="No customer can pay. 1,240 failed requests so far.",
        recommendation="Fail over to the standby database. The command is in the drafts.",
        evidence="- ALB: 1,240 of 1,240 requests got 502.\n- Database log: too many connections.",
        paged=NOW - 70,
        page_reason=f"Every payment has failed since {began} UTC because the primary database refuses connections.",
    )
    log(
        c,
        6,
        ("step", "acknowledged"),
        ("tool", "run_readonly aws elbv2 describe-target-health"),
        ("result", "0 of 6 healthy"),
        ("verdict", "real: the payment API is down"),
        ("page", "PAGED YOU: every payment fails"),
    )
    draft(
        c,
        "command",
        "# Why: this restores payments. It changes production.\naws rds failover-db-cluster \\\n  --profile acme-prod --region eu-west-1 \\\n  --db-cluster-identifier payments\n# Then: 5xx should stop within 2 minutes.",
        changes=1,
    )
    alert(
        4115,
        5,
        "P2",
        "acme",
        "[Acme-Prod] Checkout queue is not drained",
        "checkout-queue",
        "unsure",
        summary="The queue grows, and the cause is not clear.",
        held=NOW - 50,
        held_by=c,
    )
    also(c, 816, "ack" if MODE == "mine" else None)
    if MODE == "mine":
        s.update(c, answered=NOW - 40)
on = MODE != "off"
if MODE == "off":
    also("demo-4121", 790)
s.set("duty", {"opsgenie": on, "pagerduty": on})
s.set("primary", {"opsgenie": True, "pagerduty": True})
s.set("heartbeat", time.time())
s.set("enabled", {"on": on})
s.set("on_duty", on)
s.set("duty_ready", on)
s.set("duty_since", NOW - 5.6 * 3600)
s.set(
    "shift",
    {"from": NOW - 5.6 * 3600, "to": NOW + 2.4 * 3600} if on else {"from": NOW + 20 * 3600, "to": NOW + 28 * 3600},
)
s.set("gap", {"from": NOW - 9000, "to": NOW - 6480} if MODE == "busy" else None)
s.set(
    "usage",
    {
        "unifiedWindows": {
            "five_hour": {"utilization": 0.84 if MODE == "alarm" else 0.31},
            "seven_day": {"utilization": 0.12},
        }
    },
)


class Ops:
    def ack(self, i):
        return True

    def close(self, i):
        time.sleep(1)
        return True

    def snooze(self, i, until):
        time.sleep(1)
        return True

    def alert(self, i):
        return {"status": "open"}

    def on_call_ids(self, schedule):
        return ["me"]


class DemoVpn:
    """Four invented profiles. The Acme and Globex ones clash, and #4110 works with Globex - Prod."""

    up, result, busy, own = (
        {"Globex - Prod"},
        None,
        None,
        {"Acme - Prod": "acme", "Acme - NonProd": "acme", "Globex - Prod": "globex", "Initech - Prod": "initech"},
    )

    def clash(self, p):
        return {q for q in self.up if {self.own[p], self.own[q]} == {"acme", "globex"}}

    def overview(self):
        rows = []
        for p, c in self.own.items():
            takes = [] if p in self.up else sorted(self.clash(p))
            rows.append(
                {
                    "name": p,
                    "customer": c,
                    "status": "Connected"
                    if p in self.up
                    else "WaitingForIdentity"
                    if p == self.busy
                    else "Disconnected",
                    "takes": takes,
                    "drops": ["4110"] if "Globex - Prod" in ([p] if p in self.up else takes) else [],
                }
            )
        return {"available": True, "profiles": rows, "busy": self.busy, "result": self.result}

    def by_hand(self, p, on, force=False):
        i = str(time.time())
        self.busy = p

        def end():
            self.up = (self.up - self.clash(p)) | {p} if on else self.up - {p}
            self.busy, self.result = None, {"id": i, "status": "connected" if on else "disconnected", "detail": ""}

        threading.Timer(2, end).start()
        return {"ok": True, "id": i}


class DemoSso:
    """busy: signed out, so the dialog shows what to do. Other modes: all is well."""

    auto, window, busy, out, until = True, False, False, MODE == "busy", 0 if MODE == "busy" else NOW + 2700

    def overview(self):
        return {
            "available": True,
            "why": None,
            "session": "acme",
            "auto": self.auto,
            "until": self.until or None,
            "renewed": self.until - 3600 if self.until else None,
            "busy": self.busy,
            "window": self.window,
            "signed_out": self.out,
            "problem": "accounts.google.com asks you to sign in. Do that under AWS login, on the laptop"
            if self.out
            else None,
        }

    def by_hand(self, what):
        if what == "window":
            self.window = True
            return {"ok": True}
        ok, self.window, self.busy = what == "done" or not self.out, False, True

        def end():
            self.busy = False
            if ok:
                self.out, self.until = False, time.time() + 3600
                s.set("health", {k: v for k, v in s.get("health", {}).items() if k != "AWS login"})

        threading.Timer(3, end).start()
        return {"ok": True}


class Svc:
    vpn, sso = DemoVpn(), DemoSso()

    def __init__(self):
        self.s, self.o, self.last_primary, self.cfg, self.slack = (
            s,
            Ops(),
            True,
            {
                "port": PORT,
                "deadline_minutes": {"P1": 5, "P2": 15, "P3": 20},
                "hard_limit_minutes": 30,
                "max_parallel": 4,
            },
            self,
        )

    def kill(self, i):
        pass

    def free(self, i):
        pass

    def go_on(self, i, text):
        s.update(i, follow=time.time())
        s.event(i, "ask", text or "Check again.")
        s.event(i, "tool", "run_readonly aws cloudwatch describe-alarms --state-value ALARM")

        def end():
            s.event(
                i,
                "answer",
                "No, it has not come back. The alarm is **OK** since 12:58 UTC and there were 0 blocked requests in the last hour.",
            )
            s.update(i, follow=None)

        threading.Timer(4, end).start()
        return {"ok": True}

    def request(self, n):
        return later(n, "posting", "posted")


def later(n, a, b):
    s.x("UPDATE outbox SET status=?,detail='' WHERE n=?", a, n)
    threading.Timer(3, lambda: s.x("UPDATE outbox SET status=? WHERE n=?", b, n)).start()
    return {"ok": True}


web.knowledge.accept = lambda st, n: later(n, "saving", "saved")


def expose(on):
    s.set("phone_access", on)
    web.EXPOSED.update(ip="100.64.0.1" if on else None)
    return (
        {
            "exposed": True,
            "url": f"http://100.64.0.1:{PORT}",
            "password": "demo-password",
            "phones": [p["name"] for p in PHONES if p["on"]],
        }
        if on
        else {"exposed": False}
    )


web.expose = expose
web.decide.jira = lambda st, n: later(n, "saving", "done")
web.decide.where = lambda o: {"jira": "OPS", "mute": "24 h", "customer_message": f"#shared-{o['customer']}"}.get(
    o["kind"]
)
PHONES = [{"id": "n1", "name": "Pixel 9", "on": True}, {"id": "n2", "name": "iPad", "on": False}]


def fake_phone(st, i, on):
    for p in PHONES:
        p["on"] = on if p["id"] == i else p["on"]
    return {"ok": True}


web.phones.listed, web.phones.approve = lambda st: PHONES, fake_phone
FAKE = {"agents": [], "on": False, "n": 7}


def fake_agents(st):
    return {
        "problem": None,
        "agents": [
            {
                **a,
                "customer": (a["alert"] or {}).get("customer", "Notes").capitalize(),
                "alert": (a["alert"] or {}).get("id"),
                "state": "works" if time.time() - a["ts"] < 60 else "done",
                "link": "https://claude.ai/code" if time.time() - a["ts"] > 3 else None,
                "last": "Reading the repository",
                "task": True,
                "linked": True,
            }
            for a in FAKE["agents"]
        ],
    }


def fake_start(st, folder, text, alert=None):
    FAKE["n"] += 1
    FAKE["agents"].insert(
        0,
        {
            "id": f"c{FAKE['n']}",
            "name": web.remote.title_of(alert) if alert else text.splitlines()[0][:60],
            "folder": folder or "/Users/demo/work",
            "ts": time.time(),
            "alert": alert and dict(alert),
        },
    )
    if alert:
        s.event(alert["id"], "step", f"you started an agent for this alert: c{FAKE['n']} in Herdr")
    return {"ok": True, "id": FAKE["agents"][0]["id"], "queued": False}


if MODE == "busy":
    fake_start(s, None, "", s.one("SELECT * FROM alerts WHERE id='demo-4095'"))


def fake_stop(st, i):
    FAKE["agents"] = [a for a in FAKE["agents"] if a["id"] != i]
    return {"ok": True}


def fake_screen(on=None):
    if on is not None:
        FAKE["on"] = on
    return {"installed": True, "on": FAKE["on"], "url": "https://demo.example.ts.net:7443" if FAKE["on"] else None}


web.remote.start, web.remote.stop, web.remote.agents, web.remote.screen = (
    fake_start,
    fake_stop,
    fake_agents,
    fake_screen,
)
web.remote.folders = lambda: ["/Users/demo/work", "/Users/demo/work/payments-api", "/Users/demo/personal/notes"]
real_config = web.config
web.config = lambda: {**real_config(), "slack_post": "on"}
EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "customers.example.json")
if os.path.exists(EXAMPLE):  # a copy, so the settings page can change it
    with open(EXAMPLE) as a, open(os.environ["ONCALL_CUSTOMERS"], "w") as b:
        b.write(a.read())
web.parts = lambda: {k: not SMALL for k in ("vpn", "aws", "phone", "screen", "agents", "slack", "restart")}
web.settings.absent = lambda: ["vpn", "aws", "slack", "investigator"] if SMALL else []
web.settings.moved = lambda: False
if SMALL:
    s.x("DELETE FROM refs WHERE source='opsgenie' AND alert IN(SELECT alert FROM refs WHERE source='pagerduty')")
    s.x("UPDATE refs SET source='pagerduty'")
    s.x(
        "INSERT INTO refs(id,alert,source,tiny,link) SELECT id,id,'pagerduty',tiny,'https://example.com/pagerduty/'||tiny FROM alerts WHERE id NOT IN(SELECT alert FROM refs)"
    )
    s.set("health", {})
    s.set("duty", {"pagerduty": True})
    s.set("primary", {"pagerduty": True})
    s.x("DELETE FROM outbox WHERE kind='internal_thread'")
    web.decide.where = lambda o: "24 h" if o["kind"] == "mute" else None
web.start(Svc())
print(f"demo '{MODE}' on http://127.0.0.1:{PORT}", flush=True)
i = 0
while True:
    time.sleep(6)
    i += 1
    s.set("heartbeat", time.time())
    if MODE in ("busy", "alarm", "mine"):
        s.x(
            "INSERT INTO events(alert,ts,kind,text) VALUES(?,?,?,?)",
            "demo-4110",
            time.time(),
            *(
                ("tool", f"run_readonly kubectl get pods -n shop (check {i})")
                if i % 4
                else ("note", f"{40 + i} failed requests in the last minute.")
            ),
        )
