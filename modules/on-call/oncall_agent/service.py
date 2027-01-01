"""On-call service. No AI in here: it acks, starts one agent per alert, calls the engineer, and cleans up after failures."""

import contextlib, json, os, re, signal, sqlite3, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from . import answer, claude_models, grouping, guidance, handover, knowledge, repeats, sources, web
from .customers import VPN_GROUPS
from .kept import BROKEN
from .ops import OpsError
from .policy import redact
from .slack import Slack
from .store import DATA, REPORTS, Store, config
from .system import PATH, SETTINGS, command_of, find, need, off, only_one
from .triage import RULES, customer_of, follow_up, prompt, resource_of, shape_of
from .sso import Sso
from .terminal import Tabs
from .vpn import Vpn

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools_server.py")
UNFINISHED = "('queued','investigating')"
SILENT = 150  # seconds without a heartbeat before the service counts as down
MAX_FOLLOW = 3  # follow-up questions at the same time, beside the investigations


def ts(iso):
    from datetime import datetime

    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def notify(title, text):
    """Mac notification for things that need the engineer but are not urgent."""
    try:
        subprocess.run(
            [
                need("terminal-notifier"),
                "-title",
                title,
                "-message",
                redact(text)[:200].lstrip("-[("),
                "-group",
                title,
                "-open",
                f"http://127.0.0.1:{config()['port']}",
            ],
            capture_output=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


class Service:
    def __init__(self, store=None, ops=None, launch=None, notifier=notify, clock=time.time):
        self.s, self.cfg = store or Store(), config()
        self.o = sources.wrap(self.s, ops, clock, lambda: self.cfg)
        self.launch, self.notify, self.now = launch or self.start_agent, notifier, clock
        self.follow = (lambda r, text: launch(r)) if launch else self.headless
        self.procs, self.lock, self.hlock, self.fail, self.stopping = {}, threading.RLock(), threading.Lock(), {}, False
        self.pairs = threading.Lock()
        self.odd, self.rang, self.bad_since = (
            {},
            {},
            None,
        )  # errors that were told, alerts that ring again because nothing could be written, since when rounds fail
        self.slack = Slack(self.s, clock)
        self.prim, self.last_primary, self.tend_at, self.answer_at, self.settle_at, self.retry_at = (
            {},
            None,
            0,
            0,
            0,
            {},
        )
        # page -> [time of the last app alert, how many, confirmed by the phone ("sent": PagerDuty cannot say), how much
        # later it rings]
        self.pushed = {}
        self.vpn = Vpn(self.s, self.log, self.health, self.notify, self.now, self.cfg)
        self.sso = Sso(self.log, self.health, self.cfg, self.now)
        self.tabs = Tabs(self)

    # ---------------------------------------------------------------- duty
    def log(self, text):
        self.s.event("service", "service", text)
        print(time.strftime("%FT%TZ", time.gmtime()), redact(text), flush=True)

    def health(self, name, problem):
        with self.hlock:  # the VPN thread reports here too
            h = self.s.get("health", {})
            if h.get(name) != problem:
                h[name] = problem
                self.s.set("health", h)
                if problem:
                    self.log(f"{name}: {problem}")
                    self.notify("On-call agent needs you", f"{name}: {problem}")

    def wanted(self):
        e = self.s.get("enabled", {"on": False})
        if e.get("then") == "auto" and self.now() >= (e.get("until") or 1e12):
            self.s.set("enabled", {"on": True})
            self.log("your on-call override ended, the schedule decides again")
            return True
        if e["on"] and e.get("until") and self.now() >= e["until"]:
            self.s.set("enabled", {"on": False})
            self.log("the requested period ended")
            return False
        return e["on"]

    def primary(self, name):
        """In this tool. The two can differ: a swapped shift reaches PagerDuty later."""
        p = self.prim.setdefault(name, [False, 0, None])  # the answer, when it was read, the last failure
        if self.now() - p[1] > 45:
            try:
                p[:] = [bool(self.o.primary(name)), self.now(), None]
            except OpsError as e:
                if p[2] != str(e):
                    self.log(f"{sources.NAMES[name]}: on-call schedule not readable: {e}")
                p[2] = str(e)
                if self.now() - p[1] > 600:
                    p[0] = False
                    if name != "opsgenie":
                        self.health(sources.NAMES[name], f"does not work, so the agent does nothing there: {e}")
        return p[0]

    def on(self):
        """The tools in which the agent is on duty. An older version knows only `on_duty`, so that one decides, and without a tool next to it, it is Opsgenie."""
        if not self.s.get("on_duty", False):
            return []
        d = self.s.get("duty") or {}
        return [n for n in sources.NAMES if d.get(n)] or ["opsgenie"]

    def set_on(self, name, yes):
        d = {**{n: True for n in self.on()}, name: yes}
        self.s.set("duty", d)
        if yes:
            self.s.set("on_duty", True)

    def duty(self):
        want, on = self.wanted(), self.on()
        force = want and bool(self.s.get("enabled").get("force"))  # the engineer said "on" for some hours
        prim = {n: self.primary(n) for n in self.o.active()} if want else {}
        if want:
            self.last_primary = any(prim.values())
            if self.s.get("primary") != prim:
                self.s.set("primary", prim)
        wants = [n for n in prim if prim[n] or force]
        out = [n for n in on if n not in wants]
        if out:
            self.leave("shift ended" if self.wanted() else "stopped", out)
        for n in wants:
            if n not in on and self.now() >= self.retry_at.get(n, 0):
                self.enter(n)
        return bool([n for n in self.on() if n in wants])

    def enter(self, n):
        first = not self.on()
        try:
            self.set_on(n, True)  # both first: a crash half way must still trigger the restore
            warn = self.o.enter(n, self.cfg["delay_minutes"])
            if warn:
                self.log(warn)
            if first:
                self.s.set("duty_since", self.now())
            self.s.set("since:" + n, self.now())
            self.s.set("duty_ready", True)
            self.health(sources.SETUP[n], warn if n == "pagerduty" else None)
            self.log(
                "ON DUTY%s: normal notifications wait %d minutes, real alerts page you at once"
                % (" in Opsgenie" if len(self.o.active()) > 1 else "", self.cfg["delay_minutes"])
                if n == "opsgenie"
                else "ON DUTY in PagerDuty: your own notification rules stay as they are, real alerts page you"
            )
        except (OpsError, OSError) as e:
            self.health(sources.SETUP[n], f"could not go on duty, {sources.NAMES[n]} notifies you as usual. {e}")
            self.leave("could not go on duty", [n])
            self.retry_at[n] = self.now() + 300

    def part(self, why, out):
        """One tool leaves and the other goes on: only the copies there are handed back."""
        for r in self.s.q(f"SELECT * FROM alerts WHERE state IN {UNFINISHED}") + [
            x for x in grouping.held(self) if x["state"] == "done"
        ]:
            mine = [x["source"] for x in self.o.refs(r["id"]) if not x["back"]]
            if mine and all(n in out for n in mine):
                self.release(r, f"On-call agent {why} before this was finished.")
            elif any(n in out for n in mine):
                try:
                    self.o.unack(r["id"], f"On-call agent {why} before this was finished.", out)
                except OpsError as e:
                    self.s.event(r["id"], "step", f"hand back failed, trying again: {e}")

    def leave(self, why, out=None):
        """out: only these tools. The rest of the duty ends with the last one."""
        on = self.on()
        out = on if out is None else out
        rest = [n for n in on if n not in out]
        if rest:
            self.part(why, out)
        else:
            for r in self.s.q(f"SELECT * FROM alerts WHERE state IN {UNFINISHED}") + [
                x for x in grouping.held(self) if x["state"] == "done"
            ]:
                self.release(
                    r,
                    f"On-call agent {why} before this was finished. "
                    + ("It could not be settled." if r["state"] == "done" else "Not investigated to the end."),
                )
            self.s.set("duty_ready", False)
        self.o.tend(self.minutes, out or on)  # a judged alert must not wake you after the shift
        failed = False
        for n in out or ["opsgenie"]:
            try:
                self.o.give_up(n) if self.o.gone(n) else self.o.leave(n)
                self.set_on(n, False)
                if why != "could not go on duty":
                    self.health(sources.SETUP[n], None)
                self.log(
                    f"OFF DUTY ({why}): your Opsgenie settings are restored"
                    if n == "opsgenie"
                    else f"OFF DUTY in PagerDuty ({why})"
                )
            except (OpsError, OSError) as e:
                failed = True
                self.health(sources.SETUP[n], f"NOT restored, retrying: {e}")
        if rest or failed:  # not on(): with no tool marked it says Opsgenie until on_duty is off
            return
        self.s.set("on_duty", False)
        if why in ("shift ended", "stopped"):  # not after a crash or a failed start
            self.slack.shift_end()
        handover.end(self, why)
        self.tabs.tidy(True)  # last: handing back never waits for Herdr

    def minutes(self, r):
        """How long an acknowledgement in PagerDuty lasts: until the alert should be judged, and 10 minutes more."""
        return self.cfg["deadline_minutes"].get(r["priority"], 20) + 10

    # ---------------------------------------------------------------- intake
    def poll(self):
        sources.parallel([lambda n=n: self.read(n) for n in self.on() if self.o.on(n)])

    def read(self, name):
        since = self.s.get("since:" + name) or self.s.get("duty_since", self.now())
        try:
            rows = self.o.rows(name, since - 600)
            self.fail[name] = 0
            self.health(sources.NAMES[name], None)
        except OpsError as e:
            self.fail[name] = self.fail.get(name, 0) + 1
            if self.fail[name] == 5:
                self.health(sources.NAMES[name], f"cannot be read: {e}")
            return
        new = []
        for a in rows:
            if a["priority"] not in ("P1", "P2", "P3"):
                continue
            aid = self.o.owner(a["id"])
            r = self.s.one("SELECT id,state,released FROM alerts WHERE id=?", aid)
            if r is None:
                new.append(a)
            elif a["status"] == "closed" and r["state"] == "queued":
                if len(self.o.refs(aid)) > 1 and not self.is_closed(aid):
                    continue
                self.s.update(
                    aid,
                    state="closed",
                    finished=self.now(),
                    verdict="recovered",
                    summary="Closed by itself before the investigation began.",
                )
            elif (
                a["status"] != "closed" and r["state"] == "done" and name == "opsgenie"
            ):  # PagerDuty's list does not hold the level
                repeats.raised(self, {**a, "id": aid})
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(self.take, reversed(new)))

    def is_closed(self, aid):
        try:
            return self.o.look(aid)["status"] == "closed"
        except OpsError:
            return False

    def take(self, a):
        a, full = {**a, "at": ts(a["createdAt"])}, None
        if hasattr(self.o.c[sources.source_of(a["id"])], "full"):  # its list has no level, key or details
            try:
                full = self.o.full(a)
                a.update({k: full[k] for k in ("priority", "alias", "message", "status", "acknowledged")})
            except OpsError as e:
                self.log(f"#{a['tinyId']}: the details could not be read, it is worked as {a['priority']}: {e}")
        base = dict(
            id=a["id"],
            tiny=a["tinyId"],
            priority=a["priority"],
            customer=customer_of(a),
            title=a["message"],
            shape=shape_of(a["message"]),
            created=a["at"],
            seen=self.now(),
        )
        if a["status"] == "closed" or a["acknowledged"]:
            base["state"] = "closed" if a["status"] == "closed" else "taken"
            base["summary"] = (
                "Closed by itself before the agent saw it."
                if a["status"] == "closed"
                else "Acknowledged by a person, so the agent left it alone."
            )
            if a["status"] == "closed":
                base["verdict"] = "recovered"
            self.insert(base, a)
            return
        base["priority"] = a["priority"] = (
            a["priority"] if a["priority"] in ("P1", "P2", "P3") else "P3"
        )  # made less urgent since the list was read
        if not self.join(a, base):
            base.update(acked=self.now(), state="queued")
            self.own(a, base)
            try:
                self.o.take_new(a, self.minutes(a))
                self.s.event(
                    a["id"],
                    "step",
                    f"acknowledged {base['priority']} {self.now() - base['created']:.0f}s after it was created",
                )
            except OpsError as e:
                self.s.event(
                    a["id"],
                    "step",
                    f"the acknowledgement was not confirmed and is tried again; {sources.NAMES[sources.source_of(a['id'])]} may still notify you: {e}",
                )
        else:
            return
        try:
            full = full or self.o.full(a)
        except OpsError:
            full = a
        self.s.update(a["id"], payload=json.dumps(full), resource=resource_of(full))
        if self.st(a["id"]) != "queued":  # handed back meanwhile, for example after the computer slept
            return
        if repeats.muted(self, a["id"]):
            return
        with self.lock:
            # An alert others already joined stays the lead, and leads with followers come first: one lead per burst, no
            # chains.
            lead = self.s.one(
                f"SELECT l.id,l.tiny FROM alerts l WHERE customer=? AND shape=? AND id<>? AND lead IS NULL AND state IN {UNFINISHED} "
                "AND priority<=? AND seen>? ORDER BY (SELECT COUNT(*) FROM alerts f WHERE f.lead=l.id) DESC, started IS NULL, seen LIMIT 1",
                base["customer"],
                base["shape"],
                a["id"],
                a["priority"],
                self.now() - 1800,
            )
            if (
                lead
                and base["customer"] != "unknown"
                and not self.s.one("SELECT 1 x FROM alerts WHERE lead=?", a["id"])
            ):
                self.s.update(a["id"], lead=lead["id"])
                self.s.event(a["id"], "step", f"same alert as #{lead['tiny']}, joined that investigation")
                self.s.event(lead["id"], "step", f"#{a['tinyId']} is the same alert and joined")

    def own(self, a, base):
        """Stored before the acknowledgement: when its answer is lost or the process ends, the alert is known as ours and is handed back, not taken for a person's."""
        self.insert(base, a)
        self.s.x("UPDATE refs SET todo='join' WHERE id=?", a["id"])

    def join(self, a, base):
        """The other tool has this alert already: one line, one investigation, one page. A failure in here makes two alerts of it."""
        try:
            shut = self.o.shut(a, base["customer"])
            # both tools may bring the same alert at the same time. No call to a tool in here: it would hold up every
            # other alert
            with self.pairs:
                t = self.o.twin(a, base["customer"], shut)
                if not t:
                    base.update(acked=self.now(), state="queued")
                    self.own(a, base)
                    return False
                self.o.add(a, t["id"], "join")
        except Exception as e:
            self.log(
                f"#{a['tinyId']}: could not be compared with the other tool, so it is an alert of its own: {type(e).__name__}"
            )
            return False
        name = sources.NAMES[sources.source_of(a["id"])]
        with answer.turn(t["id"], 20) as mine:
            t = self.s.one("SELECT * FROM alerts WHERE id=?", t["id"])
            if t["state"] in (
                "releasing",
                "released",
            ):  # it was handed back just now, so this one is not a copy of our work
                self.s.x("DELETE FROM refs WHERE id=? AND todo='join'", a["id"])
                return False
            try:
                if not mine:
                    raise OpsError("the alert is busy")
                self.o.take_new(a, self.minutes(t), held=True)
                self.s.event(
                    t["id"],
                    "step",
                    f"{name} has this alert too, as #{a['tinyId']}: acknowledged there, one investigation for both",
                )
            except OpsError as e:
                self.s.event(
                    t["id"],
                    "step",
                    f"{name} has this alert too, as #{a['tinyId']}, and did not confirm the acknowledgement. It is tried again: {e}",
                )
        if a["priority"] < t["priority"]:
            self.s.update(t["id"], priority=a["priority"])
            self.s.event(t["id"], "step", f"{name} says {a['priority']}, so it is worked as {a['priority']}")
        return True

    def st(self, aid):
        return (self.s.one("SELECT state FROM alerts WHERE id=?", aid) or {}).get("state")

    def insert(self, d, a):
        d.setdefault("payload", json.dumps(a))
        self.s.x(f"INSERT OR IGNORE INTO alerts({','.join(d)}) VALUES({','.join('?' * len(d))})", *d.values())
        self.o.add({"at": d["created"], **a})

    # ---------------------------------------------------------------- agents
    def schedule(self):
        run = self.s.one("SELECT COUNT(*) n FROM alerts WHERE state='investigating' AND lead IS NULL")["n"]
        for r in self.s.q("SELECT * FROM alerts WHERE state='queued' AND lead IS NULL ORDER BY priority, seen"):
            # A P1 never waits for a slot.
            if run >= self.cfg["max_parallel"] + (2 if r["priority"] == "P1" else 0):
                continue
            self.s.update(r["id"], state="investigating", started=self.now(), attempts=r["attempts"] + 1)
            run += 1
            try:
                self.launch(self.s.one("SELECT * FROM alerts WHERE id=?", r["id"]))
            except (OSError, ValueError) as e:
                self.ended(r["id"], f"agent did not start: {e}")

    def start_agent(self, r):
        if self.tabs.wanted(r):
            self.tabs.launch(r, prompt(r))
        else:
            self.headless(r)

    def headless(self, r, text=None):
        rid, run = r["id"], str(uuid.uuid4())
        self.s.update(rid, run=run)  # from here on a verdict of an older run is refused
        mcp = {
            "mcpServers": {
                "oncall": {
                    "command": find("python3") or sys.executable,
                    "args": [TOOLS],
                    "env": {
                        **{k: os.environ[k] for k in SETTINGS if os.environ.get(k)},
                        "ONCALL_ALERT": rid,
                        "ONCALL_CUSTOMER": r["customer"],
                        "ONCALL_DB": self.s.path,
                        "ONCALL_RUN": run,
                    },
                }
            }
        }
        cwd = os.path.join(DATA, "run")
        os.makedirs(cwd, exist_ok=True)
        env = {k: os.environ[k] for k in ("HOME", "USER", "LANG", "TMPDIR") if k in os.environ}
        env.update(PATH=PATH, MCP_TOOL_TIMEOUT="180000", MCP_TIMEOUT="30000")
        p = subprocess.Popen(
            [
                need("claude"),
                "-p",
                "--setting-sources",
                "",
                "--strict-mcp-config",
                "--mcp-config",
                json.dumps(mcp),
                "--tools",
                "",
                "--allowedTools",
                "mcp__oncall",
                "--append-system-prompt",
                RULES + guidance.text(),
                *claude_models.start(self.cfg, r["priority"]),
                "--output-format",
                "stream-json",
                "--verbose",
                "--no-session-persistence",
                "--max-budget-usd",
                str(self.cfg.get("budget_usd") or 3),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=cwd,
            env=env,
            start_new_session=True,
        )
        self.procs[rid] = p
        self.s.update(rid, pid=p.pid)
        threading.Thread(target=self.read_agent, args=(rid, p, text or prompt(r)), daemon=True).start()

    def read_agent(self, rid, p, text):
        err = None
        try:
            p.stdin.write(text)
            p.stdin.close()
            for line in p.stdout:
                try:
                    m = json.loads(line)
                except ValueError:
                    err = line.strip()[:300] or err
                    continue
                for c in (
                    (m.get("message") or {}).get("content") or [] if m.get("type") in ("assistant", "user") else []
                ):
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "text" and m["type"] == "assistant" and c["text"].strip():
                        self.s.event(rid, "say", c["text"])
                    elif c.get("type") == "tool_use":
                        name = c["name"].replace("mcp__oncall__", "")
                        if name not in ("note", "submit_verdict"):
                            i = c.get("input") or {}
                            self.s.event(
                                rid,
                                "tool",
                                name
                                + " "
                                + (" ".join(map(str, i["argv"])) if isinstance(i.get("argv"), list) else json.dumps(i)),
                            )
                    elif c.get("type") == "tool_result":
                        t = c.get("content")
                        t = (
                            t
                            if isinstance(t, str)
                            else " ".join(x.get("text", "") for x in t or [] if isinstance(x, dict))
                        )
                        self.s.event(rid, "result", t[:1500])
                if m.get("type") == "result":
                    old = self.s.one("SELECT cost,follow FROM alerts WHERE id=?", rid)
                    self.s.update(rid, cost=(old["cost"] or 0) * bool(old["follow"]) + (m.get("total_cost_usd") or 0))
                    if old["follow"] and not m.get("is_error") and str(m.get("result") or "").strip():
                        self.s.event(rid, "answer", str(m["result"])[:6000])
                    if m.get("is_error"):
                        err = str(m.get("result") or m.get("subtype"))[:300]
                    if m.get("subtype") == "error_max_budget_usd":
                        err = grouping.BROKE
                if m.get("type") == "rate_limit_event":
                    self.s.set("usage", m.get("rate_limit_info"))
        except (OSError, ValueError) as e:
            err = str(e)
        p.wait()
        self.procs.pop(rid, None)
        self.ended(rid, err)

    def go_on(self, rid, question):
        """The engineer asks a finished investigation to go on. Nothing changes in the alert: no acknowledgement, no page, no automatic post."""
        question = (
            redact(str(question or "").strip())[:4000] or "Check again whether anything changed since the last result."
        )
        with self.lock:
            r = self.s.one("SELECT * FROM alerts WHERE id=?", rid)
            if not r or r["state"] in ("queued", "investigating", "releasing") or r["follow"] or rid in self.procs:
                return {"error": "this alert is being worked on already"}
            if self.s.one("SELECT COUNT(*) n FROM alerts WHERE follow IS NOT NULL")["n"] >= MAX_FOLLOW:
                return {"error": f"{MAX_FOLLOW} follow-ups run already. Wait for one, or stop it."}
            seen = self.s.q(
                "SELECT ts,kind,text FROM events WHERE alert=? AND kind IN('note','step','page','verdict','tool','ask','answer') ORDER BY n",
                rid,
            )
            self.s.update(rid, follow=self.now())
            self.s.event(rid, "ask", question)
        try:
            self.follow(self.s.one("SELECT * FROM alerts WHERE id=?", rid), follow_up(r, seen, question))
        except (OSError, ValueError) as e:
            self.follow_ended(rid, str(e))
            return {"error": f"the investigator did not start: {e}"}
        return {"ok": True}

    def follow_ended(self, rid, err=None):
        r = self.s.one("SELECT * FROM alerts WHERE id=?", rid)
        self.s.update(rid, follow=None, pid=None)
        if err:
            self.s.event(rid, "step", f"the follow-up ended without an answer: {err}")
        self.report(self.s.one("SELECT * FROM alerts WHERE id=?", rid))
        self.notify(f"Follow-up {'failed' if err else 'answered'}: #{r['tiny']}", err or r["title"])

    def ended(self, rid, err=None):
        with self.lock:
            r = self.s.one("SELECT * FROM alerts WHERE id=?", rid)
            if r and r["follow"]:
                return self.follow_ended(rid, err)
            if not r or r["state"] != "investigating":
                return
            if not r["verdict"]:
                broke = err == grouping.BROKE  # a second start would cost the same again and come later
                if r["attempts"] < 2 and not broke:
                    self.s.event(
                        rid, "step", f"the agent stopped without a verdict ({err or 'no reason given'}), starting again"
                    )
                    self.s.update(rid, state="queued", pid=None)
                    return
                self.s.update(
                    rid,
                    verdict="unsure",
                    confidence="low",
                    summary=f"No clear answer: the investigation ended because {err}."
                    if broke
                    else f"The agent failed twice: {err or 'no verdict'}",
                )
                r = self.s.one("SELECT * FROM alerts WHERE id=?", rid)
                if broke and r["priority"] == "P3":  # P1 and P2 page in decide()
                    self.page(r, r["summary"])
            self.decide(r)
            r = self.s.one("SELECT * FROM alerts WHERE id=?", rid)
            if r["state"] != "investigating":  # the page failed and the alert goes back: "done" would end the retries
                self.s.update(rid, pid=None)
                self.report(r)
                return
            self.s.update(rid, state="done", finished=self.now(), pid=None)
            r = self.s.one("SELECT * FROM alerts WHERE id=?", rid)
            for j in self.s.q(f"SELECT * FROM alerts WHERE lead=? AND state IN {UNFINISHED}", rid):
                self.s.update(
                    j["id"],
                    state="done",
                    finished=self.now(),
                    verdict=r["verdict"],
                    severity=r["severity"],
                    confidence=r["confidence"],
                    summary=f"Same as #{r['tiny']}: {r['summary']}",
                    cause=r["cause"],
                    impact=r["impact"],
                    recommendation=r["recommendation"],
                )
            self.report(r)
            self.slack.verdict(rid)

    def decide(self, r):
        """Call when it is real, or when a P1 or P2 cannot be settled."""
        if r["paged"]:
            return
        if r["verdict"] == "real":
            self.page(r, f"{r['severity'] or ''} {r['summary']}".strip())
        elif r["verdict"] == "unsure" and r["priority"] in ("P1", "P2"):
            self.page(r, f"Could not be settled: {r['summary']}")
        elif r["verdict"] == "unsure":
            self.notify("P3 could not be checked", f"#{r['tiny']} {r['title']}")

    # ---------------------------------------------------------------- calling
    def page(self, r, why):
        """Calls the engineer. A page does not depend on the disk: when it cannot be written down, the alert rings again in its own tool."""
        if self.now() - self.rang.get(r["id"], -1e9) < 300:
            return
        try:
            self.page_(r, why)
        except sqlite3.Error as e:
            self.rang[r["id"]] = self.now()
            print(f"#{r['tiny']} could not be written down ({e}), so it rings again in {self.tools(r)}", flush=True)
            self.o.ring(r["id"], redact("On-call agent: " + why))
            self.notify(f"PAGED {r['priority']} {r['customer']}", why)

    def page_(self, r, why):
        if r["paged"] or r["state"] == "released" or grouping.quiet(self, r):
            return
        failed = False
        with answer.turn(r["id"], 20):  # no page waits longer than this for an answer that hangs
            if self.s.one("SELECT answered FROM alerts WHERE id=?", r["id"])["answered"]:
                return  # the engineer took it just now
            self.s.update(r["id"], paged=self.now(), page_reason=redact(why)[:900], held=None, settled=None)
            try:
                if not self.o.call_user(r["id"], redact("On-call agent: " + why)):
                    raise OpsError("the un-ack did not show up")
                self.s.event(r["id"], "page", "PAGED YOU: " + why)
            except OpsError as e:
                failed = True
                self.s.event(r["id"], "page", f"paging failed ({e}), handing the alert back to {self.tools(r)}")
                self.s.update(r["id"], page_failed=self.now())
        if failed:
            self.release(r, "On-call agent could not page you: " + why)
        self.notify(f"PAGED {r['priority']} {r['customer']}", why)

    def delivery(self, r):
        """A page counts only when the phone confirmed it. Until then it is sent again. True while it is missing."""
        now, p = self.now(), self.pushed.setdefault(r["id"], [r["paged"], 1, False, 0])
        p[3:] = [self.o.late(r["id"])]
        if not p[2] or p[2] == "sent":
            try:
                got = self.o.received(r["id"], r["paged"] - 15) if not p[2] else "sent"
            except OpsError:
                if len(self.o.refs(r["id"])) < 2:
                    raise
                got = False
            if got and got != p[2]:
                p[2] = got
                self.s.event(
                    r["id"],
                    "step",
                    f"your phone confirmed the page after {now - r['paged']:.0f} s"
                    if got is True
                    else f"PagerDuty sent the page to your phone after {now - r['paged']:.0f} s. It cannot say whether the phone got it",
                )
        more = self.o.spread(r["id"], redact("On-call agent: " + (r["page_reason"] or "")), r["paged"], p[2])
        if more:
            self.s.event(r["id"], "page", f"PAGED YOU: also through {more}, because no phone confirmed the first page")
        if p[2]:
            return False
        if now - p[0] >= (30 if now - r["paged"] < 300 else 120) and self.o.push(r["id"]):
            p[0], p[1] = now, p[1] + 1
            self.s.event(r["id"], "step", f"your phone has not confirmed the page, sent again (number {p[1]})")
        return p[1] > 1 or p[3] and now - r["paged"] > p[3] + 60

    def tools(self, r):
        """Where this alert is, in words."""
        return " and ".join(sources.NAMES[x["source"]] for x in self.o.refs(r["id"]))

    def release(self, r, why):
        """Hand the alert back: its tool notifies and escalates again as if nobody had acked it. Never acked again.
        An answer of the engineer stays. A page that nobody answered stays a page, so that it can still be answered in Herdr."""
        with answer.turn(r["id"]) as mine:
            r = self.s.one(
                "SELECT * FROM alerts WHERE id=?", r["id"]
            )  # an answer may have come since the list was read
            sent = answer.went_out(self.s, r) and not r["page_failed"]
            try:
                if not mine:
                    raise OpsError("an answer is still on its way")
                try:
                    a = self.o.alert(r["id"])
                except OpsError:
                    if sent or len(self.o.refs(r["id"])) < 2:
                        raise
                    a = {
                        "status": "open",
                        "acknowledged": True,
                    }  # one tool is silent: the copy in the other goes back now
                if (
                    a["status"] != "closed"
                    and not a["acknowledged"]
                    and not r["answered"]
                    and len(self.o.refs(r["id"])) > 1
                ):
                    self.o.unack(
                        r["id"], redact(why), loud=not sent
                    )  # it rings in one tool: a copy that is still silent goes back too
                if a["status"] != "closed" and a["acknowledged"] and not r["answered"]:
                    if sent:
                        self.s.update(r["id"], answered=self.now())
                        self.s.event(r["id"], "step", "the page was answered: the alert is acknowledged")
                        with contextlib.suppress(OpsError):
                            self.o.ack(r["id"])  # the copy in the other tool, or its hold would end and ring
                    elif self.o.unack(r["id"], redact(why)) is False:
                        raise OpsError(f"{self.tools(r)} did not confirm it")
                self.s.event(r["id"], "step", f"handed back to {self.tools(r)}: " + why)
            except OpsError as e:
                self.s.event(r["id"], "step", f"hand back failed, trying again: {e}")
                self.s.update(r["id"], state="releasing", page_reason=redact(why)[:900])
                return
            self.s.update(r["id"], state="released", released=None if sent else self.now(), finished=self.now())
        self.free(r["id"])
        self.kill(r["id"])

    def free(self, rid):
        """The lead ended without an answer for the alerts that joined it: each gets its own investigation, with its own time."""
        for j in self.s.q("SELECT id FROM alerts WHERE lead=? AND state IN('queued','investigating')", rid):
            self.s.update(j["id"], lead=None, state="queued", acked=self.now())
            self.s.event(j["id"], "step", "the alert it joined ended early, so this one is investigated by itself")

    def kill(self, rid):
        p = self.procs.get(rid)
        if p and p.poll() is None:
            if hasattr(p, "stop"):
                return p.stop()
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass

    def told(self, what, e):
        """An error that comes back every two seconds is said once an hour."""
        k = f"{what}: {type(e).__name__}: {e}"
        if self.now() - self.odd.get(k, -1e9) >= 3600:
            self.odd[k] = self.now()
            self.log(f"error in {k}")

    def deadline(self, r, now):
        age = (now - r["acked"]) / 60
        if r["verdict"]:
            self.decide(r)
        elif age >= self.cfg["deadline_minutes"][r["priority"]] and not r["paged"]:
            if r["priority"] in ("P1", "P2"):
                self.page(r, f"No clear answer after {age:.0f} minutes, still investigating: {r['title']}")
            else:
                self.s.update(
                    r["id"], verdict="unsure", confidence="low", summary="Ran out of time before a clear answer."
                )
                self.kill(r["id"]) if r["id"] in self.procs else self.force_end(r)
        if age >= self.cfg["hard_limit_minutes"]:
            self.kill(r["id"]) if r["id"] in self.procs else self.force_end(r)

    def deadlines(self):
        now = self.now()
        if now - self.tend_at >= 10:
            self.tend_at = now
            self.o.tend(self.minutes)
        for r in self.s.q(f"SELECT * FROM alerts WHERE state IN {UNFINISHED} AND lead IS NULL"):
            try:
                self.deadline(r, now)
            except Exception as e:  # one alert that cannot be handled takes nothing from the others, and it pages
                self.told(f"#{r['tiny']}", e)
                self.page(r, f"The on-call agent has a problem with this alert, so look at it yourself: {r['title']}")
        for r in self.s.q("SELECT id FROM alerts WHERE follow<?", now - self.cfg["hard_limit_minutes"] * 60):
            self.kill(r["id"]) if r["id"] in self.procs else self.follow_ended(r["id"], "it ran out of time")
        if now - self.answer_at >= 10:  # an ack on the phone, by anyone on the team, is the answer
            self.answer_at = now
            missing, unknown = [], False
            for r in self.s.q(
                "SELECT id,tiny,paged,released,page_reason FROM alerts WHERE paged IS NOT NULL AND answered IS NULL AND settled IS NULL AND state<>'releasing' AND (released IS NULL OR page_failed IS NOT NULL)"
            ):
                try:
                    a = self.o.alert(r["id"])
                except OpsError:
                    if r["released"] or len(self.o.refs(r["id"])) < 2:
                        continue
                    a = {
                        "status": "open",
                        "acknowledged": False,
                    }  # the tool that paged is silent: the other may have to page
                if a["status"] == "closed" or a["acknowledged"]:
                    self.s.update(r["id"], answered=now, **({"settled": now} if a["status"] == "closed" else {}))
                    self.s.event(
                        r["id"],
                        "step",
                        "the alert closed"
                        if a["status"] == "closed"
                        else "the page was answered: the alert is acknowledged",
                    )
                    if a["status"] != "closed" and len(self.o.refs(r["id"])) > 1:
                        try:
                            self.o.ack(r["id"])  # an answer in one tool counts in both
                        except OpsError:
                            continue
                elif not r["released"]:
                    try:
                        if self.delivery(r):
                            missing.append("#" + str(r["tiny"]))
                    except OpsError:  # not known now: the warning stays as it is
                        unknown = True
            if missing or not unknown:
                self.health(
                    "Page not delivered",
                    f"your phone has not confirmed the page for {', '.join(missing)}" if missing else None,
                )
        if now - self.settle_at >= 60:  # an answered page stays "yours" on the dashboard until the alert closes
            self.settle_at = now
            for r in self.s.q(
                "SELECT id FROM alerts WHERE paged IS NOT NULL AND answered IS NOT NULL AND settled IS NULL AND (released IS NULL OR page_failed IS NOT NULL)"
            ):
                try:
                    if self.o.alert(r["id"])["status"] == "closed":
                        self.s.update(r["id"], settled=now)
                        self.s.event(r["id"], "step", "the alert closed")
                except OpsError:
                    continue
        for r in self.s.q("SELECT * FROM alerts WHERE state='releasing'"):
            self.release(r, r["page_reason"] or "On-call agent stopped.")

    def force_end(self, r):
        if not self.s.one("SELECT verdict FROM alerts WHERE id=?", r["id"])["verdict"]:
            self.s.update(r["id"], verdict="unsure", confidence="low", summary="Ran out of time before a clear answer.")
        self.s.update(r["id"], state="investigating")
        self.ended(r["id"])

    # ---------------------------------------------------------------- report and loop
    def report(self, r):
        d = os.path.join(REPORTS, r["customer"])
        os.makedirs(d, exist_ok=True)
        f = lambda t: time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t)) if t else "-"
        ev = self.s.q(
            "SELECT ts,kind,text FROM events WHERE alert=? AND kind IN('note','step','page','verdict','tool','ask','answer') ORDER BY n",
            r["id"],
        )
        with open(os.path.join(d, f"{time.strftime('%Y-%m-%d', time.gmtime(r['created']))}_{r['tiny']}.md"), "w") as o:
            o.write(
                f"# #{r['tiny']} {r['priority']} {r['title']}\n\n- Verdict: **{r['verdict']}** ({r['confidence']}), {r['severity'] or 'no severity'}\n- Created: {f(r['created'])}\n"
                f"- Called: {f(r['paged'])}\n\n## Summary\n{r['summary']}\n\n## Cause\n{r['cause']}\n\n## Impact\n{r['impact']}\n\n## Recommendation\n{r['recommendation']}\n\n"
                f"## Evidence\n{r['evidence']}\n\n## Log\n"
                + "".join(
                    f"- {time.strftime('%H:%M:%S', time.gmtime(e['ts']))} [{e['kind']}] {e['text'][:600]}\n" for e in ev
                )
            )

    def recover(self):
        """After a restart: agents of the old process are gone or orphaned. Stop them and investigate again."""
        for r in self.s.q(
            "SELECT * FROM alerts WHERE paged IS NOT NULL AND answered IS NULL AND settled IS NULL AND released IS NULL AND page_failed IS NULL AND state<>'releasing'"
        ):
            if not answer.went_out(
                self.s, r
            ):  # it ended in the middle of a page: the alert may still be acknowledged, so silent
                self.s.update(
                    r["id"],
                    state="releasing",
                    page_reason="The on-call agent stopped while it paged you. " + (r["page_reason"] or ""),
                )
        for r in self.s.q("SELECT * FROM alerts WHERE state='investigating' AND lead IS NULL OR follow IS NOT NULL"):
            if r["pid"]:
                if "mcp__oncall" in command_of(r["pid"]):
                    try:
                        os.killpg(r["pid"], signal.SIGTERM)
                    except OSError:
                        pass
            self.s.event(r["id"], "step", "the service restarted")
            self.ended(r["id"], "service restart")

    def tick(self):
        on = self.duty()
        if on:
            self.poll()
        return on

    def step(self):
        """One part that fails does not keep the next one from running: the deadlines come last, and they are what pages."""
        bad = None
        for part in (self.schedule, lambda: grouping.watch(self), self.deadlines):
            try:
                part()
            except Exception as e:
                bad = e
                self.told("the loop", e)
        if bad:
            raise bad

    def round(self, tick):
        """One turn of the loop. The heartbeat comes only after a turn in which everything worked: when errors stay, the watchdog hands the alerts back
        and restores the notification rules. After that a new try comes every 5 minutes, so that duty does not go on and off all the time."""
        bad, alive = (
            False,
            (lambda: None) if self.bad_since else self.beat,
        )  # first too: a turn can take a while, and after a sleep the watchdog looks at once
        for part in (alive, lambda: self.health("Settings file", " ".join(BROKEN.values()) or None), tick, self.step):
            try:
                part()
            except Exception as e:  # a bug must not stop the loop
                bad = True
                self.told("the loop", e)
        if not bad:
            try:
                self.beat()
                self.bad_since = None
                return True
            except sqlite3.Error as e:
                self.told("the loop", e)
        self.bad_since = self.bad_since or self.now()
        return False

    def lost(self):
        """Rounds fail for so long that the watchdog has taken over."""
        return bool(self.bad_since) and self.now() - self.bad_since > SILENT

    def beat(self):
        """A long silence means that nobody watched the alerts: the Mac slept, or the service was down. The page says so for a day."""
        now, last = self.now(), self.s.get("heartbeat")
        if last and now - last > SILENT and self.s.get("enabled", {}).get("on"):
            self.s.set("gap", {"from": last, "to": now})
            self.log(
                f"nobody watched the alerts for {(now - last) / 60:.0f} minutes: this computer slept, or the service was down"
            )
        self.s.set("heartbeat", now)

    def read_shift(self):
        """Only for the page: when the shift ends, or the next one begins. Duty itself asks who is on call now."""
        try:
            self.s.set("shift", self.o.shift())
        except (OpsError, OSError, KeyError, TypeError, ValueError) as e:
            self.s.set("shift", None)  # no time is better than an old one
            print(f"shift times: {type(e).__name__}: {redact(str(e))}", flush=True)

    def shift_loop(self):
        while True:
            self.read_shift()
            time.sleep(900)

    def stop(self, *_):
        self.stopping = True  # the loop ends after the step it is in

    def begin(self):
        """What this computer cannot do is said once, at the start."""
        if off():
            self.log(off())
        self.s.set("begun", self.now())
        self.s.set("restarting", 0)  # used up: a logout a minute later must hand everything back
        self.health(
            "Investigator",
            None if find("claude") else "the claude CLI is not installed, so no alert can be investigated",
        )
        self.health(
            "Opsgenie user",
            None
            if self.s.get("uid") or not self.o.on("opsgenie")
            else "not set, so the agent never goes on duty. Run: python3 -m oncall_agent set-user <your Opsgenie user name>",
        )
        self.recover()
        self.tabs.sweep()

    def run(self):
        self.begin()
        threading.Thread(target=self.vpn.loop, daemon=True).start()
        threading.Thread(target=self.vpn.guard_loop, daemon=True).start()
        threading.Thread(target=self.sso.loop, daemon=True).start()
        threading.Thread(target=self.slack.loop, daemon=True).start()
        threading.Thread(target=self.shift_loop, daemon=True).start()
        threading.Thread(target=self.tabs.loop, daemon=True).start()
        threading.Thread(target=guidance.loop, args=(self.health,), daemon=True).start()
        threading.Thread(target=web.keep_open, args=(self.health,), daemon=True).start()
        knowledge.resume(self.s)
        nxt, awake = 0, None

        def tick():
            nonlocal nxt, awake
            if time.time() < nxt:
                return
            nxt = time.time() + (300 if self.lost() else self.cfg["poll_seconds"])
            on = self.tick()
            on = on or bool(web.EXPOSED["srv"])  # a sleeping Mac cannot be reached
            if on and find("caffeinate") and (awake is None or awake.poll() is not None):
                awake = subprocess.Popen([need("caffeinate"), "-is", "-w", str(os.getpid())])
            elif not on and awake:
                awake.terminate()
                awake = None

        while not self.stopping:
            try:
                self.round(tick)
            except Exception as e:  # not even the error could be written down; the watchdog covers it
                print(f"loop error: {type(e).__name__}: {e}", flush=True)
            time.sleep(2)
        if (
            self.now() - self.s.get("restarting", 0) < 90
        ):  # a new version: it is back in seconds and goes on with its alerts
            self.log("the service restarts")
            return
        self.log("the service was asked to stop")
        self.finish()
        for rid in list(self.procs):  # follow-ups have a session of their own and would go on alone
            self.kill(rid)

    def finish(self, sleep=time.sleep, tries=5):
        """Hands everything back before the process ends. A tool may be slow just now, so it is tried a few times."""
        for i in range(tries):
            if self.s.get("on_duty"):
                self.leave("shut down")
            if (
                not self.s.get("on_duty")
                and not self.s.one("SELECT 1 x FROM alerts WHERE state='releasing'")
                and not self.o.left()
            ):
                return True
            sleep(5)
            self.deadlines()  # tries the hand-backs that failed
        self.log("NOT everything was handed back. Run: python3 -m oncall_agent watchdog")
        return False


