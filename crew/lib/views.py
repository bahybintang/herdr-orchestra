"""What the window reads: view/board.json and view/history.json, made from the state after each change."""

import datetime as dt, json, os, re, time
import follow, leftover, proof, store


def group(t):
    if t["state"] == "queued":
        return "queued"
    if t.get("needs_you") or t.get("status") == "blocked":
        return "needs"
    q = t.get("question")
    if q and time.time() - q["ts"] > 180:
        return "needs"  # the orchestrator did not pick it up
    if t.get("status") == "working" or q or t.get("launching", 0) > time.time() - 120:
        return "working"
    if t.get("review") or (t.get("status") == "done" and t.get("reviewed", 0) < t.get("since", 0)):
        return "review"
    return "idle"


def waits(t):
    """What this worker did not get yet, and why: {why, since, mine}. `mine`: an answer of the user is among it."""
    return (
        {
            "why": (t.get("waits") or {}).get("why"),
            "since": (t.get("waits") or {}).get("since"),
            "mine": any(x.startswith(store.MINE) for x in t["outbox"]),
        }
        if t.get("outbox")
        else None
    )


def line_now(t):
    if t.get("needs_you"):
        return t["needs_you"]
    if t.get("status") == "blocked":
        return "Waiting for your answer in its terminal"
    if t.get("question"):
        return "Asked the orchestrator: " + t["question"]["text"]
    return t.get("said") or t.get("now") or t.get("doing") or ""


def tags(t):
    """The tickets and pull requests a task is about: from its name, folder and links, else its latest line."""
    where = " ".join([t["title"], os.path.basename(t.get("folder") or ""), *(t.get("links") or [])])
    key = r"\b[A-Z][A-Z0-9]{1,9}-\d{1,6}\b"
    keys = re.findall(key, where) or re.findall(key, line_now(t))[:1]
    return [k for k in dict.fromkeys(keys) if k not in t["title"]][:2] + [
        f"PR #{n}" for n in dict.fromkeys(re.findall(r"/pull/(\d+)", " ".join(t.get("links") or [])))
    ][:2]


def spans(evs, since):
    """When a task's agent was running: [start, end], end null while it still is."""
    out, start = [], None
    for e in evs:
        if e["kind"] in ("working", "continued") or (e["kind"] == "taken over" and e["text"].endswith("(working)")):
            start = start or e["ts"]
        elif e["kind"] in ("stopped", "blocked", "closed", "error", "agent exited") and start:
            out.append([start, e["ts"]])
            start = None
    if start:
        out.append([start, None])
    return [x for x in out if (x[1] or since) >= since]


