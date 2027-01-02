"""The recorder: looks at Herdr after every change, writes down what happened, and starts what is due."""

import argparse, contextlib, datetime as dt, fcntl, json, os, re, subprocess, sys, time
import chats, contract, delivery, follow, leftover, modules, orchestrator, store, tasks, views, window


def adopt(s, term, sid, name, cwd):
    ask = chats.first_prompt(sid)
    if not ask:
        return  # an empty new chat: wait until it has work
    where = (term["labels"].get("where") or "").split(" / ", 1)
    tab = where[1] if len(where) > 1 else ""
    title = tab if tab and not tab.isdigit() and tab != "Claude Code" else name or term.get("title") or "Untitled"
    known = next((t for t in s["tasks"].values() if t["session"] == sid and t["state"] == "closed"), None)
    if known:
        known.update(state="active", terminal=term["address"], ended=None, sent_at=int(time.time()))
        store.event(known["id"], "resumed", "by hand")
        return
    t = tasks.new_task(
        s,
        customer=where[0] or "Other",
        title=title[:80],
        ask=ask,
        brief="",
        folder=cwd,
        source="adopted",
        session=sid,
        terminal=term["address"],
        model=None,
    )
    st = window.status_of(term)
    t["status"] = st
    t["since"] = int((term.get("status_ms") or time.time() * 1000) / 1000)
    if st == "working":
        t["driver"] = "you"
    store.event(t["id"], "taken over", f"{tasks.label(t)}, as it was ({st})")


def answered_there(t, at):
    """The user typed in the worker's own tab after its question, so that is settled. A worker that wakes up by itself, for example
    when a background job ends, also looks like the user's turn: its question must stay."""
    asked = (t.get("question") or {}).get("ts") or t.get("asked_user") or 0
    if (t.get("needs_you") or t.get("question")) and at > asked:
        t.update(needs_you=None, question=None, options=[], context="")


def observe(s, terms, c):
    now = int(time.time())
    by_term = {t["terminal"]: t for t in s["tasks"].values() if t["state"] == "active" and t.get("terminal")}
    for t in by_term.values():
        term = terms.get(t["terminal"])
        if not term:
            t.update(
                state="closed",
                ended=now,
                terminal=None,
                outcome=t.get("outcome") or "Its tab was closed before an outcome was recorded.",
                needs_you=None,
                question=None,
                outbox=[],
            )
            leftover.keep_open(s, t)
            store.event(t["id"], "closed", "its terminal is gone")
            if t["source"] == "crew" and not t.get("reported"):
                delivery.tell_main(s, f"{t['id']} {tasks.label(t)}: its terminal closed before it reported.")
            continue
        st, old = window.status_of(term), t.get("status")
        title = re.sub(r"^[^\w(\[]+", "", term.get("title") or "")
        if title and title != "Claude Code":
            t["doing"] = title
        if st == old:
            continue
        if st is None and now - t["since"] < 60:
            continue  # still starting
        t["status"] = st
        t["since"] = now
        if old == "working" and t.get("driver") == "you":
            said, at = chats.last_asked(t.get("session"))
            if said and at > t.get("asked_at", 0):
                t["asked_at"] = at
                store.event(t["id"], "you asked", said)
            answered_there(t, at)
        if st == "working" and old != "blocked":
            t["driver"] = "main" if t.get("expect", 0) >= now else "you"
            t["expect"] = t["launching"] = 0
            t["turn_at"] = now
            if t["driver"] == "you":
                t["review"] = False
                if t.get("needs_you") or t.get("question"):
                    answered_there(t, chats.last_asked(t.get("session"))[1])
            store.event(t["id"], "working", by=t["driver"])
        elif st == "working":
            store.event(t["id"], "continued")
        elif st == "blocked":
            t["blocked_at"] = now
            store.event(t["id"], "blocked", "waiting for an answer in its terminal")
            if t["driver"] != "you":
                delivery.tell_main(
                    s,
                    f"{t['id']} {tasks.label(t)} is stopped on a prompt in its own terminal. Read it with `crew peek {t['id']}`, and tell the user what it asks in one line. It is in the Inbox already; only they answer it, in that tab.",
                )
        elif st in ("done", "idle") and old in ("working", "blocked"):
            store.event(t["id"], "stopped")
            if t["driver"] == "you":
                t["user_end"] = now
            elif t.get("reported", 0) < t.get("turn_at", 0):
                t["review"] = True
                delivery.tell_main(
                    s, f"{t['id']} {tasks.label(t)} stopped without a report. Read it with `crew peek {t['id']}`."
                )
        elif st is None or st == "error":
            store.event(t["id"], "agent exited" if st is None else "error")
    if c.get("adopt"):
        for addr, term in terms.items():
            if (
                term.get("parent")
                or "herdr.space" not in term["labels"]
                or term["labels"].get("crew.role")
                or not isinstance(term.get("status"), dict)
            ):
                continue
            if (term["status"].get("app") or "") != "claude-code":
                continue
            sid, name, cwd = chats.session_of(term)
            if not sid or (cwd or "").rstrip("/") == store.ROOT:
                continue
            t = by_term.get(addr)
            if t and t["state"] == "active":
                if t["session"] == sid:
                    continue
                if t["source"] == "crew":
                    t["session"] = sid
                    continue
                if not chats.first_prompt(sid):
                    continue
                t.update(
                    state="closed",
                    ended=now,
                    terminal=None,
                    outcome=t.get("outcome") or "A new chat was started in its terminal.",
                )
                leftover.keep_open(s, t)
                store.event(t["id"], "closed", "new chat in the same terminal")
            elif any(x.get("launching", 0) > now - 120 and x["session"] == sid for x in s["tasks"].values()):
                continue
            adopt(s, term, sid, name, cwd)


