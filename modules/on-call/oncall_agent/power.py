"""The switch: nothing of the agent runs unless it is on. The two launchd jobs live outside ~/Library/LaunchAgents, so they are no login items.

on    loads the jobs. off asks the service to hand everything back, and removes the jobs only when Opsgenie and PagerDuty have confirmed it.
tick  runs once a minute from a small launchd job of its own (me.oncall-agent.minute): ends the shift, loads the jobs again after a restart of the Mac, cleans up after a crash,
      reminds of a shift, and renews the AWS login while the agent is off."""

import contextlib, json, os, pwd, subprocess, sys, time
from datetime import datetime, timedelta
from types import SimpleNamespace
from . import feed, handover, ops, sources, web
from .policy import redact
from .service import SILENT, UNFINISHED
from .sso import Sso
from .store import DATA, Store, config, lock
from .system import MAC, ROOT, find

LABEL = os.environ.get("ONCALL_LABEL") or "me.oncall-agent"
JOBS = (LABEL, LABEL + ".watchdog")
FOLDER = os.path.join(ROOT, "launchd")
OLD = os.path.expanduser("~/Library/LaunchAgents")
WEEK = 7 * 86400
SOON, READ, AGAIN, POST = (
    600,
    3600,
    600,
    300,
)  # seconds: a reminder before the shift, between two reads of it, after a failed read, for the last Slack posts


def when(text, now):
    """90m, 3h or 2d from now, HH:MM is the next time the clock shows it, YYYY-MM-DD HH:MM is local time, and a plain number is Unix seconds."""
    text = text.strip()
    if text[-1:] in ("m", "h", "d") and text[:-1].strip().isdecimal():
        return now + int(text[:-1]) * {"m": 60, "h": 3600, "d": 86400}[text[-1]]
    if text.replace(".", "", 1).isdigit():
        return float(text)
    if len(text) <= 5:
        h, m = map(int, text.split(":"))
        d = datetime.fromtimestamp(now).replace(hour=h, minute=m, second=0, microsecond=0)
        return (d if d.timestamp() > now else d + timedelta(days=1)).timestamp()
    return datetime.fromisoformat(text).timestamp()


def own_home():
    """launchd answers by user, not by folder: a copy in another home, such as a test, would reach the jobs of the real one. A label of its own is safe."""
    return bool(os.environ.get("ONCALL_LABEL")) or os.path.realpath(os.path.expanduser("~")) == os.path.realpath(
        pwd.getpwuid(os.getuid()).pw_dir
    )


class Launchd:
    domain = property(lambda self: f"gui/{os.getuid()}")

    def run(self, *a, timeout=80):
        if not own_home():
            return 1
        try:
            return subprocess.run(["/bin/launchctl", *a], capture_output=True, text=True, timeout=timeout).returncode
        except (OSError, subprocess.TimeoutExpired):
            return 1

    def loaded(self, label):
        return self.run("print", f"{self.domain}/{label}") == 0

    def load(self, label):
        if not own_home():
            return False
        for _ in range(10):  # just after a bootout, launchd refuses for a moment
            if self.loaded(label) or self.run("bootstrap", self.domain, os.path.join(FOLDER, label + ".plist")) == 0:
                return True
            time.sleep(1)
        return self.loaded(label)

    def unload(self, label):
        self.run("bootout", f"{self.domain}/{label}")
        for _ in range(70):  # the service may still be ending
            if not self.loaded(label):
                return True
            time.sleep(1)
        return False


def tell(title, text):
    """A Mac notification that opens nothing: while the agent is off there is no page."""
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        if find("terminal-notifier"):
            subprocess.run(
                [find("terminal-notifier"), "-title", title, "-message", redact(text)[:200], "-group", title],
                capture_output=True,
                timeout=10,
            )


def managed():
    return all(os.path.exists(os.path.join(FOLDER, j + ".plist")) for j in JOBS)


