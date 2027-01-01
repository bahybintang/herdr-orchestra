"""What a module finds out about the open things of crew (docs/modules.md, Check): an item that can go, a draft that was sent, work for a worker. The module only answers; crew changes its own list."""

import json, os, subprocess, time
import follow, leftover, modules, store, tasks


def checkers(only=None):
    return [
        p
        for p in modules.pages()
        if p.get("check") and (only is None or only in (p["id"], *p["check"].get("after", [])))
    ]  # only: one module was read, or asks for itself


def ask(p, *more, **body):
    """One question to the module, as JSON on its standard input. The answer is JSON too."""
    argv = p["check"]["run"]
    r = subprocess.run(
        [os.path.expanduser(argv[0]), *argv[1:], *more],
        input=json.dumps(body, ensure_ascii=False),
        capture_output=True,
        text=True,
        timeout=150,
    )
    if r.returncode:
        raise RuntimeError(store.clean(r.stderr or r.stdout).strip()[:400] or "it did not work")
    try:
        d = json.loads(r.stdout or "{}")
        assert isinstance(d, dict)
        return d
    except (ValueError, AssertionError):
        raise RuntimeError("its answer cannot be read")


def known(s):
    """What a module gets: the open items that came from modules, the open points about a draft with what their task said, and the tasks that run."""
    points = [l for l in leftover.loose_open(s) if l["unsent"]]
    said = store.events_of({l["task"] for l in points}) if points else {}
    return {
        "items": [
            {
                **{k: i.get(k) for k in ("id", "source", "key", "thread", "ts", "title", "ask", "links")},
                "taken": i.get("pr_task"),
                "taken_key": i.get("pr_key"),
                "keep": bool(i.get("keep")),
            }
            for i in follow.plain_open(s)
            if i["source"] != "note"
        ],
        "points": [
            {
                **{k: l.get(k) for k in ("id", "task", "text", "unsent", "draft")},
                "said": " ".join(e["text"] for e in said.get(l["task"], [])),
            }
            for l in points
        ],
        "tasks": [
            {
                "id": t["id"],
                "title": t["title"],
                "kind": t.get("kind"),
                "prs": t.get("prs") or [],
                "waits": bool(t.get("question") or t.get("needs_you")),
            }
            for t in s["tasks"].values()
            if t["state"] in store.LIVE
        ],
    }


def check(only=None):
    """Asks each module that checks something. Returns {its id: why it did not work}, with None for the ones that did."""
    out = {}
    for p in checkers(only):
        s = store.peek_state()
        d = {}
        try:
            d = ask(p, **known(s))
            use(p, s, d)
            out[p["id"]] = store.clean(str(d.get("error") or ""))[:200] or None
        except Exception as e:
            out[p["id"]] = store.clean(str(e))[:200] or "no reason given"
    return out


def use(p, was, d):
    now = int(time.time())
    gone = d.get("clear") or {}
    points = d.get("points") or {}
    sent = []
    if gone or points:
        with store.state() as s:
            for iid, why in gone.items():
                i = s["inbox"].get(iid)
                why = store.clean(str(why))[:600]
                if not i or i["state"] != "open" or i["key"] != was["inbox"][iid]["key"] or i.get("keep"):
                    continue  # it changed meanwhile, or the user put it back
                i.update(state="cleared", ended=now, waiting=False, cleared=why)
                i["log"].append([now, f"cleared by itself: {why}"[:600]])
                with open(f"{store.ROOT}/logs/cleared.log", "a") as f:
                    f.write(f"{time.strftime('%F %T')} {iid} {i['links'][0] if i['links'] else ''} {why}\n")
            for lid, x in points.items():
                l = s["loose"].get(lid)
                if not l or l["state"] != "open":
                    continue
                l["draft"] = x.get("draft")
                link = x.get("link")
                if link and link not in l["links"]:
                    l["links"].insert(0, link)
                if x.get("sent"):
                    leftover.settle(
                        l, "sent", f"The draft was sent {time.strftime('%d %b %H:%M', time.localtime(x['sent']))}"
                    )
                    sent.append((l["task"], l["text"]))
    for task, text in sent:
        store.event(task, "point sent", text)
    if d.get("start"):
        start(p, d["start"])


