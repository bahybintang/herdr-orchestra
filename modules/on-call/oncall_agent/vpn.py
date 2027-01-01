"""The only code that connects or disconnects a VPN. Investigations ask through the vpn_req table; one thread here answers.

A request that ended 'connected' is a lease: that profile stays up until the investigation ends. Only profiles listed in
customers.json are ever disconnected: when the VPN client names one as the clash and it is not leased, or, leased or not, when
one that the agent connected takes the network away (guard)."""

import json, re, socket, ssl, subprocess, threading, time, uuid
from urllib.parse import urlsplit
from .customers import CUSTOMERS, VPN_GROUPS
from .policy import redact
from . import vpn_login
from . import pagerduty, sources
from .ops import base
from .system import find

SCHEMA = "CREATE TABLE IF NOT EXISTS vpn_req(alert TEXT, profile TEXT, ts REAL, status TEXT, detail TEXT, PRIMARY KEY(alert,profile))"
CLASH = re.compile(r"Disconnect from '([^']+)'")
EVERY, SETTLE, WATCH, KEEP_OFF = (
    5,
    30,
    600,
    1800,
    # the network guard, in seconds: between checks, for the network to come back, how long a VPN that is not the agent's is
    # watched, how long a VPN that cut the network stays off
)
LIVE = "FROM vpn_req v JOIN alerts a ON a.id=v.alert WHERE (a.state='investigating' OR a.follow IS NOT NULL) AND v.ts>=COALESCE(a.follow,a.started,0)"


def ask(s, alert, profile, wait=150, sleep=time.sleep, now=time.time):
    """The investigator's side. Asking again while a login is pending keeps the place in the queue."""
    s.x(SCHEMA)
    s.x(
        "INSERT INTO vpn_req VALUES(?,?,?,'waiting','') ON CONFLICT(alert,profile) DO UPDATE SET ts=excluded.ts,status='waiting',detail='' "
        "WHERE status NOT IN('waiting','working') OR ts<(SELECT started FROM alerts WHERE id=excluded.alert)",
        alert,
        profile,
        now(),
    )
    s.event(alert, "step", f"asked for VPN {profile}")
    end = now() + wait
    while True:
        r = s.one("SELECT status,detail FROM vpn_req WHERE alert=? AND profile=?", alert, profile)
        if r["status"] not in ("waiting", "working"):
            return f"{r['status']}: {r['detail']}"
        if now() >= end:
            return f"still waiting ({r['detail'] or 'another investigation or a login holds the VPN'}). Go on with AWS API checks and try again later."
        sleep(2)


# The VPN client opens its login page with /usr/bin/open. Without the Launch Services that fails, and the client then
# prints the address.
HIDE = '(version 1)(allow default)(deny mach-lookup (global-name-regex #"^com\\.apple\\.(lsd|coreservices\\.launchservicesd|coreservices\\.quarantine|launchservices).*"))'


def run_cli(*a, hidden=False):
    """Output of the VPN client, or None when it hangs or is missing. hidden: print the login address and do not open it."""
    try:
        r = subprocess.run(
            [
                *(["/usr/bin/sandbox-exec", "-p", HIDE] if hidden else []),
                find("aws-vpn-client") or "/usr/local/bin/aws-vpn-client",
                *a,
            ],
            capture_output=True,
            text=True,
            timeout=15 if a[0].startswith(("list", "get")) else 60,
        )
        return r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired):
        return None


def tcp(target):
    host, _, port = target.rpartition(":")
    try:
        socket.create_connection((host, int(port)), timeout=5).close()
        return True
    except (OSError, ValueError):
        return False


def reach(limit=8):
    """Whether Opsgenie (or PagerDuty, when it is alone) answers from here: name, route and certificate. No key and no request is sent. A name lookup can hang far longer than its timeout, so it gets a thread."""
    host, ok = urlsplit(base() if sources.on("opsgenie") else pagerduty.BASE["eu"]).hostname, []

    def look():
        try:
            with (
                socket.create_connection((host, 443), timeout=5) as c,
                ssl.create_default_context().wrap_socket(c, server_hostname=host),
            ):
                ok.append(True)
        except (OSError, ValueError):
            pass

    t = threading.Thread(target=look, daemon=True)
    t.start()
    t.join(limit)
    return bool(ok)


