"""The end of a shift: a text to hand over, and what stays open as loose ends in Herdr.

end() marks what is open. points() lists it for crew, which reads it once a minute: the alert number, the customer and a link, never the alert's text.
A point is gone from the list when the alert is closed or somebody took it, or when the draft was answered."""

import re, sys, time
from . import answer, sources
from .ops import OpsError
from .policy import redact
from .store import config

READ, MOST, KEEP = (
    300,
    25,
    7 * 86400,
)  # seconds between two looks at the alerts, how many at once, how long a point can stay
OPEN = "handover IS NOT NULL AND settled IS NULL"
WAITING = "status IN('waiting','failed')"
NAMES = {
    "customer_message": "message to the customer",
    "internal_thread": "reply in the alert thread",
    "close_alert": "proposal to close it",
    "mute": "proposal to mute it",
    "jira": "Jira ticket",
    "knowledge": "knowledge note",
    "command": "command to run",
    "shift_summary": "shift summary",
    "handover": "handover text",
}


def end(v, why):
    """Called by service.leave() after your rules are restored. It can fail without harm: nothing here pages."""
    try:
        if why == "could not go on duty" or not v.cfg.get("loose_ends"):
            return
        since, now = v.s.get("duty_since"), v.now()
        if not since:
            return
        v.s.x(
            "UPDATE alerts SET handover=? WHERE seen>=? AND settled IS NULL AND (state IN('released','releasing') OR paged IS NOT NULL OR verdict IN('real','unsure') AND state='done')",
            now,
            since,
        )
        v.s.x(f"UPDATE outbox SET handover=? WHERE {WAITING} AND kind<>'handover'", now)
        v.s.set("handover_read", 0)
        if why in ("shift ended", "stopped") and v.s.get("handover_for") != since:
            t = text(v.s, since, now)
            v.s.set("handover_for", since)
            if t:
                v.s.x("UPDATE outbox SET status='dismissed' WHERE kind='handover' AND status='waiting'")
                v.s.x("INSERT INTO outbox(ts,kind,text,handover) VALUES(?,'handover',?,?)", now, t, now)
    except Exception as e:
        v.log(f"the handover was not written: {type(e).__name__}: {e}")


def text(s, since, now):
    """For the next person on call. The engineer reads it, changes it and posts it."""
    rows = s.q("SELECT * FROM alerts WHERE seen>=? ORDER BY priority,created", since)
    if not rows:
        return None
    at = lambda t: time.strftime("%d %b %H:%M", time.gmtime(t))
    cut = lambda t, n: (lambda x: x if len(x) <= n else x[:n].rsplit(" ", 1)[0] + "...")(
        re.sub(r"\s+", " ", str(t or "")).strip()
    )
    name = lambda r: f"- #{r['tiny']} {r['priority']} {r['customer']}: {cut(r['title'], 100)}"
    own = [r for r in rows if not r["lead"]]
    still = [r for r in own if r["handover"] and not r["settled"]]
    over = [r for r in own if r["paged"] and r not in still]
    out = [
        f"On-call handover, {at(since)} to {at(now)} UTC",
        f"{len(rows)} alert{'s' * (len(rows) != 1)}, {sum(bool(r['paged']) for r in rows)} paged.",
    ]
    for head, rs, more in (
        ("Still open", still, lambda r: cut(r["recommendation"] or r["summary"], 220) or "not investigated to the end"),
        ("Paged and over", over, lambda r: cut(r["summary"], 220)),
    ):
        if rs:
            out += [f"\n{head}", *(f"{name(r)}\n  {more(r)}" for r in rs[:12])] + [f"- and {len(rs) - 12} more"] * (
                len(rs) > 12
            )
    if not still:
        out.append("\nNothing is open.")
    return redact("\n".join(out))[:6000]


def refresh(s, o, now):
    """Asks the tools, every 5 minutes at most, whether the open ones are still open. Read-only."""
    if now - (s.get("handover_read") or 0) < READ:
        return
    s.set("handover_read", now)
    s.x("UPDATE alerts SET handover=NULL WHERE handover<?", now - KEEP)
    s.x("UPDATE outbox SET status='dismissed' WHERE kind='handover' AND status='waiting' AND ts<?", now - 86400)
    for r in s.q(
        f"SELECT id,state,paged,answered,verdict FROM alerts WHERE {OPEN} ORDER BY handover DESC LIMIT {MOST}"
    ):
        try:
            a = o.look(r["id"])
        except OpsError as e:
            if "HTTP 404" in str(e):  # deleted
                s.update(r["id"], settled=now)
                continue
            return  # not known: the list stays as it is
        # The agent un-acknowledged a released alert and one that it paged, so an acknowledgement there is a person who
        # took it.
        if a["status"] == "closed" or (
            a["acknowledged"] and not r["answered"] and (r["state"] == "released" or answer.went_out(s, r))
        ):
            s.update(r["id"], settled=now)
            s.event(
                r["id"],
                "step",
                "the alert closed" if a["status"] == "closed" else "somebody took the alert after the handover",
            )


