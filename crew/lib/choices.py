"""crew's settings as the Settings window shows them. config.json stays the source and can still be edited by hand."""
import contextlib, datetime as dt, json, os, re, time
import folders, claude_models as models, modules, slack, store, views

stamp = lambda x: int(dt.datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", (x or "1970-01-01T00:00:00Z").replace("Z", "+00:00"))).timestamp())
MODELS = models.models()
EFFORTS = [(models.STANDARD, "Standard"), *models.EFFORTS]
THINKS = "More effort thinks longer and uses your limits faster."
HOST = r"[a-z0-9-]+(\.[a-z0-9-]+)+"
def f_(key, label, kind, help, **k): return {"key": key, "label": label, "kind": kind, "help": help, **k}   # range: lowest, highest, step of - and +, unit. Any whole number between the two can be typed, so a limit stands only where a value beyond it cannot work or is a slip of the keys
ICONS = {"modules": "layers", "workers": "users", "chat": "diamond", "reading": "inbox", "slack": "message-square", "prs": "git-pull-request"}
SETTINGS = [  # one group for each function, so that a group can go with its function
    ("workers", "Workers", [
        f_("max_working", "Workers at the same time", "number", "More tasks wait in the queue. Each worker uses your Claude limits, so a higher number uses them faster.", range=[1, 999, 1, ""]),
        f_("worker_model", "Model for workers", "model", "For new tasks. A task that is open or queued keeps its own."),
        f_("worker_effort", "Effort for workers", "choice", THINKS, options=EFFORTS, beside="worker_model", both="Model and effort for workers"),
        f_("simple_model", "Model for simple tasks", "model", "For new tasks that the orchestrator calls simple."),
        f_("simple_effort", "Effort for simple tasks", "choice", "", options=EFFORTS, beside="simple_model", both="Model and effort for simple tasks"),
        f_("hands_off_minutes", "Keep a task to yourself for", "number", "After you type to a worker, the orchestrator's messages to it wait this long.", range=[1, 1440, 1, "min"]),
        f_("adopt", "Take over chats you start yourself", "switch", "A Claude chat that you open in a space also becomes a task. Chats taken over before stay tasks.")]),
    ("chat", "Orchestrator chat", [
        f_("main_model", "Model", "model", "From the next orchestrator chat. The one that is open keeps its own."),
        f_("main_effort", "Effort", "choice", THINKS, options=EFFORTS, beside="main_model", both="Model and effort"),
        f_("auto_fresh", "Start a new chat each day", "switch", "By itself, after 04:00, when the chat is from an earlier day and you were away."),
        f_("away_hours", "You are away after", "number", "Hours without anything happening in the orchestrator's chat. Used for the new chat of the day.", range=[1, 168, 1, "h"]),
        f_("remote_control", "Follow chats on your phone", "switch", "With Claude's Remote Control, for the orchestrator and the workers. Only for new chats.")]),
    ("reading", "Reading and sorting", [
        f_("fetch_minutes", "Read Slack, Jira and GitHub every", "number", "It only reads, and uses no AI.", range=[1, 1440, 1, "min"]),
        f_("sort", "Sort new Slack and Jira items", "switch", "By itself, a small model decides what needs you. It costs a little. When off, every new item counts as needing you."),
        f_("sort_minutes", "Sort every", "number", "Only when there is something new.", range=[1, 1440, 5, "min"]),
        f_("sort_model", "Model for sorting", "model", "From the next time it sorts. A larger model costs more.")]),
    ("slack", "Slack messages", [
        f_("slack", "Read Slack", "switch", "Messages that name you come into the Inbox. It needs the workspace ID below. When off, nothing new comes in."),
        f_("slack_skip", "Senders to leave out", "list", "Their new messages do not come into the Inbox. What is there already stays."),
        f_("slack_groups_skip", "Groups to leave out", "list", "New messages to these groups do not come into the Inbox. A message that also names you still does."),
        f_("slack_groups_bots", "Show what apps post to your groups", "switch", "Such as alerts and reminders. New messages only."),
        f_("slack_workspace", "Workspace ID", "text", "From the next read. This Mac must be signed in to it.", match=r"T[A-Z0-9]{6,}", example="T0123ABCD"),
        f_("slack_host", "Workspace address", "text", "For the links to your Slack drafts.", match=HOST, example="company.slack.com")]),
    ("prs", "GitHub PRs", [
        f_("pr_clear", "Clear finished PR requests", "switch", "A request leaves the Inbox by itself when all its PRs are merged, closed or approved by you."),
        f_("pr_worker", "Let workers approve PRs", "switch", "By itself, a worker reviews the PRs that people ask you for, approves them in your name and adds the check mark in Slack. It uses your Claude limits. Works only while “Clear finished PR requests” is on.", ask=["true", "Click again to turn it on. Workers then approve PRs in your name, without asking you"]),
        f_("pr_folder", "Folder for these workers", "text", "For new tasks. It is made when it is not there.", example="~/Documents/Work/PRs")]),
]
FIELDS = {f["key"]: f for _, _, fs in SETTINGS for f in fs}

def as_text(f, v):
    """A value as the text that the form shows and sends."""
    if f["kind"] == "list": return "\n".join(map(str, [v] if isinstance(v, str) else v or []))
    return "" if v is None else str(v).lower() if isinstance(v, bool) else str(v)

def read_config():
    try: d = store.load(store.CONFIG, {})
    except (ValueError, OSError) as e: store.die(f"config.json cannot be read, so nothing was changed. Correct it by hand first: {e}")
    return d if isinstance(d, dict) else store.die("config.json does not hold settings, so nothing was changed. Correct it by hand first.")

def settings_rev():
    import hashlib
    with contextlib.suppress(FileNotFoundError), open(store.CONFIG, "rb") as f: return hashlib.sha256(f.read()).hexdigest()[:16]
    return ""

def settings_form():
    c = {**store.DEFAULTS, **read_config()}; s = store.peek_state(); out = modules.modules_form()
    for gid, title, fs in SETTINGS:
        rows = []
        for f in fs:
            v = as_text(f, c[f["key"]]); r = {k: f[k] for k in ("key", "label", "help", "kind", "range", "example", "beside", "both", "ask") if k in f} | {"value": v}
            if f["kind"] in ("model", "choice"): o = MODELS if f["kind"] == "model" else models.efforts(c[f["beside"]]) if "beside" in f else f["options"]; r.update(kind="choice", options=[list(x) for x in o] + [[v, v or "Not set"]] * (v not in dict(o)))
            if f["kind"] == "switch": r.update(kind="choice", options=[["true", "On"], ["false", "Off"]])
            if f["kind"] == "list": r["names"], r["known"] = slack.slack_known(s, f["key"])
            rows.append(r)
        out.append({"id": f"crew:{gid}", "title": title, "icon": ICONS[gid], "crew": True, "fields": rows})
    return {"rev": settings_rev(), "groups": out}   # the same shape as the on-call agent's /api/settings

def to_value(f, text, s):
    """The text of one field as its value. Stops with the reason when it cannot be used."""
    text = str(text).strip(); bad = lambda why: store.die(f"{f['label']}: {why}"); kind = f["kind"]
    if kind == "number":
        low, high = f["range"][:2]; return int(text) if re.fullmatch(r"[0-9]{1,6}", text) and low <= int(text) <= high else bad(f"enter a whole number from {low} to {high}.")
    if kind == "switch": return text == "true" if text in ("true", "false") else bad("choose on or off.")
    if kind in ("model", "choice"): return text if text in dict(MODELS if kind == "model" else f["options"]) else bad("choose one from the list.")
    if kind == "list":
        names, _ = slack.slack_known(s, f["key"]); group = f["key"] == "slack_groups_skip"; plain = lambda x: str(x).strip().lstrip("@").lower(); ids = {plain(n): k for k, n in names.items()} | {k.lower(): k for k in names}; had = {plain(x): x for x in store.config()[f["key"]] or []}; out = []
        for x in filter(None, map(str.strip, text.splitlines())):
            if len(x) > 80: bad("a name has at most 80 characters.")
            if plain(x) in had: out.append(had[plain(x)]); continue  # as it stands in the file
            if group and plain(x) not in ids: bad(f"there is no Slack group named {x}.")
            out.append(ids.get(plain(x)) or plain(x))
        return list(dict.fromkeys(out))
    if not text: bad("this cannot be empty.")
    if f.get("match") == HOST: text = re.sub(r"^https?://|/+$", "", text.lower())
    if f.get("match") and not re.fullmatch(f["match"], text): bad(f"{text[:80]} does not look right. Example: {f['example']}")
    if f["key"] == "pr_folder":
        mine = store.config()["trusted_folders"]; inside = lambda r: (os.path.realpath(os.path.expanduser(text)) + "/").startswith(os.path.realpath(os.path.expanduser(r)) + "/")
        if mine and not any(map(inside, folders.trusted())): bad(f"choose a folder in {' or '.join(mine)}. Workers may not start elsewhere.")
        if not mine and (not inside(store.HOME) or os.path.realpath(os.path.expanduser(text)) == os.path.realpath(store.HOME)): bad("choose a folder inside your home folder.")
    return text

def act_settings(a):
    """The user's own change in the Settings window: {"values": {key: text}, "was": {key: the text they saw}}. All of it is saved, or nothing."""
    if a.action != "settings": store.die("Unknown action.")
    try: d = json.loads(a.text); values, was = d["values"], d.get("was") or {}; assert values and isinstance(values, dict) and isinstance(was, dict)
    except (ValueError, KeyError, TypeError, AssertionError): store.die("Not the settings form.")
    if any(k.startswith("module:") for k in values): return modules.act_modules(values, was, a.dry_run)
    if unknown := [k for k in values if k not in FIELDS]: store.die(f"Not a setting: {', '.join(unknown)[:100]}")
    with store.state() as s:
        c = read_config(); now = {**store.DEFAULTS, **c}
        if old := [FIELDS[k]["label"] for k in values if k in was and as_text(FIELDS[k], now[k]) != was[k]]: store.die(f"{', '.join(old)}: changed in the meantime, somewhere else. Nothing was saved.")
        new = {k: to_value(FIELDS[k], v, s) for k, v in values.items()}
        for f in FIELDS.values():
            if "beside" in f and {f["key"], f["beside"]} & set(new) and (e := {**now, **new}[f["key"]]) != models.STANDARD and e not in models.levels(m := {**now, **new}[f["beside"]]): store.die(f"{f['label']}: {models.name(m)} does not have the level {dict(EFFORTS).get(e, e)}. Choose another one, or Standard.")
        if a.dry_run: print(json.dumps({"set": new})); return
        try: store.save(store.CONFIG, {**c, **new}, 2)
        except OSError as e: store.die(f"config.json could not be written: {e.strerror}. Nothing was saved.")
        if new.get("slack_workspace", now["slack_workspace"]) != now["slack_workspace"]:  # who the user is there, and its groups, are read again
            s.pop("slack_me", None)
            with contextlib.suppress(OSError): os.replace(f"{store.ROOT}/view/.slack-groups.json", f"{store.ROOT}/view/.slack-groups.before.json")
        with contextlib.suppress(Exception): views.render(s)  # it is saved; the recorder draws the board again anyway
    with open(f"{store.ROOT}/logs/actions.log", "a") as l: l.write(f"{time.strftime('%F %T')} crew settings {json.dumps(new, ensure_ascii=False)}\n")
    print(json.dumps({"ok": True, "rev": settings_rev()}))

def cmd_settings(a):
    d = settings_form()
    if a.json: print(json.dumps(d, ensure_ascii=False)); return
    for g in d["groups"]:
        print(g["title"])
        for f in g["fields"]: v = f["value"]; print(f"  {f['label']}: " + (", ".join(f["names"].get(x, x) for x in v.splitlines()) or "none" if f["kind"] == "list" else dict(map(tuple, f.get("options", []))).get(v, v) or "not set") + f"  ({f['key']})")
    print("Only the user changes these, in the Settings window (cmd-,).")

def cmd_act(a):
    """The user's own click in the Settings window. Agents are refused."""
    if not a.dry_run: store.from_panel()
    act_settings(a)
