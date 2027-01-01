"""Slack: messages that name the user or a group of theirs. Read only."""
import contextlib, json, os, re, subprocess, time
import store

def ask_json(*args, env=None, timeout=40, empty=None):
    """A program's JSON. `empty` is the answer when it prints nothing at all."""
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, env={**os.environ, **(env or {})})
    if r.returncode: raise RuntimeError((r.stderr or r.stdout).strip()[:200] or f"{args[0]} failed")
    if empty is not None and not r.stdout.strip(): return empty
    return json.loads(r.stdout[min((x for x in (r.stdout.find("["), r.stdout.find("{")) if x >= 0), default=0):])

GROUP = r"<(?:!subteam\^|@)(S\w+)(?:\|@?([^>]*))?>"  # Slack writes a group mention both ways

def slack_groups(ws, me):
    """Every Slack group's name, and which ones the user is in. The list is read once a day; a group's members when the group changed, or after a week.
    slackcli looks up each member by name, so only a few groups are read per run."""
    path = f"{store.ROOT}/view/.slack-groups.json"; now, bad, d = int(time.time()), [], {}
    with contextlib.suppress(ValueError): d = store.load(path, {})
    d.setdefault("groups", {})
    try:
        if now - d.get("at", 0) > 86400:
            got = ask_json("slackcli", "usergroups", "list", "--workspace", ws, "--json", "--fields", "id,handle,name,date_update,user_count")["usergroups"]; old = d["groups"]
            d["groups"] = {x["id"]: {"mine": False, "read": 0, "was": None, **old.get(x["id"], {}), "handle": x.get("handle") or x["name"], "is": [x.get("date_update"), x.get("user_count")]} for x in got}; d["at"] = now
    except Exception as e: bad.append(f"list of groups: {e}")
    due = [(k, g) for k, g in sorted(d["groups"].items(), key=lambda x: x[1]["read"]) if g["was"] != g["is"] or now - g["read"] > 7 * 86400]
    for k, g in due[:5]:
        try: g.update(mine=bool(g["is"][1]) and me in ask_json("slackcli", "usergroups", "read", k, "--workspace", ws, "--json", "--fields", "member_ids")["member_ids"], was=g["is"], read=now)
        except Exception as e: bad.append(f"@{g['handle']}: {e}")
    store.save(path, d); return d["groups"], bad

def slack_text(text, me, names, groups={}):
    """A Slack message as plain text (for the agent and lists) and as Markdown (for reading)."""
    text = store.clean(text or "")
    who = lambda m: "you" if m[1] == me else names.get(m[1]) or m[2] or "someone"
    def shape(md):
        t = re.sub(GROUP, lambda m: f"{'**' * md}@{groups.get(m[1], {}).get('handle') or m[2] or 'group'}{'**' * md}", text)
        t = re.sub(r"<@(\w+)(?:\|([^>]+))?>", lambda m: f"**@{who(m)}**" if md else f"@{who(m)}", t)
        t = re.sub(r"<!date\^[^|>]*\|([^>]*)>", r"\1", t); t = re.sub(r"<!(\w+)[^>]*>", r"@\1", t)
        t = re.sub(r"<#\w+\|([^>]*)>", r"#\1", t)
        t = re.sub(r"<((?:https?|mailto):[^|>]+)(?:\|([^>]+))?>", lambda m: f"[{(m[2] or re.sub('^https?://', '', m[1])[:70]).replace('[', '(').replace(']', ')')}]({m[1]})" if md else m[2] or m[1], t)
        return t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip()
    out, code = [], False
    for l in shape(True).split("\n"):
        if "```" in l: code = code != (l.count("```") % 2 == 1); out.append(l); continue
        if code: out.append(l); continue
        l = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"**\1**", l); l = re.sub(r"(?<![\w~])~([^~\n]+)~(?![\w~])", r"~~\1~~", l)
        b = re.match(r"\s*[•◦▪]\s*(.*)", l)
        if b: out.append("- " + re.sub(r"^([^:*`\[]{3,60}):(?=\s)", r"**\1:**", b[1]))
        else: out += ["", re.sub(r"^(\s*)(#+)(?=\s)", r"\1\\\2", l), ""]
    return shape(False), re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()

