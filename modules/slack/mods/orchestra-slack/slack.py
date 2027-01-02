#!/usr/bin/python3 -I
"""Slack messages that name the user, or a group of theirs, through `slackcli`. It only reads.
  slack.py read     read Slack now
  slack.py list     the messages of the last days
  slack.py show <id>
  slack.py proof    crew gives links to messages and gets back whether they are there (docs/modules.md, Proof)
`act` is the user's own click in Settings and refuses agents."""

import argparse, contextlib, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from outside import (
    CREW,
    ON_OFF,
    SLACK,
    Store,
    ago,
    ask_json,
    clean,
    die,
    from_crew,
    host,
    load,
    no,
    print_form,
    save,
    save_fields,
    sh,
    user_only,
)

store = Store("slack")
KEEP = 4 * 86400  # the search goes three days back
DEFAULTS = {"workspace": None, "host": None, "skip": [], "groups_skip": [], "groups_bots": False}


def config():
    return {**DEFAULTS, **from_crew("slack", SLACK)}


def known():
    """What it remembers: who the user is, the names, which apps are robots, how far each group was read, the groups, and the messages of the last days. Taken over once from crew, which had this before."""
    d = load(store.path("known.json"))
    if d is not None:
        return d
    s = load(f"{CREW}/state.json", {}) or {}
    seen = s.get("seen") or {}
    last = seen.get("slack")
    groups = load(f"{CREW}/view/.slack-groups.json", {}) or {}
    people = {}
    for i in (s.get("inbox") or {}).values():
        if i.get("source") == "slack" and i.get("name"):
            people[i["name"]] = people.get(i["name"], 0) + 1
    return {
        "me": s.get("slack_me"),
        "names": s.get("slack_names") or {},
        "robots": s.get("slack_bots") or {},
        "last": last if isinstance(last, (int, float)) else None,
        "upto": seen.get("slack_groups") or {},
        "groups": groups,
        "people": people,
        "had": [i["key"] for i in (s.get("inbox") or {}).values() if i.get("source") == "slack" and i.get("key")],
        "rows": [],
    }


GROUP = r"<(?:!subteam\^|@)(S\w+)(?:\|@?([^>]*))?>"  # Slack writes a group mention both ways


def my_groups(d, ws):
    """Every Slack group's name, and which ones the user is in. The list is read once a day; a group's members when the group changed, or after a week.
    slackcli looks up each member by name, so only a few groups are read per run."""
    now, bad, g_ = int(time.time()), [], d["groups"]
    g_.setdefault("groups", {})
    try:
        if now - g_.get("at", 0) > 86400:
            got = ask_json(
                "slackcli",
                "usergroups",
                "list",
                "--workspace",
                ws,
                "--json",
                "--fields",
                "id,handle,name,date_update,user_count",
            )["usergroups"]
            old = g_["groups"]
            g_["groups"] = {
                x["id"]: {
                    "mine": False,
                    "read": 0,
                    "was": None,
                    **old.get(x["id"], {}),
                    "handle": x.get("handle") or x["name"],
                    "is": [x.get("date_update"), x.get("user_count")],
                }
                for x in got
            }
            g_["at"] = now
    except Exception as e:
        bad.append(f"list of groups: {e}")
    due = [
        (k, g)
        for k, g in sorted(g_["groups"].items(), key=lambda x: x[1]["read"])
        if g["was"] != g["is"] or now - g["read"] > 7 * 86400
    ]
    for k, g in due[:5]:
        try:
            g.update(
                mine=bool(g["is"][1])
                and d["me"]
                in ask_json("slackcli", "usergroups", "read", k, "--workspace", ws, "--json", "--fields", "member_ids")[
                    "member_ids"
                ],
                was=g["is"],
                read=now,
            )
        except Exception as e:
            bad.append(f"@{g['handle']}: {e}")
    return g_["groups"], bad


