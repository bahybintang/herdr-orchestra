#!/usr/bin/python3 -I
"""The user's open Jira tickets, through `acli`. The page runs this; in a terminal:
  jira.py list [--search X]   the tickets assigned to the user
  jira.py show <KEY>          one ticket with its conversation
  jira.py read                read Jira now
  jira.py proof               crew gives keys on standard input and gets back their status (docs/modules.md, Proof)
`act` is the user's own click and refuses agents."""

import argparse, contextlib, hashlib, json, os, re, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from outside import Store, ago, ask_json, clean, die, finish, load, run_for_user, save, sh, show, stamp, tidy, user_only

HOST = r"[a-z0-9-]+(\.[a-z0-9-]+)+"
store = Store("jira")


def site():
    """The address in the settings, else the one that acli is signed in to."""
    if s := store.config().get("site"):
        return s
    r = sh("acli", "jira", "auth", "status")
    if r.returncode == 127:
        raise RuntimeError(
            "acli is not installed: brew tap atlassian/homebrew-acli, brew install acli, then acli jira auth login --web"
        )
    m = re.search(rf"(?m)^\s*Site:\s*({HOST})\s*$", r.stdout)
    if not m:
        raise RuntimeError("acli is not signed in to Jira: acli jira auth login --web")
    return m[1]


def get():
    at = site()
    d = ask_json(
        "acli",
        "jira",
        "workitem",
        "search",
        "--jql",
        "assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC",
        "--fields",
        "key,summary,status,priority",
        "--limit",
        "80",
        "--json",
    )
    rows = [
        {
            "key": x["key"],
            "title": clean(x["fields"]["summary"]),
            "status": x["fields"]["status"]["name"],
            "group": x["fields"]["status"].get("statusCategory", {}).get("name", ""),
            "priority": (x["fields"].get("priority") or {}).get("name"),
            "url": f"https://{at}/browse/{x['key']}",
        }
        for x in d
    ]
    known = load(store.path(".projects.json"), {})  # projects a ticket can be made in: not the service desks
    for k in {x["key"].split("-")[0] for x in rows} - set(known):
        with contextlib.suppress(Exception):
            known[k] = ask_json("acli", "jira", "project", "view", "--key", k, "--json").get("projectTypeKey")
    save(store.path(".projects.json"), known)
    return {"rows": rows, "projects": sorted(k for k, v in known.items() if v and v != "service_desk")}


def for_crew(d):
    rows = d.get("rows", [])
    return {
        "at": d.get("at"),
        "brief": f"{len(rows)} open Jira tickets",
        "find": [
            {
                "id": j["key"],
                "group": "Tickets",
                "icon": "ticket",
                "tone": "ansi4",
                "title": j["title"],
                "sub": f"{j['key']}, {j['status']}",
            }
            for j in rows
        ],
        "open": [
            {
                "key": j["key"],
                "title": f"{j['key']} {j['title']}",
                "ask": j["title"],
                "who": f"Assigned to you, {j['status']}",
                "link": j["url"],
            }
            for j in rows
        ],
    }


def adf(n, depth=0):
    """Jira's document format as Markdown."""
    k = n.get("type")
    kids = n.get("content") or []
    a = n.get("attrs") or {}
    inner = lambda sep="": sep.join(adf(c, depth) for c in kids)
    if k == "text":
        x = n.get("text", "")
        lead, x, tail = re.match(r"(\s*)(.*?)(\s*)$", x, re.S).groups()
        for m in (n.get("marks") or []) if x else []:
            x = {
                "strong": f"**{x}**",
                "em": f"*{x}*",
                "code": f"`{x}`",
                "strike": f"~~{x}~~",
                "link": f"[{x}]({(m.get('attrs') or {}).get('href')})",
            }.get(m["type"], x)
        return lead + x + tail
    if k in ("bulletList", "orderedList", "taskList"):
        return "\n".join(
            ("  " * depth)
            + ("- " if k != "orderedList" else f"{i}. ")
            + "\n".join(adf(g, depth + 1) for g in (c.get("content") or [])).strip()
            for i, c in enumerate(kids, 1)
        )
    if k == "taskItem":
        return inner()
    if k == "heading":
        return "### " + inner()
    if k == "codeBlock":
        return "```\n" + inner() + "\n```"
    if k == "hardBreak":
        return "  \n"
    if k == "rule":
        return "---"
    if k == "table":
        rows = [
            [
                " ".join(adf(x) for x in (c.get("content") or [])).replace("\n", " ").replace("|", "/")
                for c in (r.get("content") or [])
            ]
            for r in kids
        ]
        return "\n".join(
            "| " + " | ".join(r) + " |" + ("\n|" + "---|" * len(r) if i == 0 else "") for i, r in enumerate(rows)
        )
    if k in ("mention", "emoji", "status", "inlineCard", "blockCard"):
        return a.get("text") or a.get("url") or a.get("shortName") or ""
    if k in ("mediaSingle", "mediaGroup", "media"):
        return "*(image)*"
    if k == "blockquote":
        return "\n".join("> " + l for l in inner("\n\n").splitlines())
    return inner("" if k == "paragraph" else "\n\n")


