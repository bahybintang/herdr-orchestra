"""What the program of a module needs that reads another system (GitHub, Jira) and writes to it for the user: its files, one read at a time, and no writes for an agent.
Runs with the Python of macOS (3.9) and nothing else."""

import contextlib, datetime as dt, fcntl, json, os, re, signal, subprocess, sys, time

sys.dont_write_bytecode = True  # Herdr reads a mod again when a file in its folder changes
HOME = os.path.expanduser("~")
LATE = 100  # seconds for one read; the page stops waiting a little later
SECRET = re.compile(
    r"(?i)\b(AKIA[0-9A-Z]{12,}|sk-[\w-]{16,}|gh[pousr]_\w{20,}|xox[a-z]-[\w-]{10,}|eyJ[\w-]{20,}\.[\w.-]+)|((?:token|secret|password|passwd|api_?key)[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+"
)


def clean(s):
    return SECRET.sub(lambda m: (m.group(2) or "") + "[removed]", s or "")


def tidy(s):
    return clean(re.sub(r"<!--.*?-->", "", s or "", flags=re.S)).strip()


def die(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def stamp(x):
    return int(
        dt.datetime.fromisoformat(
            re.sub(
                r"([+-]\d\d)(\d\d)$", r"\1:\2", re.sub(r"\.\d+", "", x or "1970-01-01T00:00:00Z").replace("Z", "+00:00")
            )
        ).timestamp()
    )


def ago(ts):
    m = max(0, int((time.time() - ts) / 60))
    return f"{m}m" if m < 90 else f"{m // 60}h" if m < 2880 else f"{m // 1440}d"


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, data):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def sh(*args, timeout=90, env=None):
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            env={**os.environ, **(env or {})},
        )
    except FileNotFoundError:
        return subprocess.CompletedProcess(args, 127, "", f"{args[0]} is not installed")
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 1, "", str(e))


def ask_json(*args, env=None, timeout=40, empty=None):
    """A program's JSON. `empty` is the answer when it prints nothing at all."""
    r = sh(*args, timeout=timeout, env=env)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[:200] or f"{args[0]} failed")
    if empty is not None and not r.stdout.strip():
        return empty
    at = min((x for x in (r.stdout.find("["), r.stdout.find("{")) if x >= 0), default=0)
    return json.loads(r.stdout[at:])


def by_agent():
    """True inside a Herdr terminal, or below an agent whatever its environment says."""
    if os.environ.get("HC_TERMINAL_ID"):
        return True
    ps = {
        int(a): (int(b), c)
        for a, b, c in (
            l.split(None, 2)
            for l in sh("ps", "-axo", "pid=,ppid=,comm=").stdout.splitlines()
            if len(l.split(None, 2)) == 3
        )
    }
    pid = os.getppid()
    while pid in ps and pid > 1:
        if re.search(r"(^|/)(claude|codex|gemini|opencode|herdr-core|hc)( |$)|/claude/versions/", ps[pid][1]):
            return True
        pid = ps[pid][0]
    return False


def user_only():
    if by_agent():
        die("Only the user's own click in Herdr can do this. Ask the user instead.")


class Store:
    """The files of one module, in ~/.local/share/herdr-modules/<name>/: data.json (what was read last), rows.json (for crew), config.json, actions.log."""

    def __init__(self, name):
        self.dir = f"{HOME}/.local/share/herdr-modules/{name}"
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self.path = lambda f: f"{self.dir}/{f}"

    def data(self):
        return load(self.path("data.json"), {}) or {}

    def config(self):
        return load(self.path("config.json"), {}) or {}

    def log(self, *words):
        with open(self.path("actions.log"), "a", encoding="utf-8") as f:
            f.write(" ".join([time.strftime("%F %T"), *(w for w in words if w)]) + "\n")

    def read(self, get, rows, fresh=False):
        """One read at a time. Who asks while one runs gets its result; `fresh` reads again, because the running one may be from before a change.
        get() returns the new data. data.json also says that a read runs (`run`), and why the last one failed (`error`). Returns that reason."""
        with open(self.path(".lock"), "w") as l:
            try:
                fcntl.flock(l, fcntl.LOCK_EX | fcntl.LOCK_NB)
                waited = False
            except OSError:
                fcntl.flock(l, fcntl.LOCK_EX)
                waited = True
            d = self.data()
            run = d.get("run") or {}
            if waited and not fresh and run.get("end"):
                return d.get("error")
            d["run"] = run = {"pid": os.getpid(), "start": time.time(), "end": None}
            save(self.path("data.json"), d)

            def late(*_):
                raise TimeoutError(f"no answer within {LATE} seconds")

            old = {n: signal.signal(n, late) for n in (signal.SIGALRM, signal.SIGTERM)}
            signal.alarm(LATE)
            try:
                d.update(get())
                d.update(at=int(time.time()), error=None)
            except Exception as e:
                d["error"] = clean(str(e))[:200] or "no reason given"
            finally:
                signal.alarm(0)
                [signal.signal(n, h) for n, h in old.items()]
                run["end"] = time.time()
                save(self.path("data.json"), d)
            save(self.path("rows.json"), rows(d))
            return d["error"]


