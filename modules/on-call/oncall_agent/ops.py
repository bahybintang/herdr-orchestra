"""Opsgenie client. The user is addressed by Opsgenie user id; no email address is ever sent."""

import json, os, threading, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime
from . import secret
from .store import DATA, config

BASE = {"eu": "https://api.eu.opsgenie.com/v2", "us": "https://api.opsgenie.com/v2"}
BACKUP = os.path.join(DATA, "notification-rules-backup.json")


def region():
    return "us" if config()["opsgenie_region"] == "us" else "eu"


def base():
    return BASE[region()]


class OpsError(Exception):
    pass


SHORT = threading.local()  # .on: one short try for the calls of this thread, see sources.do()


class SetupError(OpsError):
    """The tool answered, but its settings or the engineer's rules there cannot be used."""


class Ops:
    def __init__(self):
        self._keys = {}

    def key(self, write):
        a = "sre_automation_api_key" if write else "api_key"
        if a not in self._keys:
            try:
                self._keys[a] = secret.read(config()["opsgenie_keychain"], a)
            except secret.SecretError as e:
                raise OpsError(str(e)) from None
        return self._keys[a]

    def call(self, method, path, params=None, body=None, write=False, tries=3, timeout=15):
        if getattr(SHORT, "on", False):
            tries, timeout = 1, min(timeout, 5)
        url = base() + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        last = None
        for i in range(tries):
            req = urllib.request.Request(
                url,
                data=data,
                method=method,
                headers={
                    "Authorization": "GenieKey " + self.key(write),
                    "Content-Type": "application/json",
                    "User-Agent": "oncall-agent",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as e:
                last = f"HTTP {e.code} {e.read()[:300].decode(errors='replace')}"
                if e.code != 429 and e.code < 500:
                    self._keys.clear()
                    break
            except OSError as e:
                last = str(e)
            time.sleep(1.5 * (i + 1))
        raise OpsError(f"{method} {path.split('?')[0]}: {last}")

    # --- reads
    def alerts(self, query, limit=100):
        return self.call("GET", "/alerts", {"query": query, "limit": limit, "sort": "createdAt", "order": "desc"})[
            "data"
        ]

    def alert(self, aid):
        return self.call("GET", f"/alerts/{aid}", {"identifierType": "id"})["data"]

    def look(self, aid):
        """One short try, for a question that must not hold up a page."""
        return self.call("GET", f"/alerts/{aid}", {"identifierType": "id"}, tries=1, timeout=5)["data"]

    def user_id(self, username):
        off = 0
        while True:
            d = self.call("GET", "/users", {"limit": 100, "offset": off})["data"]
            for u in d:
                if u["username"].lower() == username.lower():
                    return u["id"]
            if len(d) < 100:
                raise SetupError("your Opsgenie user was not found")
            off += 100

    def on_call_ids(self, schedule):
        d = self.call("GET", f"/schedules/{urllib.parse.quote(schedule)}/on-calls", {"scheduleIdentifierType": "name"})[
            "data"
        ]
        out = []

        def walk(ps):
            for p in ps or []:
                if p.get("type") == "user":
                    out.append(p["id"])
                walk(p.get("onCallParticipants"))

        walk(d.get("onCallParticipants"))
        return out

    def shift(self, uid, schedule, now):
        """The user's shift that runs now, or else the next one in at least 7 days: {"from", "to"}, or None. Overrides count.
        Two weeks, because Opsgenie answers in calendar weeks: one week read on a Sunday ends on that Sunday."""
        at = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()
        d = self.call(
            "GET",
            f"/schedules/{urllib.parse.quote(schedule)}/timeline",
            {"identifierType": "name", "interval": 2, "intervalUnit": "weeks"},
        )["data"]
        mine = sorted(
            (at(p["startDate"]), at(p["endDate"]))
            for r in d["finalTimeline"]["rotations"]
            for p in r.get("periods") or []
            if (p.get("recipient") or {}).get("id") == uid
        )
        out = None
        for a, b in mine:
            if b <= now:
                continue
            if out and a > out["to"] + 60:
                break
            out = (
                {"from": out["from"], "to": max(out["to"], b)} if out else {"from": a, "to": b}
            )  # shifts back to back are one
        return out

    # --- alert actions
    def _act(self, aid, action, body, want=None):
        self.call("POST", f"/alerts/{aid}/{action}", {"identifierType": "id"}, body, write=True)
        if want is None:
            return True
        for _ in range(6):
            time.sleep(1.5)
            if want(self.alert(aid)):
                return True
        return False

    def ack(self, aid):
        return self._act(aid, "acknowledge", {"source": "oncall-agent"}, lambda a: a["acknowledged"])

    def close(self, aid):
        """Only for the engineer's own click on the dashboard. The agent never closes an alert by itself."""
        closed = lambda a: a["status"] == "closed"
        return closed(self.alert(aid)) or self._act(
            aid,
            "close",
            {"source": "oncall-agent", "note": "Closed by the engineer on call, from the dashboard."},
            closed,
        )

    def snooze(self, aid, until):
        """Only for the engineer's own click. Opsgenie wakes the alert again at that time."""
        end = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until))
        return self._act(
            aid,
            "snooze",
            {"endTime": end, "source": "oncall-agent", "note": "Muted by the engineer on call, from the dashboard."},
            lambda a: bool(a.get("snoozed")),
        )

    def unack(self, aid, why):
        return self._act(
            aid, "unacknowledge", {"note": why[:900]}, lambda a: a["status"] == "closed" or not a["acknowledged"]
        )

    def call_user(self, uid, aid, why):
        """Assign, then un-ack. The "Assigned Alert" rule sends the app alert at once; the un-ack makes the normal
        notification follow after the delay and restarts the team escalation until someone acks (tested 2026-12-27)."""
        try:
            self._act(
                aid,
                "assign",
                {"owner": {"id": uid}, "note": why[:900]},
                lambda a: a.get("ownerTeamId") is not None or a.get("owner"),
            )
        except OpsError:
            pass  # an un-ack alone still notifies and escalates
        return self.unack(aid, why)

    def push(self, uid, aid):
        """The app alert once more. Assigning an alert to its owner again sends a new one (tested 2026-12-27)."""
        return self._act(aid, "assign", {"owner": {"id": uid}})

    def received(self, uid, aid, since):
        """Whether this user's own phone confirmed an app alert. "Sent" only means that Opsgenie gave it to the push service."""
        mine = [
            c["to"]
            for c in self.call("GET", f"/users/{uid}/contacts")["data"]
            if "mobile" in (c.get("method"), c.get("contactMethod"))
        ]
        at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(since))
        logs = self.call("GET", f"/alerts/{aid}/logs", {"identifierType": "id", "limit": 100, "order": "desc"})["data"]
        return any(
            x["createdAt"] >= at and "Received [mobile]" in x["log"] and any(f"[{m}]" in x["log"] for m in mine)
            for x in logs
        )

    def note(self, aid, text):
        return self._act(aid, "notes", {"note": text[:20000]})

    # --- notification rules: back up, change while on duty, restore
    def rules(self, uid):
        rs = self.call("GET", f"/users/{uid}/notification-rules")["data"]
        want = {"create-alert", "assigned-alert"}
        return [
            self.call("GET", f"/users/{uid}/notification-rules/{r['id']}")["data"]
            for r in rs
            if r["actionType"] in want
        ]

    def _patch_steps(self, uid, rule, steps):
        self.call("PATCH", f"/users/{uid}/notification-rules/{rule['id']}", body={"steps": steps})

    @staticmethod
    def _clean(steps):
        return [
            {
                "contact": {"method": s["contact"]["method"], "to": s["contact"]["to"]},
                "sendAfter": {"timeAmount": s.get("sendAfter", {}).get("timeAmount", 0)},
                "enabled": s["enabled"],
            }
            for s in steps
        ]

    def enter_duty(self, uid, delay):
        """Returns a warning when the rules look as if another agent had already changed them."""
        rules, warn = self.rules(uid), None
        fresh = not os.path.exists(BACKUP)
        if fresh:  # never overwrite the original with an already changed copy
            fd = os.open(BACKUP, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(rules, f)
        # The engineer keeps voice calls off: the Android app alert is the page. Never add or enable a voice step.
        live = lambda rs, kind: [
            x for r in rs if r["actionType"] == kind and r["enabled"] for x in r["steps"] if x["enabled"]
        ]
        if not any(
            x["sendAfter"]["timeAmount"] == 0 and x["contact"]["method"] == "mobile"
            for x in live(rules, "assigned-alert")
        ):
            raise SetupError("your Assigned Alert rule does not send the app alert at once")
        for r in rules:
            if r["actionType"] == "create-alert":
                st = self._clean(r["steps"])
                if fresh and st and all(x["sendAfter"]["timeAmount"] == delay for x in st):
                    warn = f"your notification rules already waited exactly {delay} minutes. If another on-call agent runs for this Opsgenie account, stop one of them now"
                for x in st:
                    x["sendAfter"]["timeAmount"] = max(x["sendAfter"]["timeAmount"], delay)
                self._patch_steps(uid, r, st)
        now = live(self.rules(uid), "create-alert")
        if not now or any(x["sendAfter"]["timeAmount"] < delay for x in now):
            self.leave_duty(uid)
            raise SetupError("notification rules did not read back as expected; restored")
        return warn

    def leave_duty(self, uid):
        if not os.path.exists(BACKUP):
            return False
        with open(BACKUP) as f:
            old = json.load(f)
        for r in old:
            self._patch_steps(uid, r, self._clean(r["steps"]))
        now = {r["id"]: self._clean(r["steps"]) for r in self.rules(uid)}
        key = lambda ss: sorted((s["contact"]["method"], s["sendAfter"]["timeAmount"], s["enabled"]) for s in ss)
        for r in old:
            if key(now[r["id"]]) != key(self._clean(r["steps"])):
                raise SetupError("restored notification rules do not match the backup")
        os.rename(BACKUP, BACKUP + ".last")
        return True