def start_again(s, terms, now):
    """A task that was to start and has no tab: its start was cut off. Its tab may be there already, else it starts once more, and then the user hears of it.
    Returns the ones to start."""
    out = []
    for t in s["tasks"].values():
        if (
            t["state"] != "active"
            or t.get("terminal")
            or t["source"] != "crew"
            or not t.get("launching")
            or t.get("needs_you")
            or now - t["launching"] < 180
        ):
            continue
        there = next((n for n, x in terms.items() if t.get("session") and chats.session_of(x)[0] == t["session"]), None)
        if there:
            t.update(terminal=there, since=int(now), status=None)
            store.event(t["id"], "started", "its tab was found again")
        elif t.get("again"):
            t.update(
                needs_you="Could not start: its tab never opened, twice.",
                launching=0,
                since=int(now),
                asked_user=int(now),
            )
            store.event(t["id"], "error", "could not start, twice")
        else:
            t.update(again=int(now), launching=int(now))
            store.event(t["id"], "queued", "its start was cut off, so it starts once more")
            out.append(t["id"])
    return out


def list_tasks(s):
    """Open tasks for Herdr's own search (it reads every mod's `palette` when it opens): typing c36 or a title finds the task."""
    path = f"{store.APP}/mods/orchestra-tasks/mod.json"
    d = {
        "place": "none",
        "palette": [
            {
                "title": f"{t['id']} {t['title']}",
                "group": "Task",
                "command": "agent.focus",
                "args": {"terminal": t["terminal"]},
                "words": t["customer"],
            }
            for t in s["tasks"].values()
            if t["state"] == "active" and t.get("terminal")
        ],
    }
    if store.load(path, None) != d:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        store.save(path, d)


