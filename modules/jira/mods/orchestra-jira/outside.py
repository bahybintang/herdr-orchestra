"""What the program of a module needs that reads another system (GitHub, Jira) and writes to it for the user: its files, one read at a time, and no writes for an agent.
Runs with the Python of macOS (3.9) and nothing else."""
import contextlib, datetime as dt, fcntl, json, os, re, signal, subprocess, sys, time

sys.dont_write_bytecode = True  # Herdr reads a mod again when a file in its folder changes
HOME = os.path.expanduser("~")
LATE = 100  # seconds for one read; the page stops waiting a little later
SECRET = re.compile(r"(?i)\b(AKIA[0-9A-Z]{12,}|sk-[\w-]{16,}|gh[pousr]_\w{20,}|xox[a-z]-[\w-]{10,}|eyJ[\w-]{20,}\.[\w.-]+)|((?:token|secret|password|passwd|api_?key)[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+")

def clean(s): return SECRET.sub(lambda m: (m.group(2) or "") + "[removed]", s or "")
def tidy(s): return clean(re.sub(r"<!--.*?-->", "", s or "", flags=re.S)).strip()
def die(msg, code=1): print(msg, file=sys.stderr); sys.exit(code)
def stamp(x): return int(dt.datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", re.sub(r"\.\d+", "", x or "1970-01-01T00:00:00Z").replace("Z", "+00:00"))).timestamp())
def ago(ts): m = max(0, int((time.time() - ts) / 60)); return f"{m}m" if m < 90 else f"{m // 60}h" if m < 2880 else f"{m // 1440}d"

def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError): return default

def save(path, data):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False)
    os.chmod(tmp, 0o600); os.replace(tmp, path)

def sh(*args, timeout=90, env=None):
    try: return subprocess.run(args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, env={**os.environ, **(env or {})})
    except FileNotFoundError: return subprocess.CompletedProcess(args, 127, "", f"{args[0]} is not installed")
    except (OSError, subprocess.TimeoutExpired) as e: return subprocess.CompletedProcess(args, 1, "", str(e))

def ask_json(*args, env=None, timeout=40):
    r = sh(*args, timeout=timeout, env=env)
    if r.returncode: raise RuntimeError((r.stderr or r.stdout).strip()[:200] or f"{args[0]} failed")
    at = min((x for x in (r.stdout.find("["), r.stdout.find("{")) if x >= 0), default=0)
    return json.loads(r.stdout[at:])

def by_agent():
    """True inside a Herdr terminal, or below an agent whatever its environment says."""
    if os.environ.get("HC_TERMINAL_ID"): return True
    ps = {int(a): (int(b), c) for a, b, c in (l.split(None, 2) for l in sh("ps", "-axo", "pid=,ppid=,comm=").stdout.splitlines() if len(l.split(None, 2)) == 3)}; pid = os.getppid()
    while pid in ps and pid > 1:
        if re.search(r"(^|/)(claude|codex|gemini|opencode|herdr-core|hc)( |$)|/claude/versions/", ps[pid][1]): return True
        pid = ps[pid][0]
    return False
def user_only():
    if by_agent(): die("Only the user's own click in Herdr can do this. Ask the user instead.")


class Store:
    """The files of one module, in ~/.local/share/herdr-modules/<name>/: data.json (what was read last), rows.json (for crew), config.json, actions.log."""
    def __init__(self, name):
        self.dir = f"{HOME}/.local/share/herdr-modules/{name}"; os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self.path = lambda f: f"{self.dir}/{f}"
    def data(self): return load(self.path("data.json"), {}) or {}
    def config(self): return load(self.path("config.json"), {}) or {}
    def log(self, *words):
        with open(self.path("actions.log"), "a", encoding="utf-8") as f: f.write(" ".join([time.strftime("%F %T"), *(w for w in words if w)]) + "\n")

    def read(self, get, rows, fresh=False):
        """One read at a time. Who asks while one runs gets its result; `fresh` reads again, because the running one may be from before a change.
        get() returns the new data. data.json also says that a read runs (`run`), and why the last one failed (`error`). Returns that reason."""
        with open(self.path(".lock"), "w") as l:
            try: fcntl.flock(l, fcntl.LOCK_EX | fcntl.LOCK_NB); waited = False
            except OSError: fcntl.flock(l, fcntl.LOCK_EX); waited = True
            d = self.data(); run = d.get("run") or {}
            if waited and not fresh and run.get("end"): return d.get("error")
            d["run"] = run = {"pid": os.getpid(), "start": time.time(), "end": None}; save(self.path("data.json"), d)
            def late(*_): raise TimeoutError(f"no answer within {LATE} seconds")
            old = {n: signal.signal(n, late) for n in (signal.SIGALRM, signal.SIGTERM)}; signal.alarm(LATE)
            try: d.update(get()); d.update(at=int(time.time()), error=None)
            except Exception as e: d["error"] = clean(str(e))[:200] or "no reason given"
            finally:
                signal.alarm(0); [signal.signal(n, h) for n, h in old.items()]
                run["end"] = time.time(); save(self.path("data.json"), d)
            save(self.path("rows.json"), rows(d)); return d["error"]

def run_for_user(cmd, text=None, env=None):
    """Runs the user's action. Ends with the other system's own words when it refuses."""
    r = subprocess.run(cmd, input=text or "", capture_output=True, text=True, timeout=90, env={**os.environ, **(env or {})})
    said = (r.stderr.strip() + "\n" + r.stdout.strip()).strip()
    if r.returncode or "✗" in said:
        why = ""
        with contextlib.suppress(Exception): d = json.loads(r.stdout); why = " ".join([d.get("message", ""), *(e if isinstance(e, str) else e.get("message", "") for e in d.get("errors", []))])
        die(clean(why or said.replace("✗ Error:", "").strip())[:300] or "It did not work.")
    return said

def show(out):
    """A ticket or pull request for somebody who reads it in a terminal."""
    return "\n".join(f"{k}: {v}" for k, v in out["facts"]) + "\n\n" + out["md"] + "".join(f"\n\n--- {c['name']}, {ago(c['ts'])} ago{' (' + c['tag'] + ')' if c.get('tag') else ''}\n{c['md']}" for c in out["talk"][-15:])

def finish(out):
    """The last 60 messages in order, without empty ones, and the facts that are known."""
    out["talk"] = sorted((c for c in out["talk"] if c["md"] or c.get("tag")), key=lambda c: c["ts"])[-60:]; out["facts"] = [x for x in out["facts"] if x[1]]; out["md"] = tidy(out["md"])[:14000]; return out
