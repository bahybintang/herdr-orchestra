"""Who has an alert: the engineer's answer, the page and the hand-back, one at a time for each alert.

An answer can come at any moment, also while the service hands everything back or while nothing of it runs. Without turn() a hand-back that had begun
could take the acknowledgement away again. An answer counts only when the tool confirmed it."""

import time, zlib
from .store import lock

NOT_ACKED = (
    "Opsgenie did not confirm it, so it still notifies you. Try again, or acknowledge the alert in the Opsgenie app."
)


def turn(aid, wait=60):
    """Over all threads and processes. False when another one needs longer than `wait`."""
    return lock(f"alert-{zlib.crc32(str(aid).encode()) % 16}.lock", wait)


def take(s, o, aid):
    """I have it: stops the calls and the escalation."""
    from .sources import who

    with turn(aid) as mine:
        if not mine or not o.ack(aid):
            return {"error": NOT_ACKED.replace("Opsgenie", who())}
        s.update(aid, answered=time.time())
        s.event(aid, "step", "you took this alert")
        rest = o.waits(aid) if hasattr(o, "waits") else []
    return (
        {"ok": True, "warn": f"{' and '.join(rest)} did not confirm it yet and may still ring. It is tried again."}
        if rest
        else {"ok": True}
    )


def went_out(s, r):
    """The page took the agent's own acknowledgement away, and Opsgenie confirmed that. So one that is there now is a person's."""
    return bool(
        r["paged"]
        and s.one("SELECT 1 x FROM events WHERE alert=? AND kind='page' AND text LIKE 'PAGED YOU:%'", r["id"])
    )
