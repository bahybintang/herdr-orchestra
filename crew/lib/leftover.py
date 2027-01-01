"""Open points: what closed tasks left open. The orchestrator keeps them; each comes to the user on its day."""

import datetime as dt, re, time
import follow, inbox, modules, store, tasks, views

OPENS = re.compile(r"(?:^|(?<=[\s(]))(?:Open|Still open|Open points?|Not done):\s+")
UNSENT = re.compile(
    r"(?i)\bunsent\b[^.;]{0,60}\bdrafts?\b|\bdrafts?\b[^.;]{0,120}\b(?:unsent|not (?:yet |been )?sent)\b"
)


def open_points(text):
    """The points after "Open:" in an outcome, one per line or semicolon, and any sentence about an unsent draft before it."""
    head, *rest = OPENS.split(text or "")
    out = [
        x.strip()
        for x in re.split(r"(?<=[.!?])\s+|\n+", head)
        if UNSENT.search(x) and not re.search(r"(?i)\b(?:no|without)\b (?:\w+ ){0,2}drafts?\b", x)
    ]
    for part in rest:
        out += [re.sub(r"^(?:[-•*]|\d+[.)])\s+", "", x.strip()).strip() for x in re.split(r";\s+|\n+", part)]
    return [x for x in out if len(x) > 2 and not re.match(r"(?i)(none|nothing|n/a|no open points)\b.{0,25}$", x)][:12]


def add_loose(s, t, text, links=()):
    who, day, text = point_head(text)
    box = s.setdefault("loose", {})
    text = store.clean(text).strip()[:700]
    norm = lambda x: " ".join(re.findall(r"\w+", x.lower()))
    if any(
        l["task"] == t["id"] and (norm(text) in norm(l["text"]) or norm(l["text"]) in norm(text)) for l in box.values()
    ):
        return None
    n = s.get("next_loose", 1)
    s["next_loose"] = n + 1
    now = int(time.time())
    found = [x.rstrip(".,;:") for x in re.findall(r"https?://[^\s<>)\]\"']+", text)]
    l = box[f"l{n}"] = {
        "id": f"l{n}",
        "task": t["id"],
        "customer": t["customer"],
        "title": t["title"],
        "text": text,
        "links": list(dict.fromkeys([*links, *found])),
        "unsent": bool(UNSENT.search(text)),
        "draft": None,
        "ts": t.get("ended") or now,
        "state": "open",
        "ended": None,
        "why": "",
        "log": [[now, "added"]],
        "who": who,
        "day": day,
    }
    return l


def keep_open(s, t, points=()):
    """When a task closes: its open points are kept."""
    return [l for x in [*points, *open_points(t.get("outcome"))] if (l := add_loose(s, t, x))]


DONE_ALREADY = "It is done already."
DO_POINT = [
    "Take care of it now. Ask me only for what needs my yes.",
    "Check where it stands first, read-only, then tell me what is left.",
    DONE_ALREADY,
]


def point_head(text):
    """ "@Sam 2027-01-11 | the text": who it waits for and the day it comes back, both optional."""
    m = re.match(r"\s*(?:@([^|@]{1,40}?))?\s*(\d{4}-\d\d-\d\d)?\s*\|\s*(.+)", text, re.S)
    if not m or not (m[1] or m[2]):
        return "", None, text
    try:
        day = int((dt.datetime.fromisoformat(m[2]) + dt.timedelta(hours=9)).timestamp()) if m[2] else None
    except ValueError:
        day = None
    return store.clean((m[1] or "").strip()), day, m[3]


def points_of(s, i):
    return [l for x in i.get("points", []) if (l := s.get("loose", {}).get(x)) and l["state"] == "open"]


def points_sync(s, now):
    """Points whose day has come, as one Inbox item for each subject. The item leaves when they are settled or moved."""
    due = {}
    box = s.setdefault("inbox", {})
    duty = {
        p["id"] for p in modules.pages() if p.get("feed") and (modules.feed_of(p) or {}).get("on")
    }  # on duty the module's own rows show them
    for l in reversed(loose_open(s)):
        if l.get("page", "oncall") not in duty if l.get("oncall") else (l.get("day") or now + 1) <= now:
            due.setdefault(modules.shift_of(l) if l.get("oncall") else l.get("about") or l["task"], []).append(l)
    have = {i["src"]: i for i in box.values() if i.get("kind") == "point" and i["state"] == "open"}
    for key, ls in due.items():
        i = have.pop(key, None)
        ids = [l["id"] for l in ls]
        one = ls[0]
        shift = bool(one.get("oncall"))
        if i and i["points"] == ids:
            continue
        name = (
            f"{one['title']} left these open"
            if shift and len(ls) > 1
            else follow.short_q(one["text"])
            if shift
            else one.get("about") or (follow.short_q(one["text"]) if len(ls) == 1 else one["title"])
        )
        f = {
            "title": name + (f": {len(ls)} open points" if len(ls) > 1 else ""),
            "ask": "\n".join(f"- {'Waits for ' + l['who'] + ': ' if l.get('who') else ''}{l['text']}" for l in ls)
            if len(ls) > 1 or one.get("about")
            else (f"Waits for {one['who']}: " if one.get("who") else "") + one["text"],
            "points": ids,
            "options": [] if shift else list(DO_POINT),
            "links": list(dict.fromkeys(x for l in ls for x in l["links"]))[:6],
            "customer": one["customer"],
            "about": None if one.get("about") or shift else one["title"],
            "oncall": one.get("oncall") if shift else None,
            "page": one.get("page", "oncall") if shift else None,
        }
        if i:
            i.update(f)
            i["log"].append([now, "its points changed"])
        else:
            follow.add_item(s, "point", f.pop("title"), kind="point", src=key, who="Kept by the orchestrator", **f)
    for i in have.values():
        follow.follow_end(i, "settled", "Its open points are settled, or got another day")


