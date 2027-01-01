"""The controls of the web page, also while on-call is off. Herdr uses this: python3 -m oncall_agent desk get <path> | post <path> (JSON on stdin).

While the service runs, it gets the request. While it is off, the same functions run here, on the same files and database, so there is one way to
save a setting or to answer a draft. What needs the service says so. A phone never comes here: it reaches only the web page."""

import functools, json, os, subprocess, sys, threading, time, urllib.error, urllib.request, uuid
from types import SimpleNamespace
from . import decide, knowledge, ops, settings, vpn, web
from .customers import VPN_GROUPS
from .policy import redact
from .power import LABEL, Power, lock, tell
from .slack import Slack
from .store import DATA, config, port

BUSY = "The on-call agent does not answer. If it is starting or stopping, try again in a moment. If this stays, turn on-call off and on again."
NEEDS_ON = {
    "/api/continue": "On-call is off, so nobody would watch the investigator. Turn it on first, or send your question to the orchestrator.",
    "/api/kill": "On-call is off, so nothing runs that could be stopped.",
    "/api/restart": "On-call is off, so there is nothing to restart. New settings are used when you turn it on.",
}
SWITCH = ("/api/start", "/api/stop", "/api/duty")  # oncall power does these
NOW = lambda f: f()  # this process ends after the answer, so nothing may go on in a thread


class Failed(Exception):
    pass


class Silent(Failed):
    pass  # nothing came back, so it is not known what was done


