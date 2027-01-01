"""What everything else stands on: the files in ~/.crew, one lock around the state, the settings, and the journal."""
import contextlib, fcntl, json, os, re, subprocess, sys, time

HOME = os.path.expanduser("~")
ROOT = os.environ.get("CREW_HOME") or f"{HOME}/.crew"
APP = os.environ.get("HERDR_APP_HOME") or f"{HOME}/.config/herdr-app"
STATE, EVENTS, LOCK = f"{ROOT}/state.json", f"{ROOT}/journal/events.jsonl", f"{ROOT}/.lock"
CREW = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "bin", "crew")  # the command itself
LAYOUT = f"{APP}/layouts/herdr-orchestra.json"
SECRET = re.compile(r"(?i)\b(AKIA[0-9A-Z]{12,}|sk-[\w-]{16,}|gh[pousr]_\w{20,}|xox[a-z]-[\w-]{10,}|eyJ[\w-]{20,}\.[\w.-]+)|((?:token|secret|password|passwd|api_?key)[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+")
LIVE = ("queued", "active")
MINE = "Decision (from the user)"   # how an answer of the user to a worker starts

def clean(s):
    return SECRET.sub(lambda m: (m.group(2) or "") + "[removed]", s or "")

def die(msg, code=1):
    print(msg, file=sys.stderr); sys.exit(code)

def sh(*args, timeout=90, cwd=None):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=cwd, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 1, "", str(e))

def load(path, default):
    try:
        with open(path) as f: return json.load(f)
    except FileNotFoundError:
        return default

WARNED = {}  # file -> what is wrong with it, while its last good copy is used

def load_kept(path, default):
    """state.json or config.json, or the last good copy when it cannot be read: a cut file or a typo must not stop everything."""
    try: d = load(path, default); assert isinstance(d, dict), "it does not hold an object"; WARNED.pop(path, None); return d
    except (ValueError, AssertionError) as e: why = str(e)
    try: d = load(last_of(path), None)
    except ValueError: d = None
    if not isinstance(d, dict): die(f"{path} cannot be read ({why}), and there is no good copy of it. Correct it by hand, or move it away to start empty.")
    if path not in WARNED: print(f"crew: {path} cannot be read ({why}). The last good version is used.", file=sys.stderr)
    WARNED[path] = f"{os.path.basename(path)} cannot be read: {why}"; return d

def last_of(path): return f"{ROOT}/backup/last-{os.path.basename(path)}"

def keep_last(path):
    """The file as it is now, which was just read well, becomes the last good copy. A link, so it costs nothing: save() puts a new file in its place."""
    with contextlib.suppress(OSError):
        os.makedirs(f"{ROOT}/backup", exist_ok=True); tmp = f"{last_of(path)}.{os.getpid()}"
        with contextlib.suppress(FileNotFoundError): os.unlink(tmp)
        os.link(path, tmp); os.replace(tmp, last_of(path))

def save(path, data, indent=1):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w") as f: json.dump(data, f, indent=indent, ensure_ascii=False); f.write("\n" * (indent > 1))
    os.chmod(tmp, 0o600); os.replace(tmp, path)

CONFIG = f"{ROOT}/config.json"
# What counts when config.json does not say it. Values of a company (sites, workspace) stand only in config.json. The form for all of it: SETTINGS.
DEFAULTS = {"max_working": 10, "hands_off_minutes": 10, "away_hours": 3, "worker_model": "claude-opus-5-6", "simple_model": "claude-sonnet-5-6", "worker_effort": "auto", "simple_effort": "auto", "main_model": "claude-opus-5-6", "main_effort": "high", "remote_control": True, "adopt": False, "auto_fresh": False,
            "fetch_minutes": 5, "sort": True, "sort_minutes": 30, "sort_model": "claude-haiku-5-5", "slack": True, "slack_workspace": None, "slack_host": None, "slack_skip": [], "slack_groups_skip": [], "slack_groups_bots": False,
            "pr_clear": True, "pr_worker": False, "pr_folder": "~/Documents/Work/PR reviews"}
# Only by hand in config.json, not in the form. trusted_folders: work folders where Claude does not ask "Trust this folder?". not_pr: words of the company's own document tools, so that
# a request with one of them is not taken for a pull request. pr_account: the GitHub account for reviews, when gh has more than one. spaces: see space_of().
BY_HAND = {"trusted_folders": [], "not_pr": [], "pr_account": None, "spaces": {}}
def config(): return {**DEFAULTS, **BY_HAND, **load_kept(CONFIG, {})}

@contextlib.contextmanager
def state():
    """Read, change and save the state under one lock. Never call hc inside for long."""
    import follow, views  # here, not above: they stand on this file
    with open(LOCK, "w") as l:
        fcntl.flock(l, fcntl.LOCK_EX)
        s = load_kept(STATE, {"next": 1, "tasks": {}, "main": None, "mains": [], "outbox": []})
        before = json.dumps(s, sort_keys=True)
        yield s
        follow.follow_sync(s)
        if json.dumps(s, sort_keys=True) != before:
            if STATE in WARNED: os.replace(STATE, f"{ROOT}/backup/broken-state-{time.strftime('%Y%m%d-%H%M%S')}.json")  # kept, to look at
            else: keep_last(STATE)
            save(STATE, s); WARNED.pop(STATE, None); views.render(s)

def peek_state():
    return load_kept(STATE, {"next": 1, "tasks": {}, "main": None, "mains": [], "outbox": []})

def event(task, kind, text="", by=None):
    e = {"ts": int(time.time()), "task": task, "kind": kind, "text": clean(text)[:4000]}
    if by: e["by"] = by
    with open(EVENTS, "a") as f:
        os.chmod(EVENTS, 0o600); f.write(json.dumps(e, ensure_ascii=False) + "\n")

def events_of(ids=None):
    out = {}
    try:
        for line in open(EVENTS):
            try: e = json.loads(line)
            except ValueError: continue
            if ids is None or e["task"] in ids: out.setdefault(e["task"], []).append(e)
    except FileNotFoundError: pass
    return out

def from_panel():
    """The user's own words come from Herdr's panel, never from inside a terminal, where agents run."""
    if by_agent(): die("Only the user's own panel in Herdr can do this. Ask the user instead.")

def by_agent():
    """True inside a Herdr terminal, or below an agent whatever its environment says."""
    if os.environ.get("HC_TERMINAL_ID"): return True
    ps = {int(a): (int(b), c) for a, b, c in (l.split(None, 2) for l in sh("ps", "-axo", "pid=,ppid=,comm=").stdout.splitlines() if len(l.split(None, 2)) == 3)}; pid = os.getppid()
    while pid in ps and pid > 1:
        if re.search(r"(^|/)(claude|codex|gemini|opencode|herdr-core|hc)( |$)|/claude/versions/", ps[pid][1]): return True
        pid = ps[pid][0]
    return False