def tick(mem):
    """One look. True when Herdr answered."""
    terms = window.snapshot()
    if terms is None:
        return False
    c = store.config()
    now = time.time()
    if store.CONFIG not in store.WARNED and mem.get("config") != (
        mark := os.stat(store.CONFIG).st_mtime_ns if os.path.exists(store.CONFIG) else 0
    ):
        mem["config"] = mark
        with contextlib.suppress(OSError):
            os.makedirs(f"{store.ROOT}/backup", exist_ok=True)
            store.save(store.last_of(store.CONFIG), store.load(store.CONFIG, {}), 2)
    with store.state() as s:
        observe(s, terms, c)
        if now - mem.get("listen", 0) > 5:
            mem["listen"] = now
            chats.listen(s)
        ready = [
            t["id"]
            for t in s["tasks"].values()
            if t["state"] == "active"
            and t.get("outbox")
            and (not delivery.hands_off(t) or (t.get("waits") or {}).get("now"))
            and t.get("status") in ("idle", "done", "working")
        ]
        queue = sorted(
            (t for t in s["tasks"].values() if t["state"] == "queued"),
            key=lambda t: (not t.get("urgent"), t["created"]),
        )
        start = queue[0]["id"] if queue and tasks.busy(s) < c["max_working"] else None
        if start:
            s["tasks"][start].update(state="active", launching=int(now))
        starts = [*([start] if start else []), *start_again(s, terms, now)]
        over = [
            t["id"]
            for t in s["tasks"].values()
            if t.get("kind")
            and t["state"] == "active"
            and t.get("finished", 0) >= t.get("turn_at", 0) > 0
            and t.get("status") in ("idle", "done")
            and not delivery.hands_off(t)
        ]
        m = s["main"]
        mt = terms.get(m["terminal"]) if m else None
        if mt:
            st = window.status_of(mt)
            if st != m.get("status") or st == "working":
                m["status"], m["active"] = st, int(now)
        orchestrator.weekly_look(s, now)
    delivery.check_posts(terms, mem)
    orchestrator.to_main(m, mt, mem)
    # A group can change with time alone (a question nobody picked up).
    if now - mem.get("render", 0) > 30:
        mem["render"] = now
        views.render(store.peek_state())
    follow.read_prompts(mem)
    for tid in ready:
        texts = store.peek_state()["tasks"][tid]["outbox"]
        if texts:
            delivery.deliver(
                tid,
                "\n\n".join(texts),
                force=bool((store.peek_state()["tasks"][tid].get("waits") or {}).get("now")),
                mem=mem,
                held=len(texts),
            )
    with contextlib.suppress(OSError):
        list_tasks(store.peek_state())
        modules.show_pages()
        modules.place_pages()
    if now - mem.get("points_at", 0) > 60:
        mem["points_at"] = now
        modules.feed_points()
    for tid in starts:
        tasks.launch(tid)
    if over and now - mem.get("over", 0) > 60:
        mem["over"] = now
        [
            store.sh(sys.executable, "-I", store.CREW, "close", tid) for tid in over
        ]  # what a module asked for ends by itself
    for job, every in (("fetch", c.get("fetch_minutes", 5) * 60), ("cost", 60), ("sort", 60), ("corrections", 600)):
        p = mem.get(job)
        if (p is None or p.poll() is not None) and now - mem.get(job + "_at", 0) > every:
            mem[job + "_at"] = now
            mem[job] = subprocess.Popen(
                [sys.executable, "-I", store.CREW, job, *(["tick"] if job in ("sort", "corrections") else [])],
                stdin=subprocess.DEVNULL,
            )
    if not m:
        return True
    # The orchestrator's terminal is gone, or it is a bare shell after a restart: bring the chat back.
    if not mt or (window.status_of(mt) is None and now - m["started"] > 90 and now - m["active"] > 90):
        if now - mem.get("revive", 0) > 300:
            mem["revive"] = now
            term, old = orchestrator.start_main(resume=m["session"])
            print("orchestrator brought back in", term, flush=True)
            if mt:
                store.sh("hc", "kill", m["terminal"])
        return True
    orchestrator.point_layout(m["terminal"])
    gone = now - m["active"] > c["away_hours"] * 3600
    if (
        c.get("auto_fresh")
        and gone
        and dt.date.fromtimestamp(m["started"]) < dt.date.today()
        and time.localtime().tm_hour >= 4
        and window.status_of(mt) in ("idle", "done")
    ):
        # Someone may be typing right now: only switch when its screen has not changed for a minute.
        screen = store.sh("hc", "read", "--lines", "0", m["terminal"]).stdout
        if mem.get("screen") != screen:
            mem["screen"], mem["still"] = screen, now
        elif now - mem["still"] > 60:
            mem.pop("screen")
            orchestrator.cmd_fresh(argparse.Namespace(force=False))
    return True


