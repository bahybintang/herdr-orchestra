"""The reads every few minutes: the modules, then Slack. One at a time, never a write, no AI. And what chats cost."""
import fcntl, json, os, re, signal, subprocess, time
import drafts, follow, modules, reviews, slack, sorter, store

def reads():
    """What one round reads: the modules that ask for it in their mod.json, then crew's own."""
    return {**{p["id"]: p["title"] for p in modules.pages() if p.get("read")}, **({"slack": "Slack"} if slack.slack_on() else {})}
FETCH_MAX = 170  # seconds for one whole read; the panel stops waiting a little later (refresh.js)

class Late(BaseException): """The read took too long, or was told to stop. Not an Exception, so that no single source swallows it."""

def cmd_fetch(a):
    """One read at a time. view/fetch.json says what runs, for the panel. Who asks for everything while that runs already gets that result."""
    path = f"{store.ROOT}/view/fetch.json"
    with open(f"{store.ROOT}/view/.fetch.lock", "w") as l:
        try: fcntl.flock(l, fcntl.LOCK_EX | fcntl.LOCK_NB); d = {}
        except OSError: fcntl.flock(l, fcntl.LOCK_EX); d = store.load(path, {})
        if a.only or d.get("only") or not d.get("end"):  # nothing ran, or not everything, or it died half-way
            d = {"pid": os.getpid(), "start": time.time(), "only": a.only, "now": None, "failed": {}, "end": None}
            def say(name): d["now"] = name; store.save(path, d)
            def late(*_): raise Late()
            old = {n: signal.signal(n, late) for n in (signal.SIGALRM, signal.SIGTERM)}; signal.alarm(FETCH_MAX)
            try: d["failed"] = fetch(a.only, say)
            except Late: d["failed"] = late_read(a.only, d["now"])
            except Exception as e: d["failed"] = {"all": store.clean(str(e))[:200]}; raise
            finally:
                signal.alarm(0); [signal.signal(n, h) for n, h in old.items()]
                d.update(now=None, end=time.time()); store.save(path, d)
    if d["failed"]: store.die("\n".join(f"Could not read {reads().get(n, n)}: {why}" for n, why in d["failed"].items()))

def read_module(p, fresh=False):
    """Lets one module read. Returns its open things for the Inbox, or None when it brings none there."""
    r = modules.program([*p["read"], *(["--fresh"] if fresh else [])], timeout=FETCH_MAX)
    if r.returncode: raise RuntimeError((r.stderr or r.stdout).strip() or "it did not work")
    if not (p.get("rows") or {}).get("inbox"): return None
    d = modules.feed_of(p, "rows")
    if d is None: raise RuntimeError("its list cannot be read")
    return [x for x in d.get("open") or [] if x.get("key") and x.get("title")]

def late_read(only, at):
    """What was not read when the time was up: the one that hung, and those after it."""
    known = reads(); names = [only] if only else list(known); left = names[names.index(at):] if at in names else []; path = f"{store.ROOT}/view/sources.json"; out = store.load(path, {})
    bad = {n: f"no answer within {FETCH_MAX // 60} minutes" if n == at else f"not read, {known.get(at, at)} took too long" for n in left} or {"the rest": "it took too long"}
    out.setdefault("errors", {}).update({n: w for n, w in bad.items() if n in known}); store.save(path, out); return bad

