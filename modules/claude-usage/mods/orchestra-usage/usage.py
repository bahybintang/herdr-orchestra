#!/usr/bin/python3
"""Claude's limits, and what the work of Claude Code on this Mac costs at list prices.

  usage.py read      ask Claude Code for the limits (its own /usage: no model is called, nothing is paid)
  usage.py days      work out the cost of the last 30 days, by model
  usage.py show      print what was read last
  usage.py cost      (for crew) the cost of the chats on standard input, see docs/modules.md

Costs come from the transcripts in ~/.claude/projects. Of them it keeps ids, days, models and costs, no text. Needs only the Python of macOS."""

import argparse, contextlib, datetime as dt, fcntl, glob, json, os, re, sqlite3, sys, time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from outside import HOME, Store, clean, die, load, save, sh
import prices

store = Store("claude-usage")
DAYS = 30
CHATS = f"{os.environ.get('CLAUDE_CONFIG_DIR') or HOME + '/.claude'}/projects"


# ---- the limits
def limits():
    r = sh(
        "claude",
        "-p",
        "/usage",
        "--output-format",
        "json",
        "--no-session-persistence",
        "--strict-mcp-config",
        timeout=60,
    )
    if r.returncode == 127:
        raise RuntimeError("Claude Code is not installed: see claude.com/claude-code")
    try:
        said = json.loads(r.stdout)["result"]
    except (ValueError, KeyError, TypeError):
        raise RuntimeError(clean((r.stderr or r.stdout).strip())[:160] or "Claude Code gave no answer")
    rows = re.findall(r"^Current (session|week)(?: \(([^)]*)\))?: (\d+)% used(?:.*?resets ([^(\n]+))?", said, re.M)
    if not rows:
        raise RuntimeError("Claude Code did not report its limits. They exist only with a Claude subscription")
    return {
        "limits": [
            {
                "name": "5h" if k == "session" else "Week" if not m or m == "all models" else m,
                "used": int(n),
                "resets": at.strip(),
            }
            for k, m, n, at in rows
        ]
    }


def cmd_read(a):
    os.chdir(store.dir)  # claude -p looks at the folder it starts in
    if why := store.read(limits, lambda d: {"at": d.get("at"), "limits": d.get("limits") or []}, a.fresh):
        die(why)


# ---- the costs: one line in costs.db for each answer, so that a transcript is read only from where the last read ended
@contextlib.contextmanager
def costs():
    with open(store.path(".costs.lock"), "w") as l:
        fcntl.flock(l, fcntl.LOCK_EX)
        path = store.path("costs.db")
        for again in (True, False):
            db = None
            try:
                db = sqlite3.connect(path)
                if db.execute("PRAGMA user_version").fetchone()[0] != prices.VERSION:
                    db.executescript(
                        f"DROP TABLE IF EXISTS files; DROP TABLE IF EXISTS calls; PRAGMA user_version={prices.VERSION}; CREATE TABLE files(path TEXT PRIMARY KEY, at INT, seen INT); CREATE TABLE calls(path TEXT, id TEXT, day TEXT, model TEXT, usd REAL, PRIMARY KEY(path, id)) WITHOUT ROWID;"
                    )
                break
            except sqlite3.DatabaseError:  # damaged: everything in it can be worked out again
                if db:
                    db.close()
                if not again:
                    raise
                os.remove(path)
        os.chmod(path, 0o600)
        try:
            yield db
            db.commit()
        finally:
            db.close()