def http(path, body=None, timeout=80):
    """The answer of the running service, or None when nothing listens. After any other failure of a write it is not known whether it was done."""
    q = urllib.request.Request(
        f"http://127.0.0.1:{port()}{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={"X-Oncall": "1", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(q, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            why = json.load(e).get("error")
        except (ValueError, AttributeError):
            why = None
        raise Failed(str(why or e)) from None
    except (OSError, ValueError) as e:
        if isinstance(getattr(e, "reason", e), ConnectionRefusedError):
            return None
        raise Silent(
            "The on-call agent did not answer."
            + ("" if body is None else " It is not known if this was done: look before you try again.")
        ) from None


class HandVpn:
    """The VPN while the service is off. Each switch gets a process of its own, because the network guard must go on after this one ends."""

    saml = None

    def __init__(self, s, cfg, make=None, spawn=subprocess.Popen):
        self.s, self.make, self.spawn = (
            s,
            make or (lambda: vpn.Vpn(s, print, lambda *a: None, lambda *a: None, cfg=cfg)),
            spawn,
        )

    def overview(self):
        r, job, note = self.make().overview(), self.s.get("vpn_hand"), self.s.get("vpn_note")
        return {
            **r,
            "busy": job["profile"] if job and time.time() - job["at"] < 300 else None,
            "note": note["text"] if note and time.time() - note["at"] < vpn.KEEP_OFF else None,
        }

    def by_hand(self, prof, on, force=False):
        if prof not in VPN_GROUPS:
            return {"error": "this profile is not in customers.json"}
        job = self.s.get("vpn_hand")
        if job and time.time() - job["at"] < 300:
            return {"error": "another switch is still running"}
        i = uuid.uuid4().hex
        self.s.set("vpn_hand", {"id": i, "profile": prof, "at": time.time()})
        with open(os.path.join(DATA, "vpn-hand.log"), "a") as log:
            self.spawn(
                [
                    sys.executable,
                    "-m",
                    "oncall_agent",
                    "desk",
                    "vpn",
                    json.dumps({"id": i, "profile": prof, "off": not on, "force": bool(force)}),
                ],
                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        return {"ok": True, "id": i}


def guarded(s, m, make=None, sleep=time.sleep, now=time.time, thread=vpn.in_thread):
    """One switch by hand, and then the same guard as in the service, for as long as the service would keep it for a VPN connected by hand."""

    def health(name, problem):
        if problem:
            s.set("vpn_note", {"name": name, "text": redact(problem), "at": now()})
            tell(name, problem)
        elif (s.get("vpn_note") or {}).get("name") == name:
            s.set("vpn_note", None)

    v = (
        make(health)
        if make
        else vpn.Vpn(s, lambda text: s.event("service", "service", text), health, tell, cfg=config())
    )
    s.set("vpn_manual", m)
    thread(v.guard_loop)
    end, r = now() + 290, None
    while now() < end and not r:
        v.step()
        got = s.get("vpn_manual_result") or {}
        r = got if got.get("id") == m["id"] else sleep(1)
    s.set("vpn_hand", None)
    if not r:  # its thread ends with this process, so a late connect would have no guard
        v.cli("disconnect", "--profile-name", m["profile"])
        return v.answer(m, "failed", "it took longer than 5 minutes")
    while (
        r["status"] == "connected"
        and not v.is_down(m["profile"])
        and (v.misses or now() - v.since.get(m["profile"], 0) < vpn.WATCH)
    ):
        sleep(vpn.EVERY)


def supervise(s, m, run=subprocess.run, cli=vpn.run_cli):
    """Without its guard no VPN stays up that was connected here."""
    try:
        code = run([sys.executable, "-m", "oncall_agent", "desk", "vpn-guarded", json.dumps(m)]).returncode
    except OSError:
        code = 1
    if code:
        if not m["off"]:
            cli("disconnect", "--profile-name", m["profile"])
            tell("VPN", f"{m['profile']} was disconnected: its network guard ended unexpectedly.")
        s.set("vpn_manual_result", {"id": m["id"], "status": "failed", "detail": "the switch ended unexpectedly"})
        s.set("vpn_manual", None)
    s.set("vpn_hand", None)


class Desk:
    def __init__(self, power=None, call=http, vpn=None):
        self.p, self.call = power or Power(), call
        self.s, cfg = self.p.s, config()
        sso = SimpleNamespace(
            overview=lambda: {
                **(
                    self.s.get("sso_view")
                    or {"available": False, "why": "not read yet. The recorder reads it once a minute"}
                ),
                "auto": config().get("sso_auto_login") is True,
            },
            by_hand=self.aws,
        )
        self.svc = SimpleNamespace(
            s=self.s,
            o=self.p.o,
            cfg=cfg,
            last_primary=None,
            slack=Slack(self.s),
            vpn=vpn or HandVpn(self.s, cfg),
            sso=sso,
        )

    def aws(self, do):
        with lock("sso.lock", 90) as mine:
            r = self.p.aws(do) if mine else {"error": "a login is running"}
        if "view" in r:
            self.s.set("sso_view", r.pop("view"))
        return r

    def off(self):
        """True when nothing of the service runs. In between, it could undo or miss what is written here."""
        if self.p.jobs.loaded(LABEL):
            raise Failed(BUSY)
        web.SVC = self.svc
        return True

    def get(self, path):
        r = self.call(path)
        return r if r is not None else self.off() and {**web.view(path), "off": True}

    def post(self, path, b):
        if path in SWITCH:
            raise Failed("Use the On-call switch for this.")
        if path == "/api/answer":
            return self.answer(path, b)
        r = self.call(path, b)
        if r is not None:
            return r
        with lock("power.lock", 60) as mine:  # nobody turns it on while this writes
            if not mine:
                raise Failed(BUSY)
            self.off()
            r = {"error": NEEDS_ON[path]} if path in NEEDS_ON else self.alone(path, b)
        if r is None or "error" in r:
            raise Failed(r["error"] if r else "not found")
        return {**r, "off": True}

    def answer(self, path, b):
        """I have it: also while the service starts, stops or hangs. It needs only the tool that has the alert, and answer.py keeps it apart from a hand-back. Twice does no harm."""
        try:
            r = (functools.partial(http, timeout=40) if self.call is http else self.call)(path, b)
        except Silent:
            r = None
        if r is None:
            web.SVC = self.svc
            r = web.act(path, b)
            if "error" not in r and not self.p.jobs.loaded(LABEL):
                r = {**r, "off": True}
        if "error" in r:
            raise Failed(r["error"])
        return r

    def alone(self, path, b):
        if path == "/api/settings":
            r = settings.save(self.svc, b)
            return {k: v for k, v in r.items() if k != "restart"}
        if path == "/api/expose":  # the web page opens it at its next start
            self.s.set("phone_access", b.get("on") is True)
            return {"ok": True, "exposed": False}
        if path in ("/api/jira", "/api/knowledge", "/api/slack"):
            return self.draft(path, int(b["n"]))
        return web.act(path, b)

    def draft(self, path, n):
        r = (
            decide.jira(self.s, n, start=NOW)
            if path == "/api/jira"
            else knowledge.accept(self.s, n, start=NOW)
            if path == "/api/knowledge"
            else self.svc.slack.request(n)
        )
        if "error" in r:
            return r
        look = lambda: self.s.one("SELECT status,detail FROM outbox WHERE n=?", n)
        for _ in range(5):  # an older post may be first in the queue
            if look()["status"] != "posting" or not self.svc.slack.step():
                break
        o = look()
        if o["status"] == "posting":  # nobody would try it again while on-call is off
            self.svc.slack.set(n, "posting", status="failed")
        return (
            {"error": f"It did not work: {o['detail'] or 'no reason given'}"}
            if o["status"] in ("posting", "failed")
            else r
        )


def main(a, desk=None):
    try:
        if len(a) == 2 and a[0] in ("vpn", "vpn-guarded"):
            s, m = Power().s, json.loads(a[1])
            guarded(s, m) if a[0] == "vpn-guarded" else supervise(s, m)
        elif len(a) == 2 and a[0] == "get":
            print(json.dumps((desk or Desk()).get(a[1])))
        elif len(a) == 2 and a[0] == "post":
            print(json.dumps((desk or Desk()).post(a[1], json.loads(sys.stdin.read() or "{}"))))
        else:
            sys.exit("oncall desk get <path> | post <path>, with the JSON on stdin")
    except (Failed, ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired, ops.OpsError) as e:
        sys.exit(redact(str(e))[:400])
    return 0
