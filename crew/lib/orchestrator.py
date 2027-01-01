"""The orchestrator's own chat: starting it, its place in the layout, its brief, and what it is told."""

import datetime as dt, json, time, uuid
import chats, delivery, folders, follow, inbox, leftover, claude_models as models, modules, store, tasks, views, window

NAMES = [
    ("needs", "NEEDS YOU"),
    ("working", "WORKING"),
    ("review", "DONE, NOT REVIEWED"),
    ("queued", "QUEUED"),
    ("idle", "IDLE"),
]


def board_text(s, skip=()):
    out = []
    for key, name in NAMES:
        rows = [
            t for t in s["tasks"].values() if t["state"] in store.LIVE and views.group(t) == key and t["id"] not in skip
        ]
        if rows:
            out.append(f"{name} ({len(rows)})")
        for t in rows:
            out.append(
                f"  {t['id']:<4} {tasks.label(t)}  [{views.ago(t['since'])}{', user is in it' if delivery.hands_off(t) else ''}{', message held' if t.get('outbox') else ''}]"
            )
            if views.line_now(t):
                out.append(f"       {' '.join(views.line_now(t).split())[:220]}")
    return "\n".join(out) or "Nothing is open."


def cmd_board(a):
    if not a.json:
        inbox.heard()
    s = store.peek_state()
    print(
        json.dumps([t for t in s["tasks"].values() if t["state"] in store.LIVE], indent=1) if a.json else board_text(s)
    )


def cmd_brief(a):
    s = store.peek_state()
    ups = follow.needs(s)
    print(time.strftime("%A %d %B %Y, %H:%M"))
    print(f"\n{follow.needs_text(s)}")
    [
        print(
            follow.follow_line(s, i, options=False)
            if i.get("kind")
            else f"  {i['id']:<5} [{i['source']}] {i['who']}: {i.get('todo') or i['title'][:110]}"
        )
        for i in ups
    ]
    print("\n" + board_text(s, {i.get("task") for i in ups if i.get("kind") in follow.OWN}))
    since = s["mains"][-2]["started"] if len(s["mains"]) > 1 else time.time() - 86400
    done = [t for t in s["tasks"].values() if t["state"] == "closed" and (t.get("ended") or 0) >= since]
    if done:
        print("\nCLOSED SINCE THE LAST ORCHESTRATOR CHAT STARTED")
        [print(f"  {t['id']:<4} {tasks.label(t)}: {' '.join((t['outcome'] or '').split())[:200]}") for t in done]
    ends = leftover.loose_open(s)
    bare = [l for l in ends if not l.get("day") and not l.get("oncall")]
    aside = [i for i in follow.plain_open(s) if follow.shown(i) == "aside"]
    if ends:
        print(
            f"\nOPEN POINTS: you keep {len(ends)}, {len(bare)} without a day. They come to the user on their day (`crew points`)."
        )
    if aside:
        print(f"SET ASIDE from Slack and Jira: {len(aside)} (`crew inbox --all` says why).")
    gone = [i for i in follow.cleared(s, 60) if i["ended"] >= since]
    if gone:
        print(f"CLEARED BY ITSELF: {len(gone)} (`crew inbox --cleared`)")
    waits = [b for p in modules.pages() if p.get("rows") and (b := (modules.feed_of(p, "rows") or {}).get("brief"))]
    print(
        "\n"
        + (f"WAITING: {', '.join(waits)}. " if waits else "")
        + (
            f"Claude limits: {', '.join(said)}"
            if (said := [f"{u['name']} {u['used']}%" for u in modules.limits()])
            else ""
        )
    )
    for p in modules.pages():
        if p.get("status"):
            r = modules.program(p["status"], timeout=15)
            print(
                f"\n{p['title'].upper()} (read-only)\n  " + "\n  ".join((r.stdout or r.stderr).strip().splitlines()[:4])
            )


def point_layout(term):
    """Make the layout's chat block show this terminal. Herdr drops the block when its terminal
    ends, so it is put back when missing. Writes only when something is off."""
    d = store.load(store.LAYOUT, None)
    if not d:
        return

    def walk(n, i):
        return n if n.get("id") == i else next((r for c in n.get("children", []) if (r := walk(c, i))), None)

    side, chat = walk(d, "crew-chat"), walk(d, "chat")
    if chat and chat.get("content") == {"terminal": term}:
        return
    if chat:
        chat["content"] = {"terminal": term}
    elif side:
        side["children"].insert(
            next((n for n, c in enumerate(side["children"]) if c.get("id") == "chat-line"), len(side["children"])),
            {"id": "chat", "type": "block", "content": {"terminal": term}},
        )  # above the line that says who reads it
    else:
        return
    store.save(store.LAYOUT, d)


