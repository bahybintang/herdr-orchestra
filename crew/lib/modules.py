"""The other modules: their pages, programs and feeds (docs/modules.md), and turning them on or off."""

import glob, json, os, re, subprocess, sys, time
import choices, contract, leftover, store, tasks, views


def ask_module(page, *args):
    """What a module itself says about its list or one thing in it."""
    p = next((p for p in pages() if p["id"] == page and p.get("ask")), None) or store.die(
        f"The {page} module is off or not installed: ./module list in the herdr-orchestra folder shows them."
    )
    r = program([*p["ask"], *(x for x in args if x)])
    print(r.stdout.rstrip()) if r.stdout.strip() else None
    if r.returncode:
        store.die((r.stderr or "It did not work.").strip()[:400])


def cmd_look(a):
    ask_module(a.page, a.do, "--" if a.ref else None, a.ref)


def cmd_prs(a):
    ask_module("prs", "list", a.mine and "--mine", a.old and "--old", a.search and f"--search={a.search}")


def cmd_jira(a):
    ask_module("jira", "list", a.search and f"--search={a.search}")


def cmd_detail(a):
    ask_module(
        "jira" if a.kind == "jira" else "prs",
        "diff" if a.kind == "diff" else "show",
        a.account and f"--account={a.account}",
        a.json and "--json",
        "--",
        a.ref,
    )


def cmd_usage(a):
    p = next((p for p in pages() if (p.get("rows") or {}).get("limits")), None)
    if not p:
        store.die("No module for Claude's limits and costs is on (claude-usage).")
    d = store.load(f"{store.ROOT}/view/sources.json", {})
    at = d.get("at", {}).get(p["id"])
    why = d.get("errors", {}).get(p["id"])
    print(
        f"Read {views.ago(at)} ago." if at else "Not read yet: run `crew fetch`.",
        f"Last try failed: {why}" if why else "",
    )
    for u in limits():
        print(f"  Claude {u['name']} limit: {u['used']}% used, resets {u['resets']}")
    c = store.load(f"{store.ROOT}/view/costs.json", {"tasks": {}})
    s = store.peek_state()
    print(
        f"Estimated at API list prices, not the user's bill. Today: ${c.get('today', 0)}. Last orchestrator chats: ${c.get('main', 0)}. Sorting the Inbox today: ${c.get('sort', 0)}."
    )
    for tid, n in sorted(c["tasks"].items(), key=lambda x: -x[1]):
        print(f"  {tid:<4} ${n:<8} {tasks.label(s['tasks'][tid]) if tid in s['tasks'] else ''}")


def off_mods():
    """Mods that ./module is taking out, so that their page goes before their folder."""
    out = set()
    for path in glob.glob(f"{glob.escape(store.HOME)}/.local/share/herdr-modules/*/record.json"):
        try:
            d = store.load(path, {})
        except (OSError, ValueError):
            continue
        if d.get("on") is False:
            out |= {m[1] for p in d.get("files", {}) if (m := re.search(r"/mods/([^/]+)/", p))}
    return out


def read_pages():
    """(The pages of the modules that are on, {mod: what is wrong in its mod.json}). They are those whose folder is in Herdr's mods/. Each says so itself, in the block "crew" of its mod.json
    (docs/modules.md; contract.py reads it). own: it draws its page itself, in the block page-<id>. The others are the module's own files and commands, in which {mod} is its folder."""
    out, bad, off = {}, {}, off_mods()
    for path in sorted(glob.glob(f"{glob.escape(store.APP)}/mods/*/mod.json")):
        mod = os.path.basename(os.path.dirname(path))
        if mod in off:
            continue
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            bad[mod] = ["mod.json cannot be read"]
            continue  # somebody is writing it, or it has a typo: the other modules go on
        if not isinstance(d, dict) or "crew" not in d:
            continue
        got, wrong = contract.pages(
            {"crew": json.loads(json.dumps(d["crew"]).replace("{mod}", json.dumps(os.path.dirname(path))[1:-1]))}, mod
        )
        for p in got:
            if p["id"] in out:
                wrong.append(f"{p['id']}: {out[p['id']]['mod']} has a page with this id already")
                continue
            own = p.pop("own", False)
            p = {
                "order": 50,
                "words": "",
                **p,
                "title": p["title"][:40],
                "mod": mod,
                **({"block": f"page-{p['id']}"} if own else {}),
            }
            if not p.get("window"):
                p.pop("window", None)
            out[p["id"]] = p
        if wrong:
            bad[mod] = wrong
    return sorted(out.values(), key=lambda p: (p["order"], p["title"])), bad


