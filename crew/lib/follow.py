"""The one list of what the user must decide: what tasks call for becomes an item, and leaves when its reason is gone."""

import contextlib, datetime as dt, glob, json, re, time
import inbox, leftover, sorter, store, tasks, views


def add_item(s, source, title, **kw):
    n = s.get("next_inbox", 1)
    s["next_inbox"] = n + 1
    now = int(time.time())
    i = {
        "id": f"i{n}",
        "source": source,
        "title": store.clean(title)[:200],
        "who": "",
        "ask": "",
        "context": "",
        "options": [],
        "links": [],
        "key": None,
        "ts": now,
        "state": "open",
        "waiting": False,
        "log": [[now, "added"]],
        "got": now,
        **kw,
    }
    s.setdefault("inbox", {})[i["id"]] = i
    return i


def item(s, ref):
    ref = ref.lstrip("#")
    i = s.get("inbox", {}).get(ref)
    if not i and ref in s["tasks"]:  # a task stands for its open question
        mine = [x for x in follow_open(s) if x.get("task") == ref]
        if len(mine) != 1:
            store.die(
                f"{ref} has {'no' if not mine else 'more than one'} open question{': ' + ', '.join(x['id'] for x in mine) if mine else ''}."
            )
        i = mine[0]
    if not i:
        store.die(f"No inbox item {ref}.")
    return i


def item_text(i):
    p = i.get("prompt") or {}
    opts = (
        "\nReady answers:" + "".join(f"\n  {n}. {o}" for n, o in enumerate(i["options"], 1))
        if i.get("kind") and i["options"]
        else ""
    )
    return (
        f"{i['id']} [{KINDS.get(i.get('kind')) or i['source']}] {i['title']}"
        + (f"\nTask: {i['task']}" if i.get("task") else "")
        + (
            f"\nCommand{'' if p.get('exact') else ' (from its screen, may be cut)'}: {p['command']}"
            if p.get("command")
            else ""
        )
        + opts
        + "".join(f"\n{n}: {i[k]}" for n, k in (("From", "who"), ("Text", "ask"), ("Context", "context")) if i[k])
        + (f"\nLinks: {' '.join(i['links'])}" if i["links"] else "")
    )


FILL = "Look up what is needed (read-only, a few quick calls), then run `crew fill {id} --context \"...\" --option \"...\"` with 2 or 3 choices, the recommended one first. Do not start the work and do not reply to anyone; the user picks in the panel."

KINDS = {
    "prompt": "waits for permission",
    "question": "a worker asks",
    "decision": "the orchestrator asks",
    "point": "its day has come",
    "close": "done, may it be closed",
}
CLOSE_AFTER = 3600
OWN = ("prompt", "question", "close")  # these follow a task: they come and go with its state


def short_q(text):
    """The question itself: the first sentence that asks, else the first sentence."""
    said = [x.strip() for x in re.split(r"(?<=[.?!])\s+|\n+", re.sub(r"[*`#]+", "", text or "")) if x.strip()] or ["?"]
    x = next((x for x in said if x.endswith("?")), said[0])
    return x if len(x) <= 190 else x[:189].rstrip() + "…"


def follow_open(s):
    """Open questions in the order to answer them: a stopped worker first, then by kind, the longest wait first. What is put off comes last."""
    now = time.time()
    late = lambda i: (i.get("until") or 0) > now
    return sorted(
        (i for i in s.get("inbox", {}).values() if i["state"] == "open" and i.get("kind")),
        key=lambda i: (late(i), i["until"] if late(i) else list(KINDS).index(i["kind"]), i["ts"]),
    )


def follow_done(s, days=3):
    return sorted(
        (
            i
            for i in s.get("inbox", {}).values()
            if i["state"] != "open" and i.get("kind") and (i.get("ended") or 0) > time.time() - days * 86400
        ),
        key=lambda i: -i["ended"],
    )[:40]


def follow_card(s, i):
    t = s["tasks"].get(i.get("task") or "") or {}
    return {
        **{k: v for k, v in i.items() if k not in ("log", "key", "src")},
        "customer": t.get("customer") or i.get("customer"),
        "about": t.get("title") or i.get("about"),
        "terminal": t.get("terminal"),
        "links": list(dict.fromkeys([*i["links"], *(t.get("links") or [])])),
    }


