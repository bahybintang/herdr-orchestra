"""Feedback, and the extra rows of the On-call page: joined alerts, repeated bugs, mutes, and pages without your opinion."""

import sys
from . import grouping, repeats
from .store import config

CLOSED = "closed as proposed"  # the note of a feedback that was not given in words
ASK = 3 * 86400  # how long the question after a page stays


def agreed(s, aid):
    """The engineer closed the alert because the agent proposed it. An opinion given in words is never changed."""
    if config().get("learn_from_close") is not False and s.x(
        "UPDATE alerts SET feedback='right',feedback_note=? WHERE id=? AND feedback IS NULL", CLOSED, aid
    ):
        s.event(aid, "step", "counted as your feedback: right, because you closed it as proposed")


def state(s, cfg, now, pushed):
    try:
        ask = cfg.get("ask_repeats") is not False
        cols = "id,tiny,priority,customer,title,created,state,verdict,summary,paged,answered,settled,page_reason"
        return {
            "grouped": grouping.joined(s, pushed, now),
            "repeats": repeats.questions(s, now) if ask else [],
            "mutes": repeats.mutes(s, now) if ask else [],
            # A page is over when the alert closed or the engineer said so. Closing it as proposed says nothing about
            # the page itself.
            "opinions": s.q(
                f"SELECT {cols} FROM alerts WHERE paged>? AND settled IS NOT NULL AND state='done' AND (feedback IS NULL OR feedback_note=?) ORDER BY paged DESC",
                now - ASK,
                CLOSED,
            ),
        }
    except Exception as e:  # the page must show the alerts, whatever happens in here
        print(f"extra rows: {type(e).__name__}", file=sys.stderr)
        return {"grouped": [], "repeats": [], "mutes": [], "opinions": []}