def points_end(s, i, how, why, agent=False):
    """The user (or the orchestrator on their word) settles an item with all its points."""
    ls = points_of(s, i)
    for l in ls:
        settle(l, how, why)
    follow.follow_end(i, "answered" if how == "done" else "dismissed", why)
    for l in ls:
        store.event(l["task"], f"point {l['state']}", f"{l['text']} ({why})", by="main" if agent else "you")
        if l.get("oncall") and not agent:
            modules.point_done(l)  # only the user's own click answers a draft of the agent


def loose_open(s):
    return sorted(
        (l for l in s.get("loose", {}).values() if l["state"] == "open"), key=lambda l: (-l["ts"], int(l["id"][1:]))
    )


def loose_note(l):
    if not l["unsent"]:
        return ""
    d = l.get("draft")
    return (
        ""
        if d and not d.get("gone")
        else "No longer in your drafts, and no matching sent message was found"
        if d
        else "Not matched to one of your current drafts"
    )


def loose_line(l, n=400):
    return (
        f"{l['id']:<4} {l['customer']} / {l['title'][:50]} ({l['task']}, {time.strftime('%d %b', time.localtime(l['ts']))}){' [unsent draft]' if l['unsent'] else ''}{' [waits for ' + l['who'] + ']' if l.get('who') else ''}{time.strftime(' [back %d %b]', time.localtime(l.get('day'))) if l.get('day') else ' [no day]'}{' [' + l['about'] + ']' if l.get('about') else ''}: {' '.join(l['text'].split())[:n]}"
        + "".join(f"\n       {x}" for x in l["links"][:2])
        + (f"\n       {loose_note(l)}" if loose_note(l) and l["state"] == "open" else "")
    )


def settle(l, how, why=""):
    now = int(time.time())
    l.update(state=how, ended=now, why=store.clean(why))
    l["log"].append([now, f"{how}{': ' + l['why'] if why else ''}"[:300]])


def cmd_points(a):
    if a.do == "list":
        s = store.peek_state()
        rows = [l for l in loose_open(s) if not (a.undated and (l.get("day") or l.get("oncall")))]
        print("\n".join(map(loose_line, rows)) or "No open points.")
        if a.all:
            print("\nSETTLED")
            [
                print(
                    f"{loose_line(l, 160)}\n       {l['state']} {time.strftime('%d %b %H:%M', time.localtime(l['ended']))}{': ' + l['why'] if l['why'] else ''}"
                )
                for l in sorted(
                    (l for l in s.get("loose", {}).values() if l["state"] != "open"), key=lambda l: -l["ended"]
                )
            ]
        if e := store.load(f"{store.ROOT}/view/sources.json", {}).get("errors", {}).get("drafts check"):
            print(f"Drafts could not be checked: {e}")
        return
    if not a.ref:
        store.die("Which one? `crew points` lists them.")
    by = "main" if store.by_agent() else "you"
    day = None if a.on in (None, "none") else views.when(a.on)
    said = []
    with store.state() as s:
        if a.do == "add":
            t = tasks.find(s, a.task or store.die("--task: which task left it open?"))
            l = add_loose(s, t, a.ref, a.link)
            if not l:
                store.die("That task already has this point.")
            said = [l]
        else:
            said = [s.get("loose", {}).get(x) or store.die(f"No open point {x}.") for x in a.ref.split(",")]
            for l in said:
                if a.do == "back":
                    l.update(state="open", ended=None, why="", **({"keep": True} if l.get("oncall") else {}))
                    l["log"].append([int(time.time()), "put back"])
                elif a.do != "set":
                    settle(l, {"done": "done", "remove": "removed"}[a.do], a.why or "")
        for l in said:
            if a.on:
                l.update(day=day, handed=False)
            if a.who is not None:
                l["who"] = store.clean(a.who)
            if a.about is not None:
                l["about"] = store.clean(a.about)[:80]
            if by == "you" and a.do != "add":
                what = {"done": "done", "remove": "removed, not needed", "back": "open again"}.get(a.do) or (
                    "changed"
                    + (
                        f", back on {time.strftime('%A %d %B', time.localtime(day))}"
                        if day
                        else ", without a day"
                        if a.on
                        else ""
                    )
                    + (f", waits for {l['who']}" if a.who else "")
                )
                inbox.did(
                    s,
                    l["id"],
                    f"Open point {l['id']} “{' '.join(l['text'].split())[:110]}” ({l['task']}): {what}{': ' + store.clean(a.why)[:200] if a.why and a.do != 'set' else ''}.",
                    undo=a.do == "back",
                )
    for l in said:
        if l.get("oncall") and by == "you" and a.do in ("done", "remove"):
            modules.point_done(l)  # only the user's own click answers a draft of the agent
        if a.do != "set":
            store.event(
                l["task"],
                f"point {'added' if a.do == 'add' else l['state'] if a.do != 'back' else 'put back'}",
                l["text"] + (f" ({l['why']})" if l["why"] else ""),
                by=by,
            )
        print(
            loose_line(l, 120)
            if a.do in ("set", "add")
            else f"{l['id']} {'is open again' if a.do == 'back' else l['state']}: {l['text'][:120]}"
        )
    if a.do == "add" and not said[0]["day"] and not a.on:
        print(
            "It has no day. Give it one, or the person it waits for: `crew points set "
            + said[0]["id"]
            + " --on 2027-01-11 --who Sam`."
        )