COMMON = set(
    "a an and are as at be but by can do does for from has have i if in is it its may me my no not of on or our shall should so that the their them then there they this to up was we what when which will with would yes you your".split()
)


def one_matter(a, b, much=0.6):
    """Two questions are about the same thing when most words of the shorter one are in the other one."""
    x, y = ({w[:6] for w in re.findall(r"[a-z0-9]+", f.lower()) if w not in COMMON} for f in (a, b))
    n = min(len(x), len(y))
    return n >= 2 and len(x & y) / n >= much


def twin(s, title, text="", task=None):
    """The question that already asks this, or None: (item, why). One matter is asked once, whoever asks it."""
    words = lambda i: [i["title"], i["ask"]] if i.get("kind") != "close" else [i["title"]]
    same = lambda i, much=0.6: (
        any(one_matter(q, w, much) for q in {title, text} - {""} for w in words(i))
        and not (task and i.get("task") and i["task"] != task)
    )
    for i in follow_open(s):
        if i["kind"] != "prompt" and ((task and i.get("task") == task) or same(i)):
            return i, "open"
    for i in follow_done(s, 1):
        if i.get("state") == "answered" and same(i, 0.75):
            return i, "answered"
    return None


def follow_want(t, now):
    """What this task needs from the user now: (kind, a mark of this one occasion, fields)."""
    if t["state"] != "active":
        return
    if t.get("status") == "blocked" and (
        t.get("driver") != "you" or now - t["since"] >= 20
    ):  # someone who sits in the tab sees it there
        yield (
            "prompt",
            t.get("blocked_at") or t["since"],
            {
                "title": "It wants to run something and waits for your permission",
                "ask": "",
                "options": [],
                "ts": t.get("blocked_at") or t["since"],
            },
        )
    # The orchestrator closes finished work itself. Only what it leaves for an hour comes to the user.
    q = t.get("question")
    mine = t.get("needs_you")
    if mine or (q and now - q["ts"] > 180):  # the orchestrator did not pick it up
        text = mine or q["text"]
        again = (
            ["Try to start it again.", "Do not start it. Close the task."]
            if not t.get("terminal")
            else [
                "Yes, go ahead with what you recommended.",
                "I cannot decide yet. Give me two or three choices, and what each one means.",
            ]
        )
        yield (
            "question",
            (t.get("asked_user") or t["since"]) if mine else q["ts"],
            {
                "title": short_q(text),
                "ask": text,
                "options": t.get("options") if mine and t.get("options") else again,
                "context": t.get("context") or "" if mine else "",
                "ts": q["ts"] if q else t.get("asked_user") or t["since"],
            },
        )
    elif (
        t.get("outcome")
        and not t.get("kind")
        and t.get("finished", 0) > max(t.get("reviewed", 0), t.get("sent_at", 0))
        and now - t["finished"] > CLOSE_AFTER
    ):
        yield (
            "close",
            t["finished"],
            {
                "title": f"“{t['title']}” is done. May it be closed?",
                "ask": t["outcome"],
                "options": ["Close it."],
                "ts": t["finished"],
            },
        )