class Power:
    folder = DATA  # where publish() writes

    def __init__(self, store=None, o=None, jobs=None, clock=time.time, sleep=time.sleep, notify=tell, sso=None):
        self.s, self.o, self.jobs, self.now, self.sleep, self.notify = (
            store or Store(),
            None,
            jobs or Launchd(),
            clock,
            sleep,
            notify,
        )
        self.o = sources.wrap(self.s, o, clock)
        self.sso = sso

    # ---------------------------------------------------------------- facts
    def managed(self):
        return managed()

    def get(self):
        return self.s.get("power") or {"on": False}

    def put(self, **kw):
        self.s.set("power", {**self.get(), **kw})

    def left(self):
        """What is not handed back yet. While this is not empty, the jobs must run: an acknowledged alert is silent."""
        n = self.s.one(f"SELECT COUNT(*) n FROM alerts WHERE state IN {UNFINISHED} OR state='releasing'")["n"]
        return (
            [f"{n} alert{'s' * (n != 1)}"] * bool(n)
            + ["your Opsgenie rules" if sources.on("opsgenie") else "your settings"]
            * bool(self.s.get("on_duty") or os.path.exists(ops.BACKUP))
            + ([] if n else self.o.left())
        )

    def posting(self, since):
        """The shift summary and other posts that were already accepted, for a few minutes at most."""
        return self.now() - since < POST and bool(
            self.s.one("SELECT 1 x FROM outbox WHERE status IN('posting','saving')")
        )

    def alive(self):
        return self.now() - (self.s.get("heartbeat") or 0) < SILENT

    def shift(self, every=READ):
        """The shift that runs now, or the next one. An old answer is better than none here: it only reminds."""
        if self.now() >= self.s.get("shift_next", 0) or not every:
            try:
                self.s.set("shift", self.o.shift())
                self.s.set("shift_next", self.now() + READ)
                self.s.set("shift_problem", None)
            except (ops.OpsError, OSError, KeyError, TypeError, ValueError) as e:
                self.s.set("shift_next", self.now() + AGAIN)
                self.s.set("shift_problem", redact(str(e))[:200])
        x = self.s.get("shift")
        return x if x and x["to"] > self.now() else None

    # ---------------------------------------------------------------- the switch
    def on(self, stay=False, until=None):
        """Follow the schedule, for this shift or until turned off. With `until`: on now, whoever is on call, and then back to what was set before."""
        if not self.managed():
            return {"error": "The jobs are not set up for this switch. Run: make on-demand"}
        if until:
            return self.on_now(until)
        sh = self.shift(0)
        if not stay and not sh and not self.s.get("shift_problem"):
            return {
                "error": f"{sources.who()} show{'s' * (len(sources.names()) < 2)} no shift of yours in the next 7 days. Turn it on until you turn it off instead."
            }
        if not self.alive():
            self.s.set("heartbeat", self.now())  # the time it was off is no gap in the watch
        self.s.set("enabled", {"on": True})
        self.s.set(
            "power",
            {"on": True, "stay": bool(stay), "until": None if stay or not sh else sh["to"], "since": self.now()},
        )
        return self.start()

    def on_now(self, until):
        if not self.now() < until <= self.now() + WEEK:
            return {
                "error": "Give an end within the next 7 days. Until then it takes the alerts of other people's shifts too."
            }
        if not self.alive():
            self.s.set("heartbeat", self.now())
        p = self.get()
        if (
            p["on"] and not p.get("stopping") and not p.get("period")
        ):  # it follows the schedule: the service goes back to that by itself
            self.s.set("enabled", {"on": True, "force": True, "until": until, "then": "auto"})
        else:  # it was off: `period` is when it is off again
            self.s.set("enabled", {"on": True, "force": True, "until": until})
            self.s.set(
                "power",
                {
                    "on": True,
                    "stay": False,
                    "until": None,
                    "period": until,
                    "again": p.get("again"),
                    "since": self.now(),
                },
            )
        return self.start()

    def start(self):
        begin = self.now()
        ok, up = self.jobs.load(LABEL), False
        for _ in range(40 if ok else 0):
            up = self.s.get("begun", 0) >= begin or self.alive() and self.s.get("heartbeat") > begin
            if up:
                break
            self.sleep(0.5)
        ok = self.jobs.load(JOBS[1]) and ok  # second: before the first sign of life it would hand everything back
        if not ok:
            return {
                "error": f"macOS did not start the on-call agent. {sources.usual()}. Look at the log: ~/.oncall-agent/data/service.log"
            }
        return (
            {"ok": True}
            if up
            else {
                "error": f"The on-call agent was started but gives no sign of life. {sources.usual()}. Look at the log: ~/.oncall-agent/data/service.log"
            }
        )

    def off(self, wait=60, why="you", until=None):
        """Safe to repeat. The answer is `done` only when nothing is left and nothing runs. With `until`: the schedule decides again from then on."""
        if until and not self.now() < until <= self.now() + WEEK:
            return {"error": "The end must be within the next 7 days."}
        p = self.get()
        before = p if p["on"] and not p.get("period") else p.get("again") or {}
        again = {"at": until, "stay": bool(before.get("stay"))} if until else None
        self.s.set("enabled", {"on": False})
        self.put(on=True, stopping=p.get("stopping") or self.now(), why=p.get("why") or why, again=again)
        sh = self.s.get("shift")
        if why == "you" and sh and sh["from"] - SOON <= self.now() < sh["to"]:
            self.s.set("reminded", {"from": sh["from"], "stage": 2})  # the engineer chose this
        end = self.now() + wait
        while True:
            if self.settle():
                return {"ok": True, "done": True}
            if self.now() >= end:
                return {"ok": True, "done": False, "left": self.left()}
            self.sleep(1)

    def settle(self):
        """Removes the jobs once nothing is left. Otherwise makes sure that they run, for they do the hand-back."""
        p = self.get()
        if (self.s.get("enabled") or {}).get("on"):
            self.s.set("enabled", {"on": False})  # an override that ended just now had switched it on again
        if self.left():
            if os.path.exists(ops.BACKUP) and not self.s.get("on_duty"):
                self.s.set("on_duty", True)  # the service restores the rules only when it thinks it is on duty
            if not all(map(self.jobs.loaded, JOBS)):
                for j in JOBS:
                    self.jobs.load(j)
            return False
        if self.posting(p.get("stopping") or 0) and self.jobs.loaded(LABEL):
            return False
        if not all([self.jobs.unload(j) for j in JOBS]):
            return False
        if self.left():  # it changed in the last moment
            return False
        self.s.set("power", {"on": False, "ended": self.now(), **({"again": p["again"]} if p.get("again") else {})})
        self.s.set("health", {})  # what it said about itself is over
        if p.get("why") in ("shift", "period"):
            self.notify(
                "On-call is off",
                f"{'Your shift' if p['why'] == 'shift' else 'The time you set'} is over. {sources.usual()}.",
            )
        return True

    def ended(self, p):
        """The shift is over, and the service has seen that too: it left duty by itself."""
        e = self.s.get("enabled") or {}
        return bool(
            not p.get("stay")
            and p.get("until")
            and self.now() >= p["until"]
            and not self.left()
            and not (e.get("force") and (e.get("until") or 0) > self.now())
        )

    # ---------------------------------------------------------------- once a minute
    def tick(self):
        if not self.managed():
            return
        p = self.get()
        if p.get("stopping") or not p["on"]:
            if p.get("stopping") or self.left() or any(map(self.jobs.loaded, JOBS)):
                if not p.get("stopping"):  # a crash or a hand-made start: clean up, then off
                    self.s.set("enabled", {"on": False})
                    self.put(on=True, stopping=self.now(), why="clean-up")
                self.settle()
            elif p.get("again") and self.now() >= p["again"]["at"]:
                self.back_on(p["again"])
            else:
                self.remind()
            return
        if p.get("period"):
            p = self.follow_web(p)
        if p.get("period"):
            if self.now() >= p["period"]:
                e, again = self.s.get("enabled") or {}, p.get("again")
                if again and again["at"] <= self.now():  # it was off until a time that passed meanwhile
                    return self.back_on(again)
                web_off = (
                    e.get("until")
                    if not e.get("on") and e.get("then") == "auto" and (e.get("until") or 0) > self.now()
                    else None
                )
                return self.off(wait=0, why="period", until=web_off or again and again["at"])
            return self.run_jobs()
        sh = self.shift()
        if not p.get("stay") and sh and (sh["from"] <= self.now() or not p.get("until")) and sh["to"] != p.get("until"):
            self.put(until=sh["to"])  # an override, or the first read that worked
            p = self.get()
        late = not p.get("stay") and p.get("until") and self.now() >= p["until"]
        if late and self.shift(0) and self.s.get("shift")["from"] <= self.now():
            return self.put(until=self.s.get("shift")["to"])
        if self.ended(p):
            return self.off(wait=0, why="shift")
        self.run_jobs()

    def run_jobs(self):
        if not all(map(self.jobs.loaded, JOBS)):  # the Mac was restarted, or somebody unloaded them
            self.s.event("service", "service", "on-call is on, but its jobs were not running: started again")
            self.start()

    def follow_web(self, p):
        """The web page changed the mode while it was on for a period: that choice is newer."""
        e = self.s.get("enabled") or {}
        if self.now() < p["period"] and e.get("on"):
            if e.get("force") and e.get("until") != p["period"]:
                self.put(period=e["until"])
            elif not e.get("force"):
                self.put(period=None, stay=True)
        return self.get()

    def back_on(self, again):
        """The end of "off until". Without a shift ahead there is nothing to follow, so it stays off."""
        r = self.on(stay=again["stay"])
        if "no shift" in r.get("error", ""):
            self.s.event(
                "service",
                "service",
                "the time you set on-call off for is over, and you have no shift ahead: it stays off",
            )
            self.off(wait=0, why="period") if self.get()["on"] else self.s.set("power", {"on": False})
        elif "error" in r:
            self.notify("On-call did not start", r["error"])

    def remind(self):
        """Forgetting it loses no page: the tools notify as usual. So one word before the shift and one at its start."""
        sh = self.shift()
        if not sh or self.now() < sh["from"] - SOON:
            return
        stage, seen = 2 if self.now() >= sh["from"] else 1, self.s.get("reminded") or {}
        if seen.get("from") == sh["from"] and seen["stage"] >= stage:
            return
        if (self.shift(0) or {}).get("from") != sh["from"]:  # swapped since the last read
            return
        self.s.set("reminded", {"from": sh["from"], "stage": stage})
        at = time.strftime("%H:%M", time.localtime(sh["from"]))
        self.notify(
            "On-call is off",
            f"Your shift began at {at}. Turn it on in Herdr, On-call."
            if stage == 2
            else f"Your shift begins at {at}. Turn it on in Herdr, On-call?",
        )

    def skip(self):
        """Not this shift."""
        sh = self.shift()
        if sh:
            self.s.set("reminded", {"from": sh["from"], "stage": 2})
            self.s.set("skipped", sh["from"])
        return {"ok": True}

    # ---------------------------------------------------------------- the AWS login, while the service is off
    KEPT = ("wish", "opened", "seen", "failed_end", "fails", "next", "signed_out", "problem", "renewed")

    def aws(self, do=None):
        """One round of what the service does every 5 seconds. Its memory is kept between two runs."""
        x = self.sso or Sso(
            lambda text: self.s.event("service", "service", text),
            lambda k, v: self.s.set("sso_problem", v),
            config(),
            self.now,
        )
        x.follow()
        old = self.s.get("sso_state") or {}
        if old.get("session") == x.session:
            for k in self.KEPT:
                setattr(x, k, old.get(k))
        r = x.by_hand(do) if do else {"ok": True}
        if (not do or do == "login") and "error" not in r:
            if do or config().get("sso_when_off") is not False:
                x.step()
        self.s.set("sso_state", {"session": x.session, **{k: getattr(x, k) for k in self.KEPT}})
        return {**r, "view": x.overview()}

    # ---------------------------------------------------------------- for the page in Herdr
    def view(self):
        p, sh, loaded = self.get(), self.s.get("shift"), self.jobs.loaded(LABEL)
        sh = sh if sh and sh["to"] > self.now() else None
        due = bool(
            self.managed()
            and not p["on"]
            and not p.get("again")
            and sh
            and self.now() >= sh["from"] - SOON
            and self.s.get("skipped") != sh["from"]
        )
        web.SVC = SimpleNamespace(s=self.s, last_primary=None, cfg=config())
        live = loaded and self.alive()
        return {
            "loose": handover.view(self.s, self.o, self.now(), live),
            "at": self.now(),
            "managed": self.managed(),
            "power": p,
            "enabled": self.s.get("enabled") or {"on": False},
            "left": self.left() if p.get("stopping") else [],
            "running": loaded,
            "due": due,
            "shift": sh,
            "shift_problem": self.s.get("shift_problem"),
            "sso": self.s.get("sso_view"),
            "state": None if live else web.state(),
            "sources": sources.view(self.s),
            "who": sources.who(),
            "usual": sources.usual(),
        }