def slack_text(text, me, names, groups={}):
    """A Slack message as plain text (for the agent and lists) and as Markdown (for reading)."""
    text = clean(text or "")
    who = lambda m: "you" if m[1] == me else names.get(m[1]) or m[2] or "someone"

    def shape(md):
        t = re.sub(
            GROUP, lambda m: f"{'**' * md}@{groups.get(m[1], {}).get('handle') or m[2] or 'group'}{'**' * md}", text
        )
        t = re.sub(r"<@(\w+)(?:\|([^>]+))?>", lambda m: f"**@{who(m)}**" if md else f"@{who(m)}", t)
        t = re.sub(r"<!date\^[^|>]*\|([^>]*)>", r"\1", t)
        t = re.sub(r"<!(\w+)[^>]*>", r"@\1", t)
        t = re.sub(r"<#\w+\|([^>]*)>", r"#\1", t)
        t = re.sub(
            r"<((?:https?|mailto):[^|>]+)(?:\|([^>]+))?>",
            lambda m: (
                f"[{(m[2] or re.sub('^https?://', '', m[1])[:70]).replace('[', '(').replace(']', ')')}]({m[1]})"
                if md
                else m[2] or m[1]
            ),
            t,
        )
        return t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip()

    out, code = [], False
    for l in shape(True).split("\n"):
        if "```" in l:
            code = code != (l.count("```") % 2 == 1)
            out.append(l)
            continue
        if code:
            out.append(l)
            continue
        l = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"**\1**", l)
        l = re.sub(r"(?<![\w~])~([^~\n]+)~(?![\w~])", r"~~\1~~", l)
        b = re.match(r"\s*[•◦▪]\s*(.*)", l)
        if b:
            out.append("- " + re.sub(r"^([^:*`\[]{3,60}):(?=\s)", r"**\1:**", b[1]))
        else:
            out += ["", re.sub(r"^(\s*)(#+)(?=\s)", r"\1\\\2", l), ""]
    return shape(False), re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def get():
    """Reads the messages that mention the user, or a Slack group they are in, and that they have not answered in the same thread."""
    c = config()
    ws = c["workspace"]
    d = known()
    os.path.exists(store.path("config.json")) or save(store.path("config.json"), c)
    now = time.time()
    me = d["me"]
    if not ws:
        raise RuntimeError("the workspace ID is missing: Settings, Slack messages")
    if d.get("ws") not in (None, ws):
        d.update(me=None, groups={})
        me = None  # another workspace: who the user is there, and its groups, are read again
    if not me:
        r = sh("slackcli", "auth", "whoami", "--workspace", ws, "--json")
        me = d["me"] = next(iter(re.findall(r'"user_id":\s*"(\w+)"', r.stdout)), None)
    if not me:
        raise RuntimeError(
            "slackcli is not installed"
            if r.returncode == 127
            else "Slack login has ended: run `slackcli auth login-auto`"
        )
    d["ws"] = ws
    day = time.strftime("%Y-%m-%d", time.localtime(now - 3 * 86400))
    names, robots = d["names"], d["robots"]
    last = d["last"] or now - 86400
    rows = {x["key"]: x for x in d["rows"]}
    had = set(rows) | set(d.pop("had", []))
    find_ = lambda q, n: ask_json(
        "slackcli", "search", "messages", q, "--limit", n, "--workspace", ws, "--json", empty={"matches": []}
    )["matches"]
    thread = lambda m: (m["channel"]["id"], (re.search(r"thread_ts=([\d.]+)", m["permalink"]) or [0, m["ts"]])[1])
    mine = {}
    for m in find_(f"from:<@{me}> after:{day}", "100"):
        mine[thread(m)] = max(float(m["ts"]), mine.get(thread(m), 0))
    skip = {str(x).lower() for x in c["skip"] or []} - {""}

    def name(uid):
        if uid and uid not in names:
            with contextlib.suppress(Exception):
                u = ask_json("slackcli", "users", "info", uid, "--workspace", ws, "--json")
                u = u.get("user", u)
                names[uid] = clean(u.get("real_name") or u["profile"].get("display_name") or u["name"])
        return names.get(uid) or "Someone"

    def full(text):
        for uid in re.findall(r"<@([UW]\w+)", text or ""):
            name(uid)
        return slack_text(text, me, names, groups)

    groups, bad = my_groups(d, ws)
    newest = last

    def take(m, last, to=()):
        key = f"{m['channel']['id']}/{m['ts']}"
        ts = float(m["ts"])
        th = thread(m)
        if m.get("user") == me or {(m.get("username") or "").lower(), (m.get("user") or "").lower()} & skip:
            return None  # an app by its name, a person by their id
        if ts <= last or mine.get(th, 0) > ts:
            return ts
        plain, md = full(m.get("text"))
        person = name(m.get("user")) if m.get("user") else m.get("username") or "Someone"
        place = "Direct message" if m["channel"].get("is_im") else "#" + m["channel"].get("name", "?")
        before = []
        if th[1] != m["ts"]:  # what was said in the thread before it
            with contextlib.suppress(Exception):
                for b in [
                    b
                    for b in ask_json(
                        "slackcli",
                        "conversations",
                        "read",
                        th[0],
                        "--thread-ts",
                        th[1],
                        "--limit",
                        "100",
                        "--workspace",
                        ws,
                        "--json",
                    )["messages"]
                    if float(b["ts"]) < ts
                ][-3:]:
                    before.append(
                        {
                            "name": "You"
                            if b.get("user") == me
                            else name(b["user"])
                            if b.get("user")
                            else b.get("username") or (b.get("bot_profile") or {}).get("name") or "Slack app",
                            "ts": int(float(b["ts"])),
                            "md": full(b.get("text"))[1][:900],
                        }
                    )
        called = "|".join(re.escape(n) for n in ("you", *to))
        aim = ", ".join(f"@{n}" for n in to)
        bare = lambda l: re.sub(rf"^(?:@(?:{called})(?![\w-])[\s,:]*)+|(?:\s*@you\b)+$", "", l.strip()).strip()
        head = next(filter(None, map(bare, plain.splitlines())), f"Mentioned {aim or 'you'}")
        rows[key] = {
            "key": key,
            "thread": list(th),
            "ts": ts,
            "title": head[:200],
            "name": person,
            "place": place,
            "who": f"{person} in {place}" + (f", to {aim}" if to else ""),
            "groups": list(to),
            "ask": plain[:3000],
            "md": md[:5000],
            "before": before,
            "link": m["permalink"],
        }
        d["people"][person] = d["people"].get(person, 0) + 1
        return ts

    for m in find_(f"<@{me}> after:{day}", "50"):
        newest = max(newest, take(m, last) or 0)
    # Groups: each has its own "read up to", so one failed search loses nothing. A group seen for the first time starts
    # at most a day back.
    off = {str(x).lower().lstrip("@") for x in c["groups_skip"] or []}
    seen = {}
    found = {}
    for g in [g for g, v in groups.items() if v["mine"] and not {g.lower(), v["handle"].lower()} & off]:
        seen[g] = d["upto"].get(g) or max(last, now - 86400)
        try:
            got = find_(f"{g} after:{day}", "50")  # the bare id finds both ways of writing it
        except Exception as e:
            bad.append(f"@{groups[g]['handle']}: {e}")
            continue
        for m in got:
            said = (m.get("text") or "") + json.dumps(m.get("blocks") or [])  # not a quoted message's text
            if g in said and f"<@{me}" not in said and f'"{me}"' not in said:
                x = found.setdefault(m["permalink"], [m, 0, []])
                x[1] = max(x[1], seen[g])
                x[2].append(groups[g]["handle"])
        seen[g] = max([seen[g]] + [float(m["ts"]) for m in got])

    def robot(m):
        uid = m.get("user")
        if not uid or m.get("bot_id"):
            return True
        if uid not in robots:
            u = ask_json("slackcli", "users", "info", uid, "--workspace", ws, "--json")
            robots[uid] = bool(u.get("user", u).get("is_bot"))
        return robots[uid]

    for m, since, to in found.values():
        if float(m["ts"]) <= since or f"{m['channel']['id']}/{m['ts']}" in had or m.get("user") == me:
            continue
        try:
            auto = not c["groups_bots"] and robot(m)
        except Exception:
            auto = False
        if not auto:
            take(m, since, to)
    d.update(
        last=newest,
        upto={**d["upto"], **{g: max(ts, d["upto"].get(g, 0)) for g, ts in seen.items()}},
        rows=sorted((x for x in rows.values() if x["ts"] > now - KEEP), key=lambda x: x["ts"]),
    )
    save(store.path("known.json"), d)
    return {
        "rows": d["rows"],
        "replied": [{"thread": list(k), "ts": ts, "how": "you replied"} for k, ts in mine.items()],
        "warn": clean("only messages to your groups, direct mentions are fine. " + "; ".join(bad))[:200]
        if bad
        else None,
    }


