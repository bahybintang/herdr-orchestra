"""What one click of the engineer does with a draft: close or mute an alert in every tool that has it, or create a Jira ticket.

Only the dashboard calls this. The agent never does any of it by itself, and an investigator has no tool for it."""

import json, os, re, subprocess, threading, time
from . import after
from .repeats import MAX_HOURS, WRONG_HOURS, chosen
from .sources import copies, who
from .customers import CUSTOMERS
from .policy import redact
from .store import config
from .system import PATH, find, need

NOT_CLOSED = "Opsgenie did not confirm that the alert is closed. Try again, or close it in Opsgenie."
NOT_MUTED = "Opsgenie did not confirm the mute, so the alert may still notify. Try again, or snooze it in Opsgenie."
LOOK_FIRST = "it is not known whether the ticket was created. Look in Jira before you try again"
HOURS = 24


def hours(o):
    return min(max(o.get("hours") or HOURS, 1), MAX_HOURS)


def waiting(s, n, kind):
    o = s.one(
        "SELECT o.*,a.tiny,a.customer FROM outbox o JOIN alerts a ON a.id=o.alert WHERE o.n=? AND o.kind=? AND o.status IN('waiting','failed')",
        n,
        kind,
    )
    return o, None if o else {"error": "this draft is not waiting any more"}


def close(s, ops, n):
    o, bad = waiting(s, n, "close_alert")
    if bad or not ops.close(o["alert"]):
        return bad or {"error": NOT_CLOSED.replace("Opsgenie", who())}
    s.x("UPDATE outbox SET status='done' WHERE n=?", n)
    s.x("UPDATE alerts SET settled=? WHERE id=? AND paged IS NOT NULL AND settled IS NULL", time.time(), o["alert"])
    s.event(o["alert"], "step", "you closed this alert from the dashboard")
    after.agreed(s, o["alert"])
    return {"ok": True}


def mute(s, ops, n, typed=None):
    """A snooze in each tool that has it: it ends by itself, so a forgotten mute cannot hide a later problem."""
    o, bad = waiting(s, n, "mute")
    if bad:
        return bad
    if ops.alert(o["alert"])["status"] == "closed":
        return {"error": "this alert is closed already, so there is nothing to mute."}
    h = hours(o) if typed is None else chosen(typed)
    if not h:
        return {"error": WRONG_HOURS}
    until = time.time() + h * 3600
    if not ops.snooze(o["alert"], until):
        return {"error": NOT_MUTED.replace("Opsgenie", who())}
    s.x("UPDATE outbox SET status='done' WHERE n=?", n)
    s.event(o["alert"], "step", f"you muted this alert until {time.strftime('%d %b %H:%M', time.gmtime(until))} UTC")
    return {"ok": True}


def ticket(o, names=("Opsgenie alert",)):
    """The first line of the draft is the title, the rest is the description."""
    head, _, body = o["text"].strip().partition("\n")
    title = re.sub(r"^(#+\s*)?(\**(title|summary):\**\s*)?", "", head.strip(), flags=re.I).strip("* ")[:200]
    who = (CUSTOMERS.get(o["customer"]) or {}).get("jira")
    if who and who.lower() not in title.lower():
        title = f"{who} - {title}"
    return title, f"{body.strip() or title}\n\n" + ", ".join(
        f"{n} #{t}" for n, t in zip(names, o.get("tinies") or [o["tiny"]])
    )


def create(title, text, run=subprocess.run):
    """Returns (key, link). A failure after the start may still have created the ticket, so it says so."""
    try:
        p = run(
            [
                need("acli"),
                "jira",
                "workitem",
                "create",
                "--project",
                config()["jira_project"],
                "--type",
                config().get("jira_type") or "Task",
                "--summary",
                title,
                "--description",
                text,
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
            env=env(),
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("Jira did not answer in time, and " + LOOK_FIRST) from None
    key = re.search(r'"key"\s*:\s*"([A-Z][A-Z0-9]+-\d+)"', p.stdout)
    if p.returncode or not key:
        why = ((p.stderr or p.stdout).strip().splitlines() or ["no answer"])[-1]
        raise RuntimeError(redact(why)[:200] + ("" if p.returncode else ". " + LOOK_FIRST))
    site = re.search(r"https://[\w-]+\.atlassian\.net", p.stdout)
    return key[1], f"{site[0]}/browse/{key[1]}" if site else None


def env():
    return {**{k: os.environ[k] for k in ("HOME", "USER", "LANG", "TMPDIR") if k in os.environ}, "PATH": PATH}


def jira(s, n, start=lambda f: threading.Thread(target=f, daemon=True).start(), make=create):
    o, bad = waiting(s, n, "jira")
    if bad:
        return bad
    if not find("acli"):
        return {"error": "acli is not installed, so the ticket cannot be created from here."}
    s.x("UPDATE outbox SET status='saving',detail='' WHERE n=?", n)

    def work():
        try:
            cs = copies(s, o["alert"])
            key, link = make(
                *ticket(
                    {**o, "tinies": [c["tiny"] or o["tiny"] for c in cs]},
                    ["PagerDuty incident" if c["source"] == "pagerduty" else "Opsgenie alert" for c in cs],
                )
            )
            s.x(
                "UPDATE outbox SET status='done',detail=?,links=? WHERE n=?", key, json.dumps([link] if link else []), n
            )
            s.event(o["alert"], "step", f"you created the Jira ticket {key}" + (f": {link}" if link else ""))
        except Exception as e:
            why = str(e) if isinstance(e, RuntimeError) else type(e).__name__
            s.x("UPDATE outbox SET status='failed',detail=? WHERE n=?", why, n)
            s.event(o["alert"], "step", f"the Jira ticket was not confirmed: {why}")

    start(work)
    return {"ok": True}


def where(o):
    """Where a yes to this draft goes, for the button. None: the engineer does it by hand."""
    if o["kind"] == "jira":
        return config()["jira_project"] if find("acli") else None
    if o["kind"] == "mute":
        return f"{hours(o):g} h"
    if o["kind"] == "customer_message":
        c = (CUSTOMERS.get(o["customer"]) or {}).get("slack") or {}
        return "#" + c["name"] if config().get("slack_post") == "on" and c.get("channel") and c.get("name") else None
    return None