def points(s, live):
    """live: the agent runs. Then its drafts and pages stand on the On-call page and in the Inbox, and only what was handed back is a loose end."""
    drafts = (
        []
        if live
        else s.q(f"SELECT n,alert,kind,handover FROM outbox WHERE {WAITING} AND handover IS NOT NULL ORDER BY n")
    )
    out, links = {}, lambda i: [c["link"] for c in sources.copies(s, i) if c["link"]] or [None]
    names = lambda i: " and ".join(sources.NAMES[c["source"]] for c in sources.copies(s, i))
    for r in s.q(
        f"SELECT id,tiny,priority,customer,state,paged,answered,released,page_failed,handover FROM alerts WHERE {OPEN}"
    ):
        page = r["paged"] and not r["released"] and r["state"] != "releasing"  # still on the On-call page
        if live and (page or r["state"] not in ("released", "releasing") or r["page_failed"]):
            continue
        what = (
            ("paged you, and you took it" if r["answered"] else "paged you, and nobody answered")
            if page
            else f"was handed back to {names(r['id'])}"
            if r["state"] in ("released", "releasing")
            else "could not be settled"
        )
        out[r["id"]] = {
            "key": f"alert:{r['id']}",
            "customer": r["customer"],
            "ts": r["handover"],
            "text": f"Alert #{r['tiny']} ({r['priority']}) {what}. It is still open.",
            "link": links(r["id"])[0],
            "links": links(r["id"]),
            "alert": r["id"],
            "tiny": r["tiny"],
        }
    for d in drafts:
        a = s.one("SELECT id,tiny,customer FROM alerts WHERE id=?", d["alert"]) if d["alert"] else None
        k = a["id"] if a else d["kind"]
        p = out.setdefault(
            k,
            {
                "key": f"alert:{k}" if a else f"draft:{d['n']}",
                "customer": a["customer"] if a else "",
                "ts": d["handover"],
                "text": "",
                "link": links(k)[0] if a else None,
                "links": links(k) if a else [],
                "alert": a and a["id"],
            },
        )
        p.setdefault("drafts", []).append(NAMES.get(d["kind"], d["kind"]))
        p["tiny"] = a and a["tiny"]
    for p in out.values():
        ds, tiny = p.pop("drafts", []), p.get("tiny")
        # What "Done" would drop, counted as done() drops it, so that Herdr can ask once more.
        p["drafts"] = (
            s.one(f"SELECT COUNT(*) n FROM outbox WHERE alert=? AND {WAITING} AND handover IS NOT NULL", p["alert"])[
                "n"
            ]
            if p["alert"]
            else 0
        )
        if ds and tiny:
            p["text"] = (
                p["text"] or f"Alert #{tiny}:"
            ) + f" {len(ds)} draft{'s' * (len(ds) != 1)} without your answer ({', '.join(dict.fromkeys(ds))})."
        elif ds:
            p["text"] = (
                "The handover text of your shift is ready to copy."
                if ds == ["handover text"]
                else f"Your {ds[0]} was not sent."
            )
    return sorted(out.values(), key=lambda p: -p["ts"])


def view(s, o, now, live):
    """For `oncall power tick`. None: not known, so crew changes nothing."""
    try:
        if config().get("loose_ends") is False:
            return []
        refresh(s, o, now)
        return points(s, live)
    except Exception as e:
        print(f"handover: {type(e).__name__}", file=sys.stderr)
        return None


def done(s, key, now=None):
    """The engineer ticked a loose end in Herdr."""
    kind, _, ref = key.partition(":")
    if kind == "alert":
        n = s.x("UPDATE alerts SET settled=? WHERE id=? AND settled IS NULL", now or time.time(), ref) + s.x(
            f"UPDATE outbox SET status='dismissed' WHERE alert=? AND {WAITING} AND handover IS NOT NULL", ref
        )
        if n:
            s.event(ref, "step", "you marked this as done in Herdr")
    else:
        n = s.x(f"UPDATE outbox SET status='dismissed' WHERE n=? AND {WAITING}", int(ref) if ref.isdigit() else -1)
    return bool(n)
