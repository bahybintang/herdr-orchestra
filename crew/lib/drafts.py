"""Drafts that a task left in Slack or Gmail: sent, changed or gone?"""
import json, re, time
import leftover, slack, store

def mail_text(p):
    """The plain text of a Gmail message."""
    import base64
    if p.get("mimeType") == "text/plain" and (p.get("body") or {}).get("data"): return base64.urlsafe_b64decode(p["body"]["data"] + "===").decode(errors="ignore")
    return next(filter(None, map(mail_text, p.get("parts") or [])), "")

def alike(a, b):
    """The same text, allowing for small edits before sending."""
    import difflib
    x, y = (re.findall(r"\w+", store.clean(t).lower())[:900] for t in (a, b))
    return len(x) > 2 and difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.9

def check_drafts():
    """Ties open points to the user's drafts and drops one once its draft was sent. Read-only. Never guesses:
    a draft that is gone without a matching sent message stays on the list."""
    s = store.peek_state(); want = [l for l in leftover.loose_open(s) if l["unsent"]]; c = store.config(); now = int(time.time()); bad = []; new = {}
    if not want: return ""
    gmail = lambda *a, **k: slack.ask_json("gws", "gmail", "users", *a, "--params", json.dumps({"userId": "me", **k}))
    have = {}
    try: have["slack"] = {d["draft_id"]: d for d in slack.ask_json("slackcli", "messages", "list-drafts", "--limit", "200", "--workspace", c.get("slack_workspace"), "--json")["drafts"]}
    except Exception as e: bad.append(f"Slack: {e}")
    try: have["mail"] = {d["id"]: d for d in gmail("drafts", "list", maxResults=200).get("drafts") or []}
    except Exception as e: bad.append(f"Gmail: {e}")
    ev = store.events_of({l["task"] for l in want})
    for l in want:
        d = dict(l.get("draft") or {})
        try:
            if not d:
                ids = lambda x: [("slack", i) for i in re.findall(leftover.SLACK_DRAFT, x)] + [("mail", i) for i in re.findall(leftover.MAIL_DRAFT, x)]
                said = ids(l["text"]) or ids(" ".join(e["text"] for e in ev.get(l["task"], [])))
                if re.search(r"(?i)\bslack\b|#[a-z]", l["text"]): said = [x for x in said if x[0] == "slack"]
                elif re.search(r"(?i)\be?-?mail(?:box)?\b", l["text"]): said = [x for x in said if x[0] == "mail"]
                live = [x for x in dict.fromkeys(said) if x[1] in have.get(x[0], {})]
                if len(live) != 1: continue
                kind, i = live[0]; x = have[kind][i]
                if kind == "slack": d = {"kind": kind, "id": i, "at": now, "channel": x["channel_id"], "thread": x.get("thread_ts"), "text": store.clean(x.get("text"))[:6000]}
                else: m = gmail("drafts", "get", id=i, format="full")["message"]; d = {"kind": kind, "id": i, "at": now, "thread": m["threadId"], "text": store.clean(mail_text(m.get("payload") or {}))[:6000]}
                th = d["thread"]; base = f"https://{c['slack_host']}/archives/{d.get('channel')}" if c["slack_host"] else ""
                new[l["id"]] = (d, base and base + (f"/p{th.replace('.', '')}?thread_ts={th}&cid={d['channel']}" if th else "") if kind == "slack" else f"https://mail.google.com/mail/u/0/#all/{th}", None); continue
            if d["kind"] not in have: continue
            if d["id"] in have[d["kind"]]:
                if d.pop("gone", None): new[l["id"]] = (d, None, None)
                continue
            if now - d.get("gone", now) > 86400: continue  # looked for a day
            if d["kind"] == "slack":
                me = s.get("slack_me"); where = ["--thread-ts", d["thread"]] if d["thread"] else []
                sent = [(float(m["ts"]), m.get("text") or "") for m in slack.ask_json("slackcli", "conversations", "read", d["channel"], *where, "--oldest", str(d["at"]), "--limit", "200", "--workspace", c.get("slack_workspace"), "--json")["messages"] if me and m.get("user") == me]
            else: sent = [(int(m["internalDate"]) / 1000, mail_text(m.get("payload") or {})) for m in gmail("threads", "get", id=d["thread"], format="full").get("messages", []) if "SENT" in m.get("labelIds", [])]
            hit = next((ts for ts, text in sent if ts >= d["at"] and alike(d["text"], text)), None)
            d.setdefault("gone", now); new[l["id"]] = (d, None, hit)
        except Exception as e: bad.append(f"{l['id']}: {e}")
    if new:
        with store.state() as s:
            for i, (d, link, hit) in new.items():
                l = s["loose"].get(i)
                if not l or l["state"] != "open": continue
                l["draft"] = d
                if link and link not in l["links"]: l["links"].insert(0, link)
                if hit: leftover.settle(l, "sent", f"The draft was sent {time.strftime('%d %b %H:%M', time.localtime(hit))}")
        for i, (d, link, hit) in new.items():
            if hit: store.event(store.peek_state()["loose"][i]["task"], "point sent", store.peek_state()["loose"][i]["text"])
    return "; ".join(bad)
