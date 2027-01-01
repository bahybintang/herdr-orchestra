"""Fewer pages for one outage. Two reasons not to page now, and never for a verdict of "real":

look    an alert that nobody could settle is read once more. Closed in Opsgenie: no page.
hold    a P1 or P2 joins the page of the same customer that went out in the last 10 minutes. It stays tracked: hold() and watch() page it as soon as
        that page no longer covers it.

Every failure in here ends in a page."""

import math
from .ops import OpsError
from .sources import who

WINDOW = 600  # seconds after a page in which another alert of that customer may join it
ANSWER = 180  # the first page must be answered in this time, or the others page as well
REACHED = 60  # and the phone must have confirmed it in this time
LONGEST = 1800  # after this a joined alert pages by itself, also when the first was answered
BROKE = "it reached its cost limit"  # why an investigation ended; service.ended() does not start it again


def quiet(v, r):
    """True: no page now. Only service.page() asks, before it does anything."""
    try:
        now = v.s.one(
            "SELECT * FROM alerts WHERE id=?", r["id"]
        )  # the investigator may have changed its mind meanwhile
        if now["verdict"] == "real":
            return False
        return cleared(v, now) or hold(v, now)
    except Exception as e:
        failed(v, r, e)
        return False


def failed(v, r, e):
    try:
        v.s.event(r["id"], "step", f"grouping did not work, so this one pages: {type(e).__name__}")
    except Exception:
        print("grouping:", type(e).__name__, flush=True)


def cleared(v, r):
    if not v.cfg.get("look_again"):
        return False
    try:
        if (v.o.look(r["id"]) or {}).get("status") != "closed":
            return False
    except (OpsError, OSError):
        return False
    # Not when a "real" was written during the look: the condition is checked by the database.
    if not v.s.x(
        "UPDATE alerts SET verdict='recovered',summary=?,held=NULL,settled=? WHERE id=? AND COALESCE(verdict,'unsure')='unsure'",
        f"Closed in {who()} before a page was needed. " + (r["summary"] or "The cause was not found."),
        v.now(),
        r["id"],
    ):
        return False
    v.s.event(r["id"], "step", "looked once more before paging you: the alert is closed, so no page")
    v.notify(f"Closed before a page: {r['priority']} {r['customer']}", f"#{r['tiny']} {r['title']}")
    return True


def lead_of(v, r):
    """The page that this alert may join. A P1 never waits behind a P2."""
    return v.s.one(
        "SELECT * FROM alerts WHERE customer=? AND id<>? AND priority<=? AND paged>? AND page_failed IS NULL ORDER BY paged DESC LIMIT 1",
        r["customer"],
        r["id"],
        r["priority"],
        v.now() - WINDOW,
    )


def cover(lead, pushed, now):
    """Whether the first page still stands for the others. A page through PagerDuty rings later, so it gets that much more time."""
    p = pushed.get(lead["id"]) if lead else None
    if p and not p[2] and not lead["answered"] and now - lead["paged"] > REACHED + late(p):
        return False
    return bool(
        lead
        and lead["paged"]
        and not lead["page_failed"]
        and not lead["released"]
        and not lead["settled"]
        and lead["state"] not in ("releasing", "released")
        and (lead["answered"] or now - lead["paged"] < ANSWER + late(p))
    )


def late(p):
    return p[3] if p and len(p) > 3 else 0


def pages_at(r, lead, pushed, now):
    """The latest time at which a joined alert pages. hold() obeys it and the screen shows it, so the two cannot differ. None: at once."""
    if not r["held"] or not cover(lead, pushed, now):
        return None
    end = (
        r["held"] + LONGEST
        if lead["answered"]
        else min(r["held"] + LONGEST, lead["paged"] + ANSWER + late(pushed.get(lead["id"])))
    )
    return end if now < end else None


def joined(s, pushed, now):
    """For the screen: each open joined alert, the alert whose page it joined, and the minute by which it pages."""
    out = []
    for r in s.q(
        "SELECT id,tiny,priority,customer,title,created,state,verdict,summary,paged,answered,settled,page_reason,held,held_by FROM alerts "
        "WHERE held IS NOT NULL AND paged IS NULL AND released IS NULL ORDER BY held"
    ):
        lead = s.one("SELECT * FROM alerts WHERE id=?", r["held_by"])
        at = pages_at(r, lead, pushed, now)
        # Rounded up: the screen shows minutes, and it says "at the latest".
        out.append(
            {
                **r,
                "with": {k: lead[k] for k in ("id", "tiny", "answered")} if lead else None,
                "pages_by": at and math.ceil(at / 60) * 60,
            }
        )
    return out


def hold(v, r):
    if not v.cfg.get("group_pages"):
        return False
    if r["held_by"]:  # joined before: only that first page counts, or a hold could go on for ever
        return pages_at(r, v.s.one("SELECT * FROM alerts WHERE id=?", r["held_by"]), v.pushed, v.now()) is not None
    if r["priority"] not in ("P1", "P2") or r["customer"] in (None, "", "unknown"):
        return False
    lead = lead_of(v, r)
    if not cover(lead, v.pushed, v.now()):
        return False
    v.s.update(r["id"], held=v.now(), held_by=lead["id"])
    v.s.event(
        r["id"],
        "step",
        f"no page of its own: #{lead['tiny']} of this customer paged you {v.now() - lead['paged']:.0f} s ago. This one pages when that page is not answered in time, or ends first",
    )
    v.s.event(lead["id"], "step", f"#{r['tiny']} joined this page")
    try:  # so that the phone shows it as well
        v.o.note(
            lead["id"],
            f"On-call agent: #{r['tiny']} ({r['priority']}) of this customer is open too and did not page you. It pages when nobody answers this alert, when this alert ends, or in {LONGEST // 60} minutes. Taking this one does not take #{r['tiny']}.",
        )
    except (OpsError, OSError):
        pass
    v.notify(f"Also open: {r['priority']} {r['customer']}", f"#{r['tiny']} joined the page of #{lead['tiny']}")
    return True


def held(v):
    return v.s.q(
        "SELECT * FROM alerts WHERE held IS NOT NULL AND paged IS NULL AND released IS NULL AND state<>'releasing'"
    )


def watch(v):
    """Every round of the loop: a joined alert ends quietly, waits on, or pages."""
    seen, down = v.__dict__.setdefault("looked", {}), False
    for r in held(v):
        try:
            if r["answered"] or r["settled"] or r["verdict"] in ("known", "noise", "recovered", "taken over"):
                v.s.update(r["id"], held=None)
                continue
            if not down and v.now() - seen.get(r["id"], 0) >= 10:
                seen[r["id"]] = v.now()
                try:
                    if v.o.look(r["id"])["status"] == "closed" and r["verdict"] != "real":
                        v.s.update(r["id"], held=None, settled=v.now())
                        v.s.event(r["id"], "step", "the alert closed")
                        continue
                except (OpsError, OSError):
                    # one try in a round, so that the pages behind it do not wait. Not known: it stays held only while
                    # the first page covers it
                    down = True
            if r["verdict"] != "real" and hold(v, r):
                continue
        except Exception as e:
            failed(v, r, e)
        v.page(
            r,
            r["summary"]
            if r["verdict"] == "real"
            else f"Still open, and the page it had joined no longer covers it: {r['summary'] or r['title']}",
        )