def take(db, path):
    """Reads what was added to one transcript."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return
    at = (db.execute("SELECT at FROM files WHERE path=?", (path,)).fetchone() or [0])[0]
    if size < at:
        at = 0
        db.execute("DELETE FROM calls WHERE path=?", (path,))
    if size > at:
        with open(path, "rb") as h:
            h.seek(at)
            for raw in h:
                if not raw.endswith(b"\n"):
                    break  # still being written
                at += len(raw)
                if b'"usage"' not in raw or b'"assistant"' not in raw:
                    continue
                try:
                    d = json.loads(raw)
                    m = d.get("message") or {}
                    name = prices.model_name(m.get("model"))
                    usd = prices.cost(name, m["usage"]) if name and d.get("type") == "assistant" else None
                    if usd is None:
                        continue
                    day = (
                        dt.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00"))
                        .astimezone()
                        .strftime("%Y-%m-%d")
                    )
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                db.execute(
                    "INSERT OR REPLACE INTO calls VALUES(?,?,?,?,?)",
                    (path, d.get("requestId") or d.get("uuid") or str(at), day, name, usd),
                )  # one answer spans several lines, the last one counts
    db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (path, at, int(time.time())))


def forget(db):
    """Transcripts that nobody asked about for 40 days."""
    old = (int(time.time()) - 40 * 86400,)
    db.execute("DELETE FROM calls WHERE path IN (SELECT path FROM files WHERE seen<?)", old)
    db.execute("DELETE FROM files WHERE seen<?", old)


def cmd_cost(_a):
    """Gets {"items": [{"id", "sessions": [...], and what the window shows: "group", "name", "sub", "icon", "space"}], "more": dollars of today that are in no chat}.
    Prints {"items": {id: dollars}, "today": dollars}."""
    try:
        d = json.load(sys.stdin)
        items = [x for x in d["items"] if re.fullmatch(r"[\w.-]{1,60}", str(x["id"]))]
        more = float(d.get("more") or 0)
    except (ValueError, KeyError, TypeError):
        die("Not a list of chats.")
    today = time.strftime("%Y-%m-%d")
    out = {}
    day = more
    with costs() as db:
        for x in items:
            for sid in dict.fromkeys(x.get("sessions") or []):
                if not re.fullmatch(r"[\w-]{6,80}", str(sid)):
                    continue
                for path in glob.glob(f"{glob.escape(CHATS)}/*/{sid}.jsonl") + glob.glob(
                    f"{glob.escape(CHATS)}/*/{sid}/subagents/**/*.jsonl", recursive=True
                ):
                    take(db, path)
                    total, now = db.execute(
                        "SELECT COALESCE(SUM(usd),0), COALESCE(SUM(CASE day WHEN ? THEN usd END),0) FROM calls WHERE path=?",
                        (today, path),
                    ).fetchone()
                    out[x["id"]] = out.get(x["id"], 0) + total
                    day += now
        forget(db)
    out = {k: round(v, 2) for k, v in out.items()}
    day = round(day, 2)
    save(
        store.path("items.json"),
        {
            "at": int(time.time()),
            "today": day,
            "items": [
                {k: str(x[k])[:200] for k in ("id", "group", "name", "sub", "icon", "space") if x.get(k)}
                | {"usd": out[x["id"]]}
                for x in items
                if x.get("group") and x["id"] in out
            ],
        },
    )
    print(json.dumps({"items": out, "today": day}))


def days():
    since = time.time() - DAYS * 86400
    day = lambda n: (dt.date.today() - dt.timedelta(days=n)).isoformat()
    with costs() as db:
        for path in glob.glob(f"{glob.escape(CHATS)}/**/*.jsonl", recursive=True):
            with contextlib.suppress(OSError):
                if os.path.getmtime(path) >= since:
                    take(db, path)
        forget(db)
        # A chat that goes on in a new file copies its past into it: each answer counts once.
        one = "(SELECT id, MAX(day) AS day, model, MAX(usd) AS usd FROM calls WHERE day>=? GROUP BY id)"
        by = lambda n: db.execute(f"SELECT COALESCE(SUM(usd),0) FROM {one}", (day(n),)).fetchone()[0]
        models = db.execute(
            f"SELECT model, SUM(usd) FROM {one} GROUP BY model ORDER BY 2 DESC", (day(DAYS - 1),)
        ).fetchall()
        return {
            "at": int(time.time()),
            "today": round(by(0), 2),
            "week": round(by(6), 2),
            "month": round(by(DAYS - 1), 2),
            "models": [[m, round(v, 2)] for m, v in models],
        }


def cmd_days(_a):
    d = days()
    save(store.path("days.json"), d)
    print(json.dumps(d))


def cmd_show(_a):
    d = store.data()
    c = load(store.path("days.json"), None)
    for u in d.get("limits") or []:
        print(f"Claude {u['name']} limit: {u['used']}% used, resets {u['resets']}")
    if d.get("error"):
        print(f"The last read failed: {d['error']}")
    if c:
        print(
            f"Estimated at list prices, not a bill. Today: ${c['today']}. Last 7 days: ${c['week']}. Last {DAYS} days: ${c['month']}."
        )
    if not d and not c:
        print("Nothing was read yet.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("read", cmd_read), ("days", cmd_days), ("show", cmd_show), ("cost", cmd_cost)):
        x = sub.add_parser(name)
        x.set_defaults(fn=fn)
        if name == "read":
            x.add_argument("--fresh", action="store_true")
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