def follow_sync(s):
    """Adds the questions that tasks call for, and settles those whose reason is gone. Runs on every save, so none is missed and none stays behind."""
    now = int(time.time())
    box = s.setdefault("inbox", {})
    live = {}
    past = set()
    for i in box.values():
        if (
            i["source"] == "note"
            and not i.get("kind")
            and i["state"] == "open"
            and not i["waiting"]
            and (i.get("name") == "Orchestrator" or i["context"] or i["options"])
        ):
            i["kind"] = "decision"
        if i.get("kind") in OWN:
            (
                live.__setitem__((i["kind"], i["task"]), i)
                if i["state"] == "open"
                else past.add((i["kind"], i["task"], i["src"]))
            )
    want = {(kind, t["id"]): (src, f) for t in s["tasks"].values() for kind, src, f in follow_want(t, now)}
    for (kind, tid), (src, f) in want.items():
        i = live.get((kind, tid))
        f = {k: store.clean(v) if isinstance(v, str) else v for k, v in f.items()}
        if i and i["src"] != src:
            i.update(f, src=src, until=None, waiting=False)
            i["log"].append([now, "asked again: " + f["title"]])
        elif not i and (kind, tid, src) not in past:
            for d in [
                d
                for d in box.values()
                if kind == "question"
                and d.get("kind") == "decision"
                and d["state"] == "open"
                and d.get("task") in (None, tid)
                and (one_matter(d["title"], f["title"], 0.75) or one_matter(d["ask"], f["ask"], 0.75))
            ]:
                f["context"] = f.get("context") or d["context"]
                f["links"] = d["links"]
                follow_end(d, "settled", "Joined with the worker's own question, so that you answer it once")
            add_item(s, "task", f.pop("title"), kind=kind, task=tid, src=src, who=s["tasks"][tid]["title"], **f)
    for (kind, tid), i in live.items():
        if (kind, tid) in want:
            continue
        t = s["tasks"].get(tid) or {}
        last = (t.get("decisions") or [None])[-1]
        said = kind == "question" and last and last["ts"] >= i["ts"]
        if said:
            how = (
                f"You answered: {last['a']}"
                if last["by"] == "you"
                else f"The orchestrator answered: {last['a']} (why: {last['why']})"
            )
        elif t.get("state") != "active":
            how = f"The task was closed: {t.get('outcome') or ''}"
        elif kind == "prompt":
            how = "The prompt is gone: answered in its tab, or refused by itself after its time limit"
        elif kind == "close":
            how = (
                "Marked as reviewed, the task stays open"
                if t.get("reviewed", 0) >= i["ts"]
                else "The task got more work"
            )
        else:
            how = "You went on with it in its tab" if t.get("driver") == "you" else "The question is gone"
        follow_end(i, "answered" if said else "settled", how)
    leftover.points_sync(s, now)


def follow_end(i, state_, how):
    now = int(time.time())
    i.update(state=state_, ended=now, waiting=False, until=None, how=store.clean(how)[:600])
    i["log"].append([now, i["how"][:300]])


def prompt_text(screen, uses=()):
    """What a stopped Claude asks permission for, from its screen: {what, command, why, by, exact}. `uses` are its tool calls without a result yet:
    the screen can fold or cut a long command, the call has all of it."""
    lines = screen.splitlines()
    end = next((n for n in range(len(lines) - 1, -1, -1) if re.match(r"\s*❯\s*\d+\. ", lines[n])), None)
    if end is None:
        return None
    top = next((n for n in range(end, -1, -1) if re.match(r"\s*[─━]{20,}", lines[n])), -1)
    body = lines[top + 1 : end]
    cuts = [n for n, l in enumerate(body) if re.match(r"\s*╌{20,}", l)]
    bare = lambda ls: "\n".join(re.sub(r"^\s*[│|] ?", "", l).rstrip() for l in ls).strip()
    head = [l.strip() for l in body[: cuts[0] if cuts else len(body)] if l.strip()]
    rest = body[cuts[-1] + 1 :] if len(cuts) > 1 else []
    shown = bare(body[cuts[0] + 1 : cuts[1]] if len(cuts) > 1 else body[cuts[0] + 1 :] if cuts else body[1:])
    squash = lambda x: re.sub(r"[\s│]+", "", x)
    seen = squash("\n".join(lines))
    full = []
    for u in uses:
        d = u.get("input") or {}
        c = d.get("command") or d.get("file_path") or d.get("url") or json.dumps(d, indent=1, ensure_ascii=False)
        k = squash(c)
        if len(k) > 3 and (k[:50] in seen or k[-50:] in seen):
            full.append(c)
    left = re.search(r"automatically block this request in (\d+):(\d\d)", screen)
    why = bare(l for l in rest if re.match(r"\s*[│|]", l))
    text = full[0] if len(set(full)) == 1 else shown
    return {
        "what": head[1] if len(head) > 1 and cuts else head[0] if head else "",
        "command": store.clean(text)[:6000],
        "exact": len(set(full)) == 1 and len(text) <= 6000,
        "why": store.clean(why)[:600],
        "by": int(time.time()) + int(left[1]) * 60 + int(left[2]) if left else None,
    }


