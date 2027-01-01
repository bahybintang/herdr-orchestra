"""Opsgenie and PagerDuty behind one interface. The service works on alerts; each alert has one copy (a row in `refs`) for each tool that holds it.

A tool that does not answer never stops the other. What could not be done there stays on its copy (`todo`) and is tried again until that tool confirms.
In doubt an alert counts as not answered and not closed: a double page is better than a silent miss."""

import contextlib, os, re, time
from . import ops
from .answer import turn
from concurrent.futures import ThreadPoolExecutor, wait
from .ops import SHORT, Ops, OpsError, SetupError
from .pagerduty import PREFIX, Pager
from .store import config

NAMES = {
    "opsgenie": "Opsgenie",
    "pagerduty": "PagerDuty",
}  # also the order of a page: Opsgenie says when the phone has it
OG_LINK = {
    "eu": "https://app.eu.opsgenie.com/alert/detail/{}/details",
    "us": "https://app.opsgenie.com/alert/detail/{}/details",
}
PAUSE = 15  # seconds without a new try after a tool did not answer
ROUND = 20  # seconds for one round of tend(): it runs in the main loop, whose heartbeat may be 150 s old at most
TWIN = 600  # the same alert in both tools begins within this time
SPREAD = 60  # the other tool pages too when no phone confirmed in this time
PD_LATE = 120  # a PagerDuty page rings this much later: a snooze of a minute, and the rule's own minute
GIVE_BACK = 600  # an incident given to the engineer does not escalate, so without an answer it goes back
RENEW = 300  # a hold is renewed when less than this is left
GONE = 900  # a tool that is switched off and silent for this long is given up
KNOWN = ("known", "noise", "recovered", "taken over")


def source_of(aid):
    return "pagerduty" if str(aid).startswith(PREFIX) else "opsgenie"


def on(name, cfg=None):
    return (cfg or config()).get(name + "_on") is True


def names(cfg=None):
    return [NAMES[n] for n in NAMES if on(n, cfg)] or ["Opsgenie"]


def who(cfg=None):
    return " and ".join(names(cfg))


def usual(cfg=None):
    """What happens without the agent."""
    n = names(cfg)
    return f"{' and '.join(n)} notif{'y' if len(n) > 1 else 'ies'} you as usual"


def copies(s, aid):
    """The copies of an alert for a page or a report. An alert from before PagerDuty has no row: it is an Opsgenie one."""
    rs = s.q("SELECT * FROM refs WHERE alert=? ORDER BY source", aid)
    if not rs:
        a = s.one("SELECT tiny FROM alerts WHERE id=?", aid) or {}
        rs = [
            {
                "id": aid,
                "alert": aid,
                "source": source_of(aid),
                "tiny": a.get("tiny"),
                "link": None,
                "created": None,
                "todo": None,
                "why": None,
                "out": None,
                "back": None,
                "hold": None,
                "direct": None,
                "closed": None,
            }
        ]
    return [
        {**r, "link": r["link"] or (OG_LINK[ops.region()].format(r["id"]) if r["source"] == "opsgenie" else None)}
        for r in rs
    ]


def listed(s, aid):
    """The same for the screens."""
    return [
        {
            "source": r["source"],
            "name": NAMES[r["source"]],
            "id": r["id"],
            "tiny": r["tiny"],
            "link": r["link"],
            "waits": r["todo"],
        }
        for r in copies(s, aid)
    ]


def view(s, cfg=None):
    """One line for each tool: `oncall status`, the web page and Herdr."""
    duty, prim, shifts, health = (
        s.get("duty") or {},
        s.get("primary") or {},
        s.get("shifts") or {},
        s.get("health") or {},
    )
    if s.get("duty") is None and s.get("on_duty"):
        duty = {"opsgenie": True}
    return [
        {
            "id": n,
            "name": NAMES[n],
            "on": on(n, cfg),
            "duty": bool(duty.get(n)),
            "primary": prim.get(n),
            "shift": shifts.get(n),
            "waits": s.one("SELECT COUNT(*) n FROM refs WHERE source=? AND todo IS NOT NULL", n)["n"],
            "problem": health.get(NAMES[n]) or health.get(SETUP[n]),
        }
        for n in NAMES
        if on(n, cfg) or duty.get(n)
    ]


# The keys in `health`. Opsgenie keeps its old ones, because older screens know them.
SETUP = {"opsgenie": "notification rules", "pagerduty": "PagerDuty set-up"}