def in_thread(f):
    threading.Thread(target=f, daemon=True).start()


class Vpn:
    def __init__(
        self,
        store,
        log,
        health,
        notify,
        now=time.time,
        cfg=None,
        cli=run_cli,
        helper=None,
        sleep=time.sleep,
        spawn=in_thread,
        groups=None,
        probe=tcp,
        present=None,
        reach=reach,
    ):
        self.s, self.log, self.health, self.notify, self.now, self.sleep = store, log, health, notify, now, sleep
        self.cli, self.spawn, self.groups, self.probe = cli, spawn, VPN_GROUPS if groups is None else groups, probe
        self.present = present or (lambda: cli is not run_cli or bool(find("aws-vpn-client")))
        self.helper = helper or vpn_login.Helper(cfg=cfg, log=log)
        self.lock, self.job, self.leaving = threading.RLock(), None, set()
        self.blind, self.down, self.next_look, self.next_restore, self.saml = 0, {}, 0, 0, None
        self.reach, self.since, self.misses, self.looked, self.innocent = reach, {}, 0, 0, False
        self.s.x(SCHEMA)

    def loop(self):
        self.s.x("UPDATE vpn_req SET status='waiting' WHERE status='working'")  # left by a restart
        self.s.set("vpn_manual", None)
        while True:
            try:
                self.step()
            except Exception as e:  # the loop must survive anything the VPN client does
                self.log(f"VPN step failed: {type(e).__name__} {e}")
            time.sleep(2)

    # ---------------------------------------------------------------- facts
    def up(self):
        """The connected profiles, or None when the client gives no usable answer. None never means 'down'."""
        try:
            return {
                c["profile-name"]
                for c in json.loads(self.cli("list-connections") or "")
                if c["connection-status"] == "Connected"
            }
        except (ValueError, KeyError, TypeError):
            return None

    def is_up(self, prof):
        return prof in (self.up() or ())

    def is_down(self, prof):
        up = self.up()
        return up is not None and prof not in up  # an empty answer is a good answer

    def needs_login(self, prof):
        if self.saml is None:
            try:
                self.saml = {
                    p["profile-name"]: p["auth-type"] == "saml" for p in json.loads(self.cli("list-profiles") or "")
                }
            except (ValueError, KeyError, TypeError):
                return True
        return self.saml.get(prof, True)

    def live(self, status):
        return self.s.q(
            f"SELECT v.*,a.customer,a.priority,a.tiny {LIVE} AND v.status=? ORDER BY a.priority,v.ts", status
        )

    def users(self, prof, but=None):
        return [r for r in self.live("connected") if r["profile"] == prof and r["alert"] != but]

    def clashes(self, prof):
        """Learned from the VPN client, or named in customers.json (vpn_clashes): with a browser login the client tells of a clash only after the login."""
        told = [(p, o) for c in CUSTOMERS.values() for p, v in (c.get("vpn_clashes") or {}).items() for o in v]
        return set(self.s.get("vpn_clashes", {}).get(prof, [])) | {
            b for a, b in told + [(b, a) for a, b in told] if a == prof
        }

    def learn(self, a, b):
        c = self.s.get("vpn_clashes", {})
        for x, y in ((a, b), (b, a)):
            c[x] = sorted({*c.get(x, []), y})
        self.s.set("vpn_clashes", c)

    def done(self, r, status, detail=""):
        self.s.x(
            "UPDATE vpn_req SET status=?,detail=? WHERE alert=? AND profile=?",
            status,
            redact(detail),
            r["alert"],
            r["profile"],
        )
        self.s.event(r["alert"], "step", f"VPN {r['profile']}: {status} {detail}".strip())

    # ---------------------------------------------------------------- one round
    def step(self):
        with self.lock:
            self.s.x(
                f"UPDATE vpn_req SET status='ended' WHERE status IN('waiting','connected') AND NOT EXISTS(SELECT 1 {LIVE} AND v.alert=vpn_req.alert AND v.profile=vpn_req.profile)"
            )
            waiting, leases, manual, orig = (
                self.live("waiting"),
                self.live("connected"),
                self.s.get("vpn_manual"),
                self.s.get("vpn_original", {}),
            )
            if not waiting and not manual:
                if not leases and not orig.get("down") or self.now() < self.next_look:
                    return
                self.next_look = self.now() + 10
        if not self.present():  # Linux, a container, or a Mac without the client: answer at once
            for r in waiting:
                self.done(r, "refused", "VPN switching is not available on this computer; continue without it")
            if manual:
                self.answer(manual, "refused", "aws-vpn-client is not installed on this computer")
            return
        up = self.up()
        if up is None:
            self.blind += 1
            if self.blind >= 3:
                self.health("VPN client", "aws-vpn-client does not answer")
                for r in waiting:
                    self.done(r, "failed", "the VPN client on the laptop does not answer; continue without it")
                if manual:
                    self.answer(manual, "failed", "aws-vpn-client does not answer")
            return
        if self.blind:
            self.blind = 0
            self.health("VPN client", None)
        with self.lock:
            self.dropped(leases, up)
            if not self.job and set(orig.get("mine", [])) - up:  # taken down by hand: no longer the agent's
                self.s.set("vpn_original", {**orig, "mine": [p for p in orig["mine"] if p in up]})
            if manual and not self.job:
                self.start_manual(manual, up)
            self.serve(waiting, up)
            if not waiting and not leases and not manual and not self.job:
                self.restore(up)

    def dropped(self, leases, up):
        """The engineer or the network took a leased VPN down. It is not brought back unasked."""
        for r in leases:
            k = (r["alert"], r["profile"])
            self.down[k] = 0 if r["profile"] in up else self.down.get(k, 0) + 1
            if self.down[k] >= 3:  # not a short reconnect
                self.down.pop(k)
                self.done(r, "dropped", "it was disconnected outside the agent; ask again if you still need it")

    def serve(self, waiting, up):
        reserved, hold = set(), self.s.get("hold_vpn")
        for r in waiting:  # most urgent first
            prof = r["profile"]
            if self.groups.get(prof) != r["customer"]:
                self.done(r, "refused", "this VPN is not one of this customer's profiles")
                continue
            # A more urgent alert waits for this profile to go down: only those already working with a VPN may go on.
            if prof in reserved and not any(l["alert"] == r["alert"] for l in self.live("connected")):
                continue
            if prof in up and prof not in self.leaving:
                self.done(r, "connected", "already up" + self.traffic(prof))
                continue
            if hold:
                self.done(r, "refused", "the engineer is holding the VPN; continue without it")
                continue
            if self.cut(prof):
                self.done(
                    r, "refused", "it cut this computer off from the network a short time ago; continue without it"
                )
                continue
            clash = self.clashes(prof)
            reserved |= clash
            busy = [l for p in clash & up for l in self.users(p, r["alert"])]
            if busy:
                self.explain(r, f"#{busy[0]['tiny']} is using {busy[0]['profile']}")
            elif not self.job:
                self.s.x("UPDATE vpn_req SET status='working' WHERE alert=? AND profile=?", r["alert"], prof)
                self.start(prof, r)

    def explain(self, r, why):
        if r["detail"] != why:
            self.s.x("UPDATE vpn_req SET detail=? WHERE alert=? AND profile=?", why, r["alert"], r["profile"])
            self.s.event(r["alert"], "step", f"VPN {r['profile']} has to wait: {why}")
            if r["priority"] in ("P1", "P2"):
                self.notify(f"{r['priority']} waits for a VPN", f"#{r['tiny']} needs {r['profile']}, {why}")

    # ---------------------------------------------------------------- switching: one at a time, beside the loop
    def start(self, prof, r=None, manual=None):
        self.job = {
            "profile": prof,
            "alert": r and r["alert"],
            "priority": r["priority"] if r else "P9",
            "manual": bool(manual),
        }

        def work():
            try:
                st, detail = self.switch(prof, r, bool(manual))
            except Exception as e:
                st, detail = "failed", f"{type(e).__name__}: {e}"
            with self.lock:
                self.job, self.leaving = None, set()
                if st == "connected":
                    self.connected(prof, mine=bool(r))
                if r and st == "waiting":
                    self.s.x("UPDATE vpn_req SET status='waiting' WHERE alert=? AND profile=?", r["alert"], prof)
                elif r:
                    self.done(r, st, detail)
                elif manual:
                    self.answer(manual, st, detail)
                elif st not in ("connected", "waiting"):
                    self.not_restored(prof, detail)

        self.spawn(work)

    def outranked(self):
        j = self.job or {}
        if j.get("manual"):
            return False
        gone = j.get("alert") and not self.s.one(
            "SELECT 1 x FROM alerts WHERE id=? AND (state='investigating' OR follow IS NOT NULL)", j["alert"]
        )
        return bool(gone or self.s.get("hold_vpn")) or any(
            r["priority"] < j["priority"] and r["profile"] != j["profile"] for r in self.live("waiting")
        )

    def switch(self, prof, r, manual):
        """Returns (status, detail). 'waiting' puts the request back in the queue."""
        alert, restoring, own, cancelled = (
            r and r["alert"],
            not r and not manual,
            self.s.get("vpn_original", {}).get("mine", []),
            False,
        )
        for _ in range(8):
            if self.s.get("hold_vpn") and not manual:
                return "refused", "the engineer is holding the VPN; continue without it"
            saml = self.needs_login(prof)
            no_login = (self.blocked(prof, manual) or self.helper.ready(prof, manual)) if saml else None
            if restoring and no_login:
                return "needs login", no_login  # nobody waits for it: never open a login page just for this
            known = min(self.clashes(prof) & (self.up() or set()), default=None) if saml else None
            out = (
                f"Disconnect from '{known}'"
                if known
                else self.cli("connect", "--profile-name", prof, **({"hidden": True} if saml and not no_login else {}))
            )
            if out is None:
                self.cli("disconnect", "--profile-name", prof)
                return "failed", "the VPN client did not answer"
            m = CLASH.search(out)
            if m:
                other = m.group(1)
                if other not in self.groups:
                    return "refused", "it clashes with a VPN that the agent does not manage"
                self.learn(prof, other)
                if no_login:
                    self.tell_login(prof, no_login)
                    return (
                        "needs login",
                        f"{other} was left up because nobody can log in now; continue without this VPN",
                    )
                if restoring and other not in own:
                    return "refused", "you connected another VPN since"
                with self.lock:  # from here on nobody is given this profile
                    if self.users(other, alert):
                        return (
                            ("failed", f"#{self.users(other, alert)[0]['tiny']} is using {other}")
                            if manual
                            else ("waiting", "")
                        )
                    self.leaving.add(other)
                if other in (self.up() or ()):
                    self.remember(other)
                self.cli("disconnect", "--profile-name", other)
                self.log(f"disconnected VPN {other} so that {prof} can connect" + (f" for #{r['tiny']}" if r else ""))
                self.wait(lambda: self.is_down(other), 15)
                continue
            if "WaitingForIdentity" in out or (saml and not no_login and vpn_login.URL.search(out)):
                done = self.sign_in(prof, out, no_login, manual)
                if done:
                    return done
                continue
            if "Already connected" in out and not self.is_up(prof) and not cancelled:
                self.cli("disconnect", "--profile-name", prof)  # an old login that nobody finished
                cancelled = True
                continue
            if self.wait(lambda: self.is_up(prof), 20):
                return "connected", "connected" + self.traffic(prof)
            late = self.cli("get-connection-status", "--profile-name", prof) or ""
            self.cli("disconnect", "--profile-name", prof)
            return "failed", redact(vpn_login.URL.sub("(address)", " ".join((out + " " + late).split())))[-200:]
        return "failed", "still clashing after 8 attempts"

    def wait(self, ok, seconds):
        end = self.now() + seconds
        while not ok():
            if self.now() >= end:
                return False
            self.sleep(2)
        return True

    # ---------------------------------------------------------------- login
    def blocked(self, prof, manual):
        f = self.s.get("vpn_login_fails", {}).get(prof)
        return f["why"] if f and not manual and (f["n"] >= 2 or self.now() < f.get("until", 0)) else None

    def count(self, prof, why, n=1, until=0):
        d = self.s.get("vpn_login_fails", {})
        d[prof] = {"n": d.get(prof, {}).get("n", 0) + n, "why": why, "until": until}
        self.s.set("vpn_login_fails", d)
        return d[prof]["n"]

    def clear_fails(self, prof):
        d = self.s.get("vpn_login_fails", {})
        if d.pop(prof, None):
            self.s.set("vpn_login_fails", d)

    def tell_login(self, prof, why):
        self.health("VPN login", f'{prof} needs your login ({why}). Run: oncall vpn-login "{prof}"')

    def sign_in(self, prof, out, no_login, manual):
        if manual:
            self.clear_fails(prof)
        why = no_login
        while not why:
            res, text = self.helper.login(
                prof, (vpn_login.URL.search(out) or [""])[0], lambda: self.is_up(prof), self.outranked
            )
            if res == "ok":
                return "connected", "after the automatic login" + self.traffic(prof)
            self.log(f"VPN login for {prof}: {res}, {text}")
            others = (self.up() or set()) - {prof}
            if (
                res == "fail"
                and text == vpn_login.NOT_UP
                and len(others) == 1
                and others <= set(self.groups)
                and not others & self.clashes(prof)
            ):
                self.learn(prof, *others)  # the usual reason: its routes clash with the one VPN that is up
                self.cli("disconnect", "--profile-name", prof)
                return None
            if res == "aborted":
                self.cli("disconnect", "--profile-name", prof)
                return "waiting", ""
            n = self.count(prof, text, 2 if res == "final" else 1)
            self.cli("disconnect", "--profile-name", prof)  # ends the pending login
            if res != "fail" or n >= 2:
                self.tell_login(prof, text)
                return "needs login", f"the automatic login stopped: {text}; continue without this VPN"
            out = self.cli("connect", "--profile-name", prof, hidden=True) or ""
            if not vpn_login.URL.search(out):
                return "failed", "the second login could not start"
        # The page is open and nothing else was taken down that a login could not follow: give the engineer a moment.
        self.tell_login(prof, why)
        if self.wait(lambda: self.is_up(prof) or self.outranked(), 90) and self.is_up(prof):
            return "connected", "after your login" + self.traffic(prof)
        self.cli("disconnect", "--profile-name", prof)
        return (
            ("waiting", "")
            if self.outranked() and not self.s.get("hold_vpn")
            else ("needs login", "nobody finished the browser login; continue without this VPN")
        )

    def traffic(self, prof):
        """An optional test address per profile: a tunnel can be up and pass nothing."""
        t = next((c["vpn_probe"][prof] for c in CUSTOMERS.values() if prof in (c.get("vpn_probe") or {})), None)
        if not t or self.probe(t) or self.probe(t):
            return ""
        self.health("VPN traffic", f"{prof} is connected but its test address does not answer")
        return "; WARNING: its test address does not answer, so the tunnel may pass no traffic. Do not read a timeout as an outage"

    # ---------------------------------------------------------------- the network guard
    def guard_loop(self):
        """Its own thread: the other loops can hang in a name lookup just when the network is gone."""
        while True:
            try:
                self.guard()
            except Exception as e:
                self.log(f"network guard failed: {type(e).__name__} {e}")
            time.sleep(EVERY)

    def cut(self, prof):
        return self.s.get("vpn_cut", {}).get(prof, 0) > self.now()

    def keep_off(self, prof, on):
        d = {p: t for p, t in self.s.get("vpn_cut", {}).items() if t > self.now() and p != prof}
        if on:
            d[prof] = self.now() + KEEP_OFF
        self.s.set("vpn_cut", d)
        if not d:
            self.health("VPN network", None)

    def watched(self):
        """What the agent connected, the newest first. A VPN it does not own, only for a while: a later fault is then hardly the VPN's."""
        mine = self.s.get("vpn_original", {}).get("mine", [])
        return sorted(
            {*mine, *(p for p, t in self.since.items() if self.now() - t < WATCH)}, key=lambda p: -self.since.get(p, 0)
        )

    def guard(self):
        """A VPN can take the whole network away, also minutes after it connected. No page can go out then, so it goes down at once."""
        if self.s.get("vpn_cut") and not any(map(self.cut, self.s.get("vpn_cut"))):
            self.keep_off(None, False)
        slept, self.looked = self.now() - self.looked > 60, self.now()
        watched = self.watched()
        if not watched and not self.innocent or not self.present():
            self.misses = 0
            return
        if self.reach():
            self.misses, self.innocent = 0, False
            return
        self.misses = 0 if slept else self.misses + 1  # after a sleep the Wi-Fi needs a moment
        if self.misses < 2 or self.innocent:
            return
        up, gone = self.up(), []
        for prof in [p for p in watched if up is None or p in up]:
            if self.take_down(prof):
                for p in gone:  # they were not the cause
                    self.keep_off(p, False)
                return
            gone.append(prof)
        if any(map(self.is_up, gone)):  # still not disconnected: try again in the next round
            return
        self.misses = 0
        if gone:  # not the VPN's fault: they may connect again, and are left alone until Opsgenie answered once
            self.innocent = True
            for prof in gone:
                self.keep_off(prof, False)
            self.log("Opsgenie cannot be reached, and it did not help to disconnect " + " and ".join(gone))

    def take_down(self, prof):
        """True when the network came back without it."""
        self.keep_off(prof, True)  # first, so that nobody gets it again meanwhile
        with self.lock:
            own = prof in self.s.get("vpn_original", {}).get("mine", [])
            self.remember(prof)
        self.cli("disconnect", "--profile-name", prof)
        self.since.pop(prof, None)
        back = self.wait(self.reach, SETTLE)
        with self.lock:
            for r in self.users(prof):
                self.done(
                    r,
                    "dropped",
                    "this computer lost the network while it was up, so the agent disconnected it. Timeouts since then say nothing about the customer; "
                    + ("continue without this VPN" if back else "ask again if you still need it"),
                )
            if back:
                o = self.s.get("vpn_original", {})
                self.s.set(
                    "vpn_original", {**o, "down": [p for p in o.get("down", []) if p != prof]}
                )  # do not bring it back by itself
        if back:
            self.health(
                "VPN network",
                f"{prof} cut this computer off from the network, so the agent disconnected it. Investigations go on without it for {KEEP_OFF // 60} minutes"
                + ("" if own else ". Connect it again yourself if you need it"),
            )
        elif self.is_up(prof):
            self.since[prof] = self.now()  # still watched, so the next round tries again
            self.health(
                "VPN network",
                f"Opsgenie cannot be reached and {prof} could not be disconnected. Disconnect it in the AWS VPN client now",
            )
        return back

    # ---------------------------------------------------------------- the engineer's own VPN
    def remember(self, prof):
        """Called before a disconnect: what the agent did not connect itself is the engineer's, and comes back later."""
        o = self.s.get("vpn_original", {})
        mine, down = o.get("mine", []), o.get("down", [])
        if prof in mine:
            mine.remove(prof)
        elif prof not in down:
            down.append(prof)
        self.s.set("vpn_original", {"mine": mine, "down": down})

    def connected(self, prof, mine):
        self.clear_fails(prof)
        self.health("VPN login", None)
        self.since[prof] = self.now()
        o = self.s.get("vpn_original", {})
        back = prof in o.get("down", [])
        o = {
            "mine": sorted({*o.get("mine", []), prof})
            if mine and not back
            else [p for p in o.get("mine", []) if p != prof],
            "down": [p for p in o.get("down", []) if p != prof],
        }
        self.s.set("vpn_original", o)
        if back and not o["down"]:
            self.health("VPN restore", None)
            self.log(f"your VPN {prof} is connected again")

    def restore(self, up):
        o = self.s.get("vpn_original", {})
        down = [p for p in o.get("down", []) if p not in up]
        if self.s.get("hold_vpn") or not down:  # on hold the engineer decides; the record is dropped
            if o.get("down"):
                self.s.set("vpn_original", {"mine": [p for p in o.get("mine", []) if p in up], "down": []})
                self.health("VPN restore", None)
            return
        if self.now() >= self.next_restore:
            self.next_restore = self.now() + 60
            self.start(down[0])

    def not_restored(self, prof, why):
        self.health(
            "VPN restore",
            f'{prof} was disconnected for an investigation and is not back ({why}). Run: oncall vpn-login "{prof}"',
        )
        if why.startswith("you connected"):
            self.s.set("vpn_original", {"mine": self.s.get("vpn_original", {}).get("mine", []), "down": []})
            self.health("VPN restore", None)

    # ---------------------------------------------------------------- started by hand: the dashboard and oncall
    # vpn-login
    def overview(self):
        """What the dashboard shows. drops: the investigations that lose their VPN, and takes: the VPNs that go down, when the engineer switches this one."""
        if not self.present():
            return {"available": False, "profiles": []}
        try:
            now = {c["profile-name"]: c["connection-status"] for c in json.loads(self.cli("list-connections") or "")}
        except (ValueError, KeyError, TypeError):
            return {"available": True, "error": "The AWS VPN client does not answer.", "profiles": []}
        up, out = {p for p, st in now.items() if st == "Connected"}, []
        for p, customer in sorted(self.groups.items()):
            takes = [] if p in up else sorted(self.clashes(p) & up)
            out.append(
                {
                    "name": p,
                    "customer": customer,
                    "status": now.get(p, "Disconnected"),
                    "takes": takes,
                    "drops": sorted({l["tiny"] for q in ([p] if p in up else takes) for l in self.users(q)}),
                }
            )
        j, m = self.job, self.s.get("vpn_manual")
        return {
            "available": True,
            "profiles": out,
            "busy": j["profile"] if j else m["profile"] if m else None,
            "result": self.s.get("vpn_manual_result"),
        }

    def by_hand(self, prof, on, force=False):
        """The engineer's click. The loop does it, so that nothing else switches at the same time."""
        with self.lock:
            if prof not in self.groups:
                return {"error": "this profile is not in customers.json"}
            if self.s.get("vpn_manual") or (self.job or {}).get("manual"):
                return {"error": "another switch is still running"}
            i = uuid.uuid4().hex
            self.s.set("vpn_manual", {"id": i, "profile": prof, "off": not on, "force": bool(force)})
        return {"ok": True, "id": i}

    def answer(self, m, status, detail):
        self.s.set("vpn_manual_result", {"id": m["id"], "status": status, "detail": redact(detail)})
        if (self.s.get("vpn_manual") or {}).get("id") == m["id"]:
            self.s.set("vpn_manual", None)

    def start_manual(self, m, up):
        prof = m["profile"]
        self.s.set("vpn_manual", None)
        if prof not in self.groups:
            return self.answer(m, "refused", "this profile is not in customers.json")
        if m.get("check"):
            return self.spawn(lambda: self.answer(m, "check", self.helper.check(prof)))
        if (prof in up) != bool(m.get("off")):
            return self.answer(
                m,
                "disconnected" if m.get("off") else "connected",
                "it was already " + ("down" if m.get("off") else "up"),
            )
        busy = [l for p in ({prof} if m.get("off") else self.clashes(prof) & up) for l in self.users(p)]
        if busy and not m.get("force"):
            return self.answer(m, "refused", f"#{busy[0]['tiny']} is using {busy[0]['profile']}")
        for l in busy:
            self.done(l, "dropped", "the engineer switched the VPN by hand; continue without it")
        self.s.set("vpn_original", {"mine": [], "down": []})  # the engineer chose: nothing to put back
        self.health("VPN restore", None)
        self.keep_off(prof, False)
        if m.get("off"):
            self.cli("disconnect", "--profile-name", prof)
            down = self.wait(lambda: self.is_down(prof), 15)
            return self.answer(m, "disconnected" if down else "failed", "" if down else "it is still connected")
        self.start(prof, manual=m)
