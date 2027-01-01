"""What another program shows of the agent: is it on, what waits for the engineer, and the buttons for it. docs/feed.md describes the format.

The running service gives it at /api/feed. The minute job writes the same to data/feed.json, for the time when nothing listens. crew reads both for its
Inbox and its icons; it needs to know nothing else about the agent. Each button is a call of `oncall act`, which only the engineer's own click may make."""

import re, time
from datetime import datetime, timedelta

DEAD = 150  # seconds without a heartbeat: the watchdog's own limit
# kind: question, what yes does, yes, second click, no, can the agent do it. The page in Herdr has the same words
# (mods/orchestra-oncall/oncall.js); tests/test_feed.py compares them.
ASK = {
    "internal_thread": (
        "Post this in the alert thread?",
        "It goes to the internal Slack thread, in your name.",
        "Post to Slack",
        "Click again to post it",
        "Do not post",
        True,
    ),
    "shift_summary": (
        "Send yourself this shift summary?",
        "It goes to your own Slack DM.",
        "Send to my DM",
        "Click again to send it",
        "Do not send",
        True,
    ),
    "close_alert": (
        "Close this alert?",
        "It is closed at once, in every tool that has it.",
        "Close alert",
        "Click again to close it",
        "Keep it open",
        True,
    ),
    "knowledge": (
        "Add this to the team knowledge?",
        "It is saved to that page and shared with the team.",
        "Add to knowledge",
        "Click again to share it with the team",
        "Do not add",
        True,
    ),
    "handover": (
        "Hand over your shift?",
        "Copy it, change what you like and post it where your team hands over. The agent does not send it.",
        "I posted it",
        "Click again to mark it as posted",
        "Not needed",
        False,
    ),
}
OPINIONS = (
    ("right", "Right"),
    ("wrong", "Wrong"),
    ("should_have_called", "Should have paged me"),
    ("should_not_have_called", "Should not have paged me"),
)


def ask(d):
    goes, k = d.get("goes"), d["kind"]
    if k == "customer_message":
        return (
            (
                "Send this to the customer?",
                f"They read it in {goes}, in your name.",
                f"Send to {goes}",
                "Click again to send it. The customer reads it",
                "Do not send",
                True,
            )
            if goes
            else (
                "Send this to the customer?",
                "This customer has no Slack channel in the settings. Copy it and send it yourself.",
                "I sent it",
                "Click again to mark it as sent",
                "Do not send",
                False,
            )
        )
    if k == "mute":
        return (
            "Mute this alert?",
            "Your phone stays silent for this alert until the mute ends. It stays open.",
            f"Mute for {goes or '24 h'}",
            "Click again to mute it",
            "Do not mute",
            True,
        )
    if k == "jira":
        return (
            (
                "Create this Jira ticket?",
                "The first line is the title.",
                f"Create {goes} ticket",
                f"Click again to create it in {goes}",
                "No ticket",
                True,
            )
            if goes
            else (
                "Create this Jira ticket?",
                "The agent cannot create tickets on this computer. Copy it into Jira.",
                "I created it",
                "Click again to mark it as created",
                "No ticket",
                False,
            )
        )
    if k == "command":
        return (
            "A change for you to run" if d.get("changes") else "A check for you to run",
            "The agent never runs this. Copy it, run it in your terminal, then say so here.",
            "I ran it",
            "Click again to mark it as run",
            "Not needed",
            False,
        )
    return ASK.get(k) or (k.replace("_", " "), "", "Done", "Click again to mark it as done", "Not needed", False)


clock = lambda ts: time.strftime("%H:%M", time.localtime(ts))
cap = lambda s: s[:1].upper() + s[1:] if s else ""
many = lambda n, one: f"{n} {one}{'' if n == 1 else 's'}"
safe = lambda s: str(s or "").replace(
    "![", "["
)  # alert text comes from outside: no pictures, so nothing is loaded from an address in it


def plain(s):
    s = re.sub(r"^\s*(#+|>)\s+", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s or ""), flags=re.M)
    return re.sub(r"\s+", " ", re.sub(r"[*`]+", "", s)).strip()


def day(ts, now):
    d, today = datetime.fromtimestamp(ts), datetime.fromtimestamp(now).date()
    return (
        "Today"
        if d.date() == today
        else "Yesterday"
        if d.date() == today - timedelta(days=1)
        else f"{d:%A} {d.day} {d:%b}"
    )


def soon(ts, now):
    n = (datetime.fromtimestamp(ts).date() - datetime.fromtimestamp(now).date()).days
    return f"today {clock(ts)}" if n == 0 else f"tomorrow {clock(ts)}" if n == 1 else f"{day(ts, now)}, {clock(ts)}"


