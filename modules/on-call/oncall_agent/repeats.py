"""The same known bug for the third time: one question to the engineer. Start a worker to fix it, mute it, or leave it.

A mute is only ever the engineer's click. It covers the same customer, title and resource, never a P1 or a higher priority than before, and it ends by itself."""

import hashlib, re, time

TIMES, DAYS, HOURS = (
    3,
    7,
    24,
)  # how often within how many days; how long a mute lasts when the engineer gives no other time
MAX_HOURS = 168  # the longest mute, here and for one alert
REST = 30 * 86400  # "leave it" and "a worker fixes it": no new question for this long


def chosen(h):
    """The hours that the engineer typed for a mute, or None. Never more than a week: a mute that nobody remembers hides a later problem, and PagerDuty takes no longer snooze."""
    return int(h) if re.fullmatch(r"[0-9]{1,3}", str(h).strip()) and 1 <= int(h) <= MAX_HOURS else None


WRONG_HOURS = f"Give whole hours, 1 to {MAX_HOURS}."


def key(r):
    return hashlib.sha256("\n".join(str(r[k] or "") for k in ("customer", "shape", "resource")).encode()).hexdigest()[
        :16
    ]


def questions(s, now):
    """Investigated and known, one entry for each bug. An alert that joined another investigation is no new time."""
    said, out = {x["k"]: x for x in s.q("SELECT * FROM repeats")}, {}
    for r in s.q(
        "SELECT id,tiny,priority,customer,title,shape,resource,created,cost FROM alerts WHERE verdict='known' AND lead IS NULL AND started IS NOT NULL AND customer<>'unknown' AND created>? ORDER BY created",
        now - DAYS * 86400,
    ):
        k = key(r)
        x = said.get(k)
        if x and r["created"] <= (x["until"] if x["answer"] == "mute" else x["at"] + REST):
            continue
        q = out.setdefault(
            k,
            {
                "key": k,
                "customer": r["customer"],
                "n": 0,
                "first": r["created"],
                "cost": 0,
                "tinies": [],
                "priority": r["priority"],
            },
        )
        q.update(
            n=q["n"] + 1,
            last=r["created"],
            alert=r["id"],
            title=r["title"],
            cost=q["cost"] + (r["cost"] or 0),
            tinies=[*q["tinies"], r["tiny"]][-8:],
            priority=min(q["priority"], r["priority"]),
        )
    return [
        {**q, "can_mute": q["priority"] != "P1", "mute_hours": HOURS, "rest_days": REST // 86400}
        for q in out.values()
        if q["n"] >= TIMES
    ]


def mutes(s, now):
    """What is muted now, so that it is never forgotten."""
    out = []
    for x in s.q("SELECT * FROM repeats WHERE answer='mute' AND until>?", now):
        rows = [
            r
            for r in s.q(
                "SELECT id,tiny,priority,customer,title,shape,resource,created,seen,started FROM alerts WHERE created>? ORDER BY created DESC",
                x["at"] - DAYS * 86400,
            )
            if key(r) == x["k"]
        ]
        if rows:
            out.append(
                {
                    "key": x["k"],
                    "customer": rows[0]["customer"],
                    "title": rows[0]["title"],
                    "alert": rows[0]["id"],
                    "at": x["at"],
                    "until": x["until"],
                    "n": sum(r["seen"] >= x["at"] and not r["started"] for r in rows),
                }
            )
    return out


def act(s, b, now=None):
    now, k, do = now or time.time(), str(b.get("key")), b.get("do")
    if do == "unmute":
        return (
            {"ok": True}
            if s.x("UPDATE repeats SET until=? WHERE k=? AND answer='mute' AND until>?", now, k, now)
            else {"error": "this is not muted any more"}
        )
    q = next((q for q in questions(s, now) if q["key"] == k), None)
    if not q or do not in ("fix", "mute", "leave"):
        return {"error": "this question is not open any more" if not q else "do is fix, mute, leave or unmute"}
    if do == "mute" and not q["can_mute"]:
        return {"error": "a P1 is never muted"}
    h = HOURS if b.get("hours") is None else chosen(b["hours"])
    if do == "mute" and not h:
        return {"error": WRONG_HOURS}
    until = now + h * 3600 if do == "mute" else None
    s.x(
        "INSERT INTO repeats VALUES(?,?,?,?,?) ON CONFLICT(k) DO UPDATE SET answer=excluded.answer,at=excluded.at,until=excluded.until,priority=excluded.priority",
        k,
        do,
        now,
        until,
        q["priority"],
    )
    s.event(
        q["alert"],
        "step",
        {"fix": "you gave this bug to a worker", "leave": "you left this bug as it is"}.get(do)
        or f"you muted this bug until {time.strftime('%d %b %H:%M', time.gmtime(until))} UTC",
    )
    return {"ok": True}


def raised(v, a):
    """A muted alert that somebody gave a higher priority in Opsgenie is investigated after all, with a fresh deadline."""
    if v.s.x(
        "UPDATE alerts SET priority=?,state='queued',acked=?,verdict=NULL,confidence=NULL,summary=NULL,finished=NULL WHERE id=? AND priority>? AND state='done' AND muted IS NOT NULL AND settled IS NULL",
        a["priority"],
        v.now(),
        a["id"],
        a["priority"],
    ):
        v.s.event(a["id"], "step", f"raised to {a['priority']} in Opsgenie, so your mute does not cover it any more")


def muted(v, aid):
    """True when the engineer muted exactly this. In doubt it is investigated."""
    try:
        if not v.cfg.get("ask_repeats"):
            return False
        r = v.s.one("SELECT * FROM alerts WHERE id=?", aid)
        x = v.s.one("SELECT * FROM repeats WHERE k=? AND answer='mute' AND until>?", key(r), v.now())
        if not x or r["priority"] == "P1" or r["priority"] < x["priority"] or r["customer"] == "unknown":
            return False
        till = time.strftime("%d %b %H:%M", time.gmtime(x["until"]))
        v.s.update(
            aid,
            muted=x["until"],
            state="done",
            finished=v.now(),
            verdict="known",
            confidence="high",
            summary=f"You muted this known bug until {till} UTC, so it was not investigated.",
        )
        v.s.event(aid, "step", f"muted by you until {till} UTC: not investigated")
        return True
    except Exception as e:
        v.log(f"a mute could not be checked, so the alert is investigated: {type(e).__name__}")
        return False
