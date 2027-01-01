"""Shared history: SQLite in WAL mode, safe for several agents at once."""

import contextlib, fcntl, json, os, sqlite3, time
from .kept import read_kept
from .policy import redact
from .system import ROOT

DATA = os.path.join(ROOT, "data")
REPORTS = os.path.join(DATA, "reports")
DB = os.environ.get("ONCALL_DB") or os.path.join(DATA, "oncall.db")


@contextlib.contextmanager
def lock(name, wait):
    """False when another run holds it for longer than `wait` seconds."""
    os.makedirs(DATA, mode=0o700, exist_ok=True)
    with open(os.path.join(DATA, name), "a") as f:
        end, got = time.monotonic() + wait, False
        while not got:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
            except OSError:
                if time.monotonic() >= end:
                    break
                time.sleep(0.2)
        yield got


DEFAULTS = {
    "poll_seconds": 20,
    "vpn_auto_login": False,
    "sso_session": "",
    "sso_auto_login": True,
    "sso_when_off": True,
    "delay_minutes": 3,
    "max_parallel": 4,
    "port": 8787,
    "budget_usd": 3,
    "group_pages": True,
    "look_again": True,
    "ask_repeats": True,
    "learn_from_close": True,
    "loose_ends": True,
    "deadline_minutes": {"P1": 5, "P2": 15, "P3": 20},
    "hard_limit_minutes": 30,
    "model": {"P1": "opus", "P2": "opus", "P3": "sonnet"},
    "effort": {"P1": "auto", "P2": "auto", "P3": "auto"},  # auto: the model's own level
    "team": "SRE Team",
    "schedule": "SRE Schedule",
    "opsgenie_keychain": "opsgenie",
    "opsgenie_region": "eu",
    "opsgenie_on": True,
    "pagerduty_on": False,
    "pagerduty_schedule": "",
    "pagerduty_keychain": "pagerduty",
    "pagerduty_region": "eu",  # an empty schedule: the same name as in Opsgenie
    "web_settings": False,
    "jira_project": "OPS",
    "investigator": "headless",  # headless | p3 | herdr: which alerts are investigated in a Herdr tab
    "guidance": {},  # notes: files or folders, skills: folders, inline: skill names, skip: file names
    "slack_post": "off",
    "slack": {},  # off | dm_only | on; slack: {"team": "T...", "user": "U...", "channels": ["C...", "C..."]}
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts(
  id TEXT PRIMARY KEY, tiny TEXT, priority TEXT, customer TEXT, title TEXT, shape TEXT, resource TEXT,
  created REAL, seen REAL, acked REAL, state TEXT, lead TEXT, pid INTEGER, attempts INTEGER DEFAULT 0,
  started REAL, finished REAL, verdict TEXT, severity TEXT, confidence TEXT, summary TEXT, cause TEXT, impact TEXT,
  recommendation TEXT, evidence TEXT, paged REAL, page_reason TEXT, answered REAL, released REAL,
  feedback TEXT, feedback_note TEXT, cost REAL, payload TEXT);
CREATE INDEX IF NOT EXISTS a_state ON alerts(state);
CREATE INDEX IF NOT EXISTS a_cust ON alerts(customer, created);
CREATE TABLE IF NOT EXISTS events(n INTEGER PRIMARY KEY AUTOINCREMENT, alert TEXT, ts REAL, kind TEXT, text TEXT);
CREATE INDEX IF NOT EXISTS e_alert ON events(alert, n);
CREATE TABLE IF NOT EXISTS outbox(n INTEGER PRIMARY KEY AUTOINCREMENT, alert TEXT, ts REAL, kind TEXT, text TEXT, status TEXT DEFAULT 'waiting');
CREATE TABLE IF NOT EXISTS repeats(k TEXT PRIMARY KEY, answer TEXT, at REAL, until REAL, priority TEXT);
CREATE TABLE IF NOT EXISTS refs(id TEXT PRIMARY KEY, alert TEXT, source TEXT, tiny TEXT, link TEXT, created REAL, key TEXT,
  todo TEXT, why TEXT, out REAL, back REAL, hold REAL, direct INTEGER, closed REAL);
CREATE INDEX IF NOT EXISTS r_alert ON refs(alert);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
"""

# refs: the copies of an alert, one for each tool that holds it, see sources.py. todo: what that tool did not confirm
# yet (join: the agent's own acknowledgement, ack: the engineer's answer, back: the hand-back). out: when it paged.
# back: when it was handed back. hold: when the agent's acknowledgement ends by itself. direct: given to the engineer,
# so it does not escalate.
OUTBOX_NEW = (
    "finding TEXT",
    "attempts INTEGER DEFAULT 0",
    "next_try REAL",
    "detail TEXT",
    "dest TEXT",
    "links TEXT",
    "posted REAL",
    "cost REAL",
    "changes INTEGER DEFAULT 0",
    "hours REAL",
    "handover REAL",
)
ALERTS_NEW = (
    "settled REAL",  # when a page was over: closed in Opsgenie, or the engineer said so
    "follow REAL",  # since when a follow-up question is worked on; the alert itself stays finished
    "run TEXT",  # the investigation that may submit a verdict; an older one is refused
    "tab TEXT",  # its terminal in Herdr: address, run and pid
    "page_failed REAL",
)  # the page did not go through; the alert went back to Opsgenie
ALERTS_NEW += (
    "muted REAL",  # until when, for an alert that your mute kept from an investigation
    "held REAL",  # since when it has no page of its own, see grouping.py
    "held_by TEXT",  # the alert whose page it joined
    "handover REAL",
)  # the end of the shift that left it open, see handover.py
# What an older database needs once, when it gets the column: old pages are over, and an old command may change
# something.
BACKFILL = {
    "settled REAL": "UPDATE alerts SET settled=COALESCE(answered,paged) WHERE paged<strftime('%s','now')-86400",
    "changes INTEGER DEFAULT 0": "UPDATE outbox SET changes=1 WHERE kind='command'",
}


def filled(c):
    """A group with a value for each priority is filled up with the defaults, so that a file that names one priority does not take the others away."""
    for k in ("deadline_minutes", "model", "effort"):
        mine, fit = c.get(k) if isinstance(c.get(k), dict) else {}, (int, float) if k == "deadline_minutes" else str
        c[k] = {**DEFAULTS[k], **{p: v for p, v in mine.items() if isinstance(v, fit) and not isinstance(v, bool)}}
    return c


def config():
    p = os.environ.get("ONCALL_CONFIG") or os.path.join(ROOT, "config.json")
    return filled({**DEFAULTS, **(read_kept(p) if os.path.exists(p) else {})})


def port():
    """Where the service listens. A new port in the settings is used only after a restart, so config.json can be ahead of it."""
    try:
        with open(os.path.join(DATA, "port")) as f:
            return int(f.read())
    except (OSError, ValueError):
        return config()["port"]


class Store:
    def __init__(self, path=None):
        path = path or DB
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        self.path = path
        with self.con() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            for table, col in [("outbox", x) for x in OUTBOX_NEW] + [
                ("alerts", x) for x in ALERTS_NEW
            ]:  # added later: an existing database gets them here
                try:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
                    if col in BACKFILL:
                        c.execute(BACKFILL[col])
                except sqlite3.OperationalError as e:
                    if "duplicate column" not in str(e):
                        raise

    def con(self):
        c = sqlite3.connect(self.path, timeout=20, isolation_level=None)
        c.row_factory = sqlite3.Row
        return _Closing(c)

    def q(self, sql, *a):
        with self.con() as c:
            return [dict(r) for r in c.execute(sql, a).fetchall()]

    def one(self, sql, *a):
        r = self.q(sql, *a)
        return r[0] if r else None

    def x(self, sql, *a):
        with self.con() as c:
            return c.execute(sql, a).rowcount

    def event(self, alert, kind, text):
        """The log of an alert. It never stops what it tells about: a full disk must not keep a page from going out."""
        try:
            self.x(
                "INSERT INTO events(alert,ts,kind,text) VALUES(?,?,?,?)",
                alert,
                time.time(),
                kind,
                redact(str(text))[:6000],
            )
        except sqlite3.OperationalError as e:
            print(f"not logged ({e}): {redact(str(text))[:300]}", flush=True)

    def update(self, alert, **kw):
        self.x(f"UPDATE alerts SET {','.join(k + '=?' for k in kw)} WHERE id=?", *kw.values(), alert)

    def get(self, k, default=None):
        r = self.one("SELECT v FROM kv WHERE k=?", k)
        return json.loads(r["v"]) if r else default

    def set(self, k, v):
        self.x("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, json.dumps(v))


class _Closing:
    def __init__(self, c):
        self.c = c

    def __enter__(self):
        return self.c

    def __exit__(self, *a):
        self.c.close()