def wrap(s, o=None, clock=time.time, cfg=None):
    return o if isinstance(o, Sources) else Sources(s, {"opsgenie": o} if o else None, clock, cfg)


class Paused(OpsError):
    """Not asked: the tool did not answer a moment ago."""


class Sources:
    def __init__(self, s, clients=None, clock=time.time, cfg=None):
        self.s, self.c, self.now = s, clients or {"opsgenie": Ops(), "pagerduty": Pager()}, clock
        self.last = ""  # where the last round of tend() stopped
        self.cfg, self.dead, self.tried = cfg or config, {}, set()  # tried: tools that failed in this process

    # ---------------------------------------------------------------- one tool
    def on(self, name):
        return name in self.c and on(name, self.cfg())

    def active(self):
        return [n for n in NAMES if self.on(n)]

    def forget(self):
        for c in self.c.values():
            if getattr(c, "_keys", None):
                c._keys.clear()
            if hasattr(c, "_policies"):
                c._policies.clear()
                c._me = None

    def uid(self, name):
        return self.s.get("uid") if name == "opsgenie" else self.c[name].me()

    def schedule(self, name):
        c = self.cfg()
        return c["schedule"] if name == "opsgenie" else c.get("pagerduty_schedule") or c["schedule"]

    def do(self, name, f, must=False, short=False):
        """One call. A tool that did not answer is left alone for a moment and then asked with one short try, so that it cannot delay the other.
        Never for a tool that is alone, and not for a call that nothing else can replace (must)."""
        c = self.c[name]
        if len(self.c) < 2:
            return f(c)
        alone = self.active() == [name]
        if not alone and not must and self.dead.get(name, 0) > self.now():
            raise Paused(f"{NAMES[name]} did not answer a moment ago")
        was, SHORT.on = getattr(SHORT, "on", False), short or name in self.dead and not alone and not must
        try:
            r = f(c)
        except SetupError:
            raise
        except (
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
            IndexError,
        ) as e:  # an answer of another shape than expected
            raise OpsError(f"{NAMES[name]} gave an answer that could not be read: {type(e).__name__}") from None
        except (OpsError, OSError) as e:
            if re.search(r"HTTP (?!429|5)\d|Keychain", str(e)):  # it answered, so only this one request failed
                self.dead.pop(name, None)
            else:
                self.dead[name] = self.now() + PAUSE
            self.tried.add(name)
            self.silence(name, True)
            raise e if isinstance(e, OpsError) else OpsError(str(e)) from None
        finally:
            SHORT.on = was
        self.dead.pop(name, None)
        self.tried.discard(name)
        self.silence(name, False)
        return r

    def silence(self, name, yes):
        """Since when a tool does not work. Stored, because the watchdog and the switch are processes of their own, and any process that reaches it clears it."""
        d = self.s.get("silent") or {}
        if yes != (name in d):
            self.s.set("silent", {**d, name: self.now()} if yes else {k: v for k, v in d.items() if k != name})

    def rows(self, name, since):
        """The new alerts of the engineer's team in one tool."""
        if name == "opsgenie":
            return self.do(
                name, lambda c: c.alerts(f'createdAt >= {int(since * 1000)} AND teams: "{self.cfg()["team"]}"')
            )
        return self.do(name, lambda c: c.alerts(self.schedule(name), since))

    def primary(self, name):
        return self.do(name, lambda c: self.uid(name) in c.on_call_ids(self.schedule(name)))

    def shift(self, *_):
        """The shift that runs now, or the next one, in either tool. Fails only when no tool can be read."""
        got, bad = {}, None
        for n in self.active():
            try:
                got[n] = self.do(n, lambda c: c.shift(self.uid(n), self.schedule(n), self.now()))
            except (OpsError, OSError, KeyError, TypeError, ValueError) as e:
                bad = e
        if not got and bad:
            raise bad
        self.s.set("shifts", got)
        have = [x for x in got.values() if x]
        runs = [x for x in have if x["from"] <= self.now()]
        return (
            {"from": min(x["from"] for x in runs), "to": max(x["to"] for x in runs)}
            if runs
            else min(have, key=lambda x: x["from"], default=None)
        )

    # ---------------------------------------------------------------- copies
    def refs(self, aid):
        return [r for r in copies(self.s, aid) if r["source"] in self.c]

    def mark(self, r, **kw):
        self.s.x(
            "INSERT OR IGNORE INTO refs(id,alert,source,tiny,link) VALUES(?,?,?,?,?)",
            r["id"],
            r["alert"],
            r["source"],
            r["tiny"],
            r["link"],
        )
        self.s.x(f"UPDATE refs SET {','.join(k + '=?' for k in kw)} WHERE id=?", *kw.values(), r["id"])
        r.update(kw)

    def add(self, a, aid=None, todo=None):
        self.s.x(
            "INSERT OR IGNORE INTO refs(id,alert,source,tiny,link,created,key,todo) VALUES(?,?,?,?,?,?,?,?)",
            a["id"],
            aid or a["id"],
            source_of(a["id"]),
            str(a["tinyId"]),
            a.get("link"),
            a.get("at"),
            a.get("alias"),
            todo,
        )

    def owner(self, i):
        """The alert that this copy belongs to."""
        r = self.s.one("SELECT alert FROM refs WHERE id=?", i)
        return r["alert"] if r else i

    def each(self, rs, f):
        """f on every copy. Returns what came back and what failed; one failure never stops the next."""
        ok, bad = [], []
        for r in rs:
            try:
                x = self.do(r["source"], lambda c: f(c, r))
                (ok if x else bad).append((r, x))
            except OpsError as e:
                bad.append((r, e))
        return ok, bad

    @staticmethod
    def fail(bad):
        for _, e in bad:
            if isinstance(e, Exception):
                raise e

    # ---------------------------------------------------------------- the same alert in both tools
    def like(self, a, customer):
        """Alerts of the other tool with the same key and customer, begun within 10 minutes and not over: [(alert, id of its copy there)]."""
        key, src = str(a.get("alias") or ""), source_of(a["id"])
        if len(self.active()) < 2 or customer == "unknown" or len(key) < 8:
            return []
        out = []
        for r in self.s.q(
            "SELECT a.*,f.id ref,f.key key FROM alerts a JOIN refs f ON f.alert=a.id WHERE f.source<>? AND f.key IS NOT NULL AND a.customer=? AND ABS(f.created-?)<=? "
            "AND a.state IN('queued','investigating','done') AND a.released IS NULL AND a.page_failed IS NULL AND a.settled IS NULL "
            "AND NOT EXISTS(SELECT 1 FROM refs x WHERE x.alert=a.id AND x.source=?) ORDER BY ABS(f.created-?)",
            src,
            customer,
            a["at"],
            TWIN,
            src,
            a["at"],
        ):
            short, long = sorted((r["key"], key), key=len)
            if long == short or len(short) >= 32 and long.endswith(short):
                out.append(r)
        return out

    def shut(self, a, customer):
        """Which of these are closed in their tool, or cannot be read. Asked before twin(), which runs under a lock and must not wait for a tool."""
        out = set()
        for r in self.like(a, customer):
            try:
                if self.do(source_of(r["ref"]), lambda c: c.look(r["ref"]))["status"] == "closed":
                    out.add(r["ref"])
            except OpsError:
                out.add(r["ref"])  # not known to be open, so two alerts
        return out

    def twin(self, a, customer, shut=()):
        """The alert of the other tool that this one is a copy of, or None. One that is more urgent than what was judged gets its own investigation."""
        return next(
            (
                r
                for r in self.like(a, customer)
                if r["ref"] not in shut and not (a["priority"] < r["priority"] and r["state"] == "done")
            ),
            None,
        )

    # ---------------------------------------------------------------- reads
    def alert(self, aid, short=False):
        """One answer for all copies. Closed: every copy is. Acknowledged after a page: a person did it where it rings, for elsewhere it is still ours."""
        rs = self.refs(aid)
        read = lambda c, r: c.look(r["id"]) if short else c.alert(r["id"])
        if len(rs) == 1:
            return {**self.do(rs[0]["source"], lambda c: read(c, rs[0])), "id": aid}
        ok, bad = self.each(rs, read)
        if not ok:
            self.fail(bad)
        live = [(r, a) for r, a in ok if a["status"] != "closed"]
        first = next((a for r, a in ok if r["id"] == aid), ok[0][1])
        if not live:
            self.fail(bad)
            return {**first, "id": aid, "status": "closed"}
        loud = [r for r in rs if r["out"] or r["back"]]
        if loud:
            taken = any(a["acknowledged"] for r, a in live if r["out"] or r["back"])
            if not taken and any(r in loud for r, _ in bad):
                self.fail(bad)  # it may be answered there
        else:
            taken = all(a["acknowledged"] for _, a in live)
        return {**first, "id": aid, "status": "open", "acknowledged": taken}

    def look(self, aid):
        return self.alert(aid, True)

    def full(self, a):
        """Everything the tool knows, for the investigator."""
        return self.do(source_of(a["id"]), lambda c: c.full(a["id"]) if hasattr(c, "full") else c.alert(a["id"]))

    # ---------------------------------------------------------------- acknowledge
    def take_new(self, a, minutes, held=False):
        """The agent's own acknowledgement of one copy, which is stored with todo='join' before. In PagerDuty it ends by itself, so that a dead computer cannot keep an incident silent.
        held: the caller has the turn of this alert, so the calls are short."""
        src = source_of(a["id"])

        def f(c):
            if not c.ack(a["id"]):
                raise OpsError("the ack did not show up")
            return True

        q = "SELECT f.*,a.paged,a.state FROM refs f JOIN alerts a ON a.id=f.alert WHERE f.id=?"
        was = self.s.one(q, a["id"])
        self.do(src, f, short=held)
        with contextlib.nullcontext(True) if held else turn(was["alert"], 20) as mine:
            if not mine:
                return  # still `join`: tend() settles it
            x = self.s.one("SELECT * FROM refs WHERE id=?", a["id"])
            if not self.overtaken(x, was["paged"]):
                self.mark(
                    x, todo=None, hold=0 if hasattr(self.c[src], "hold") else None
                )  # 0: tend() makes the hold when this process ends here
                self.hold(x, minutes, short=held)
            if self.overtaken(x, was["paged"]):
                self.undo(x)

    def overtaken(self, r, paged):
        """While our acknowledgement was on its way the alert was paged or handed back, so the acknowledgement would silence it. paged: what it was before."""
        x = self.s.one(
            "SELECT f.out,a.paged,a.state,a.answered FROM refs f JOIN alerts a ON a.id=f.alert WHERE f.id=?", r["id"]
        )
        return (
            bool(x)
            and not x["answered"]
            and bool(x["out"] or x["paged"] and not paged or x["state"] in ("releasing", "released"))
        )

    def undo(self, r):
        why = "The alert was paged or handed back while the agent acknowledged it, so it rings."
        self.mark(r, todo="back", why=why, hold=None)  # first: when this fails, tend() goes on with it
        try:
            if self.do(r["source"], lambda c: c.unack(r["id"], why), must=True) is not False:
                self.mark(r, todo=None, back=self.now())
        except OpsError as e:
            self.s.event(r["alert"], "step", f"hand back to {NAMES[r['source']]} failed, trying again: {e}")

    def hold(self, r, minutes, short=False):
        if not hasattr(self.c[r["source"]], "hold"):
            return
        try:
            ends = self.do(r["source"], lambda c: c.hold(r["id"], minutes * 60), short=short)
            self.mark(r, hold=ends or self.now() + minutes * 60)
        except OpsError as e:
            if (self.s.one("SELECT hold FROM refs WHERE id=?", r["id"]) or {}).get("hold") != 0:
                self.s.event(
                    r["alert"],
                    "step",
                    f"{NAMES[r['source']]} would not wake you by itself if this computer stopped now: {e}",
                )
            self.mark(r, hold=0)  # tried again by tend()

    def ack(self, aid):
        """The engineer has it: every copy. True when one tool confirmed it; the others are tried again and named by waits()."""
        rs = self.refs(aid)
        if len(rs) == 1:
            ok = self.do(rs[0]["source"], lambda c: c.ack(rs[0]["id"]), must=True)
            if ok and (rs[0]["source"] != "opsgenie" or rs[0]["todo"]):
                self.mark(rs[0], hold=None, todo=None, direct=None)
            return ok
        ok, bad = self.each(rs, self.quiet)
        if not ok:
            self.fail(bad)
            return False
        for r, _ in ok:
            self.mark(r, todo=None, hold=None, direct=None)
        for r, _ in bad:
            self.mark(r, todo="ack")
            self.s.event(
                aid,
                "step",
                f"{NAMES[r['source']]} did not confirm your answer yet, so it may still ring. It is tried again",
            )
        return True

    @staticmethod
    def quiet(c, r):
        """Acknowledged, or closed: a closed Opsgenie alert never shows an acknowledgement, and would be tried for ever."""
        return c.look(r["id"])["status"] == "closed" or c.ack(r["id"])

    def waits(self, aid):
        """The tools that did not confirm the engineer's answer yet."""
        return [NAMES[r["source"]] for r in copies(self.s, aid) if r["todo"] == "ack"]

    # ---------------------------------------------------------------- page
    def call_user(self, aid, why, skip=()):
        """Opsgenie first, because it says when the phone has the page. The next tool only when that fails. A copy that was handed back comes last, and not when somebody has it there."""
        rs, last = sorted((r for r in self.refs(aid) if r["id"] not in skip), key=lambda r: bool(r["back"])), None
        turns = [(r, len(rs) == 1) for r in rs]
        for (
            r,
            must,
        ) in (
            turns
        ):  # grows: a tool that was only left alone for a moment is asked after all when the others could not page
            try:
                if len(rs) > 1 or r["back"]:
                    a = self.do(r["source"], lambda c: c.look(r["id"]), must)
                    if a["status"] == "closed" or r["back"] and a["acknowledged"]:
                        continue
                more = {"before": lambda: self.mark(r, direct=1)} if r["source"] == "pagerduty" else {}
                got = self.do(r["source"], lambda c: c.call_user(self.uid(r["source"]), r["id"], why, **more), must)
                if got:
                    self.mark(r, out=self.now(), hold=None, todo=None)
                    return True
            except Paused:
                turns.append((r, True))
                continue
            except OpsError as e:
                last = e
            if len(rs) > 1:
                self.s.event(aid, "step", f"no page through {NAMES[r['source']]}: {last or 'it did not confirm it'}")
        if last:
            raise last
        return False

    def ring(self, aid, why):
        """The last way out, when nothing can be written down: each copy rings again in its own tool. True when one did."""
        rang = False
        for r in self.refs(aid):
            try:
                rang = self.c[r["source"]].unack(r["id"], why) is not False or rang
            except OpsError as e:
                print(f"{NAMES[r['source']]} did not take it back: {e}", flush=True)
        return rang

    def late(self, aid):
        """How much later than an Opsgenie page this one rings."""
        rs = self.refs(aid)
        return (
            0 if any(r["source"] == "opsgenie" and r["out"] for r in rs) or not any(r["out"] for r in rs) else PD_LATE
        )

    def received(self, aid, since):
        """True: the phone has it. "sent": PagerDuty sent it, and cannot say more."""
        rs = [r for r in self.refs(aid) if r["out"]] or self.refs(aid)[:1]
        ok, bad = self.each(rs, lambda c, r: c.received(self.uid(r["source"]), r["id"], since))
        got = [x for _, x in ok]
        if got:
            return True if True in got else got[0]
        self.fail(bad)
        return False

    def push(self, aid):
        """Once more, where that is possible. PagerDuty repeats by the engineer's own rules: a new snooze would restart the escalation, and the backup would never be called."""
        rs = self.refs(aid)  # a page from before `refs` existed has no `out`
        ok, _ = self.each(
            [r for r in rs if r["source"] == "opsgenie" and (r["out"] or len(rs) == 1)],
            lambda c, r: c.push(self.uid(r["source"]), r["id"]),
        )
        return bool(ok)

    def spread(self, aid, why, since, confirmed):
        """A page that no phone confirmed, or whose tool is silent or closed it, also goes out through the other tool. Returns its name."""
        rs = self.refs(aid)
        out, rest = [r for r in rs if r["out"]], [r for r in rs if not r["out"] and not r["back"]]
        if not out or not rest:
            return None
        ok, _ = self.each(out, lambda c, r: c.look(r["id"]))
        shut = ok and all(
            a["status"] == "closed" for _, a in ok
        )  # a confirmed page of a tool that is silent now stands: the phone rings by itself
        if not shut and (confirmed or self.now() - since < SPREAD):
            return None
        return NAMES[rest[0]["source"]] if self.call_user(aid, why, {r["id"] for r in out}) else None

    # ---------------------------------------------------------------- hand back
    def unack(self, aid, why, only=None, loud=True):
        """Each copy in its own tool, and once: what is handed back already is not touched again. Raises until every tool confirmed.
        loud=False: only the copies that never paged."""
        rs = [
            r
            for r in self.refs(aid)
            if not r["back"]
            and not self.gone(r["source"])
            and r["todo"] != "ack"
            and (only is None or r["source"] in only)
            and (loud or not r["out"])
        ]
        plain = len(self.refs(aid)) == 1 and self.refs(aid)[0]["source"] == "opsgenie"
        # `join`: it may never have been acknowledged, and then it rings already
        ok, bad = self.each(
            rs,
            lambda c, r: (
                r["todo"] == "join" and not c.look(r["id"])["acknowledged"] or c.unack(r["id"], why) is not False
            ),
        )
        for r, _ in ok if plain and rs and rs[0]["todo"] else []:
            self.mark(r, todo=None)
        for r, _ in [] if plain else ok:
            self.mark(r, back=self.now(), todo=None, hold=None)
        for r, _ in [] if plain else bad:
            self.mark(r, todo="back", why=why[:900])
        self.fail(bad)
        return not bad

    # ---------------------------------------------------------------- the engineer's clicks
    def every(self, aid, f, **mark):
        rs = self.refs(aid)
        ok, bad = self.each(rs, f)
        for r, _ in ok if len(rs) > 1 or rs[0]["source"] != "opsgenie" else []:
            self.mark(r, **mark)
        if bad and ok:
            raise OpsError(
                f"{' and '.join(NAMES[r['source']] for r, _ in ok)} did it, {' and '.join(NAMES[r['source']] for r, _ in bad)} did not confirm it. Try again"
            )
        self.fail(bad)
        return not bad

    def close(self, aid):
        return self.every(aid, lambda c, r: c.close(r["id"]), closed=self.now(), todo=None, hold=None)

    def snooze(self, aid, until):
        return self.every(aid, lambda c, r: c.snooze(r["id"], until), hold=None)

    def note(self, aid, text):
        ok, bad = self.each(self.refs(aid), lambda c, r: c.note(r["id"], text))
        if not ok:
            self.fail(bad)
        return bool(ok)

    # ---------------------------------------------------------------- duty
    def enter(self, name, delay):
        def f(c):
            c.key(True)
            return c.enter_duty(self.uid(name), delay)

        return self.do(name, f)

    def leave(self, name):
        return self.do(name, lambda c: c.leave_duty(self.uid(name) if name == "opsgenie" else None))

    # ---------------------------------------------------------------- every few seconds
    def tend(self, minutes, leaving=()):
        """Tries again what a tool did not confirm, and keeps the PagerDuty holds as long as the work on the alert. minutes(alert): how long a hold lasts. leaving: tools whose duty ends now."""
        xs, end = (
            self.s.q(
                "SELECT f.id,f.alert,f.source,f.direct FROM refs f JOIN alerts a ON a.id=f.alert WHERE f.todo IS NOT NULL OR f.hold IS NOT NULL OR f.direct IS NOT NULL ORDER BY f.id"
            ),
            time.monotonic() + ROUND,
        )
        for x in sorted(
            xs, key=lambda x: (not x["direct"], x["id"] <= self.last)
        ):  # goes on where the round before stopped
            if time.monotonic() > end:
                return
            self.last = x["id"]
            if x["source"] not in self.c:
                continue
            if self.gone(x["source"]):
                self.give_up(x["source"])
                continue
            with turn(
                x["alert"], 1
            ) as mine:  # never next to a page, an answer or a hand-back, and always on what is true now
                r = mine and self.s.one(
                    "SELECT f.*,a.state,a.answered,a.priority,a.paged,a.held FROM refs f JOIN alerts a ON a.id=f.alert WHERE f.id=?",
                    x["id"],
                )
                if not r:
                    continue
                try:
                    acked = self.tend_one(r, minutes, x["source"] in leaving)
                    if (
                        acked and not r["out"] and self.overtaken(r, r["paged"])
                    ):  # a page did not wait for this any longer
                        self.undo({k: r[k] for k in ("id", "alert", "source", "tiny", "link")})
                except OpsError:
                    continue

    def tend_one(self, r, minutes, leaving):
        """One copy, with short calls: a page of this alert waits 20 seconds at most. True when it acknowledged the copy."""
        now, do = self.now(), lambda f: self.do(r["source"], f, short=True)
        ref = {k: r[k] for k in ("id", "alert", "source", "tiny", "link")}
        work = (
            r["state"] in ("queued", "investigating") or r["state"] == "done" and bool(r["held"]) and not r["paged"]
        )  # held: it may still page
        over = r["state"] in ("releasing", "released") and not r["answered"]
        if r["direct"] and not r["answered"] and (leaving or over or r["paged"] and now - r["paged"] >= GIVE_BACK):
            a = do(lambda c: c.look(r["id"]))
            if a["status"] == "closed" or r["out"] and a["acknowledged"]:
                if a["status"] != "closed":
                    self.s.update(r["alert"], answered=now)
                    self.s.event(r["alert"], "step", "the page was answered: the alert is acknowledged")
                self.mark(ref, direct=None)
                return False
            do(lambda c: c.give_back(r["id"], not r["out"]))
            self.mark(ref, direct=None)
            self.s.event(r["alert"], "step", f"no answer: {NAMES[r['source']]} calls the person on call and escalates")
        elif r["todo"] == "back" or r["todo"] == "join" and over:
            if do(
                lambda c: (
                    r["todo"] == "join"
                    and not c.look(r["id"])["acknowledged"]
                    or c.unack(r["id"], r["why"] or "On-call agent stopped.") is not False
                )
            ):
                self.mark(ref, todo=None, back=now, hold=None)
                self.s.event(r["alert"], "step", f"handed back to {NAMES[r['source']]}")
        elif r["todo"]:
            if do(lambda c: self.quiet(c, r)):
                self.mark(ref, todo=None, hold=None)
                if work and not r["answered"]:
                    self.hold(ref, minutes(r))
                self.s.event(r["alert"], "step", f"{NAMES[r['source']]} confirmed it: acknowledged")
                return True
        elif r["hold"] is not None and work and r["hold"] - now < RENEW:
            a = do(lambda c: c.look(r["id"]))
            if a["status"] != "closed" and (
                a["acknowledged"] or r["hold"] <= now
            ):  # a person who un-acknowledged it wants it to ring
                do(lambda c: c.ack(r["id"]))
                self.hold(ref, minutes(r))
                return True
            self.mark(ref, hold=None)
        elif r["hold"] is not None and r["state"] == "done" and not work:  # judged: silent until it is resolved
            a = do(lambda c: c.look(r["id"]))
            if a["status"] == "closed" or not a["acknowledged"] or do(lambda c: c.ack(r["id"])):
                self.mark(ref, hold=None)
                return True
        elif r["hold"] is not None and r["state"] in ("taken", "closed"):
            self.mark(ref, hold=None)
        return False

    def left(self):
        """What a tool did not confirm yet, for the switch: nothing may stop before it did."""
        return [
            f"{r['n']} alert{'s' * (r['n'] != 1)} in {NAMES[r['source']]}"
            for r in self.s.q(
                "SELECT f.source,COUNT(*) n FROM refs f JOIN alerts a ON a.id=f.alert WHERE f.todo IS NOT NULL OR f.direct IS NOT NULL AND a.answered IS NULL GROUP BY f.source"
            )
            if not self.gone(r["source"])
        ]

    def give_up(self, name):
        """Says once what stays there. The engineer switched it off, so it must not hold up the rest for ever."""
        n = self.s.x(
            "UPDATE refs SET todo=NULL,hold=NULL,direct=NULL WHERE source=? AND (todo IS NOT NULL OR direct IS NOT NULL)",
            name,
        )
        if name == "opsgenie" and os.path.exists(ops.BACKUP):
            os.replace(ops.BACKUP, ops.BACKUP + ".given-up")
            n = n or -1
        if n:
            self.s.event(
                "service",
                "service",
                f"{NAMES[name]} is switched off and does not answer: given up there"
                + (f" for {n} alerts. Look at them yourself" if n > 0 else "")
                + (". Your notification rules there are not restored" if name == "opsgenie" else ""),
            )

    def gone(self, name):
        """Switched off by the engineer, and it no longer answers: nothing can be handed back there."""
        since = (self.s.get("silent") or {}).get(name)
        return not self.on(name) and name in self.tried and since is not None and self.now() - since > GONE


def parallel(fs, head=5):
    """Each tool in a thread of its own, so that a slow one does not hold up the other's alerts. The first gets a short head start: its number leads when both have an alert."""
    if len(fs) < 2:
        return [f() for f in fs]
    with ThreadPoolExecutor(len(fs)) as ex:
        first = ex.submit(fs[0])
        wait([first], head)
        for x in [first, *map(ex.submit, fs[1:])]:
            x.result()