def render(s):
    colors = {
        c: i
        for i, c in enumerate(
            dict.fromkeys(t["customer"] for t in sorted(s["tasks"].values(), key=lambda t: int(t["id"][1:])))
        )
    }
    cards = [
        {
            **{
                k: t.get(k)
                for k in (
                    "id",
                    "customer",
                    "title",
                    "terminal",
                    "source",
                    "since",
                    "model",
                    "folder",
                    "links",
                    "wrote",
                    "created",
                    "options",
                    "context",
                    "outcome",
                    "said_md",
                    "typed",
                )
            },
            "group": group(t),
            "now": line_now(t),
            "tags": tags(t),
            "held": waits(t),
            "proof": proof.proof_card(t),
            "ask": (t.get("ask") or "")[:400],
            "question": bool(
                (t.get("needs_you") or t.get("question")) and t.get("terminal") and t.get("status") != "blocked"
            ),
        }
        for t in s["tasks"].values()
        if t["state"] in store.LIVE
    ]
    store.save_new(
        f"{store.ROOT}/view/board.json",
        {
            "tasks": cards,
            "main": s["main"]
            and {**s["main"], "held": s["main"].get("waits") if s.get("asks") or s["outbox"] else None},
            "max": store.config()["max_working"],
            "colors": colors,
            "inbox": [{**i, "show": follow.shown(i)} for i in follow.plain_open(s)],
            "follow": [follow.follow_card(s, i) for i in follow.follow_open(s)],
            "settled": [follow.follow_card(s, i) for i in follow.follow_done(s)],
            "loose": [
                {k: v for k, v in l.items() if k not in ("draft", "log")}
                | {"note": leftover.loose_note(l), "back": l.get("day")}
                for l in leftover.loose_open(s)
            ],
            "cleared": follow.cleared(s),
            "closed": [
                {k: t.get(k) for k in ("id", "customer", "title", "outcome", "ended", "closed_by", "links")}
                for t in sorted(
                    (
                        t
                        for t in s["tasks"].values()
                        if t["state"] == "closed"
                        and t.get("session")
                        and t.get("kind") != "prs"
                        and (t.get("ended") or 0) > time.time() - 3 * 86400
                    ),
                    key=lambda t: -t["ended"],
                )
            ],
            "finished": sum(
                1
                for t in s["tasks"].values()
                if t["state"] == "closed" and dt.date.fromtimestamp(t.get("ended") or 0) == dt.date.today()
            ),
        },
    )
    recent = sorted(s["tasks"].values(), key=lambda t: t.get("ended") or t["created"], reverse=True)[:2000]
    ev, start = store.last_events(
        time.time() - 16 * 86400
    )  # two days more than the timeline shows, for a task that ran on
    hist = [
        {
            **{
                k: t.get(k)
                for k in (
                    "id",
                    "customer",
                    "title",
                    "ask",
                    "source",
                    "created",
                    "ended",
                    "state",
                    "outcome",
                    "links",
                    "decisions",
                    "folder",
                    "session",
                    "terminal",
                    "model",
                )
            },
            "ask": (t.get("ask") or "")[:700],
            "proof": proof.proof_card(t),
            "events": ev.get(t["id"], [])[-40:],
            "spans": spans(ev.get(t["id"], []), time.time() - 14 * 86400),
        }
        for t in recent
    ]
    for x in hist:
        if (x["created"] or 0) < start:
            x.update(light=True, events=[])  # its first events were not read
    # for tasks in full. An older one has only what the list shows; its page reads the rest with `crew show --json`
    room = 700_000
    for x in hist:
        if room > 0:
            room -= len(json.dumps(x))
        if room <= 0:
            x.update(
                light=True,
                ask=x["ask"][:160],
                outcome=(x["outcome"] or "")[:240] or None,
                events=[],
                decisions=[],
                links=[],
                proof=None,
            )
    store.save_new(f"{store.ROOT}/view/history.json", {"tasks": hist, "mains": s["mains"][-60:], "colors": colors})


def when(text):
    """A time to come back: 30m, 2h, 3d, 14:00 (the next one), 2027-01-04 09:00, or a day (then at 09:00)."""
    now = dt.datetime.now()
    text = text.strip()
    if m := re.fullmatch(r"(\d{1,3})\s*([mhd])", text):
        at = now + dt.timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[m[2]]: int(m[1])})
    elif m := re.fullmatch(r"(\d{1,2}):(\d\d)", text):
        try:
            at = now.replace(hour=int(m[1]), minute=int(m[2]), second=0)
        except ValueError:
            store.die(f"Not a time: {text}")
        at += dt.timedelta(days=at <= now)
    else:
        try:
            at = dt.datetime.fromisoformat(text)
        except ValueError:
            store.die("Give the time as 2h, 3d, 14:00 or 2027-01-04 09:00.")
        if len(text) == 10:
            at = (
                at.replace(hour=9) if at.date() != now.date() or now.hour < 9 else now + dt.timedelta(seconds=1)
            )  # today: now
    if at <= now:
        store.die(f"{text} is in the past.")
    return int(at.timestamp())


def ago(ts):
    m = int((time.time() - ts) / 60)
    return f"{m}m" if m < 90 else f"{m // 60}h" if m < 2880 else f"{m // 1440}d"