def start(p, w):
    """A task that a module asks for, for items of the Inbox that are still as it saw them. It closes by itself when it is done (recorder.py)."""
    with store.state() as s:
        mine = [
            i
            for iid, key in w["items"].items()
            if (i := s["inbox"].get(iid)) and i["state"] == "open" and i["key"] == key and i.get("pr_key") != key
        ]
        if len(mine) != len(w["items"]):
            return None  # its text names them all: the next check asks again
        c = store.config()
        folder = os.path.expanduser(w["folder"])
        os.makedirs(folder, exist_ok=True)
        full = tasks.busy(s) >= c["max_working"]
        t = tasks.new_task(
            s,
            customer=(c["spaces"] or {}).get("own") or "Reviews",
            title=w["title"][:80],
            ask=w["ask"],
            brief=w["brief"],
            folder=folder,
            source="crew",
            kind=p["id"],
            items=[i["id"] for i in mine],
            prs=w.get("prs") or [],
            urgent=False,
            worktree=False,
            model=c["worker_model"],
            effort=c["worker_effort"],
            state="queued" if full else "active",
            launching=0 if full else int(time.time()),
        )
        for i in mine:
            i.update(pr_task=t["id"], pr_key=i["key"])
            i["log"].append([int(time.time()), f"{t['id']} started on it"])
        tid = t["id"]
    store.event(tid, "asked", f"Started by the recorder for {', '.join(i['id'] for i in mine)}", by="recorder")
    if full:
        store.event(tid, "queued")
    else:
        tasks.launch(tid)
    return tid


def the_one(page="prs"):
    return next((p for p in checkers() if p["id"] == page), None) or store.die(
        "The module for pull requests (github-prs) is off or not installed."
    )


def cmd_tidy(a):
    try:
        print(ask(the_one(), "--all", **known(store.peek_state())).get("say") or "Nothing to check.")
    except RuntimeError as e:
        store.die(str(e))


def cmd_pr_done(a):
    """For a pull request worker: the module checks that every PR is handled and adds the check mark; then the item is cleared."""
    s = store.peek_state()
    i = follow.item(s, a.item)
    p = the_one()
    if not a.dry_run:
        t = next(
            (
                t
                for t in s["tasks"].values()
                if t["state"] == "active" and t.get("terminal") and t["terminal"] == os.environ.get("HC_TERMINAL_ID")
            ),
            None,
        )
        if not t or t.get("kind") != "prs" or i["id"] not in t.get("items", []):
            store.die("Only the pull request worker that has this item can do this.")
    if i["state"] not in ("open", "cleared"):
        store.die(f"{i['id']} is not an open item.")
    if not p["check"].get("done"):
        store.die("The module github-prs is older than crew: ./module install github-prs")
    try:
        d = ask(
            {"check": {"run": p["check"]["done"]}},
            *(["--dry-run"] if a.dry_run else []),
            *(x for u in a.pr for x in ("--pr", u)),
            item={k: i.get(k) for k in ("id", "source", "key", "thread", "ts", "title", "ask", "links")},
        )
    except RuntimeError as e:
        store.die(str(e))
    if a.dry_run:
        print(f"{i['id']}: {d['why']}. Would {d['say']}clear it.")
        return
    with store.state() as s:
        i = follow.item(s, a.item)
        now = int(time.time())
        i.update(state="answered", ended=now, waiting=False, answer=d["why"])
        i["log"].append([now, f"{d['why']}{d.get('note') or ''}"[:600]])
    with open(f"{store.ROOT}/logs/actions.log", "a") as l:
        l.write(
            f"{time.strftime('%F %T')} pr-done {i['id']} {'check mark' if d.get('note') else 'no mark'} {d['why']}\n"
        )
    print(f"{i['id']} cleared: {d['why']}. {d['say']}")