def watchdog(s=None, o=None, now=None):
    """Runs every minute from launchd (or in watch() in a container), apart from the service. A silent service means nobody works the acked alerts."""
    s, now = s or Store(), now or time.time()
    left = s.q(
        "SELECT * FROM alerts WHERE state='releasing'"
    )  # a hand-back that failed, also when the rules are restored already
    rest = s.one(
        "SELECT 1 x FROM refs f JOIN alerts a ON a.id=f.alert WHERE f.todo IS NOT NULL OR f.direct IS NOT NULL AND a.answered IS NULL"
    )
    if not s.get("on_duty") and not left and not rest or now - s.get("heartbeat", 0) < SILENT:
        return False
    svc = Service(s, o, launch=lambda r: None)
    for r in left:
        svc.release(r, r["page_reason"] or "On-call agent stopped responding.")
    if not s.get("on_duty"):
        svc.o.tend(svc.minutes, list(sources.NAMES))
        return True
    svc.leave("stopped responding")
    svc.notify("On-call agent is DOWN", f"Alerts were handed back and {sources.usual()}.")
    return True


def watch(sleep=time.sleep, every=60, rounds=None):
    """The watchdog where no launchd starts it each minute. A failed round is told and tried again."""
    s, n = Store(), 0
    while rounds is None or n < rounds:
        n += 1
        s.set("watchdog", time.time())
        try:
            watchdog(s)
        except Exception as e:
            print(time.strftime("%FT%TZ", time.gmtime()), f"watchdog: {type(e).__name__}: {redact(str(e))}", flush=True)
        sleep(every)


def main():
    lock = only_one(DATA)
    if not lock:
        raise SystemExit(f"Another on-call agent already uses {DATA}. Only one may run.")
    svc = Service()
    if (
        os.environ.get("ONCALL_LEAVE_ON_STOP") == "1"
    ):  # containers: `docker compose down` stops the watchdog as well, so nobody else would clean up
        signal.signal(signal.SIGTERM, svc.stop)
    web.start(svc)
    svc.run()