# ---- settings of a module, as docs/modules.md describes the form. A field has `of`, which turns the text into the
# value and raises ValueError with the reason when it cannot be used
HOST = r"[a-z0-9-]+(\.[a-z0-9-]+)+"


def host(x):
    x = re.sub(r"^https?://|/+$", "", x.lower())
    return x if re.fullmatch(HOST, x) else no(f"{x[:80] or 'this'} does not look right. Example: company.example.com")


def no(why):
    raise ValueError(why)


def switch(x):
    return x == "true" if x in ("true", "false") else no("choose on or off.")


def as_text(v):
    return (
        ""
        if v is None
        else str(v).lower()
        if isinstance(v, bool)
        else "\n".join(map(str, v))
        if isinstance(v, list)
        else str(v)
    )


ON_OFF = {"kind": "choice", "options": [["true", "On"], ["false", "Off"]], "of": switch}


def print_form(groups, now):
    """`groups`: [{"id", "title", "icon", "fields": [...]}] with the value of each field from `now`."""
    print(
        json.dumps(
            {
                "rev": "",
                "groups": [
                    {
                        **g,
                        "fields": [
                            {**{k: v for k, v in f.items() if k != "of"}, "value": as_text(now.get(f["key"]))}
                            for f in g["fields"]
                        ],
                    }
                    for g in groups
                ],
            },
            ensure_ascii=False,
        )
    )


def save_fields(store, groups, now, text):
    """Saves all of it or nothing. `was` has the values that the user saw. Returns what is new."""
    try:
        d = json.loads(text)
        values, was = d["values"], d.get("was") or {}
        assert values and isinstance(values, dict) and isinstance(was, dict)
    except (ValueError, KeyError, TypeError, AssertionError):
        die("Not the settings form.")
    fields = {f["key"]: f for g in groups for f in g["fields"]}
    new = {}
    for k, v in values.items():
        if k not in fields:
            die(f"Not a setting: {str(k)[:100]}")
        if k in was and as_text(now.get(k)) != was[k]:
            die(f"{fields[k]['label']}: changed in the meantime, somewhere else. Nothing was saved.")
        try:
            new[k] = fields[k]["of"](str(v).strip())
        except ValueError as e:
            die(f"{fields[k]['label']}: {e}")
    save(store.path("config.json"), {**now, **new})
    store.log("settings", json.dumps(new, ensure_ascii=False))
    print(json.dumps({"ok": True}))
    return new


CREW = os.environ.get("CREW_HOME") or f"{HOME}/.crew"


def from_crew(name, keys):
    """The settings of a module that was a part of crew before version 1.4.0: {crew's name: the name here}. Taken over once; crew's own file is only read."""
    own = f"{HOME}/.local/share/herdr-modules/{name}/config.json"
    if os.path.exists(own):
        return load(own, {}) or {}
    was = load(f"{CREW}/config.json", {}) or {}
    return {new: was[old] for old, new in keys.items() if was.get(old) is not None}


SLACK = {
    "slack_workspace": "workspace",
    "slack_host": "host",
    "slack_skip": "skip",
    "slack_groups_skip": "groups_skip",
    "slack_groups_bots": "groups_bots",
}


def slack_account():
    """(the settings of the module slack, the user's id there): for a module that reads a thread or a draft."""
    c = from_crew("slack", SLACK)
    me = (load(f"{HOME}/.local/share/herdr-modules/slack/known.json", {}) or {}).get("me") or (
        load(f"{CREW}/state.json", {}) or {}
    ).get("slack_me")
    return c, me


def run_for_user(cmd, text=None, env=None):
    """Runs the user's action. Ends with the other system's own words when it refuses."""
    r = subprocess.run(
        cmd, input=text or "", capture_output=True, text=True, timeout=90, env={**os.environ, **(env or {})}
    )
    said = (r.stderr.strip() + "\n" + r.stdout.strip()).strip()
    if r.returncode or "✗" in said:
        why = ""
        with contextlib.suppress(Exception):
            d = json.loads(r.stdout)
            why = " ".join(
                [
                    d.get("message", ""),
                    *(e if isinstance(e, str) else e.get("message", "") for e in d.get("errors", [])),
                ]
            )
        die(clean(why or said.replace("✗ Error:", "").strip())[:300] or "It did not work.")
    return said


def show(out):
    """A ticket or pull request for somebody who reads it in a terminal."""
    return (
        "\n".join(f"{k}: {v}" for k, v in out["facts"])
        + "\n\n"
        + out["md"]
        + "".join(
            f"\n\n--- {c['name']}, {ago(c['ts'])} ago{' (' + c['tag'] + ')' if c.get('tag') else ''}\n{c['md']}"
            for c in out["talk"][-15:]
        )
    )


def finish(out):
    """The last 60 messages in order, without empty ones, and the facts that are known."""
    out["talk"] = sorted((c for c in out["talk"] if c["md"] or c.get("tag")), key=lambda c: c["ts"])[-60:]
    out["facts"] = [x for x in out["facts"] if x[1]]
    out["md"] = tidy(out["md"])[:14000]
    return out