def kind_of(proj, typ):
    """A project's type and the statuses its tickets use (acli cannot list a ticket's own transitions). Kept for a day."""
    path = store.path(".kinds.json")
    d = load(path, {})
    k = f"{proj}/{typ}"
    if d.get(k, {}).get("at", 0) < time.time() - 86400:
        desk = (
            ask_json("acli", "jira", "project", "view", "--key", proj, "--json").get("projectTypeKey") == "service_desk"
        )
        got = ask_json(
            "acli",
            "jira",
            "workitem",
            "search",
            "--jql",
            f'project = "{proj}" AND issuetype = "{typ}" ORDER BY updated DESC',
            "--fields",
            "status",
            "--limit",
            "200",
            "--json",
        )
        order = {"To Do": 0, "In Progress": 1, "Done": 2}
        st = {x["fields"]["status"]["name"]: x["fields"]["status"].get("statusCategory", {}).get("name") for x in got}
        d[k] = {"at": int(time.time()), "desk": desk, "statuses": sorted(st, key=lambda n: (order.get(st[n], 1), n))}
        save(path, d)
    return d[k]


def ticket(key):
    return key if re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", key) else die("Not a ticket key.")


def cmd_list(a):
    d = store.data()
    at = d.get("at")
    q = (a.search or "").lower()
    print(f"Read {ago(at)} ago." if at else "Not read yet.", f"Last try failed: {d['error']}" if d.get("error") else "")
    rows = [x for x in d.get("rows", []) if q in f"{x['key']} {x['title']} {x['status']}".lower()]
    print(f"{len(rows)} open tickets assigned to the user")
    [print(f"  {x['key']}  [{x['status']}]  {x['title'][:120]}  ({x.get('priority')})") for x in rows]


def cmd_show(a):
    f = ask_json(
        "acli",
        "jira",
        "workitem",
        "view",
        ticket(a.ref),
        "--fields",
        "description,created,updated,reporter,priority,comment,status,issuetype,assignee,summary",
        "--json",
    )["fields"]
    text = lambda b: adf(b) if isinstance(b, dict) else b or ""
    typ = (f.get("issuetype") or {}).get("name") or ""
    kind = {"desk": True, "statuses": []}  # not known: take it that the customer reads along
    with contextlib.suppress(Exception):
        kind = kind_of(a.ref.split("-")[0], typ)
    out = finish(
        {
            "md": text(f.get("description")),
            "facts": [
                ["Type", typ],
                ["Reporter", (f.get("reporter") or {}).get("displayName")],
                ["Assignee", (f.get("assignee") or {}).get("displayName") or "Nobody"],
                ["Priority", (f.get("priority") or {}).get("name")],
                ["Created", (f.get("created") or "")[:10]],
                ["Updated", (f.get("updated") or "")[:10]],
            ],
            "status": f["status"]["name"],
            "statuses": [x for x in kind["statuses"] if x != f["status"]["name"]],
            "desk": kind["desk"],
            "talk": [
                {
                    "name": (c.get("author") or {}).get("displayName") or "Someone",
                    "ts": stamp(c.get("created")),
                    "md": tidy(text(c.get("body"))),
                    "tag": None
                    if not kind["desk"]
                    else "Customer can see this"
                    if c.get("jsdPublic", True)
                    else "Internal",
                }
                for c in (f.get("comment") or {}).get("comments", [])
            ],
        }
    )
    print(json.dumps(out) if a.json else show(out))


def cmd_proof(a):
    """How the tickets that a worker names stand now. Only reads."""
    out = {}
    for x in json.load(sys.stdin).get("proof") or []:
        m = re.fullmatch(rf"(?:https://({HOST})/browse/)?([A-Z][A-Z0-9_]+-\d+)(?:\?\S*)?", x["ref"])
        if not m:
            continue
        try:
            if m[1] and m[1] != site():
                continue
            f = ask_json("acli", "jira", "workitem", "view", m[3], "--fields", "status,assignee,resolution", "--json")[
                "fields"
            ]
        except Exception as e:
            gone = re.search(r"(?i)does not exist|not found|404", str(e))
            out[x["id"]] = (
                {"state": "fails", "says": "no such ticket, or you cannot see it"}
                if gone
                else {"state": "wait", "says": f"Jira could not be read: {clean(str(e))[:120]}"}
            )
            continue
        st = f["status"]
        group = (st.get("statusCategory") or {}).get("name") or ""
        miss = [w for w in x.get("want") or [] if w.lower() not in (st["name"].lower(), group.lower())]
        says = [st["name"], f"assigned to {(f.get('assignee') or {}).get('displayName') or 'nobody'}"]
        if group == "Done" and not f.get("resolution"):
            says.append("no resolution set")
        out[x["id"]] = {"state": "fails" if miss else "holds", "says": clean(", ".join(says))}
    print(json.dumps({"proof": out}, ensure_ascii=False))