def publish(p):
    """What the pages in Herdr read when nothing listens: view.json for the On-call page, feed.json for any other program. Only this user can read them."""
    v = p.view()
    live = v["state"] is None
    # While it runs, the feed is asked from the service. This one then only says what it means when no answer comes.
    f = (
        {
            "at": v["at"],
            "live": True,
            "on": bool(v["enabled"].get("on")),
            "items": [],
            "cards": [],
            "count": 0,
            "rest": None,
            "silent": feed.SILENT,
        }
        if live
        else feed.make(v["state"], v, False, p.now())
    )
    for name, d in (("view.json", v), ("feed.json", {**f, "points": v["loose"]})):
        path = os.path.join(p.folder, name)
        tmp = f"{path}.{os.getpid()}.new"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as h:
            json.dump(d, h)
        os.replace(tmp, path)
    return v


def main(a, power=None):
    c = a[0] if a else "status"
    p = power or Power()
    if not MAC and not power:
        sys.exit("This switch needs a Mac. In a container the agent runs as long as the container does.")
    if c in ("on", "off", "skip"):
        try:
            until = when(" ".join(a[a.index("--until") + 1 :]), p.now()) if "--until" in a else None
        except ValueError:
            sys.exit("Give the time as 3h, HH:MM or YYYY-MM-DD HH:MM.")
        with lock("power.lock", 90) as mine:
            r = (
                {"error": "Another change of the switch is still running."}
                if not mine
                else p.on("--stay" in a, until)
                if c == "on"
                else p.off(until=until)
                if c == "off"
                else p.skip()
            )
        if "error" in r:
            sys.exit(r["error"])
        print(
            "On."
            if c == "on"
            else "Noted."
            if c == "skip"
            else "Off. Everything is handed back and nothing runs any more."
            if r["done"]
            else f"Not off yet: {' and '.join(r['left']) or 'the last posts'} still have to go back to {sources.who()}. It is tried again until that worked."
        )
    elif c == "tick":
        with lock("power.lock", 0) as mine:
            if mine:
                p.tick()
        if p.managed() and not p.jobs.loaded(LABEL):
            with lock("sso.lock", 0) as mine:
                if mine:
                    p.s.set("sso_view", p.aws()["view"])
        print(json.dumps(publish(p)))
    elif c == "aws" and len(a) > 1:
        with lock("sso.lock", 90) as mine:
            r = p.aws(a[1]) if mine else {"error": "a login is running"}
        if "view" in r:
            p.s.set("sso_view", r["view"])
        if "error" in r:
            sys.exit(r["error"])
        print("Done.")
    elif c == "alert" and len(a) > 1:
        r = p.s.one("SELECT * FROM alerts WHERE id=?", a[1])
        if not r:
            sys.exit("no such alert")
        r["refs"] = sources.listed(p.s, r["id"])
        r["outbox"] = [{**o, "goes": None} for o in p.s.q("SELECT * FROM outbox WHERE alert=?", r["id"])]
        print(
            json.dumps(
                {
                    "a": r,
                    "events": p.s.q(
                        "SELECT * FROM (SELECT n,ts,kind,text FROM events WHERE alert=? ORDER BY n DESC LIMIT 200) ORDER BY n",
                        r["id"],
                    ),
                }
            )
        )
    elif c == "done" and len(a) > 1:  # a loose end that the engineer ticked in Herdr
        print("Noted." if handover.done(p.s, a[1]) else "It was settled already.")
    elif c == "restart":  # for a new version: a short stop is no reason to hand everything back
        p.s.set("restarting", time.time())
        if p.jobs.loaded(LABEL) and p.jobs.run("kickstart", "-k", f"{p.jobs.domain}/{LABEL}"):
            sys.exit("macOS did not restart it")
        print("Restarted." if p.jobs.loaded(LABEL) else "It is off, so there is nothing to restart.")
    elif c == "idle":  # for make on-demand
        print("busy" if p.left() or p.s.one("SELECT 1 x FROM alerts WHERE follow IS NOT NULL") else "idle")
    elif c == "free":  # for `./module off on-call`: may all of it stop now?
        on = p.get()["on"] if p.managed() else (p.s.get("enabled") or {}).get("on")
        if on or p.left():
            sys.exit(
                f"On-call is on. Turn it off first: oncall {'power off' if p.managed() else 'stop'}."
                if on
                else "Alerts still go back to your alert tools. Try again in a minute."
            )
        if p.s.one("SELECT 1 x FROM alerts WHERE follow IS NOT NULL"):
            sys.exit("An investigator still works for you. Wait, or stop it on the On-call page.")
        print("free")
    elif c == "status":
        v = p.view()
        print(json.dumps({k: v[k] for k in v if k not in ("state", "loose")}))
    else:
        sys.exit(
            "oncall power on [--stay | --until TIME] | off [--until TIME] | skip | status | tick | restart | aws login|window|done | alert <id> | done <loose end>"
        )
    return 0
