"""Investigators in Herdr: the same locked-down Claude, in a tab that the engineer can open and type in.

Nothing depends on the tab. Acknowledging, paging and deadlines stay in the service, and when the tab does not start, hangs or
disappears, the background investigator takes over the same attempt. Alert text is never typed into a terminal, because a line
that starts with "!" would run in a shell there: the service types one fixed sentence and the investigator fetches the alert with a tool."""

import glob, json, os, re, shlex, shutil, signal, subprocess, sys, threading, time, uuid
from . import claude_models, grouping, guidance, remote
from .policy import redact
from .store import DATA
from .system import PATH, ROOT, SETTINGS, command_of, find, need
from .triage import RULES

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools_server.py")
MODES = {"p3": ("P3",), "herdr": ("P1", "P2", "P3")}  # any other value: always in the background
BEGIN = "Fetch the alert with the get_alert tool, then investigate it and submit a verdict."
FIRST = 20  # seconds until the first tool call, or the background investigator takes over
PAUSE = 600  # after a failed tab the next alerts do not lose time on another try
LOST = (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)


class Tab:
    """One investigation in a terminal. The service holds it where it holds the background process."""

    def __init__(self, tabs, r, text):
        self.tabs, self.v, self.r, self.rid, self.text = tabs, tabs.v, r, r["id"], text
        self.run, self.pid, self.address, self.killed, self.over = str(uuid.uuid4()), None, None, False, False
        self.dir = os.path.join(DATA, "run", self.run)

    def poll(self):
        return 0 if self.over else None

    def stop(self):
        self.killed = True  # first: the thread looks at it right after it knows the process
        self.signal()

    def signal(self, how=signal.SIGTERM):
        end_process(self.pid, self.run, how)

    def file(self, name, text=None):
        p = os.path.join(self.dir, name)
        if text is not None:
            with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
                f.write(text)
        return p

    def has(self, name):
        return os.path.exists(os.path.join(self.dir, name))

    def argv(self):
        """The rights are those of the background investigator. dontAsk refuses everything else, so no question can block it."""
        env = {k: os.environ[k] for k in ("HOME", "USER", "LANG", "TMPDIR") if k in os.environ}
        env.update(
            PATH=PATH,
            TERM="xterm-256color",
            COLORTERM="truecolor",
            MCP_TOOL_TIMEOUT="180000",
            MCP_TIMEOUT="30000",
            MAX_MCP_OUTPUT_TOKENS="60000",
            CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
            CLAUDE_CODE_DISABLE_CLAUDE_MDS="1",
            CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION="false",
            DISABLE_AUTOUPDATER="1",
        )
        mcp = {
            "mcpServers": {
                "oncall": {
                    "command": find("python3") or sys.executable,
                    "args": [TOOLS],
                    "env": {
                        **{k: os.environ[k] for k in SETTINGS if os.environ.get(k)},
                        "ONCALL_ALERT": self.rid,
                        "ONCALL_CUSTOMER": self.r["customer"],
                        "ONCALL_DB": self.v.s.path,
                        "ONCALL_RUN": self.run,
                        "ONCALL_TAB": self.dir,
                    },
                }
            }
        }
        q = lambda n: shlex.quote(self.file(n))
        settings = {
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"/usr/bin/touch {q('end')}"}]}]},
            "statusLine": {
                "type": "command",
                "command": f"/bin/cat > {q('cost.new')} && /bin/mv {q('cost.new')} {q('cost')}; echo 'Read-only. A line that starts with ! runs in a shell as you.'",
            },
        }
        self.file("task", self.text)
        name = re.sub(r"\s+", " ", remote.NAME.sub(" ", redact(f"Alert {self.r['tiny']} {self.r['title']}")))[
            :60
        ].strip()
        return [
            "/usr/bin/env",
            "-i",
            *(f"{k}={v}" for k, v in env.items()),
            need("claude"),
            "--session-id",
            self.run,
            "-n",
            name,
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "--mcp-config",
            self.file("mcp.json", json.dumps(mcp)),
            "--settings",
            self.file("settings.json", json.dumps(settings)),
            "--tools",
            "",
            "--allowedTools",
            "mcp__oncall",
            "--permission-mode",
            "dontAsk",
            "--no-chrome",
            "--disable-slash-commands",
            "--append-system-prompt",
            RULES + guidance.text(),
            *claude_models.start(self.v.cfg, self.r["priority"]),
        ]

    def start(self):
        os.makedirs(self.dir, mode=0o700)
        space = self.tabs.space(self.r["customer"])
        labels = {
            "crew.role": "alert",
            "oncall.home": ROOT,
            "oncall.run": self.run,
            "oncall.alert": self.rid,
            **({"herdr.space": space} if space else {}),
        }
        d = json.loads(
            self.tabs.hc(
                "run",
                "--json",
                "--bg",
                "--rm",
                "--no-parent",
                "--no-notify",
                *(x for k, v in labels.items() for x in ("--label", f"{k}={v}")),
                "--cwd",
                self.tabs.folder(),
                "--",
                *self.argv(),
            )
        )
        self.address = d["address"]
        self.pid = int(d.get("pid") or json.loads(self.tabs.hc("get", self.address, "--json"))["pid"])
        self.v.s.x(
            "UPDATE alerts SET pid=?,tab=? WHERE id=? AND run=?",
            self.pid,
            json.dumps({"address": self.address, "run": self.run, "pid": self.pid}),
            self.rid,
            self.run,
        )

    def cost(self):
        try:
            with open(self.file("cost")) as f:
                c = float(json.load(f)["cost"]["total_cost_usd"])
        except LOST:
            return 0
        self.v.s.x("UPDATE alerts SET cost=? WHERE id=? AND run=? AND COALESCE(cost,0)<>?", c, self.rid, self.run, c)
        return c

    def follow(self):
        """(how it ended, why). lost: the tab failed. end: Claude is finished. killed: the service or the engineer stopped it."""
        t0, sent, begun, missed = time.monotonic(), False, False, 0
        self.start()
        while True:
            if self.killed:
                return "killed", None
            if self.run not in command_of(self.pid):
                missed += 1  # one odd look, as in the moment when the program starts, is no end
                if missed == 3:
                    return "lost", "its terminal ended"
                time.sleep(self.tabs.pause)
                continue
            missed = 0
            if not sent and self.has("ready"):
                self.tabs.hc("send", self.address, BEGIN)
                sent = True
            if not begun and self.has("begun"):
                begun = True
                self.v.health("Investigators in Herdr", None)
            if not begun and time.monotonic() - t0 > self.tabs.first:
                return "lost", f"no first check after {self.tabs.first} s"
            if self.cost() > (self.v.cfg.get("budget_usd") or 3):  # --max-budget-usd works only in the background
                return "killed", grouping.BROKE
            if self.has("end"):
                return "end", None
            time.sleep(self.tabs.pause)

    def go(self):
        try:
            self.finish()
        finally:  # whatever fails here, the deadline must see that nobody works on it any more
            self.over = True
            if self.v.procs.get(self.rid) is self:
                self.v.procs.pop(self.rid)

    def finish(self):
        try:
            how, why = self.follow()
        except Exception as e:
            how, why = "killed" if self.killed else "lost", redact(str(e))[:200]
        self.over = True
        now = lambda: self.v.s.one("SELECT * FROM alerts WHERE id=?", self.rid) or {}
        keep = how == "end" and now().get("verdict") in ("real", "unsure")
        if not keep:
            self.signal()
        # The verdict first: a page never waits for Herdr.
        with self.v.lock:
            if self.v.procs.get(self.rid) is self:
                self.v.procs.pop(self.rid)
            r = now()
            if r.get("run") == self.run and r["state"] == "investigating":
                if how == "lost" and not self.killed and not r["verdict"]:
                    self.tabs.failed(self.rid, why)
                    try:
                        self.v.headless(r, self.text)
                    except (OSError, ValueError) as e:
                        self.v.ended(self.rid, f"agent did not start: {e}")
                else:
                    self.v.ended(self.rid, why)
        if how == "lost" and not self.killed:
            self.tabs.tell(why)  # after the start: a notification can take seconds
        if not keep:
            self.tabs.close(self.rid, {"address": self.address, "run": self.run, "pid": self.pid})