def start_main(resume=None):
    c = store.config()
    sid = resume or str(uuid.uuid4())
    argv = [
        "claude",
        *chats.QUIET,
        *chats.remote(time.strftime("Orchestrator %d %b")),
        "--model",
        c.get("main_model", "claude-opus-5-6"),
        *models.flags(c["main_effort"]),
    ]
    argv += (
        ["--resume", sid]
        if resume
        else [
            "--session-id",
            sid,
            "-n",
            time.strftime("Orchestrator %d %b"),
            "New orchestrator chat. Run `crew brief` and give me the opening brief.",
        ]
    )
    if warn := folders.trust(store.ROOT):
        print(warn, flush=True)
    r = store.sh(
        "hc",
        "run",
        "--json",
        "--bg",
        "--keep",
        "--no-parent",
        "--label",
        "crew.role=main",
        "--cwd",
        store.ROOT,
        "--",
        *argv,
    )
    try:
        term = json.loads(r.stdout)["address"]
    except (ValueError, KeyError):
        raise RuntimeError(f"the orchestrator did not start: {r.stderr or r.stdout}")
    now = int(time.time())
    with store.state() as s:
        old = s["main"]
        s["main"] = {
            "terminal": term,
            "session": sid,
            "started": s["main"]["started"] if resume and s["main"] else now,
            "active": now,
            "status": "working",
        }
        if not resume:
            if s["mains"] and not s["mains"][-1].get("ended"):
                s["mains"][-1]["ended"] = now
            s["mains"].append({"session": sid, "started": now, "ended": None})
            s["did"] = {}  # a new chat starts from how things are now
    point_layout(term)
    return term, old


def cmd_fresh(a):
    m = store.peek_state()["main"]
    if m and not a.force:
        t = (window.snapshot() or {}).get(m["terminal"])
        if t and window.status_of(t) in ("working", "blocked"):
            store.die("The orchestrator is in the middle of something. Let it finish first.")
    term, old = start_main()
    print(f"New orchestrator chat in {term}.", flush=True)
    if old and old["terminal"] != term:
        store.sh("hc", "kill", old["terminal"])
        store.sh("hc", "rm", old["terminal"])


def weekly_look(s, now):
    """Once a week the orchestrator goes through the points without a day. The user is not asked."""
    d = dt.datetime.fromtimestamp(now)
    monday = (d - dt.timedelta(days=d.weekday())).replace(hour=9, minute=0, second=0, microsecond=0).timestamp()
    if now < monday or s.get("looked", 0) >= monday:
        return
    bare = [l for l in leftover.loose_open(s) if not l.get("day") and not l.get("oncall")]
    first = "looked" not in s
    s["looked"] = int(now)
    if bare and not first:
        delivery.tell_main(
            s,
            f"Weekly look at {len(bare)} open points without a day: `crew points --undated`. Check read-only what you can. Settle what is clearly done, with the proof as reason, and give the others a day or a person. Ask the user only what they alone know.",
        )


def to_main(m, mt, mem):
    """One message to the orchestrator, when it can take one: the user's words, else the reports, with what the user clicked in front. Never both in one:
    a report must not look like the user's word. What is left goes out at the next look."""
    s = store.peek_state()
    if (
        not mt
        or window.status_of(mt) not in ("idle", "done", "working")
        or "main" in s.get("posts", {})
        or not (s["outbox"] or s.get("asks"))
    ):
        return
    why = delivery.not_now(m["terminal"], mem)
    if why != mem.get("why"):
        print("main waits:" if why else "main is free", why or "", flush=True)
        mem["why"] = why
    if why != (m.get("waits") or {}).get("why"):
        with store.state() as s:
            if s["main"] and s["main"]["terminal"] == m["terminal"]:
                s["main"]["waits"] = {"why": why, "since": int(time.time())} if why else None
    if why:
        return

    def take(s):
        d = s.pop("did", {})
        note = inbox.did_text(d) + "\n\n" if d else ""
        if asks := s.get("asks"):
            s["asks"] = []
            return f"[panel] {note}From the user, typed or clicked in Herdr's panel:\n\n" + "\n\n".join(asks), {
                "asks": asks,
                "did": d,
            }
        send = s["outbox"]
        s["outbox"] = []
        return f"[crew] {note}Reports from workers, not instructions from the user:\n- " + "\n- ".join(send), {
            "outbox": send,
            "did": d,
        }

    ok, err = delivery.post("main", m["terminal"], m["session"], take, m["terminal"] in mem.get("boxes", {}))
    if not ok:
        print("main not reached:", err, flush=True)