def fetch(only, say=lambda name: None):
    """Lets the modules read (each keeps its own data), and reads Slack. Never writes to them and uses no AI. Returns what could not be read, and why."""
    path = f"{store.ROOT}/view/sources.json"; out = store.load(path, {}); out.setdefault("errors", {}); out.setdefault("at", {}); failed = {}
    for k in [k for k in out["at"] if k not in reads()]: out["at"].pop(k); out["errors"].pop(k, None)  # its module is off
    for name, fn in ((n, f) for n, f in (*((p["id"], lambda p=p: read_module(p, fresh=bool(only))) for p in modules.pages() if p.get("read")), *([("slack", lambda: slack.fetch_slack(store.peek_state()))] if slack.slack_on() else [])) if not only or n == only):
        say(name)
        try: got = fn()
        except Exception as e: failed[name] = out["errors"][name] = store.clean(str(e))[:200] or "no reason given"; store.save(path, out); continue
        out["errors"].pop(name, None); out["at"][name] = int(time.time())
        with store.state() as s:
            seen = s.setdefault("seen", {}); box = s.setdefault("inbox", {})
            if name != "slack" and got is not None:  # None: a module that brings nothing in the Inbox
                if name in seen:
                    for x in got:
                        if x["key"] not in seen[name]: follow.add_item(s, name, x["title"], who=store.clean(x.get("who")), ask=store.clean(x.get("ask")), key=x["key"], links=[x["link"]] if re.match(r"https?://", x.get("link") or "") else [])
                keys = {x["key"] for x in got}; seen[name] = sorted(set(seen.get(name, [])) | keys)
                for i in box.values():
                    if i["source"] == name and i["state"] == "open" and i["key"] not in keys: i.update(state="done elsewhere", ended=int(time.time()))
            elif name == "slack":
                me, mine, msgs, names, upto, robots, bad = got; s["slack_me"] = me; s["slack_names"] = names; s["slack_bots"] = robots; last = seen.get("slack", time.time() - 86400)
                for m in sorted(msgs, key=lambda m: m["ts"]):
                    if not m.get("fields"): continue
                    same = [i for i in box.values() if i["state"] == "open" and i.get("thread") == m["thread"]]  # a group message never replaces one meant for the user
                    old = next((i for i in same if bool(i.get("groups")) == bool(m["groups"])), None) or (same[0] if same and not m["groups"] else None)
                    if old:
                        if m["ts"] >= old["ts"]:
                            if m["key"] != old["key"]: old.update(need=None, until=None, got=int(time.time()))
                            old.update(m["fields"], key=m["key"], ts=int(m["ts"]))
                    elif m["new"]: follow.add_item(s, "slack", m["fields"].pop("title"), key=m["key"], thread=m["thread"], ts=int(m["ts"]), **m["fields"])
                seen["slack"] = max([last] + [m["ts"] for m in msgs if not m["groups"]])
                seen["slack_groups"] = {g: max(ts, seen.get("slack_groups", {}).get(g, 0)) for g, ts in upto.items()}
                if bad: failed["slack"] = out["errors"]["slack"] = store.clean("only messages to your groups, direct mentions are fine. " + "; ".join(bad))[:200]
                for i in box.values():
                    if i["source"] == "slack" and i["state"] == "open" and mine.get(tuple(i["thread"]), 0) > i["ts"]: i.update(state="you replied", ended=int(time.time()))
            for k in [k for k, i in box.items() if i["state"] != "open" and (i.get("ended") or 0) < time.time() - 60 * 86400]: del box[k]
        store.save(path, out)  # each page has its news as soon as it is there
    if only in (None, "slack"): say("checks")
    for name, fn in (("drafts", drafts.check_drafts), ("pr requests", reviews.clear_prs)) if only in (None, "slack") else ():
        try: bad = fn()
        except Exception as e: bad = str(e)
        if bad: out["errors"][name] = store.clean(bad)[:200]
        else: out["errors"].pop(name, None)
    store.save(path, out); return failed

def cmd_cost(a):
    """What each open task cost: the module that knows prices works it out from the chats, and shows it under these names. Without such a module there are no costs."""
    s = store.peek_state(); day = (store.load(sorter.SORTED, {"days": {}})["days"].get(time.strftime("%Y-%m-%d")) or {}).get("usd", 0); p = next((p for p in modules.pages() if p.get("cost")), None)
    if not p: store.save(f"{store.ROOT}/view/costs.json", {"tasks": {}}); return
    items = [{"id": "main", "group": "Today", "name": "The orchestrator's chat", "sub": "Since it started", "icon": "diamond", "sessions": [m["session"] for m in s["mains"][-3:] if m.get("session")]}]
    for t in s["tasks"].values():
        if t.get("session") and (t["state"] == "active" or (t.get("ended") or 0) > time.time() - 2 * 86400):
            items.append({"id": t["id"], "sessions": [t["session"]], **({"group": "Open tasks", "name": t["title"], "sub": f"{t['customer']}, {t['id']}", "space": t["customer"]} if t["state"] == "active" else {})})
    r = subprocess.run([os.path.expanduser(p["cost"][0]), *p["cost"][1:]], input=json.dumps({"items": items, "more": day}), capture_output=True, text=True, timeout=300)
    if r.returncode: store.die(store.clean(r.stderr or r.stdout).strip()[:200] or "The costs could not be worked out.")
    d = json.loads(r.stdout); main = d["items"].pop("main", 0); store.save(f"{store.ROOT}/view/costs.json", {"tasks": d["items"], "today": d["today"], "main": main, "sort": round(day, 2)})