class Tabs:
    def __init__(self, svc):
        self.v, self.s, self.first, self.pause, self.retry = svc, svc.s, FIRST, 0.5, 0

    def hc(self, *a, tool="hc"):
        keep = (
            "HOME",
            "USER",
            "TMPDIR",
            "HC_SESSION",
            "HERDR_APP_HOME",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
            "XDG_STATE_HOME",
            "XDG_CACHE_HOME",
        )
        r = subprocess.run(
            [need(tool), *a],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
            env={**{k: os.environ[k] for k in keep if k in os.environ}, "PATH": PATH},
        )
        if r.returncode:
            raise OSError(f"Herdr: {(r.stderr or r.stdout).strip()[:200] or 'no reason given'}")
        return r.stdout

    def wanted(self, r):
        return (
            r["priority"] in MODES.get(self.v.cfg.get("investigator"), ())
            and r["attempts"] < 2
            and time.time() >= self.retry
            and bool(find("hc"))
        )

    def launch(self, r, text):
        t = Tab(self, r, text)
        self.v.procs[t.rid] = t
        self.s.update(t.rid, run=t.run, pid=None)
        threading.Thread(target=t.go, daemon=True).start()

    def failed(self, rid, why):
        self.retry = time.time() + PAUSE
        self.s.event(rid, "step", f"the investigator in Herdr failed ({why}), the background investigator took over")

    def tell(self, why):
        self.v.health(
            "Investigators in Herdr",
            f"{why}. Alerts are investigated in the background for {PAUSE // 60} minutes, then Herdr is tried again.",
        )

    def folder(self):
        """Claude asks a question in a folder it does not know, and nobody is there to answer it."""
        ok, own = remote.folders(), os.path.join(DATA, "run")
        for d in (own, os.path.expanduser("~/.crew"), *ok[:1]):
            if d in ok:
                return d
        raise OSError("Claude trusts no folder on this computer yet")

    def space(self, customer):
        """The customer's space, by name. Its id is known only while the window is open, so the last answer is kept."""
        try:
            self.s.set(
                "spaces",
                {str(x["name"]).lower(): x["id"] for x in json.loads(self.hc("ls", tool="herdr-app"))["spaces"]},
            )
        except LOST:
            pass
        return self.s.get("spaces", {}).get(customer.lower())

    def close(self, rid, t):
        """Ends the terminal and removes Claude's saved session: resumed by hand it would have the engineer's normal rights."""
        try:
            # After a restart of Herdr's core the same address can be another terminal, so the label decides.
            if (
                t["address"]
                and json.loads(self.hc("get", t["address"], "--json"))["labels"].get("oncall.run") == t["run"]
            ):
                self.hc("kill", t["address"])
        except LOST:
            pass
        for how in (signal.SIGTERM, signal.SIGKILL):
            for _ in range(15):
                if not end_process(t["pid"], t["run"], how):
                    break
                time.sleep(0.2)
        for p in glob.glob(os.path.join(remote.CLAUDE, "projects", "*", t["run"] + "*")) + [
            os.path.join(DATA, "run", t["run"])
        ]:
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.path.exists(p) and os.unlink(p)
        self.s.x("UPDATE alerts SET tab=NULL WHERE id=? AND tab LIKE ?", rid, f"%{t['run']}%")

    def tidy(self, everything=False):
        """Tabs of real and unsure alerts stay until the alert is over, for two hours when nobody was paged, and at most until the end of the shift."""
        now = self.v.now()
        for r in self.s.q("SELECT id,tab,settled,paged,finished FROM alerts WHERE tab IS NOT NULL"):
            old = r["finished"] and (r["settled"] or now - r["finished"] > (12 if r["paged"] else 2) * 3600)
            t = json.loads(r["tab"])
            if r["id"] not in self.v.procs and (everything or old or t["run"] not in command_of(t["pid"])):
                self.close(r["id"], t)

    def sweep(self):
        """At the start: terminals of a service that crashed before it could write them down."""
        if not find("hc") or self.v.cfg.get("investigator") not in MODES:
            return
        try:
            known = {json.loads(r["tab"])["run"] for r in self.s.q("SELECT tab FROM alerts WHERE tab IS NOT NULL")}
            for x in json.loads(self.hc("ls", "--json"))["terminals"]:
                d = json.loads(self.hc("get", x["address"], "--json"))
                run = d["labels"].get("oncall.run")
                if run and run not in known and d["labels"].get("oncall.home") == ROOT:
                    self.close(d["labels"].get("oncall.alert"), {"address": d["address"], "run": run, "pid": d["pid"]})
        except LOST as e:
            self.v.log(f"Herdr could not be read: {redact(str(e))[:200]}")

    def loop(self):
        while True:
            time.sleep(60)
            try:
                self.tidy()
                if self.v.cfg.get("investigator") not in MODES:
                    self.v.health("Investigators in Herdr", None)
            except Exception as e:
                self.v.log(f"tabs: {type(e).__name__}: {e}")


def end_process(pid, run, how):
    """True while the process is there. The run id in its command line proves that it is ours."""
    if not pid or run not in command_of(pid):
        return False
    try:
        os.killpg(pid, how)
    except OSError:
        try:
            os.kill(pid, how)
        except OSError:
            return False
    return True