def for_crew(d):
    return {"at": d.get("at"), "news": d.get("rows", []), "ended": d.get("replied", []), "warn": d.get("warn")}


def cmd_read(a):
    if why := store.read(get, for_crew, a.fresh):
        die(why)


def cmd_list(a):
    d = store.data()
    print(
        f"Read {ago(d['at'])} ago." if d.get("at") else "Not read yet.",
        f"Last try failed: {d['error']}" if d.get("error") else "",
    )
    for x in reversed(d.get("rows", [])):
        print(f"  {x['key']}  {x['who']}, {ago(x['ts'])} ago: {x['title'][:110]}")


def cmd_show(a):
    x = next((x for x in store.data().get("rows", []) if x["key"] == a.ref), None) or die(
        "No message with this id in the last days."
    )
    print(
        "\n\n".join(
            [
                f"{x['who']}, {ago(x['ts'])} ago\n{x['link']}",
                *(f"{b['name']}, before it:\n{b['md']}" for b in x["before"]),
                x["md"],
            ]
        )
    )


def cmd_proof(a):
    """Is the message that a worker names there, and who wrote it? Never its text."""
    out = {}
    ws, me = config()["workspace"], known().get("me")
    for x in json.load(sys.stdin).get("proof") or []:
        if not re.match(r"https://[\w-]+(\.enterprise)?\.slack\.com/archives/\w+/p\d{10,}", x["ref"]):
            continue
        more = ["--workspace", ws] if ws else []
        try:
            d = ask_json("slackcli", "conversations", "get", "--permalink", x["ref"], *more, "--json")
        except Exception as e:
            gone = re.search(r"(?i)not.?found|no message", str(e))
            out[x["id"]] = (
                {"state": "fails", "says": "there is no such message"}
                if gone
                else {"state": "wait", "says": f"Slack could not be read: {clean(str(e))[:120]}"}
            )
            continue
        m = d.get("message") or d
        by = m.get("user")
        out[x["id"]] = {
            "state": "holds",
            "says": "the message is there"
            + (", from you" if me and by == me else ", from somebody else" if by and me else ""),
        }
    print(json.dumps({"proof": out}))