def open_calls(sid):
    """An agent's tool calls that have no result yet, from the end of its session file."""
    path = next(iter(glob.glob(f"{store.HOME}/.claude/projects/*/{glob.escape(sid or '-')}.jsonl")), None)
    if not path:
        return []
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 1048576))
        lines = f.read().decode(errors="ignore").splitlines()
    calls = {}
    for line in lines:
        if '"tool_use' not in line and '"tool_result"' not in line:
            continue
        with contextlib.suppress(ValueError, AttributeError):
            for b in (json.loads(line).get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    calls[b["id"]] = b
                elif isinstance(b, dict) and b.get("type") == "tool_result":
                    calls.pop(b.get("tool_use_id"), None)
    return list(calls.values())


def read_prompts(mem):
    """Fills in what each stopped worker asks. Reads its screen and session file, and never types."""
    s = store.peek_state()
    now = time.time()
    at = mem.setdefault("prompts", {})
    for i in [i for i in follow_open(s) if i["kind"] == "prompt" and now - at.get(i["id"], 0) > 5]:
        at[i["id"]] = now
        t = s["tasks"].get(i["task"]) or {}
        if not t.get("terminal"):
            continue
        p = prompt_text(store.sh("hc", "read", t["terminal"], timeout=15).stdout, open_calls(t.get("session")))
        if not p:
            continue
        old = i.get("prompt") or {}
        if (
            all(old.get(k) == p[k] for k in ("what", "command", "exact", "why"))
            and abs((old.get("by") or 0) - (p["by"] or 0)) < 8
        ):
            continue
        with store.state() as s2:
            j = s2["inbox"].get(i["id"])
            if j and j["state"] == "open":
                j["prompt"] = p
                j["title"] = store.clean(f"May it do this? {p['what']}")[:200] if p["what"] else j["title"]


def follow_line(s, i, options=True):
    t = s["tasks"].get(i.get("task") or "")
    late = (i.get("until") or 0) > time.time()
    out = (
        f"  {i['id']:<5} [{KINDS[i['kind']]}, {views.ago(i['ts'])}{', later: back ' + time.strftime('%d %b %H:%M', time.localtime(i['until'])) if late else ''}] {i['title']}"
        + (f"\n        Task: {tasks.label(t)} ({t['id']})" if t else "")
    )
    if i["kind"] == "prompt":
        return out + "\n        Only the user answers it, in its tab."
    return (
        out + "".join(f"\n        {n}. {' '.join(o.split())[:160]}" for n, o in enumerate(i["options"], 1))
        if options
        else out
    )


def plain_open(s):
    return [i for i in s.get("inbox", {}).values() if i["state"] == "open" and not i.get("kind")]


def shown(i):
    """Where a Slack, Jira or note item stands: needs (counted), new (not sorted yet), later, aside. Nothing stays unsorted and unseen: after an hour, or with sorting off, it counts."""
    if (i.get("until") or 0) > time.time():
        return "later"
    if i["source"] == "note" or i.get("keep") or i.get("need") == "now":
        return "needs"
    if i.get("need"):
        return "aside"
    return "new" if sorter.sorting() and time.time() - i.get("got", i["ts"]) < 3600 else "needs"


def needs(s):
    """Everything that needs the user now, in the order to take it."""
    return [i for i in follow_open(s) if (i.get("until") or 0) <= time.time()] + sorted(
        (i for i in plain_open(s) if shown(i) == "needs"),
        key=lambda i: ({"slack": 0, "note": 2}.get(i["source"], 1), -i["ts"]),
    )


def needs_text(s):
    n = len(needs(s))
    return f"Needs you: {n}" if n else "Nothing needed from you."


def needs_line():
    inbox.heard()
    print("Last line of your message: " + needs_text(store.peek_state()))


def next_day():
    """09:00 tomorrow."""
    return int(
        (dt.datetime.now().replace(hour=9, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)).timestamp()
    )


def cleared(s, days=3):
    return sorted(
        (i for i in s.get("inbox", {}).values() if i["state"] == "cleared" and i["ended"] > time.time() - days * 86400),
        key=lambda i: -i["ended"],
    )
