"""Adds an accepted finding to the team knowledge. It runs only when the engineer presses "Add to knowledge".

One dated line goes into a concept that already exists, and one line into the bundle's log. The team's own sync script then validates the bundle,
scans for secrets and pushes. If any step fails, the clone goes back to how it was and nothing is shared."""

import os, re, subprocess, threading, time
from .customers import CUSTOMERS
from .guidance import KB, LOCK, pull
from .policy import redact
from .system import PATH

HEAD = "## Added from alerts"
KEYS = ("HOME", "USER", "LANG", "TMPDIR", "SSH_AUTH_SOCK")


class Problem(Exception):
    pass


def run(argv, cwd, timeout=150):
    env = {
        **{k: os.environ[k] for k in KEYS if k in os.environ},
        "PATH": PATH,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=10",
    }
    try:
        p = subprocess.run(
            argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL
        )
    except subprocess.TimeoutExpired:
        raise Problem("the sync took too long")
    except OSError as e:
        raise Problem(f"{argv[0]} cannot run here ({type(e).__name__})")
    return p.returncode, p.stdout, p.stderr


def split(text):
    m = re.match(r"\s*`?([A-Za-z0-9_][\w./-]*?)(?:\.md)?`?\s*:\s+(\S.*)", text, re.S)
    if not m or ".." in m[1]:
        raise Problem("the draft does not name the page it belongs to")
    return m[1], redact(re.sub(r"\s+", " ", m[2]).strip())


def edit(bundle, text, now):
    """Changes the two files. Returns the concept, or None when the line is already there."""
    concept, line = split(text)
    root = os.path.realpath(bundle)
    p, log = os.path.realpath(os.path.join(root, concept + ".md")), os.path.join(root, "log.md")
    if not p.startswith(root + os.sep) or not os.path.isfile(p):
        raise Problem(f"there is no page \"{concept}\" yet. Ask Claude Code to write it")
    with open(p) as f:
        t = f.read()
    if line in t:
        return None
    day, item = time.strftime("%Y-%m-%d", time.gmtime(now)), f"* {time.strftime('%Y-%m-%d', time.gmtime(now))}: {line}"
    t = (
        re.sub(rf"^{HEAD}\n+", lambda m: f"{HEAD}\n\n{item}\n", t, count=1, flags=re.M)
        if re.search(rf"^{HEAD}$", t, re.M)
        else t.rstrip("\n") + f"\n\n{HEAD}\n\n{item}\n"
    )
    with open(p, "w") as f:
        f.write(t)
    old = ""
    if os.path.exists(log):
        with open(log) as f:
            old = f.read()
    entry = f"* **Update** [{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))}]: Updated concept `{concept}.md` ({line[:110].rstrip()}{'...' if len(line) > 110 else ''})."
    m = re.search(r"^## .*$", old, re.M)
    if m and m[0] == f"## {day}":
        new = old[: m.end()] + "\n" + entry + old[m.end() :]
    else:
        at = m.start() if m else len(old)
        new = old[:at] + f"## {day}\n{entry}\n\n" + old[at:]
    with open(log, "w") as f:
        f.write(new)
    return concept


def add(name, text, tiny, now=None, apply=True, kb=KB, run=run):
    """Returns the page it was added to. apply=False goes through every check and shares nothing."""
    rel = os.path.join("customers", name)
    with LOCK:
        if run(["git", "status", "--porcelain", "--", rel], kb)[1].strip():
            raise Problem("the knowledge copy has unfinished changes")
        pull(kb)
        concept = None
        try:
            concept = edit(os.path.join(kb, rel), text, now or time.time())
            if concept is None:
                return split(text)[0]
            code, out, err = run(
                [
                    "/bin/bash",
                    os.path.join(kb, "scripts", "customer-knowledge-sync.sh"),
                    "--repo",
                    kb,
                    "--customer",
                    name,
                    "--no-log-file",
                    "--message",
                    f"finding from alert #{tiny} in {concept}",
                ]
                + (["--apply"] if apply else []),
                kb,
            )
            if code:
                bad = [x.split("] ", 2)[-1] for x in (out + err).splitlines() if "[ERROR]" in x]
                raise Problem(redact("; ".join(bad[:3]) or "the sync script failed")[:300])
            if apply:
                run(["git", "fetch", "-q", "origin", "main"], kb)
                if split(text)[1] not in run(["git", "show", f"origin/main:{rel}/{concept}.md"], kb)[1]:
                    raise Problem("the push was not confirmed. Look at the team repo before you try again")
            return concept
        finally:  # after a push the clone is already at the new state, so this changes nothing then
            run(["git", "checkout", "-q", "--", rel], kb)


def accept(s, n, start=lambda f: threading.Thread(target=f, daemon=True).start(), add=add):
    o = s.one("SELECT o.*,a.tiny,a.customer FROM outbox o LEFT JOIN alerts a ON a.id=o.alert WHERE o.n=?", n)
    if not o or o["kind"] != "knowledge":
        return {"error": "this is not a knowledge draft"}
    if o["status"] not in ("waiting", "failed"):
        return {"error": f"this draft is {o['status']}"}
    c = CUSTOMERS.get(o["customer"])
    if not c or not c.get("bundle"):
        return {"error": "this customer has no knowledge bundle"}
    s.x("UPDATE outbox SET status='saving',detail='' WHERE n=?", n)

    def work():
        try:
            st, why = "saved", add(c["bundle"], o["text"], o["tiny"])
        except Exception as e:
            st, why = "failed", str(e) if isinstance(e, Problem) else type(e).__name__
        s.x("UPDATE outbox SET status=?,detail=? WHERE n=?", st, why, n)
        s.event(
            o["alert"],
            "step",
            f"added to the team knowledge: {why}" if st == "saved" else f"not added to the team knowledge: {why}",
        )

    start(work)
    return {"ok": True}


def resume(s):
    """After a restart. A second try is safe: a line that is already in the page is not added twice."""
    s.x(
        "UPDATE outbox SET status='failed',detail='interrupted. Look in Jira before you try again: the ticket may exist' WHERE status='saving' AND kind='jira'"
    )
    s.x("UPDATE outbox SET status='failed',detail='interrupted, try again' WHERE status='saving'")