def when(ts, now):
    return f"{'' if day(ts, now) == 'Today' else day(ts, now) + ' '}{clock(ts)}"


def held(a):
    return not a["released"] or a["page_failed"]


def paged(a):
    return bool(a["paged"] and not a["answered"] and not a["settled"] and held(a))


def mine(a):
    return bool(a["paged"] and a["answered"] and not a["settled"] and held(a))


def head(s, pw, live, now):
    """Is the engineer needed, and how is the agent: a word for an icon, its colour, and one sentence. The same rules as mood() of the page in Herdr."""
    p = pw.get("power") or {}
    if pw.get("managed") and not p.get("on") and not live:
        sh = pw.get("shift")
        return {
            "word": "off",
            "tone": ("blocked" if sh and sh["from"] <= now else "working") if pw.get("due") else "dim",
            "title": "On-call is off",
        }
    if pw.get("managed") and p.get("stopping"):
        return {"word": "stopping", "tone": "working", "title": "Turning off"}
    if not live:
        return {"word": "problem", "tone": "blocked", "title": "The agent is not running"}
    if (s["enabled"]["on"] or s["on_duty"]) and s["heartbeat"] and now - s["heartbeat"] > DEAD:
        return {"word": "problem", "tone": "blocked", "title": "The agent has stopped working"}
    calls, yours, sick = [a for a in s["active"] if paged(a)], [a for a in s["active"] if mine(a)], bool(s["health"])
    word = "problem" if s["ready"] and sick else "on" if s["enabled"]["on"] else "stopping" if s["on_duty"] else "off"
    if calls:
        return {"word": "needed", "tone": "blocked", "title": "You are needed"}
    if yours:
        return {
            "word": word,
            "tone": "working",
            "title": f"You have #{yours[0]['tiny']}" if len(yours) == 1 else f"You have {len(yours)} alerts",
        }
    if s["on_duty"] and not s["enabled"]["on"]:
        return {"word": word, "tone": "working", "title": "The agent is stopping"}
    if s["ready"]:
        return {
            "word": word,
            "tone": "working" if sick else "ansi2",
            "title": "On duty, with a problem" if sick else "On duty, you are not needed",
        }
    return (
        {"word": word, "tone": "idle", "title": "Standing by"}
        if s["enabled"]["on"]
        else {"word": word, "tone": "dim", "title": "Paused" if pw.get("managed") else "The agent is off"}
    )


SILENT = {
    "word": "problem",
    "tone": "blocked",
    "title": "The agent does not answer",
    "stuck": [
        "The on-call agent does not answer, so its settings cannot be saved. Turn on-call off and on again, on the On-call page.",
        "blocked",
    ],
}


def button(label, sure, ref, action, value="", **more):
    return {"label": label, "sure": sure, "args": [str(ref), action], "value": value, **more}