def cmd_recorder(a):
    """Wakes on every Herdr change, when a `crew` command or the panel changed the state, every 15 seconds for what only time changes, and every 5 while a
    message waits: Herdr says nothing when a text leaves an input box."""
    import select

    own = open(f"{store.ROOT}/.recorder", "a+")
    try:
        fcntl.flock(own, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        store.die("A recorder is already running.")
    with contextlib.suppress(OSError):
        store.shorten(f"{store.ROOT}/logs/recorder.log")
    print("recorder started", time.strftime("%F %T"), flush=True)
    os.chmod(store.ROOT, 0o700)
    good = time.time()

    def pulse(bad):
        """For the window and `crew status`: when the last look went well, and what is wrong."""
        own.seek(0)
        own.truncate()
        own.write(json.dumps({"at": int(good), "bad": store.clean(bad)[:300] if bad else None}))
        own.flush()

    mem, p = {}, None
    changed = lambda: os.stat(store.STATE).st_mtime_ns if os.path.exists(store.STATE) else 0
    while True:
        if p is None or p.poll() is not None:
            p = subprocess.Popen(
                ["hc", "events", "--json"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL
            )
            os.set_blocking(p.stdout.fileno(), False)
        try:
            there = tick(mem)
            good = time.time() if there else good
            pulse("; ".join(store.WARNED.values()) or (None if there else "Herdr does not answer"))
            s = store.peek_state()
        except (Exception, SystemExit) as e:
            import traceback

            traceback.print_exc()
            sys.stderr.flush()
            pulse(f"{type(e).__name__}: {e}")
            time.sleep(5)
            continue
        left = bool(
            s["outbox"] or s.get("asks") or any(t.get("outbox") for t in s["tasks"].values() if t["state"] == "active")
        )
        mark, end = changed(), time.time() + (5 if left else 15)
        while not select.select([p.stdout], [], [], 0.5)[0] and changed() == mark and time.time() < end:
            pass
        time.sleep(0.7)  # let a burst settle
        try:
            while os.read(p.stdout.fileno(), 1 << 20):
                pass
            p.kill()
            p.wait()
            time.sleep(2)  # end of stream: core restarted
        except BlockingIOError:
            pass


def cmd_status(a):
    """Is all well: the recorder, the files, the last reads."""
    s = store.peek_state()
    c = store.config()
    now = time.time()
    up = window.recording()
    d = {}
    with contextlib.suppress(ValueError):
        d = store.load(f"{store.ROOT}/.recorder", {})
    old = now - d["at"] if d.get("at") else None
    print(
        "recorder:",
        "NOT running. Start it: crew restart"
        if not up
        else f"running, but its last good look was {views.ago(d['at'])} ago"
        if old and old > 120
        else "running",
    )
    if d.get("bad") and up:
        print("! " + d["bad"])
    print("orchestrator:", (s["main"] or {}).get("terminal") or "none")
    print("adopts agents:", bool(c.get("adopt")))
    print(
        f"working: {tasks.busy(s)} of {c['max_working']}, queued: {sum(t['state'] == 'queued' for t in s['tasks'].values())}"
    )
    ps, bad = modules.read_pages()
    for p in ps:
        for key, right in (("feed", contract.feed), ("rows", contract.rows)):
            if p.get(key) and (got := modules.feed_of(p, key)) is not None and (wrong := right(got)):
                bad.setdefault(p["mod"], []).append(f"its {key}: {'; '.join(wrong[:3])}")
    for mod, why in bad.items():
        print(f"! Module {mod}: {'; '.join(why)}")
    v = store.load(f"{store.ROOT}/view/sources.json", {})
    for name, at in sorted((v.get("at") or {}).items()):
        print(
            f"{name}: read {views.ago(at)} ago"
            + (f". ! The last try failed: {v['errors'][name]}" if (v.get("errors") or {}).get(name) else "")
        )


def cmd_restart(a):
    """Starts the recorder again. Workers and chats go on: they do not depend on it."""
    r = store.sh("launchctl", "kickstart", "-k", f"gui/{os.getuid()}/me.crew.recorder")
    if r.returncode:
        store.die(
            f"The recorder did not start: {(r.stderr or r.stdout).strip()[:300]}. Install it again: ./module install crew"
        )
    print("The recorder starts again.")
