"""The reads every few minutes: each module that has a `read`, then the checks. One at a time, never a write, no AI. And what chats cost."""

import fcntl, json, os, re, signal, subprocess, time
import checks, follow, modules, proof, sorter, store


def reads():
    """What one round reads: the modules that ask for it in their mod.json."""
    return {p["id"]: p["title"] for p in modules.pages() if p.get("read")}


FETCH_MAX = 170  # seconds for one whole read; the panel stops waiting a little later (refresh.js)


class Late(BaseException):
    """The read took too long, or was told to stop. Not an Exception, so that no single source swallows it."""


def cmd_fetch(a):
    """One read at a time. view/fetch.json says what runs, for the panel. Who asks for everything while that runs already gets that result."""
    path = f"{store.ROOT}/view/fetch.json"
    with open(f"{store.ROOT}/view/.fetch.lock", "w") as l:
        try:
            fcntl.flock(l, fcntl.LOCK_EX | fcntl.LOCK_NB)
            d = {}
        except OSError:
            fcntl.flock(l, fcntl.LOCK_EX)
            d = store.load(path, {})
        if a.only or d.get("only") or not d.get("end"):  # nothing ran, or not everything, or it died half-way
            d = {"pid": os.getpid(), "start": time.time(), "only": a.only, "now": None, "failed": {}, "end": None}

            def say(name):
                d["now"] = name
                store.save(path, d)

            def late(n, _):
                raise Late("stopped" if n == signal.SIGTERM else "")

            old = {n: signal.signal(n, late) for n in (signal.SIGALRM, signal.SIGTERM)}
            signal.alarm(FETCH_MAX)
            try:
                d["failed"] = fetch(a.only, say)
            except Late as e:
                d["failed"] = late_read(a.only, d["now"], bool(str(e)))
            except Exception as e:
                d["failed"] = {"all": store.clean(str(e))[:200]}
                raise
            finally:
                signal.alarm(0)
                [signal.signal(n, h) for n, h in old.items()]
                d.update(now=None, end=time.time())
                store.save(path, d)
    if d["failed"]:
        store.die("\n".join(f"Could not read {reads().get(n, n)}: {why}" for n, why in d["failed"].items()))


def read_module(p, fresh=False):
    """Lets one module read. Returns what it has for the Inbox, or None when it brings nothing there."""
    r = modules.program([*p["read"], *(["--fresh"] if fresh else [])], timeout=FETCH_MAX)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip() or "it did not work")
    if not (p.get("rows") or {}).get("inbox"):
        return None
    d = modules.feed_of(p, "rows")
    if d is None:
        raise RuntimeError("its list cannot be read")
    return d


def seen_by(s, name):
    """Under which name the keys of a source are kept that were here once. Before version 1.4.0 `slack` held a time there, which stays, so that an older crew still works after an undo."""
    return name if isinstance(s.setdefault("seen", {}).get(name, []), list) else f"{name}:keys"


def take_things(s, name, d):
    """`open`: things with a state, such as tickets. A new one comes in, one that is gone leaves. What is there at the first read is no news."""
    seen, at = s.setdefault("seen", {}), seen_by(s, name)
    rows = [x for x in d.get("open") or [] if x.get("key") and x.get("title")]
    keys = {x["key"] for x in rows}
    for x in rows if at in seen else []:
        if x["key"] not in seen[at]:
            follow.add_item(
                s,
                name,
                x["title"],
                who=store.clean(x.get("who")),
                ask=store.clean(x.get("ask")),
                key=x["key"],
                links=[x["link"]] if re.match(r"https?://", x.get("link") or "") else [],
            )
    seen[at] = sorted(set(seen.get(at, [])) | keys)
    for i in s.setdefault("inbox", {}).values():
        if i["source"] == name and i["state"] == "open" and i["key"] not in keys:
            i.update(state="done elsewhere", ended=int(time.time()))


def take_news(s, name, d):
    """`news`: messages. Each comes in once; a newer one in the same thread takes the place of the one that is open. One leaves only when `ended` names its thread."""
    seen, at, now = s.setdefault("seen", {}), seen_by(s, name), int(time.time())
    had = set(seen.get(at, []))
    rows = [x for x in d.get("news") or [] if x.get("key") and x.get("title") and x.get("thread") and x.get("ts")]
    mine = lambda: [i for i in s["inbox"].values() if i["source"] == name and i["state"] == "open"]
    s.setdefault("inbox", {})
    for x in sorted((x for x in rows if x["key"] not in had), key=lambda x: x["ts"]):
        same = [i for i in mine() if i.get("thread") == x["thread"]]
        groups = list(x.get("groups") or [])  # a message to a group never replaces one meant for the user
        old = next((i for i in same if bool(i.get("groups")) == bool(groups)), None) or (
            same[0] if same and not groups else None
        )
        f = {
            **{k: store.clean(str(x.get(k) or "")) for k in ("title", "name", "place", "who", "ask", "md")},
            "groups": groups,
            "before": x.get("before") or [],
            "links": [x["link"]] if re.match(r"https?://", x.get("link") or "") else [],
        }
        if not old:
            follow.add_item(s, name, f.pop("title"), key=x["key"], thread=x["thread"], ts=int(x["ts"]), **f)
        elif x["ts"] >= old["ts"]:
            old.update(f, need=None, until=None, got=now, key=x["key"], ts=int(x["ts"]))
    keep = {x["key"] for x in rows}
    seen[at] = sorted(keep | (had & {i.get("key") for i in s["inbox"].values()}))
    if at != name and rows:
        seen[name] = max(seen[name], *(x["ts"] for x in rows))
    ended = {json.dumps(e.get("thread")): e for e in d.get("ended") or [] if isinstance(e, dict) and e.get("ts")}
    for i in mine():
        if (e := ended.get(json.dumps(i.get("thread")))) and e["ts"] > i["ts"]:
            i.update(state=store.clean(str(e.get("how") or "done elsewhere"))[:40], ended=now)