def fetch_slack(s):
    """Messages that mention the user, or a Slack group they are in, and that they have not answered in the same thread."""
    ws = store.config()["slack_workspace"]; me = s.get("slack_me")
    if not me: me = next(iter(re.findall(r'"user_id":\s*"(\w+)"', store.sh("slackcli", "auth", "whoami", "--workspace", ws, "--json").stdout)), None)
    if not me: raise RuntimeError("Slack login has ended: run `slackcli auth login-auto`")
    day = time.strftime("%Y-%m-%d", time.localtime(time.time() - 3 * 86400))
    find_ = lambda q, n: ask_json("slackcli", "search", "messages", q, "--limit", n, "--workspace", ws, "--json", empty={"matches": []})["matches"]
    thread = lambda m: (m["channel"]["id"], (re.search(r"thread_ts=([\d.]+)", m["permalink"]) or [0, m["ts"]])[1])
    mine = {}
    for m in find_(f"from:<@{me}> after:{day}", "100"): mine[thread(m)] = max(float(m["ts"]), mine.get(thread(m), 0))
    skip = {str(x).lower() for x in store.config()["slack_skip"] or []} - {""}; names = dict(s.get("slack_names", {})); last = s.get("seen", {}).get("slack", time.time() - 86400)
    box = {i["key"]: i for i in s.get("inbox", {}).values() if i["source"] == "slack" and i["state"] == "open"}
    def name(uid):
        if uid and uid not in names:
            with contextlib.suppress(Exception):
                u = ask_json("slackcli", "users", "info", uid, "--workspace", ws, "--json"); u = u.get("user", u); names[uid] = store.clean(u.get("real_name") or u["profile"].get("display_name") or u["name"])
        return names.get(uid) or "Someone"
    def full(text):
        for uid in re.findall(r"<@([UW]\w+)", text or ""): name(uid)
        return slack_text(text, me, names, groups)
    groups, bad = slack_groups(ws, me); out = []
    def take(m, last, to=()):
        key = f"{m['channel']['id']}/{m['ts']}"; ts = float(m["ts"]); th = thread(m)
        if m.get("user") == me or {(m.get("username") or "").lower(), (m.get("user") or "").lower()} & skip: return  # an app by its name, a person by their id
        x = {"key": key, "thread": list(th), "ts": ts, "url": m["permalink"], "groups": list(to), "new": ts > last and mine.get(th, 0) <= ts}
        if x["new"] or (not to and key in box and "md" not in box[key]):
            plain, md = full(m.get("text")); person = name(m.get("user")) if m.get("user") else m.get("username") or "Someone"
            place = "Direct message" if m["channel"].get("is_im") else "#" + m["channel"].get("name", "?"); before = []
            if th[1] != m["ts"]:  # what was said in the thread before it
                with contextlib.suppress(Exception):
                    for b in [b for b in ask_json("slackcli", "conversations", "read", th[0], "--thread-ts", th[1], "--limit", "100", "--workspace", ws, "--json")["messages"] if float(b["ts"]) < ts][-3:]:
                        before.append({"name": "You" if b.get("user") == me else name(b["user"]) if b.get("user") else b.get("username") or (b.get("bot_profile") or {}).get("name") or "Slack app", "ts": int(float(b["ts"])), "md": full(b.get("text"))[1][:900]})
            called = "|".join(re.escape(n) for n in ("you", *to)); aim = ", ".join(f"@{n}" for n in to)
            bare = lambda l: re.sub(rf"^(?:@(?:{called})(?![\w-])[\s,:]*)+|(?:\s*@you\b)+$", "", l.strip()).strip()
            head = next(filter(None, map(bare, plain.splitlines())), f"Mentioned {aim or 'you'}")
            x["fields"] = {"title": head[:200], "name": person, "place": place, "who": f"{person} in {place}" + (f", to {aim}" if to else ""), "groups": list(to), "ask": plain[:3000], "md": md[:5000], "before": before, "links": [m["permalink"]]}
        out.append(x)
    for m in find_(f"<@{me}> after:{day}", "50"): take(m, last)
    # Groups: each has its own "read up to", so one failed search loses nothing. A group seen for the first time starts at most a day back.
    off = {str(x).lower().lstrip("@") for x in store.config()["slack_groups_skip"] or []}; seen = {}; found = {}; had = {i.get("key") for i in s.get("inbox", {}).values()}
    for g in [g for g, v in groups.items() if v["mine"] and not {g.lower(), v["handle"].lower()} & off]:
        seen[g] = s.get("seen", {}).get("slack_groups", {}).get(g) or max(last, time.time() - 86400)
        try: got = find_(f"{g} after:{day}", "50")  # the bare id finds both ways of writing it
        except Exception as e: bad.append(f"@{groups[g]['handle']}: {e}"); continue
        for m in got:
            said = (m.get("text") or "") + json.dumps(m.get("blocks") or [])  # not a quoted message's text
            if g in said and f"<@{me}" not in said and f'"{me}"' not in said: x = found.setdefault(m["permalink"], [m, 0, []]); x[1] = max(x[1], seen[g]); x[2].append(groups[g]["handle"])
        seen[g] = max([seen[g]] + [float(m["ts"]) for m in got])
    robots = s.get("slack_bots", {}); alerts = store.config().get("slack_groups_bots", False)
    def robot(m):
        uid = m.get("user")
        if not uid or m.get("bot_id"): return True
        if uid not in robots: u = ask_json("slackcli", "users", "info", uid, "--workspace", ws, "--json"); robots[uid] = bool(u.get("user", u).get("is_bot"))
        return robots[uid]
    for m, since, to in found.values():
        if float(m["ts"]) <= since or f"{m['channel']['id']}/{m['ts']}" in had or m.get("user") == me: continue
        try: auto = not alerts and robot(m)
        except Exception: auto = False
        if not auto: take(m, since, to)
    return me, mine, out, names, seen, robots, bad

def slack_known(s, key):
    """The names behind the ids, and who can be added: people and apps with a message in the Inbox come first."""
    if key == "slack_groups_skip":
        g = {}
        with contextlib.suppress(ValueError): g = store.load(f"{store.ROOT}/view/.slack-groups.json", {}).get("groups", {})
        return {k: "@" + v["handle"] for k, v in g.items()}, [k for k, v in sorted(g.items(), key=lambda x: x[1]["handle"]) if v.get("mine")]
    names = {k: v for k, v in (s.get("slack_names") or {}).items() if k != s.get("slack_me")}; people = {v: k for k, v in names.items()}; seen = {}
    for i in s.get("inbox", {}).values():
        if i["source"] == "slack" and i.get("name") and i["name"] != "Someone": k = people.get(i["name"]) or i["name"].lower(); names.setdefault(k, i["name"]); seen[k] = seen.get(k, 0) + 1
    return names, sorted(names, key=lambda k: (-seen.get(k, 0), names[k].lower()))
def slack_on(): c = store.config(); return bool(c["slack"] and c["slack_workspace"])