def items(s, pw, on, now):
    """What waits for the engineer, the most urgent first. While on-call is off, pages are with the alert tools again and drafts wait for the next shift."""
    who, out = s.get("who") or "Opsgenie", []
    two = len(s.get("sources") or []) > 1
    tools = lambda a: [r["name"] for r in a.get("refs") or []]

    def row(a, i, group, **kw):
        sub = f"#{a.get('tiny')}, {a.get('priority')}{', ' + ' and '.join(tools(a)) if two and tools(a) else ''}"
        return {
            "id": i,
            "group": group,
            "name": cap(a.get("customer")) or "Unknown customer",
            "title": a.get("title") or "",
            "sub": sub,
            "ts": a.get("created"),
            "text": "",
            "buttons": [],
            "open": f"alert:{a['id']}",
            "links": [
                [f"Open in {r['name']}", r["link"]]
                for r in a.get("refs") or []
                if str(r.get("link") or "").startswith("https://")
            ],
            **kw,
        }

    if not on:
        sh = pw.get("shift")
        if not (pw.get("due") and sh):
            return []
        end = (
            clock(sh["to"])
            if datetime.fromtimestamp(sh["to"]).date() == datetime.fromtimestamp(now).date()
            else soon(sh["to"], now)
        )
        return [
            {
                "id": "due",
                "group": "your shift",
                "name": "Your shift",
                "title": "Turn on-call on?",
                "sub": f"It {'began' if sh['from'] <= now else 'begins'} at {clock(sh['from'])}",
                "ts": min(sh["from"], now),
                "tag": "Off",
                "tone": "blocked" if sh["from"] <= now else "working",
                "text": f"While on-call is off, nobody investigates: {pw.get('usual') or 'Opsgenie notifies you as usual'} about every alert.",
                "links": [],
                "open": "due",
                "buttons": [
                    button(
                        f"Turn on until {end}", "Click again to turn it on", "-", "on", "shift", main=True, slow=True
                    ),
                    button(
                        "Turn on until I turn it off",
                        "Click again to turn it on. It stays on",
                        "-",
                        "on",
                        "stay",
                        slow=True,
                    ),
                    button("Not this shift", "Click again to stay off for this shift, without a reminder", "-", "skip"),
                ],
            }
        ]
    have = lambda a, label: button(
        label,
        "Click again to take it",
        a["id"],
        "answer",
        main=True,
        busy=f"Telling {who}…",
        done="Yours, confirmed",
        said=f"#{a['tiny']} is yours",
        failed=f"#{a['tiny']} is not yours yet",
        instead=f"Answer in the {who} app{'s' if ' and ' in who else ''}.",
    )
    for a in filter(paged, s["active"]):
        why = a["page_reason"] or a["summary"] or ""
        out.append(
            row(
                a,
                f"a-{a['id']}",
                "you are needed",
                title=plain(a["page_reason"] or a["summary"] or a["title"]),
                text="\n\n".join(
                    filter(
                        None, [f"**{safe(a['title'])}**", safe(why), safe(a["summary"]) if a["summary"] != why else ""]
                    )
                ),
                tag="Page failed" if a["page_failed"] else "Paged you",
                tone="blocked",
                urgent=True,
                buttons=[have(a, "I have it")],
                note=f"Acknowledges it in {' and '.join(tools(a)) or who} and stops the escalation.",
            )
        )
    for a in s.get("grouped") or []:
        w, by = a.get("with") or {}, f"pages by {when(a['pages_by'], now)}" if a.get("pages_by") else "pages now"
        n = f"#{w['tiny']}" if w else "another alert"
        text = (
            f"It joined the page of {n}, which does not cover it any more. It pages you now."
            if not a.get("pages_by")
            else f"It joined {n}, which you have. It pages you at {when(a['pages_by'], now)} at the latest if it is still open, or earlier if {n} ends."
            if w.get("answered")
            else f"It joined the page of {n}. It pages you at {when(a['pages_by'], now)} at the latest if nobody answers {n}. Taking {n} does not take this one: it stays open and still pages you later."
        )
        out.append(
            row(
                a,
                f"g-{a['id']}",
                "open too, did not page you",
                sub=", ".join(filter(None, [f"#{a['tiny']}", by, a["priority"], f"with #{w.get('tiny') or '?'}"])),
                tag="Joined",
                tone="working",
                text=text,
                buttons=[have(a, f"I have #{a['tiny']} too")],
            )
        )
    for d in s["outbox"]:
        if d["status"] not in ("waiting", "failed"):
            continue
        q, hint, yes, sure, no, can = ask(d)
        seen, bad = f"{d['kind']}|{d.get('goes') or ''}", d["status"] == "failed"
        lines = d["text"].split("\n")
        code = d["kind"] == "command"
        why = next((x[6:].strip() for x in lines if x.startswith("# Why:")), "") if code else ""
        then = next((x[7:].strip() for x in lines if x.startswith("# Then:")), "") if code else ""
        body = "\n".join(x for x in lines if not re.match(r"# (Why|Then):", x)) if code else d["text"]
        text = "\n\n".join(
            filter(
                None,
                [
                    f"Why: {why}" if why else "",
                    f"```\n{body}\n```" if code else re.sub(r"\n(?!\n)", "  \n", safe(body)),
                    f"Then: {then}" if then else "",
                    f"Could not do it: {d.get('detail') or 'no reason given'}" if bad else "",
                ],
            )
        )
        out.append(
            {
                "id": f"d-{d['n']}",
                "group": "your decision",
                "name": cap(d["customer"]) if d.get("customer") else "Your shift",
                "title": f"{q if q.endswith('?') else q + ':'} {plain(re.sub('^# Why: ', '', d['text']))}",
                "sub": f"#{d['tiny']}" if d.get("tiny") else "",
                "ts": d["ts"],
                "tag": "Did not work" if bad else "Changes production" if d.get("changes") else None,
                "tone": "blocked",
                "text": text,
                "note": hint,
                "links": [],
                "open": f"draft:{d['n']}",
                "buttons": [
                    *([{"label": "Copy", "copy": body, "main": not can}] if code or not can else []),
                    button("Try again" if bad else yes, sure, d["n"], "yes" if can else "ran", seen, main=can),
                    button(no, f"Click again: {no.lower()}", d["n"], "no", seen),
                ],
            }
        )
    for q in s.get("repeats") or []:
        nums = f"{'latest ' if len(q['tinies']) < q['n'] else ''}{', '.join('#' + str(n) for n in q['tinies'])}"
        a = {
            "id": q["alert"],
            "tiny": q["tinies"][-1],
            "customer": q["customer"],
            "title": q["title"],
            "priority": q["priority"],
            "created": q["last"],
        }
        text = (
            f"The same known bug came {q['n']} times since {when(q['first'], now)}. Alerts {nums}. Investigating them cost ${q['cost']:.2f}.\n\n"
            + (
                f"Mute: for {q['mute_hours']} hours the agent acknowledges this alert on this resource by itself. It does not investigate it and does not page you. A P1, or a higher priority than before, still comes through."
                if q["can_mute"]
                else "It includes a P1, so it cannot be muted."
            )
        )
        fix = f"Start a worker on this known on-call bug. It came {q['n']} times ({nums}). Fix the cause, up to an open pull request. Do not merge or deploy, and do not touch the alert or the on-call agent."
        out.append(
            row(
                a,
                f"q-{q['key']}",
                "the same bug again",
                sub=f"{q['n']} times since {when(q['first'], now)}",
                tag=f"{q['n']} times",
                tone="working",
                text=text,
                note=f"“Start a worker” and “Leave it” stop this question for {q['rest_days']} days.",
                buttons=[
                    button(
                        "Start a worker to fix it",
                        "Click again to start a worker",
                        q["key"],
                        "repeat",
                        "fix",
                        main=True,
                        say=fix,
                    ),
                    *(
                        [
                            button(
                                f"Mute for {q['mute_hours']} hours",
                                f"Click again to keep it silent until {when(now + q['mute_hours'] * 3600, now)}",
                                q["key"],
                                "repeat",
                                "mute",
                            )
                        ]
                        if q["can_mute"]
                        else []
                    ),
                    button(
                        "Leave it",
                        f"Click again to stop this question for {q['rest_days']} days",
                        q["key"],
                        "repeat",
                        "leave",
                    ),
                ],
            )
        )
    for a in s.get("opinions") or []:
        out.append(
            row(
                a,
                f"op-{a['id']}",
                "was this page right?",
                title=plain(a["page_reason"] or a["title"]),
                ts=a["paged"],
                tag="Your opinion",
                tone="muted",
                text=safe(a["page_reason"] or a["title"]),
                note="Later investigations read this.",
                buttons=[
                    button(label, f"Click again to say: {label.lower()}", a["id"], "feedback", k)
                    for k, label in OPINIONS
                ],
            )
        )
    return out