def late_read(only, at, stopped=False):
    """What was not read when the time was up, or when it was told to stop (a restart): the one that ran, and those after it."""
    known = reads()
    names = [only] if only else list(known)
    left = names[names.index(at) :] if at in names else []
    path = f"{store.ROOT}/view/sources.json"
    out = store.load(path, {})
    bad = {
        n: "the read was stopped"
        if stopped
        else f"no answer within {FETCH_MAX // 60} minutes"
        if n == at
        else f"not read, {known.get(at, at)} took too long"
        for n in left
    } or {"the rest": "it was stopped" if stopped else "it took too long"}
    out.setdefault("errors", {}).update({n: w for n, w in bad.items() if n in known})
    store.save(path, out)
    return bad


def fetch(only, say=lambda name: None):
    """Lets the modules read (each keeps its own data) and then check what is open. Never writes to them and uses no AI. Returns what could not be read, and why."""
    path = f"{store.ROOT}/view/sources.json"
    out = store.load(path, {})
    bad = out.setdefault("errors", {})
    at = out.setdefault("at", {})
    failed = {}
    if not only:
        say("proof")
        proof.proof_again(time.time())
    now_on = {*reads(), *(f"{p['id']} check" for p in checks.checkers())}
    for k in {*at, *bad} - now_on:
        at.pop(k, None)
        bad.pop(k, None)  # its module is off
    for p in [p for p in modules.pages() if p.get("read") and (not only or p["id"] == only)]:
        name = p["id"]
        say(name)
        try:
            d = read_module(p, fresh=bool(only))
        except Exception as e:
            failed[name] = bad[name] = store.clean(str(e))[:200] or "no reason given"
            store.save(path, out)
            continue
        bad.pop(name, None)
        at[name] = int(time.time())
        if d is not None:
            if d.get("warn"):
                failed[name] = bad[name] = store.clean(str(d["warn"]))[:200]  # it read a part
            with store.state() as s:
                (take_news if "news" in d else take_things)(s, name, d)
                box = s["inbox"]
                for k in [
                    k
                    for k, i in box.items()
                    if i["state"] != "open" and (i.get("ended") or 0) < time.time() - 60 * 86400
                ]:
                    del box[k]
        store.save(path, out)  # each page has its news as soon as it is there
    if checks.checkers(only or None):
        say("checks")
    for name, why in checks.check(only or None).items():
        bad.pop(f"{name} check", None)
        bad.update({f"{name} check": why} if why else {})
    store.save(path, out)
    return failed


def cmd_cost(a):
    """What each open task cost: the module that knows prices works it out from the chats, and shows it under these names. Without such a module there are no costs."""
    s = store.peek_state()
    day = (store.load(sorter.SORTED, {"days": {}})["days"].get(time.strftime("%Y-%m-%d")) or {}).get("usd", 0)
    look, more = s.get("corrections") or {}, 0
    if time.strftime("%F", time.localtime(look.get("at", 0))) == time.strftime("%F"):
        more = look.get("usd", 0)
    p = next((p for p in modules.pages() if p.get("cost")), None)
    if not p:
        store.save(f"{store.ROOT}/view/costs.json", {"tasks": {}})
        return
    items = [
        {
            "id": "main",
            "group": "Today",
            "name": "The orchestrator's chat",
            "sub": "Since it started",
            "icon": "diamond",
            "sessions": [m["session"] for m in s["mains"][-3:] if m.get("session")],
        }
    ]
    for t in s["tasks"].values():
        if t.get("session") and (t["state"] == "active" or (t.get("ended") or 0) > time.time() - 2 * 86400):
            items.append(
                {
                    "id": t["id"],
                    "sessions": [t["session"]],
                    **(
                        {
                            "group": "Open tasks",
                            "name": t["title"],
                            "sub": f"{t['customer']}, {t['id']}",
                            "space": t["customer"],
                        }
                        if t["state"] == "active"
                        else {}
                    ),
                }
            )
    r = subprocess.run(
        [os.path.expanduser(p["cost"][0]), *p["cost"][1:]],
        input=json.dumps({"items": items, "more": day + more}),
        capture_output=True,
        text=True,
        timeout=300,
    )
    if r.returncode:
        store.die(store.clean(r.stderr or r.stdout).strip()[:200] or "The costs could not be worked out.")
    d = json.loads(r.stdout)
    main = d["items"].pop("main", 0)
    store.save(
        f"{store.ROOT}/view/costs.json", {"tasks": d["items"], "today": d["today"], "main": main, "sort": round(day, 2)}
    )