def cmd_act(a):
    """The user's own click. --dry-run only prints the command."""
    if not a.dry_run:
        user_only()
    if a.action == "settings":
        return save_form(a)
    text, body, ji = a.text.strip(), None, ["acli", "jira", "workitem"]
    if a.action != "create":
        ticket(a.ref)
    if a.action in ("comment", "create", "title") and not text:
        die("Write something first.")
    if a.action == "comment":
        cmd, body = [*ji, "comment", "create", "--key", a.ref, "--body-file"], text
    elif a.action == "status":
        cmd = [*ji, "transition", "--key", a.ref, "--status", a.value or die("Which status?"), "--yes"]
    elif a.action == "assign":
        cmd = [
            *ji,
            "assign",
            "--key",
            a.ref,
            *(["--remove-assignee"] if a.value == "none" else ["--assignee", a.value or "@me"]),
            "--yes",
        ]
    elif a.action == "title":
        cmd = [*ji, "edit", "--key", a.ref, "--summary", text, "--yes"]
    elif a.action == "create":
        title, _, rest = text.partition("\n")
        cmd = [
            *ji,
            "create",
            "--project",
            a.ref,
            "--type",
            a.value or "Task",
            "--summary",
            title.strip(),
            "--assignee",
            "@me",
            "--json",
        ] + (["--description-file"] if rest.strip() else [])
        body = rest.strip() or None
    else:
        die("Unknown action.")
    if a.dry_run:
        print(json.dumps({"cmd": cmd, "file": body}))
        return
    tmp = None
    try:
        if body is not None:
            fd, tmp = tempfile.mkstemp(suffix=".txt")
            os.write(fd, body.encode())
            os.close(fd)
            cmd.append(tmp)
        said = run_for_user(cmd)
    finally:
        if tmp:
            os.unlink(tmp)
    store.log(a.action, a.ref, a.value)
    print(next(iter(re.findall(r"\b[A-Z][A-Z0-9_]+-\d+\b", said)), "Created") if a.action == "create" else "Done.")


# ---- its settings: one form, as docs/modules.md describes it
def rev():
    try:
        with open(store.path("config.json"), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:16]
    except OSError:
        return ""


def cmd_form(a):
    now = store.config().get("site") or ""
    if not now:
        with contextlib.suppress(RuntimeError):
            now = site()
    print(
        json.dumps(
            {
                "rev": rev(),
                "groups": [
                    {
                        "id": "site",
                        "title": "Jira",
                        "icon": "ticket",
                        "fields": [
                            {
                                "key": "site",
                                "label": "Jira site",
                                "kind": "text",
                                "value": now,
                                "help": "For the links to your tickets, from the next read. The tickets come from the Jira login on this Mac.",
                                "example": "company.atlassian.net",
                            }
                        ],
                    }
                ],
            }
        )
    )


def save_form(a):
    try:
        d = json.loads(a.text)
        new = str(d["values"]["site"]).strip()
    except (ValueError, KeyError, TypeError):
        die("Nothing to save.")
    if d.get("rev", "") != rev():
        die("Jira site: changed in the meantime, somewhere else. Nothing was saved.")
    new = re.sub(r"^https?://|/+$", "", new.lower())
    if not re.fullmatch(HOST, new):
        die(f"Jira site: {new[:80] or 'this'} does not look right. Example: company.atlassian.net")
    save(store.path("config.json"), {**store.config(), "site": new})
    print(json.dumps({"ok": True, "rev": rev()}))


def cmd_read(a):
    if why := store.read(get, for_crew, a.fresh):
        die(why)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        x = sub.add_parser(name)
        x.set_defaults(fn=fn)
        return x

    add("list", cmd_list).add_argument("--search")
    add("form", cmd_form)
    x = add("show", cmd_show)
    x.add_argument("ref")
    x.add_argument("--json", action="store_true")
    add("read", cmd_read).add_argument("--fresh", action="store_true")
    add("proof", cmd_proof)
    x = add("act", cmd_act)
    x.add_argument("ref")
    x.add_argument("action")
    x.add_argument("--text", default="")
    x.add_argument("--value", default="")
    x.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    try:
        a.fn(a)
    except RuntimeError as e:
        die(clean(str(e)))


if __name__ == "__main__":
    main()
