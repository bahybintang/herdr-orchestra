"""PagerDuty as the real account behaved on 2026-12-30, at the level of its API: the real client runs against it.

Un-acknowledge is refused. A snooze needs an acknowledged incident, lasts 60 seconds or more and replaces the one before. An acknowledgement ends it.
At its end the incident is triggered, and the engineer's rules send the app alert after their delay. A person on it by name: no escalation."""

import time
from oncall_agent.ops import OpsError
from oncall_agent.pagerduty import Pager, iso

ME, SCHED, POLICY = "PME", "SRE Schedule", "PPOL"


class FakePager(Pager):
    def __init__(self, clock):
        super().__init__()
        self.t, self.i, self.log, self.oncall, self.down, self.delay, self.refuse, self.n = (
            clock,
            {},
            [],
            True,
            None,
            1,
            set(),
            0,
        )
        self._keys = {"api_key": "k"}

    def key(self, write=False):
        return "k"

    def add(
        self,
        i,
        key="k" * 40,
        p="P2",
        title="[Acme] x is down",
        service="acme-prod",
        at=None,
        urgency="high",
        sev="critical",
        policy=POLICY,
        details=None,
    ):
        self.n += 1
        self.i[i] = {
            "id": i,
            "incident_number": 100 + self.n,
            "title": title,
            "status": "triggered",
            "urgency": urgency,
            "created_at": iso(at or self.t()),
            "service": {"summary": service},
            "assignments": [{"assignee": {"id": ME}}],
            "escalation_policy": {"id": policy},
            "html_url": f"https://example.pagerduty.com/incidents/{i}",
            "wake": None,
            "since": self.t(),
            "sent": [],
            "alerts": [
                {
                    "alert_key": key,
                    "severity": sev,
                    "body": {"details": details if details is not None else {"priority": p, "description": "d"}},
                }
            ],
        }

    def take(self, i, who="POTHER"):
        """Someone else acknowledges it, in the app or in Slack: PagerDuty assigns it to that person (seen 2026-12-31)."""
        self.i[i].update(status="acknowledged", wake=None, assignments=[{"assignee": {"id": who}}])
        self.log.append(("taken", i))

    def turn(self):
        """What PagerDuty does by itself while time passes."""
        for x in self.i.values():
            if x["status"] == "acknowledged" and x["wake"] and self.t() >= x["wake"]:
                x.update(status="triggered", since=x["wake"], wake=None)
                self.log.append(("rings", x["id"]))
            if (
                x["status"] == "triggered"
                and self.delay is not None
                and self.t() >= x["since"] + self.delay * 60
                and not any(s >= x["since"] for s in x["sent"])
                and any(a["assignee"]["id"] == ME for a in x["assignments"])
            ):
                x["sent"].append(x["since"] + self.delay * 60)
                self.log.append(("phone", x["id"]))

    def show(self, x):
        self.turn()
        return {
            **{k: v for k, v in x.items() if k not in ("alerts", "wake", "since", "sent")},
            "pending_actions": [{"type": "unacknowledge", "at": iso(x["wake"])}] if x["wake"] else [],
        }

    def call(self, method, path, params=None, body=None, tries=3, timeout=15):
        if self.down:
            raise OpsError(self.down)
        self.turn()
        self.skew = self.t() - time.time()
        p = path.strip("/").split("/")
        if (method, p[-1]) in self.refuse:
            raise OpsError(f"PagerDuty {method} {path}: HTTP 500")
        if path == "/users/me":
            return {"user": {"id": ME}}
        if path == "/schedules":
            return {"schedules": [{"id": "PS", "name": SCHED}]}
        if path == "/escalation_policies":
            return {
                "escalation_policies": [
                    {"id": POLICY, "escalation_rules": [{"targets": [{"id": "PS"}]}]},
                    {"id": "POTHER", "escalation_rules": [{"targets": [{"id": "PX"}]}, {"targets": [{"id": "PS"}]}]},
                ]
            }
        if path == "/oncalls":
            return {
                "oncalls": [
                    {
                        "escalation_level": lv,
                        "escalation_policy": {"id": POLICY},
                        "user": {"id": u},
                        "start": iso(self.t() - 3600),
                        "end": iso(self.t() + 3600),
                    }
                    for lv, u in ((1, ME if self.oncall else "POTHER"), (2, ME))
                    if u in (params or {}).get("user_ids[]", u)
                ]
            }
        if p[0] == "users":
            return {
                "notification_rules": [
                    {
                        "urgency": "high",
                        "start_delay_in_minutes": self.delay,
                        "contact_method": {"type": "push_notification_contact_method"},
                    }
                ]
                if self.delay is not None
                else []
            }
        if path == "/incidents":
            return {
                "incidents": [
                    self.show(x)
                    for x in self.i.values()
                    if x["urgency"] in (params.get("urgencies[]") or x["urgency"])
                    and x["created_at"] >= params["since"]
                ]
            }
        x = self.i.get(p[1])
        if not x:
            raise OpsError("HTTP 404")
        if p[-1] == "alerts":
            return {"alerts": x["alerts"]}
        if p[-1] == "notes":
            return {"note": {"id": "n"}}
        if p[-1] == "log_entries":
            return {
                "log_entries": [
                    {
                        "type": "notify_log_entry",
                        "created_at": iso(s),
                        "user": {"id": ME},
                        "channel": {"notification": {"type": "android_push_notification", "status": "success"}},
                    }
                    for s in x["sent"]
                ]
            }
        if p[-1] == "snooze":
            if x["status"] != "acknowledged":
                raise OpsError("HTTP 400 Incident Is Not Acknowledged")
            if body["duration"] < 60:
                raise OpsError("HTTP 400 Snooze Duration is Invalid")
            x["wake"] = self.t() + body["duration"]
            self.log.append(("snooze", x["id"], body["duration"]))
        elif method == "PUT":
            b = body["incident"]
            if b.get("status") == "triggered":
                raise OpsError("HTTP 400 Invalid Status Provided")
            if b.get("status") == "acknowledged":
                x.update(status="acknowledged", wake=None)
                self.log.append(("ack", x["id"]))
            if b.get("status") == "resolved":
                x.update(status="resolved", wake=None)
                self.log.append(("close", x["id"]))
            if b.get("assignments"):
                x["assignments"] = b["assignments"]
                self.log.append(("mine", x["id"]))
            if b.get("escalation_policy"):
                x.update(assignments=[{"assignee": {"id": ME if self.oncall else "POTHER"}}], since=self.t())
                self.log.append(("policy", x["id"]))
        return {"incident": self.show(x)}
