"""Phones that open the exposed dashboard without a password. Tailscale says which device a connection comes from; the engineer approves the device on the laptop."""

import json, subprocess, threading, time
from .system import PATH, find

FRESH = 30  # seconds that an answer of Tailscale is used again
SEEN, LOCK = {}, threading.Lock()


def ask(*argv):
    """Tailscale's answer, or None. No answer always means: ask for the password."""
    try:
        r = subprocess.run(
            [find("tailscale") or "tailscale", *argv],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
            env={"PATH": PATH},
        )
        d = json.loads(r.stdout) if r.returncode == 0 else None
        return d if isinstance(d, dict) else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def mine():
    """The phones and tablets that this laptop's own Tailscale user has signed in, and the router of a home network, which speaks for everybody in that network. No other servers: they serve other people too."""
    d = ask("status", "--json") or {}
    me = (d.get("Self") or {}).get("UserID")
    return [
        {
            "id": p["ID"],
            "user": me,
            "name": f"Home network (through {p.get('HostName')})"
            if p.get("PrimaryRoutes")
            else p.get("HostName") or "phone",
        }
        for p in (d.get("Peer") or {}).values()
        if me
        and p.get("ID")
        and p.get("UserID") == me
        and (p.get("OS") in ("android", "iOS") or p.get("PrimaryRoutes"))
        and not p.get("Tags")
        and not p.get("ShareeNode")
    ]


def listed(s):
    """What the laptop shows: every phone, and the approved ones even when Tailscale no longer lists them."""
    ok, now = s.get("phones") or [], mine()
    return [
        {"id": p["id"], "name": p["name"], "on": any(o["id"] == p["id"] for o in ok)}
        for p in now + [o for o in ok if o["id"] not in {p["id"] for p in now}]
    ]


def approve(s, i, on):
    ok = [p for p in s.get("phones") or [] if p["id"] != i]
    if on:
        new = next((p for p in mine() if p["id"] == i), None)
        if not new:
            return {"error": "Tailscale does not list this phone under your own user."}
        ok.append(new)
    s.set("phones", ok)
    return {"ok": True}


def known(s, ip):
    """Is this connection from an approved phone that still belongs to the same user?"""
    ok = s.get("phones") or []
    if not ok:
        return False
    with LOCK:
        t, who = SEEN.get(ip, (0, None))
        if not 0 <= time.monotonic() - t < FRESH or not t:
            n = (ask("whois", "--json", ip) or {}).get("Node") or {}
            who = None if n.get("Tags") else (n.get("StableID"), n.get("User"))
            if len(SEEN) > 200:
                SEEN.clear()
            SEEN[ip] = (time.monotonic(), who)
    return bool(who and who[0] and who[1]) and any((p["id"], p["user"]) == who for p in ok)