def make(s, pw, live, now=None):
    """s: the state as on the page. pw: the switch, as `oncall power status` gives it. live: the service runs and answers."""
    now = now or time.time()
    p, h = pw.get("power") or {}, head(s, pw, live, now)
    on = live or not pw.get("managed") or bool(p.get("on"))
    rows = items(s, pw, on, now)
    also = [r for r in rows if r["id"].startswith("g-")]
    urgent = [r for r in rows if r.get("urgent")]
    cards = [
        {
            "id": r["id"],
            "name": "On-call: you are needed",
            "end": r["sub"].split(",")[0],
            "title": next(a["title"] for a in s["active"] if f"a-{a['id']}" == r["id"]),
            "sub": r["title"][:200],
            "tone": "blocked",
            "open": r["open"],
        }
        for r in urgent
    ]
    if also:  # also after the first alert is taken: then this is the only card that says something is still open
        g = s["grouped"]
        said = ", ".join(
            f"#{a['tiny']} ({'pages by ' + when(a['pages_by'], now) if a.get('pages_by') else 'pages now'})" for a in g
        )
        cards.append(
            {
                "id": "joined",
                "name": "On-call",
                "end": "",
                "title": f"{len(g)} more {'is' if len(g) == 1 else 'are'} open and did not page you: {said}",
                "sub": None,
                "tone": "working",
                "open": also[0]["open"],
            }
        )
    stuck = (
        ["On-call is turning off. Its settings can be saved again when everything is handed back.", "working"]
        if p.get("stopping")
        else SILENT["stuck"]
        if (h["word"], h["tone"]) == ("problem", "blocked")
        else None
    )
    n = len(rows) - len(urgent) - len(also)
    return {
        "at": now,
        "live": live,
        "on": bool((pw.get("enabled") or s["enabled"])["on"]),
        **h,
        "count": len(rows),
        "rest": f"{many(n, 'decision')} wait{'s' * (n == 1)} in On-call" if n else None,
        "cards": cards,
        "items": rows,
        "stuck": stuck,
        "silent": SILENT,
    }
