"""PagerDuty client. It has the methods of ops.Ops and gives incidents the shape of an Opsgenie alert, so the service treats both the same.

Tested on the real account on 2026-12-30:
- The API refuses to un-acknowledge ("Invalid Status Provided"). A snooze of 60 seconds, the shortest, does it: the incident is triggered again and
  the notification rules run again. So a page takes a minute, plus the delay of the engineer's own rule.
- A new snooze replaces the old one, an acknowledgement ends it, and a triggered incident cannot be snoozed.
- An incident that is given to a person no longer escalates, so that happens only when they are not on it already.
Nothing here changes a notification rule, a schedule or a service."""

import json, re, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime
from . import secret
from email.utils import parsedate_to_datetime
from .ops import SHORT, OpsError, SetupError
from .store import config

BASE = {"eu": "https://api.eu.pagerduty.com", "us": "https://api.pagerduty.com"}
MINUTE, LONG = 60, 604800  # seconds a snooze may last
SOON = 100  # an acknowledgement that ends within this time is ours, and the page is on its way
PREFIX = "pd-"
ZULU = "%Y-%m-%dT%H:%M:%SZ"


def ts(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()


def iso(t):
    return time.strftime(ZULU, time.gmtime(t))


def raw(aid):
    return aid[len(PREFIX) :] if aid.startswith(PREFIX) else aid


def details_of(alerts):
    d = ((alerts[0].get("body") or {}).get("details") if alerts else None) or {}
    return d if isinstance(d, dict) else {"details": str(d)}


def priority_of(incident, alerts):
    """High urgency rings the phone, so it is never less than P3 here: the agent must not leave out what PagerDuty notifies about."""
    if incident.get("urgency") == "low":
        return "P4"
    d = details_of(alerts)
    for p in ((incident.get("priority") or {}).get("summary"), d.get("priority")):
        if re.fullmatch(r"P[1-5]", str(p or "")):
            return min(p, "P3")
    if (
        (incident.get("service") or {}).get("summary", "").endswith("-p3")
        or alerts
        and all(a.get("severity") in ("error", "warning", "info") for a in alerts)
    ):
        return "P3"
    return "P1" if str(d.get("AlarmName") or "").endswith("-critical") else "P2"  # critical alone does not say which


def shaped(i, alerts=(), skew=0):
    """An incident as Opsgenie would give it. skew: without it, a clock 40 s behind takes the agent's own page for an acknowledgement."""
    d, first = details_of(alerts), alerts[0] if alerts else {}
    ends = next(
        (ts(p["at"]) for p in i.get("pending_actions") or [] if p.get("type") == "unacknowledge" and p.get("at")), None
    )
    service = (i.get("service") or {}).get("summary") or ""
    return {
        "id": PREFIX + i["id"],
        "tinyId": f"PD{i['incident_number']}",
        "message": i.get("title") or first.get("summary") or "",
        "priority": priority_of(i, alerts),
        "createdAt": i["created_at"],
        "status": "closed" if i["status"] == "resolved" else "open",
        "acknowledged": i["status"] == "acknowledged" and not (ends and ends - time.time() - skew < SOON),
        "snoozed": bool(ends),
        "ends": ends,
        "assigned": [(x.get("assignee") or {}).get("id") for x in i.get("assignments") or []],
        "service": service,
        "integration": {"name": service},
        "alias": first.get("alert_key") or i.get("incident_key"),
        "description": d.get("description") or "",
        "details": {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in d.items()},
        "link": i.get("html_url"),
        "source": ((first.get("body") or {}).get("cef_details") or {}).get("source_origin"),
    }


class Pager:
    def __init__(self, cfg=None):
        self.cfg = cfg or config
        self._keys, self._me, self._policies, self.skew = (
            {},
            None,
            {},
            0,
        )  # skew: how far the clock of PagerDuty is ahead of ours

    def key(self, write=False):
        if "api_key" not in self._keys:
            try:
                self._keys["api_key"] = secret.read(self.cfg()["pagerduty_keychain"], "api_key")
            except secret.SecretError as e:
                raise OpsError(str(e)) from None
        return self._keys["api_key"]

    def call(self, method, path, params=None, body=None, tries=3, timeout=15):
        if getattr(SHORT, "on", False):
            tries, timeout = 1, min(timeout, 5)
        url = (
            BASE["us" if self.cfg().get("pagerduty_region") == "us" else "eu"]
            + path
            + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
        )
        data, last = json.dumps(body).encode() if body is not None else None, None
        for n in range(tries):
            req = urllib.request.Request(
                url,
                data=data,
                method=method,
                headers={
                    "Authorization": "Token token=" + self.key(),
                    "Accept": "application/vnd.pagerduty+json;version=2",
                    "Content-Type": "application/json",
                    "User-Agent": "oncall-agent",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    if r.headers.get("Date"):
                        self.skew = parsedate_to_datetime(r.headers["Date"]).timestamp() - time.time()
                    return json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as e:
                last = f"HTTP {e.code} {e.read()[:300].decode(errors='replace')}"
                if e.code == 401:
                    last = "the key is refused (HTTP 401)"
                if e.code != 429 and e.code < 500:
                    self._keys.clear()
                    self._me = None
                    break
            except (OSError, ValueError) as e:
                last = str(e)
            if n + 1 < tries:
                time.sleep(1.5 * (n + 1))
        raise OpsError(f"PagerDuty {method} {path}: {last}")

    def pages(self, path, name, params, most=5):
        out = []
        for n in range(most):
            d = self.call("GET", path, {**params, "limit": 100, "offset": n * 100})
            out += d[name]
            if not d.get("more"):
                break
        return out

    # --- who and when
    def me(self):
        """The key belongs to a person, and that is the engineer. An account-wide key has no user."""
        if not self._me:
            try:
                self._me = self.call("GET", "/users/me")["user"]["id"]
            except OpsError as e:
                raise OpsError(
                    "the key is not a user token, so PagerDuty does not say who you are"
                    if "HTTP 400" in str(e)
                    else str(e)
                ) from None
        return self._me

    def schedule_id(self, name):
        for s in self.pages("/schedules", "schedules", {"query": name}):
            if s["name"] == name:
                return s["id"]
        raise SetupError(f"PagerDuty has no schedule named {name}")

    def policies(self, name):
        """The escalation policies that call this schedule first. Only their incidents are the engineer's: a team can own other rotas too."""
        at, ids, sid = self._policies.get(name) or (0, None, None)
        if ids is None or time.time() - at > 3600:
            sid = self.schedule_id(name)
            ids = {
                p["id"]
                for p in self.pages("/escalation_policies", "escalation_policies", {})
                if any(t["id"] == sid for t in (p.get("escalation_rules") or [{}])[0].get("targets") or [])
            }
            if not ids:
                raise SetupError(f"no PagerDuty escalation policy begins with {name}")
            self._policies[name] = (time.time(), ids, sid)
        return ids, sid

    def on_call_ids(self, name):
        ids, sid = self.policies(name)
        return sorted(
            {
                o["user"]["id"]
                for o in self.pages("/oncalls", "oncalls", {"schedule_ids[]": sid})
                if o["escalation_level"] == 1 and o["escalation_policy"]["id"] in ids
            }
        )

    def shift(self, uid, name, now):
        ids, sid = self.policies(name)
        d = self.pages(
            "/oncalls",
            "oncalls",
            {"schedule_ids[]": sid, "user_ids[]": uid, "since": iso(now), "until": iso(now + 14 * 86400)},
        )
        out = None
        for a, b in sorted(
            {
                (ts(o["start"]), ts(o["end"]))
                for o in d
                if o["escalation_level"] == 1 and o.get("start") and o.get("end")
            }
        ):
            if b <= now:
                continue
            if out and a > out["to"] + 60:
                break
            out = {"from": out["from"], "to": max(out["to"], b)} if out else {"from": a, "to": b}
        return out

    # --- reads
    def shape(self, i, alerts=()):
        return shaped(i, alerts, self.skew)

    def alerts(self, name, since, urgency="high"):
        """Without the alerts inside: full() adds them for a new one only."""
        ids, _ = self.policies(name)
        q = {
            "since": iso(since),
            "until": iso(time.time() + 3600),
            "statuses[]": ["triggered", "acknowledged", "resolved"],
            "sort_by": "created_at:desc",
            **({"urgencies[]": urgency} if urgency else {}),
        }
        return [
            self.shape(i)
            for i in self.pages("/incidents", "incidents", q)
            if (i.get("escalation_policy") or {}).get("id") in ids
        ]

    def alert(self, aid, **k):
        return self.shape(self.call("GET", f"/incidents/{raw(aid)}", **k)["incident"])

    def look(self, aid):
        return self.alert(aid, tries=1, timeout=5)

    def full(self, aid):
        """With what the monitoring sent: the level, the key and the details."""
        return self.shape(
            self.call("GET", f"/incidents/{raw(aid)}")["incident"],
            self.call("GET", f"/incidents/{raw(aid)}/alerts", {"limit": 10})["alerts"],
        )

    # --- changes
    def put(self, aid, **kw):
        return self.call("PUT", f"/incidents/{raw(aid)}", body={"incident": {"type": "incident_reference", **kw}})[
            "incident"
        ]

    def ack(self, aid):
        """Also ends a snooze, so this one stays silent until it is resolved. A resolved incident is left alone: a change would open it again."""
        if self.alert(aid)["status"] == "closed":
            return True
        i = self.put(aid, status="acknowledged")
        return i["status"] == "acknowledged" and self.shape(i)["acknowledged"]

    def hold(self, aid, seconds):
        """Acknowledged for a limited time. When this computer sleeps or dies, PagerDuty rings by itself at the end. Returns that end."""
        i = self.call("POST", f"/incidents/{raw(aid)}/snooze", body={"duration": int(min(max(seconds, MINUTE), LONG))})[
            "incident"
        ]
        return self.shape(i)["ends"]

    def unack(self, aid, why):
        """Ring again. True once PagerDuty itself holds the end of the acknowledgement: from then on it needs nobody."""
        a = self.alert(aid)
        if a["status"] == "closed" or not a["acknowledged"]:
            return True
        try:
            self.note(aid, why[:900])
        except OpsError:
            pass  # the note is only the reason
        return bool(self.hold(aid, MINUTE))

    def call_user(self, uid, aid, why, before=lambda: None):
        """ "direct" when the incident had to be given to the engineer: then nothing escalates, and give_back() must follow. before() is called before that."""
        a = self.alert(aid)
        direct = a["status"] != "closed" and uid not in a["assigned"]
        if direct:
            before()
            self.put(aid, assignments=[{"assignee": {"id": uid, "type": "user_reference"}}])
        return self.unack(aid, why) and ("direct" if direct else True)

    def give_back(self, aid, ring=True):
        """To its own escalation policy, which notifies and escalates again. ring: the page stopped half way, so the acknowledgement there is ours."""
        i = self.call("GET", f"/incidents/{raw(aid)}")["incident"]
        if i["status"] != "resolved":
            i = self.put(
                aid, escalation_policy={"id": i["escalation_policy"]["id"], "type": "escalation_policy_reference"}
            )
            if ring and self.shape(i)["acknowledged"]:
                self.hold(aid, MINUTE)
        return True

    def received(self, uid, aid, since):
        """ "sent" at most: PagerDuty logs that it sent the app alert, and never that the phone got it."""
        d = self.call("GET", f"/incidents/{raw(aid)}/log_entries", {"limit": 100, "since": iso(since)})["log_entries"]
        for x in d:
            n = (x.get("channel") or {}).get("notification") or {}
            if (
                x["type"] == "notify_log_entry"
                and "push" in str(n.get("type"))
                and n.get("status") != "failed"
                and (x.get("user") or {}).get("id") == uid
                and ts(x["created_at"]) >= since
            ):
                return "sent"
        return False

    def note(self, aid, text):
        return bool(self.call("POST", f"/incidents/{raw(aid)}/notes", body={"note": {"content": text[:20000]}}))

    def close(self, aid):
        """Only for the engineer's own click."""
        return self.alert(aid)["status"] == "closed" or self.put(aid, status="resolved")["status"] == "resolved"

    def snooze(self, aid, until):
        """Only for the engineer's own click. A triggered incident must be acknowledged first."""
        return self.ack(aid) and bool(self.hold(aid, until - time.time()))

    # --- the engineer's own rules: read, never changed
    def push_delay(self, uid):
        """Minutes until the app alert of a high-urgency incident, or None without one."""
        rs = self.call("GET", f"/users/{uid}/notification_rules")["notification_rules"]
        ds = [
            r["start_delay_in_minutes"]
            for r in rs
            if r.get("urgency") == "high" and str((r.get("contact_method") or {}).get("type")).startswith("push")
        ]
        return min(ds) if ds else None

    def enter_duty(self, uid, delay):
        d = self.push_delay(uid)
        if d is None:
            raise SetupError(
                "you have no app alert for high urgency in PagerDuty, so a page would not ring. Add it there: My Profile, Notification Rules"
            )
        if d > 5:
            raise SetupError(
                f"your PagerDuty app alert waits {d} minutes. Set it to 1 minute: My Profile, Notification Rules"
            )
        return (
            "your PagerDuty app alert has no delay, so each new alert rings once before the agent has it. Set it to 1 minute"
            if d == 0
            else None
        )

    def leave_duty(self, uid):
        return True

    def recent(self, name, days=14):
        """For the investigators: what fired lately, oldest details left out."""
        return self.alerts(name, time.time() - days * 86400, None)
