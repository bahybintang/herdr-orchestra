"""Herdr: its terminals, spaces and tabs."""

import contextlib, fcntl, json, subprocess
import store


def snapshot():
    """Every terminal, in full: the first line of the event stream."""
    p = subprocess.Popen(
        ["hc", "events", "--json"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        text=True,
    )
    try:
        line = p.stdout.readline()
        return {t["address"]: t for t in json.loads(line)["terminals"] if t["state"] == "live"} if line else None
    except (ValueError, KeyError):
        return None
    finally:
        p.kill()
        p.wait()


def status_of(term):
    st = (term or {}).get("status")
    return st.get("state") if isinstance(st, dict) else st


def app(command, **args):
    r = store.sh("herdr-app", "do", command, json.dumps(args))
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        d = {}
    if r.returncode or (isinstance(d, dict) and d.get("error")):
        raise RuntimeError(
            (d.get("error") if isinstance(d, dict) else None)
            or r.stderr.strip()
            or r.stdout.strip()
            or f"{command} failed"
        )
    return d


def app_spaces(timeout=90):
    r = store.sh("herdr-app", "ls", timeout=timeout)
    try:
        return json.loads(r.stdout)["spaces"]
    except (ValueError, KeyError):
        return None


def recording():
    """True while a recorder runs: it holds this lock."""
    try:
        with open(f"{store.ROOT}/.recorder", "a") as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def open_tab(customer, tab, folder, argv, first=None):
    """A tab in the customer's space (made if missing), without taking the screen. Returns the terminal."""
    spaces = app_spaces()
    if spaces is None:
        raise RuntimeError("Herdr's window is not open; open it and try again")
    space = next((x for x in spaces if not x.get("machine") and x["name"].lower() == customer.lower()), None)
    args = dict(folder=folder, argv=argv, focus=False)
    if first:
        args["task"] = first
    d = (
        app("tab.new", space=space["id"], name=tab, **args)
        if space
        else app("space.new", name=customer, tab=tab, machine="", **args)
    )
    if not d.get("terminal"):
        raise RuntimeError(f"Herdr gave no terminal: {d}")
    return d["terminal"]


def close_terminal(term):
    for sp in app_spaces() or []:
        for tab in sp["tabs"]:
            if [x["terminal"] for x in tab["terminals"]] == [term]:
                with contextlib.suppress(RuntimeError):
                    app("tab.close", id=tab["id"], confirmed=True)
                    return
    store.sh("hc", "kill", term)
