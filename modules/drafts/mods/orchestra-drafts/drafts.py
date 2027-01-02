#!/usr/bin/python3 -I
"""Drafts that a task left in Slack or Gmail: sent, changed or gone? It only reads, through `slackcli` and `gws`.
drafts.py check   crew gives its open points on standard input and gets back what it found (docs/modules.md, Check)
drafts.py proof   crew gives ids of drafts and gets back whether they are still there, unsent (docs/modules.md, Proof)"""

import base64, difflib, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from outside import ask_json, clean, die, slack_account

SLACK_DRAFT, MAIL_DRAFT = r"\bDr0[A-Z0-9]{7,}\b", r"(?<![\w-])r-?\d{15,}\b"


def mail_text(p):
    """The plain text of a Gmail message."""
    if p.get("mimeType") == "text/plain" and (p.get("body") or {}).get("data"):
        return base64.urlsafe_b64decode(p["body"]["data"] + "===").decode(errors="ignore")
    return next(filter(None, map(mail_text, p.get("parts") or [])), "")


def alike(a, b):
    """The same text, allowing for small edits before sending."""
    x, y = (re.findall(r"\w+", clean(t).lower())[:900] for t in (a, b))
    return len(x) > 2 and difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.9


gmail = lambda *a, **k: ask_json("gws", "gmail", "users", *a, "--params", json.dumps({"userId": "me", **k}))


def slack_drafts(ws):
    more = ["--workspace", ws] if ws else []
    d = ask_json("slackcli", "messages", "list-drafts", "--limit", "200", *more, "--json")
    return {x["draft_id"]: x for x in d["drafts"]}


def mail_drafts():
    return {x["id"]: x for x in gmail("drafts", "list", maxResults=200).get("drafts") or []}


def check(d):
    """Ties open points to the user's drafts and says when one was sent. Never guesses: a draft that is gone without a matching sent message stays on the list."""
    want = [l for l in d.get("points") or [] if l.get("unsent")]
    now = int(time.time())
    bad = []
    new = {}
    if not want:
        return {}
    c, me = slack_account()
    ws = c.get("workspace")
    have = {}
    try:
        have["slack"] = slack_drafts(ws)
    except Exception as e:
        bad.append(f"Slack: {e}")
    try:
        have["mail"] = mail_drafts()
    except Exception as e:
        bad.append(f"Gmail: {e}")
    for l in want:
        x = dict(l.get("draft") or {})
        try:
            if not x:
                ids = lambda t: (
                    [("slack", i) for i in re.findall(SLACK_DRAFT, t)]
                    + [("mail", i) for i in re.findall(MAIL_DRAFT, t)]
                )
                said = ids(l["text"]) or ids(l.get("said") or "")
                if re.search(r"(?i)\bslack\b|#[a-z]", l["text"]):
                    said = [y for y in said if y[0] == "slack"]
                elif re.search(r"(?i)\be?-?mail(?:box)?\b", l["text"]):
                    said = [y for y in said if y[0] == "mail"]
                live = [y for y in dict.fromkeys(said) if y[1] in have.get(y[0], {})]
                if len(live) != 1:
                    continue
                kind, i = live[0]
                h = have[kind][i]
                if kind == "slack":
                    x = {
                        "kind": kind,
                        "id": i,
                        "at": now,
                        "channel": h["channel_id"],
                        "thread": h.get("thread_ts"),
                        "text": clean(h.get("text"))[:6000],
                    }
                else:
                    m = gmail("drafts", "get", id=i, format="full")["message"]
                    x = {
                        "kind": kind,
                        "id": i,
                        "at": now,
                        "thread": m["threadId"],
                        "text": clean(mail_text(m.get("payload") or {}))[:6000],
                    }
                th = x["thread"]
                base = f"https://{c['host']}/archives/{x.get('channel')}" if c.get("host") else ""
                new[l["id"]] = {
                    "draft": x,
                    "link": base and base + (f"/p{th.replace('.', '')}?thread_ts={th}&cid={x['channel']}" if th else "")
                    if kind == "slack"
                    else f"https://mail.google.com/mail/u/0/#all/{th}",
                }
                continue
            if x["kind"] not in have:
                continue
            if x["id"] in have[x["kind"]]:
                if x.pop("gone", None):
                    new[l["id"]] = {"draft": x}
                continue
            if now - x.get("gone", now) > 86400:
                continue  # looked for a day
            if x["kind"] == "slack":
                where = ["--thread-ts", x["thread"]] if x["thread"] else []
                sent = [
                    (float(m["ts"]), m.get("text") or "")
                    for m in ask_json(
                        "slackcli",
                        "conversations",
                        "read",
                        x["channel"],
                        *where,
                        "--oldest",
                        str(x["at"]),
                        "--limit",
                        "200",
                        *(["--workspace", ws] if ws else []),
                        "--json",
                    )["messages"]
                    if me and m.get("user") == me
                ]
            else:
                sent = [
                    (int(m["internalDate"]) / 1000, mail_text(m.get("payload") or {}))
                    for m in gmail("threads", "get", id=x["thread"], format="full").get("messages", [])
                    if "SENT" in m.get("labelIds", [])
                ]
            hit = next((ts for ts, text in sent if ts >= x["at"] and alike(x["text"], text)), None)
            x.setdefault("gone", now)
            new[l["id"]] = {"draft": x, **({"sent": hit} if hit else {})}
        except Exception as e:
            bad.append(f"{l['id']}: {e}")
    return {"points": new, "error": clean("; ".join(bad))[:200]}


def proof(d):
    """Is the draft that a worker names there, unsent? One that is gone was sent or deleted: this does not say which."""
    out = {}
    have = {}
    for x in d.get("proof") or []:
        kind = (
            "slack" if re.fullmatch(SLACK_DRAFT, x["ref"]) else "mail" if re.fullmatch(MAIL_DRAFT, x["ref"]) else None
        )
        if not kind:
            continue
        try:
            if kind not in have:
                have[kind] = slack_drafts(slack_account()[0].get("workspace")) if kind == "slack" else mail_drafts()
        except Exception as e:
            out[x["id"]] = {"state": "wait", "says": f"the drafts could not be read: {clean(str(e))[:120]}"}
            continue
        there, gone = x["ref"] in have[kind], "sent" in (x.get("want") or [])
        out[x["id"]] = {
            "state": ("fails" if there else "unread") if gone else "holds" if there else "fails",
            "says": "there, not sent" if there else "not among your drafts: sent or deleted",
        }
    return {"proof": out}


if __name__ == "__main__":
    do = {"check": check, "proof": proof}.get(" ".join(sys.argv[1:])) or die(__doc__, 2)
    print(json.dumps(do(json.load(sys.stdin)), ensure_ascii=False))