def pages():
    return read_pages()[0]


def program(argv, *more, timeout=100):
    """A command of another module, as its mod.json names it."""
    try:
        return store.sh(os.path.expanduser(argv[0]), *argv[1:], *more, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(argv, 1, "", str(e))


def feed_of(p, key="feed"):
    """The file that a module writes for others (docs/feed.md, and `rows` in docs/modules.md), or None."""
    try:
        d = store.load(os.path.expanduser(p[key]["file"]), None)
    except (OSError, ValueError, KeyError):
        return None
    return d if isinstance(d, dict) else None


def place_pages():
    """A module that draws its page itself gets a block in the main area, and loses it when it is off."""
    d = store.load(store.LAYOUT, None)
    ps = pages()
    if not d or not ps:
        return

    def walk(n):
        return n if n.get("id") == "crew-body" else next((r for c in n.get("children", []) if (r := walk(c))), None)

    body = walk(d)
    if not body:
        return
    want = {p["block"]: p["mod"] for p in ps if p.get("block")}
    old = body["children"]
    new = [
        c
        for c in old
        if not str(c.get("id")).startswith("page-") or (c.get("content") or {}).get("mod") == want.get(c["id"])
    ]
    new += [
        {"id": i, "type": "block", "content": {"mod": m}}
        for i, m in want.items()
        if i not in {c.get("id") for c in new}
    ]
    if new == old:
        return
    body["children"] = new
    if body.get("active") not in {c.get("id") for c in new}:
        body["active"] = "crew-home"
    store.save(store.LAYOUT, d)


def show_pages():
    """For the panel: view/pages.json, also with the sources that have no page (`hidden`). Written only when it changed. Nothing found is a read that failed, not a setup without pages."""
    path = f"{store.ROOT}/view/pages.json"
    now = {"pages": pages()}
    if now["pages"] and store.load(path, None) != now:
        store.save(path, now)
    return now["pages"]


def cmd_pages(a):
    for p in show_pages():
        print(f"{p['id']:10} {p['title']:10} from {p['mod']}{', no page of its own' if p.get('hidden') else ''}")
    for mod, why in read_pages()[1].items():
        print(f"! {mod}: {'; '.join(why)}")


def cmd_open(a):
    if a.page in {p["id"] for p in pages() if not p.get("hidden")}:
        cmd = ["herdr-app", "do", f"orchestra.{a.page}"]
    elif a.page in ("oncall", "prs", "jira", "usage"):
        store.die(f"The page {a.page} is not there: its module is off or not installed.")
    elif a.page in ("board", "board-off"):  # the details beside the chat
        if a.page == "board":
            store.sh("herdr-app", "do", "layout.select", '{"stack":"crew-body","child":"crew-home"}')
        if (
            ((store.load(f"{store.APP}/settings.json", {}) or {}).get("layouts") or {}).get("herdr-orchestra") or {}
        ).get("keep_details"):  # Herdr refuses both: an option of the layout keeps them open
            if a.page == "board-off":
                store.die("The details stay open: \"Keep the details open\" is on in Herdr's Settings, Look.")
            print("Shown on the user's screen.")
            return
        cmd = ["herdr-app", "do", "layout.show" if a.page == "board" else "layout.hide", '{"id":"crew-board"}']
    else:
        t = tasks.find(store.peek_state(), a.page)
        if not t.get("terminal"):
            store.die(f"{t['id']} has no open tab. `crew resume {t['id']} --focus` reopens it.")
        store.sh("herdr-app", "do", "layout.select", '{"stack":"crew-body","child":"crew-worker"}')
        cmd = ["herdr-app", "do", "agent.focus", json.dumps({"terminal": t["terminal"]})]
    r = store.sh(*cmd)
    if r.returncode:
        store.die((r.stderr or r.stdout).strip()[:200])
    print("Shown on the user's screen.")


def feed_points():
    """The open points in the feeds. A feed that cannot be read, or has no list, changes nothing."""
    for p in pages():
        if p.get("feed") and (f := feed_of(p)) and isinstance(f.get("points"), list):
            sync_points(p["id"], f["points"])


def sync_points(page, points):
    """What a module still has open (for on-call: alerts and unanswered drafts) as open points, one for each key. They hold a number, a customer and a link, never the alert's text.
    A point that is gone is settled. What the user settled stays settled, unless a later shift left it open again."""
    want = {p["key"]: p for p in points if isinstance(p, dict) and p.get("key") and p.get("text")}
    now = int(time.time())
    mine = lambda l: (
        l.get("oncall") and l.get("page", "oncall") == page
    )  # "oncall" holds the module's key; the name is from when only on-call had one
    if not want and not any(mine(l) and l["state"] == "open" for l in store.peek_state().get("loose", {}).values()):
        return
    with store.state() as s:
        left = next((p.get("left") or p["title"] for p in pages() if p["id"] == page), page)
        box = s.setdefault("loose", {})
        have = {l["oncall"]: l for l in box.values() if mine(l)}
        names = {t["customer"].lower(): t["customer"] for t in s["tasks"].values()}
        for key, p in want.items():
            who = p.get("customer") or ""
            new = {
                "text": store.clean(p["text"])[:300],
                "links": [x for x in p.get("links") or [p.get("link")] if x],
                "drafts": int(p.get("drafts") or 0),
                "tiny": p.get("tiny"),
                "customer": names.get(who.lower()) or who[:1].upper() + who[1:] or left,
            }
            l = have.get(key)
            if not l:
                n = s.get("next_loose", 1)
                s["next_loose"] = n + 1
                box[f"l{n}"] = {
                    "id": f"l{n}",
                    "task": shift_of({"page": page}),
                    "title": left,
                    "unsent": False,
                    "draft": None,
                    "ts": int(p.get("ts") or now),
                    "state": "open",
                    "ended": None,
                    "why": "",
                    "log": [[now, "added"]],
                    "oncall": key,
                    "page": page,
                    **new,
                }
            elif l["state"] == "open":
                l.update(new)
            elif l.get("auto") or int(p.get("ts") or 0) > (l["ended"] or 0):
                l.update(state="open", ended=None, why="", auto=False, ts=int(p.get("ts") or now), **new)
                l["log"].append([now, "open again"])
        for key, l in have.items():
            if key not in want and l["state"] == "open" and not l.get("keep"):
                leftover.settle(l, "done", "Closed, taken or answered")
                l["auto"] = True


def shift_of(l):
    return (
        "on-call" if l.get("page", "oncall") == "oncall" else l["page"]
    )  # the subject of a module's open points; "on-call" is from when only that one had them


def point_done(l):
    """The user's own click also settles it at its module."""
    p = next((p for p in pages() if p["id"] == l.get("page", "oncall")), {})
    if p.get("points"):
        program(p["points"], l["oncall"])


def form_of(p):
    """The groups of a module's settings, or none when it does not answer."""
    try:
        return json.loads(program(p["settings"]["read"]).stdout)["groups"]
    except (ValueError, KeyError, TypeError):
        return []


def module_program(*args):
    return store.sh(sys.executable, os.path.expanduser("~/.local/share/herdr-modules/program/module"), *args)


def modules_form():
    """The installed modules, each with a switch. crew itself is not there: this window goes with it."""
    try:
        ms = json.loads(module_program("list", "--json").stdout)
    except ValueError:
        return []
    fs = []
    for m in ms:
        if m["name"] == "crew":
            continue
        name, _, help = m["title"].partition(": ")
        fs.append(
            {
                "key": f"module:{m['name']}",
                "label": name,
                "help": help and help[0].upper() + help[1:] + ".",
                "kind": "choice",
                "options": [["true", "On"], ["false", "Off"]],
                "value": str(m["on"]).lower(),
                **(
                    {"ask": ["false", "Click again to turn it off. It stops working in the background too."]}
                    if m["asks"]
                    else {}
                ),
            }
        )
    return (
        [{"id": "crew:modules", "title": "Modules", "icon": choices.ICONS["modules"], "crew": True, "fields": fs}]
        if fs
        else []
    )


def act_modules(values, was, dry):
    now = {f["key"]: f["value"] for g in modules_form() for f in g["fields"]}
    for k, v in values.items():
        if k not in now or v not in ("true", "false"):
            store.die("Not a module that is installed.")
        if was.get(k, now[k]) != now[k]:
            store.die("Changed in the meantime, somewhere else. Nothing was changed.")
        if dry:
            print(json.dumps({"set": {k: v}}))
            continue
        r = module_program("on" if v == "true" else "off", k.split(":", 1)[1])
        if r.returncode:
            store.die((r.stderr or r.stdout).strip()[:300] or "The module program gave no reason.")
    if not dry:
        show_pages()
        place_pages()


def limits():
    """Claude's limits as the module that reads them has them: [{"name", "used", "resets"}]."""
    return next(
        (
            feed_of(p, "rows").get("limits") or []
            for p in pages()
            if (p.get("rows") or {}).get("limits") and feed_of(p, "rows")
        ),
        [],
    )