# ---- its settings
def names_for(key, d, now):
    """The names behind the ids, and who can be added: people and apps with a message come first."""
    if key == "groups_skip":
        g = (d.get("groups") or {}).get("groups", {})
        return {k: "@" + v["handle"] for k, v in g.items()}, [
            k for k, v in sorted(g.items(), key=lambda x: x[1]["handle"]) if v.get("mine")
        ]
    names = {k: v for k, v in d["names"].items() if k != d["me"]}
    ids = {v: k for k, v in names.items()}
    seen = {}
    for n, many in d["people"].items():
        if n != "Someone":
            k = ids.get(n) or n.lower()
            names.setdefault(k, n)
            seen[k] = many
    return names, sorted(names, key=lambda k: (-seen.get(k, 0), names[k].lower()))


def form():
    d, now = known(), config()

    def people(key):
        names, _ = names_for(key, d, now)
        group = key == "groups_skip"
        plain = lambda x: str(x).strip().lstrip("@").lower()
        ids = {plain(n): k for k, n in names.items()} | {k.lower(): k for k in names}
        had = {plain(x): x for x in now[key] or []}

        def of(text):
            out = []
            for x in filter(None, map(str.strip, text.splitlines())):
                if len(x) > 80:
                    no("a name has at most 80 characters.")
                if plain(x) in had:
                    out.append(had[plain(x)])
                    continue  # as it stands in the file
                if group and plain(x) not in ids:
                    no(f"there is no Slack group named {x}.")
                out.append(ids.get(plain(x)) or plain(x))
            return list(dict.fromkeys(out))

        return of

    def chosen(key, label, help, **k):
        names, can = names_for(key, d, now)
        person = re.compile(r"(?i)[uw][a-z0-9]{6,}")
        group = key == "groups_skip"
        low = {n.lower() for n in names.values()}
        kinds = {
            v: ("" if v in names or f"@{str(v).lstrip('@').lower()}" in low else "Not known")
            if group
            else ("Person" if v in names else "Name not known")
            if person.fullmatch(str(v))
            else "App"
            for v in dict.fromkeys([*names, *map(str, now[key] or [])])
        }
        return {
            "key": key,
            "label": label,
            "help": help,
            "kind": "list",
            "names": names,
            "known": can,
            "kinds": kinds,
            "of": people(key),
            **k,
        }

    space = lambda x: (
        x if re.fullmatch(r"T[A-Z0-9]{6,}", x) else no(f"{x[:80] or 'this'} does not look right. Example: T0123ABCD")
    )
    return [
        {
            "id": "slack",
            "title": "Slack messages",
            "icon": "message-square",
            "fields": [
                chosen(
                    "skip",
                    "Senders to leave out",
                    "Their new messages do not come into the Inbox. What is there already stays.",
                    find="Find a person or app",
                    free="App",
                ),
                chosen(
                    "groups_skip",
                    "Groups to leave out",
                    "New messages to these groups do not come into the Inbox. A message that also names you still does.",
                    find="Find a group",
                ),
                {
                    "key": "groups_bots",
                    "label": "Show what apps post to your groups",
                    "help": "Such as alerts and reminders. New messages only.",
                    **ON_OFF,
                },
                {
                    "key": "workspace",
                    "label": "Workspace ID",
                    "kind": "text",
                    "help": "From the next read. This Mac must be signed in to it.",
                    "example": "T0123ABCD",
                    "of": space,
                },
                {
                    "key": "host",
                    "label": "Workspace address",
                    "kind": "text",
                    "help": "For the links to your Slack drafts.",
                    "example": "company.slack.com",
                    "of": host,
                },
            ],
        }
    ], now


def cmd_form(a):
    print_form(*form())


def cmd_act(a):
    user_only()
    save_fields(store, *form(), a.text)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        x = sub.add_parser(name)
        x.set_defaults(fn=fn)
        return x

    add("read", cmd_read).add_argument("--fresh", action="store_true")
    add("list", cmd_list).add_argument("--search")
    add("show", cmd_show).add_argument("ref")
    add("proof", cmd_proof)
    add("form", cmd_form)
    x = add("act", cmd_act)
    x.add_argument("ref")
    x.add_argument("action", choices=["settings"])
    x.add_argument("--text", default="")
    a = p.parse_args()
    try:
        a.fn(a)
    except RuntimeError as e:
        die(clean(str(e)))


if __name__ == "__main__":
    main()
