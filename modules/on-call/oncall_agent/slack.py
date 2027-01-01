"""Slack posting: findings to the alert's own thread, one shift summary to the engineer's DM, and a customer message that the engineer accepted.

Plain code, no AI: it runs `slackcli`, which is signed in as the engineer, with three fixed commands (who am I, read, send). allowed() stands before every send.
A send that may have worked is never repeated blindly: the thread is read first, and our own text there counts as sent."""

import hashlib, html, json, os, re, subprocess, tempfile, time
from .customers import CUSTOMERS
from .pagerduty import raw
from .sources import copies
from .policy import redact
from .store import config
from .system import PATH, need

WHO, READ, SEND = ("auth", "whoami"), ("conversations", "read"), ("messages", "send")
TIMEOUT, BACKOFF = 60, (60, 300, 900)  # seconds; one first try and three more
FINDINGS = ("root_cause", "impact", "action", "monitoring_gap")
# Our own problems and tooling do not belong in a reply. A customer's VPN fault does, so "VPN" alone is fine.
INTERNAL = re.compile(
    r"\b(claude|anthropic|llm|ai (agent|assistant|model)|on-?call agent|mcp)\b|\bvpn\b.{0,20}\b(not connected|login|log-?in)\b|connect(ed|ing)? (to )?the vpn"
    r"|\b(could not|cannot|can't|couldn't|unable to|not able to)\b.{0,25}\b(access|log ?in|authenticate)\b|\b(we|i) (have|had) no access\b"
    r"|\b(token|credentials?|sso|session)\b.{0,20}\b(expired|missing)\b|\bnot verified\b|\bREDACTED\b",
    re.I,
)
PING = re.compile(r"<[!@#]|(?<![\w.])@(here|channel|everyone)\b", re.I)


class Retry(Exception):
    pass


class Refused(Exception):
    pass


def target(cfg):
    """The allowlist from the config file. Anything missing or malformed means nothing can be sent."""
    s = cfg.get("slack") if isinstance(cfg.get("slack"), dict) else {}
    team, user, ch = s.get("team"), s.get("user"), s.get("channels")
    ok = lambda v, rx: isinstance(v, str) and re.fullmatch(rx, v)
    if not ok(team, r"T[A-Z0-9]{6,}") or not ok(user, r"[UW][A-Z0-9]{6,}"):
        return None
    ch = [c for c in ch if ok(c, r"C[A-Z0-9]{6,}")] if isinstance(ch, list) else []
    return {"team": team, "user": user, "channels": ch[:3]}


def allowed(cfg, channel, thread):
    """Own DM without a thread, or a thread (never the channel itself) in one of the internal alert channels."""
    t, mode = target(cfg), cfg.get("slack_post")
    if not t or mode not in ("on", "dm_only"):
        return False
    if channel == t["user"]:
        return not thread
    return mode == "on" and channel in t["channels"] and bool(re.fullmatch(r"\d{10}\.\d{6}", thread or ""))


def customer_channel(cfg, customer):
    """The one channel of this customer, from customers.json. Only a draft that the engineer accepted goes there."""
    c = ((CUSTOMERS.get(customer) or {}).get("slack") or {}).get("channel")
    return (
        c
        if target(cfg) and cfg.get("slack_post") == "on" and isinstance(c, str) and re.fullmatch(r"[CG][A-Z0-9]{6,}", c)
        else None
    )


def tidy(text):
    text = redact(re.sub(r"\s*\u2014\s*", ", ", text)).replace("\u2013", "-").replace("\r", "")
    text = re.sub(r"[\u2600-\u27bf\ufe0f\U0001f000-\U0001faff]", "", text)  # Slack turns emoji into names
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def check_text(text, customer):
    """Why this reply may not be posted, or None."""
    if len(text) < 15:
        return "the reply is empty"
    if len(text) > 2500:
        return "the reply is too long for a thread (over 2500 characters)"
    if PING.search(text):
        return "the reply contains a mention"
    m = INTERNAL.search(text)
    if m:
        return f"the reply mentions something internal: \"{m.group(0)}\""
    for c in CUSTOMERS:
        if c != customer and re.search(
            r"(?<![a-z0-9])" + re.escape(c).replace(r"\-", "[- ]?") + r"(?![a-z])", text, re.I
        ):
            return "the reply names another customer"
    return None


ITEM = re.compile(r"^([ \t]*)([-*•]|\d{1,2}[.)])[ \t]+(.*)$", re.M)
INLINE = re.compile(
    r"`([^`\n]+)`|\[([^\]\n]+)\]\((https?://[^\s()|]+)\)|\*\*(?=\S)([^\n]+?)(?<=\S)\*\*|(https?://[^\s<>|]*[^\s<>|.,;:!?)\]])"
)


def inline(text, style=None):
    """Text, code, bold and links as elements of Slack. An element of type text never notifies anybody."""
    out, at, st = [], 0, {"style": style} if style else {}
    for m in INLINE.finditer(text):
        if m.start() > at:
            out.append({"type": "text", "text": text[at : m.start()], **st})
        code, label, url, bold, bare = m.groups()
        if code:
            out.append({"type": "text", "text": code, "style": {**(style or {}), "code": True}})
        elif bold:
            out += inline(bold, {**(style or {}), "bold": True})
        else:
            out.append({"type": "link", "url": url or bare, "text": label or bare, **st})
        at = m.end()
    return out + ([{"type": "text", "text": text[at:], **st}] if text[at:] else [])


def blocks(text):
    """The Markdown of a draft as one rich text block, because typed bullets are no list in Slack. Lines of one level and kind that follow each other are one list."""
    out, para, gap = [], [], False

    def flush():
        while para and not para[-1]:
            para.pop()
        if para:
            es = inline("\n".join(para))
            out.append({"type": "rich_text_section", "elements": es})
        para.clear()

    for line in text.split("\n"):
        m, last = ITEM.match(line), out[-1] if out and not para else None
        if m:
            flush()
            style, level = "ordered" if m[2][0].isdigit() else "bullet", min(len(m[1].expandtabs(4)) // 2, 8)
            item = {"type": "rich_text_section", "elements": inline(m[3]) or [{"type": "text", "text": " "}]}
            if last and last["type"] == "rich_text_list" and (last["style"], last["indent"]) == (style, level):
                last["elements"].append(item)
            else:
                n = int(re.match(r"\d*", m[2])[0] or 1)
                out.append(
                    {
                        "type": "rich_text_list",
                        "style": style,
                        "indent": level,
                        "elements": [item],
                        **({"offset": n - 1} if n > 1 else {}),
                    }
                )
        elif (
            line[:1].isspace() and line.strip() and last and last["type"] == "rich_text_list" and not gap
        ):  # goes on with the item above
            last["elements"][-1]["elements"] += [{"type": "text", "text": "\n"}] + inline(line.strip())
        elif line.strip() or para:
            if not para and gap and out:
                para.append("")  # the empty line after a list
            para.append(re.sub(r"^#{1,6} +(.+)$", r"**\1**", line))
        gap = not line.strip()
    flush()
    return [{"type": "rich_text", "elements": out}]


def plain(bs):
    """The text of our own blocks, for digest()."""

    def walk(x):
        if isinstance(x, list):
            return "\n".join(map(walk, x))
        if x.get("type") == "link":
            return f"<{x['url']}|{x.get('text') or x['url']}>"
        return str(x.get("text") or "") if x.get("type") == "text" else walk(x.get("elements") or [])

    return walk([b for b in bs or [] if isinstance(b, dict) and b.get("type") == "rich_text"])


def mrkdwn(text):
    """The same text in Slack's own notation, for the notification and for reading it back. Code spans stay as they are."""
    code = []
    text = re.sub(
        r"`[^`\n]+`",
        lambda m: code.append(m[0]) or f"\0{len(code) - 1}\0",
        html.escape(text.replace("\0", ""), quote=False),
    )
    text = re.sub(r"^#{1,6} +(.+)$", r"**\1**", ITEM.sub(r"\1- \3", text), flags=re.M)
    text = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s()|]+)\)", r"<\2|\1>", text)
    text = re.sub(r"\*\*(?=\S)([^\n]+?)(?<=\S)\*\*", r"*\1*", text)
    return re.sub(r"\0(\d+)\0", lambda m: code[int(m[1])], text)


def digest(text):
    """Identity of a message: letters and digits only, because Slack escapes characters and turns bare addresses into links when it stores a text."""
    bare = lambda u: re.sub(r"^(https?://|mailto:)", "", u).rstrip("/")
    text = re.sub(r"<([^|>\s]+)\|([^>]*)>", lambda m: m[2] if bare(m[1]) == bare(m[2]) else m[1] + m[2], text)
    return hashlib.sha256(
        re.sub(r"[^A-Za-z0-9]", "", re.sub(r"https?:|mailto:", "", html.unescape(text))).encode()
    ).hexdigest()


def important(r, d):
    """A named finding, from a verdict that is not a guess. Noise can only report something to change."""
    if d.get("finding") not in FINDINGS or r["confidence"] == "low" or r["priority"] not in ("P1", "P2", "P3"):
        return False
    return r["verdict"] in ("real", "known", "recovered", "unsure") or (
        r["verdict"] == "noise" and d["finding"] in ("action", "monitoring_gap")
    )


def find_thread(data, tiny, alert_id):
    """The one message in which Opsgenie created this alert: its number at the start and its id in the link. Anything else is no match."""
    apps = {u.get("id") for u in data.get("users") or [] if u.get("real_name") == "Opsgenie"}
    hits = [
        m["ts"]
        for m in data.get("messages") or []
        if m.get("bot_id")
        and m.get("user") in apps
        and any(
            str(a.get("title", "")).startswith(f"#{tiny}: ")
            and re.search(rf"/a/i/[\w-]+/{re.escape(alert_id)}$", str(a.get("title_link", "")))
            for a in m.get("attachments") or []
        )
    ]
    return hits[0] if len(hits) == 1 else None


def find_incident(data, iid):
    """The same for PagerDuty: its app posts one message for each incident, with the incident's own link."""
    apps = {u.get("id") for u in data.get("users") or [] if str(u.get("real_name")).startswith("PagerDuty")}
    hits = [
        m["ts"]
        for m in data.get("messages") or []
        if m.get("bot_id")
        and m.get("user") in apps
        and re.search(
            rf"/incidents/{re.escape(iid)}(?![A-Za-z0-9])",
            json.dumps([m.get(k) for k in ("text", "blocks", "attachments")]),
        )
    ]
    return hits[0] if len(hits) == 1 else None


def slackcli(command, *args, text=None):
    """Runs one of the three commands and returns its JSON answer. The text goes through stdin, so it is never an argument."""
    if command not in (WHO, READ, SEND):
        raise Refused("this Slack command is not used here")
    env = {k: os.environ[k] for k in ("HOME", "USER", "LANG", "TMPDIR") if k in os.environ}
    try:
        p = subprocess.run(
            [need("slackcli"), *command, *args, "--json"],
            input=text or "",
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            env={**env, "PATH": PATH},
        )
    except FileNotFoundError:
        raise Retry("slackcli is not installed")
    except subprocess.TimeoutExpired:
        raise Retry(f"slackcli {command[1]} took too long")
    if p.returncode == 0:
        try:
            return json.loads(p.stdout)
        except ValueError:
            raise Retry(f"slackcli {command[1]} gave no readable answer")
    m = re.search(r'"message":\s*"((?:[^"\\]|\\.)*)"', p.stdout + p.stderr)
    raise Retry(
        f"slackcli {command[1]}: " + (m.group(1) if m else (p.stderr.strip().splitlines() or ["failed"])[-1])[:200]
    )


# -------------------------------------------------------------------- queue
class Slack:
    def __init__(self, store, clock=time.time, run=slackcli):
        self.s, self.now, self.run = store, clock, run

    def set(self, n, only="", **kw):
        self.s.x(
            f"UPDATE outbox SET {','.join(k + '=?' for k in kw)} WHERE n=?" + (" AND status=?" if only else ""),
            *kw.values(),
            n,
            *([only] if only else []),
        )

    # --- called by the service: database writes only, and never an exception
    def verdict(self, rid):
        """Queue the thread reply of a finished investigation when it holds an important finding. Joined alerts have no drafts, so a burst posts once."""
        try:
            if config().get("slack_post") != "on" or not target(config()):
                return
            r = self.s.one("SELECT * FROM alerts WHERE id=?", rid)
            d = self.s.q("SELECT * FROM outbox WHERE alert=? AND kind='internal_thread' ORDER BY n DESC", rid)
            if not r or r["lead"] or not d or any(x["status"] != "waiting" for x in d) or not important(r, d[0]):
                return
            self.set(d[0]["n"], status="posting", attempts=0, next_try=self.now(), detail="")
        except Exception as e:
            self.s.event(rid, "step", f"Slack reply not queued: {type(e).__name__}")

    def shift_end(self):
        try:
            since = self.s.get("duty_since")
            if (
                config().get("slack_post") not in ("on", "dm_only")
                or not target(config())
                or not since
                or self.s.get("summary_for") == since
            ):
                return
            text = self.summary(since)
            self.s.set("summary_for", since)
            if text:
                self.s.x(
                    "INSERT INTO outbox(ts,kind,text,status,attempts,next_try) VALUES(?,'shift_summary',?,'posting',0,?)",
                    self.now(),
                    text,
                    self.now(),
                )
        except Exception as e:
            self.s.event("service", "service", f"shift summary not queued: {type(e).__name__}")

    def request(self, n):
        """The engineer asks to post or retry one draft. Same allowlist and text checks as an automatic post."""
        o, cfg = self.s.one("SELECT * FROM outbox WHERE n=?", n), config()
        if not o or o["kind"] not in ("internal_thread", "shift_summary", "customer_message"):
            return {"error": "this kind of draft cannot be posted"}
        if o["status"] not in ("waiting", "failed"):
            return {"error": f"this draft is {o['status']}"}
        if (
            not target(cfg)
            or cfg.get("slack_post") != "on"
            and not (cfg.get("slack_post") == "dm_only" and o["kind"] == "shift_summary")
        ):
            return {
                "error": f"Slack posting is {cfg.get('slack_post') or 'off'}, or the slack section is missing in the config"
            }
        if o["alert"] and self.s.one(
            "SELECT 1 x FROM outbox WHERE alert=? AND kind='internal_thread' AND n<>? AND status IN('posting','posted')",
            o["alert"],
            n,
        ):
            return {"error": "this alert already has a reply"}
        if o["kind"] == "customer_message":
            r = self.s.one("SELECT customer FROM alerts WHERE id=?", o["alert"])
            why = (
                "this customer has no Slack channel in customers.json"
                if not r or not customer_channel(cfg, r["customer"])
                else check_text(tidy(o["text"]), r["customer"])
            )
            if why:
                return {"error": why}
        self.set(n, status="posting", attempts=0, next_try=self.now(), detail="")
        return {"ok": True}

    def summary(self, since):
        rows = self.s.q("SELECT * FROM alerts WHERE seen>=? ORDER BY priority, created", since)
        if not rows:
            return None
        f, cut = (
            lambda t: time.strftime("%d %b %H:%M", time.gmtime(t)),
            lambda t, n: re.sub(r"\s+", " ", str(t or "")).strip()[:n],
        )
        name = lambda r: f"- #{r['tiny']} {r['priority']} {r['customer']}, {cut(r['title'], 90)}"
        count, own = {}, [r for r in rows if not r["lead"]]
        for r in rows:
            k = (
                {"taken": "handled by a person", "released": "handed back", "releasing": "handed back"}.get(r["state"])
                or r["verdict"]
                or "no verdict"
            )
            count[k] = count.get(k, 0) + 1
        paged = [r for r in own if r["paged"]]
        follow = [
            r
            for r in own
            if r["state"] in ("released", "releasing")
            or r["verdict"] in ("real", "unsure")
            or r["paged"]
            and not r["answered"]
        ]
        w = self.s.q(
            "SELECT kind,COUNT(*) n FROM outbox WHERE status IN('waiting','failed') AND kind<>'shift_summary' GROUP BY kind ORDER BY kind"
        )
        out = [
            f"**Shift summary, {f(since)} to {f(self.now())} UTC**",
            f"Alerts: {len(rows)} ({', '.join(f'{n} {k}' for k, n in sorted(count.items(), key=lambda x: -x[1]))}). Paged: {len(paged)}.",
        ]
        for head, rs, line in (
            ("Paged", paged, lambda r: f"{name(r)}: {cut(r['page_reason'], 200)}"),
            (
                "Open or needs follow-up",
                follow,
                lambda r: (
                    f"{name(r)}: {cut(r['recommendation'] or r['summary'], 200) or 'not investigated to the end'}"
                ),
            ),
        ):
            if rs:
                out.append(
                    f"\n**{head}**\n"
                    + "\n".join(line(r) for r in rs[:8])
                    + (f"\n- and {len(rs) - 8} more" if len(rs) > 8 else "")
                )
        out.append("\nDrafts waiting: " + (", ".join(f"{x['n']} {x['kind'].replace('_', ' ')}" for x in w) or "none"))
        return PING.sub(lambda m: m.group(0).strip("<@!#") or "", tidy("\n".join(out)))[:3900]

    # --- worker
    def loop(self):
        while True:
            try:
                self.step()
            except Exception as e:  # the queue must survive anything
                print("slack:", type(e).__name__, flush=True)
            time.sleep(5)

    def step(self):
        o = self.s.one(
            "SELECT * FROM outbox WHERE status='posting' AND COALESCE(next_try,0)<=? ORDER BY next_try LIMIT 1",
            self.now(),
        )
        if not o:
            return False
        n, tries = o["n"], (o["attempts"] or 0) + 1
        log = lambda t: self.s.event(o["alert"] or "service", "step" if o["alert"] else "service", t)
        # The next try is set first: after a crash a call that was still running is over before our own text is looked
        # for again.
        self.set(n, attempts=tries, next_try=self.now() + 2 * TIMEOUT)
        try:
            links = self.deliver(o)
            self.set(n, status="posted", links=json.dumps(links), detail="", posted=self.now())
            log("posted to Slack: " + " ".join(links))
        except Refused as e:  # only="posting": a draft that was dismissed meanwhile stays dismissed
            self.set(n, "posting", status="failed", detail=str(e)[:300])
            log(f"Slack post not sent: {e}")
        except (Retry, OSError, ValueError, KeyError, TypeError) as e:
            why = redact(str(e) if isinstance(e, Retry) else type(e).__name__)[:300]
            end = tries > len(BACKOFF)
            self.set(
                n,
                "posting",
                status="failed" if end else "posting",
                detail=why,
                next_try=None if end else self.now() + BACKOFF[tries - 1],
            )
            log(f"Slack post {'failed' if end else 'will be tried again'}: {why}")
        return True

    def deliver(self, o):
        cfg = config()
        t = target(cfg)
        if not t:
            raise Refused("the slack section of the config is missing or incomplete")
        text, where = tidy(o["text"]), json.loads(o["dest"] or "{}")
        if o["kind"] == "shift_summary":
            where = where or {t["user"]: {"thread": ""}}
        elif o["kind"] == "internal_thread":
            r = self.s.one("SELECT * FROM alerts WHERE id=?", o["alert"])
            if not r or r["priority"] not in ("P1", "P2", "P3"):
                raise Refused("only P1 to P3 alerts get a reply")
            same = self.s.q("SELECT tiny FROM alerts WHERE lead=? ORDER BY created LIMIT 12", r["id"])
            if same:
                text += "\n- **Same cause:** " + ", ".join("#" + x["tiny"] for x in same)
            why = check_text(text, r["customer"])
            if why:
                raise Refused(why)
            if cfg.get("slack_post") == "on" and not where:
                where = self.locate(t, r)
        elif o["kind"] == "customer_message":  # only request() queues one, so the engineer has accepted this text
            r = self.s.one("SELECT customer FROM alerts WHERE id=?", o["alert"])
            c = customer_channel(cfg, r and r["customer"])
            why = (
                "the Slack channel of this customer is not set or was changed"
                if not c or where and set(where) != {c}
                else check_text(text, r["customer"])
            )
            if why:
                raise Refused(why)
            where = where or {c: {"thread": ""}}
        else:
            raise Refused("this kind of draft is never sent")
        if not where or not all(self.may(cfg, o, c, w) for c, w in where.items()):
            raise Refused("Slack posting is switched off for this destination, or it is not on the allowlist")
        me = self.run(WHO, "--workspace", t["team"])
        if (me.get("workspace_id"), me.get("user_id")) != (t["team"], t["user"]):
            raise Refused("slackcli is signed in to another workspace or as another user")
        for c, w in where.items():
            if not w.get("link"):
                self.send(t, o, c, w, mrkdwn(text), blocks(text))
                self.set(o["n"], dest=json.dumps(where))  # after each one, so a retry does only what is left
        return [w["link"] for w in where.values()]

    def may(self, cfg, o, c, w):
        if o["kind"] == "customer_message":
            r = self.s.one("SELECT customer FROM alerts WHERE id=?", o["alert"])
            return bool(r) and not w["thread"] and c == customer_channel(cfg, r["customer"])
        return allowed(cfg, c, w["thread"])

    def locate(self, t, r):
        if not t["channels"]:
            raise Refused("no internal alert channel in the config")
        where = {}
        for ch in t["channels"]:  # an unreadable channel raises: it is not a channel without the alert
            cs = copies(self.s, r["id"])
            at = [c["created"] or r["created"] for c in cs]
            data = self.run(
                READ,
                ch,
                "--oldest",
                f"{min(at) - 5:.0f}",
                "--latest",
                f"{max(at) + 90:.0f}",
                "--limit",
                "100",
                "--workspace",
                t["team"],
                "--fields",
                "ts,user,bot_id,attachments" + ",text,blocks" * any(c["source"] == "pagerduty" for c in cs),
            )
            ts = next(
                (
                    x
                    for c in cs
                    if (
                        x := find_incident(data, raw(c["id"]))
                        if c["source"] == "pagerduty"
                        else find_thread(data, c["tiny"] or r["tiny"], c["id"])
                    )
                ),
                None,
            )
            if ts:
                where[ch] = {"thread": ts}
        if not where:
            raise Retry("no message of this alert was found in the internal alert channels")
        return where

    def look(self, t, o, room, thread, text):
        """Our own message with this text, not older than the draft."""
        data = self.run(
            READ,
            room,
            *(["--thread-ts", thread] if thread else []),
            "--oldest",
            f"{o['ts'] - 5:.0f}",
            "--limit",
            "200",
            "--workspace",
            t["team"],
            "--fields",
            "ts,user,text,blocks,attachments",
        )
        return next(
            (
                m
                for m in data.get("messages") or []
                if m.get("user") == t["user"]
                and digest(text) in (digest(m.get("text") or ""), digest(plain(m.get("blocks"))))
            ),
            None,
        )

    def send(self, t, o, c, w, text, rich):
        room = (
            c if w["thread"] or c != t["user"] else self.s.get("slack_dm")
        )  # a DM is read by its own id, known after the first message
        m, sent = self.look(t, o, room, w["thread"], text) if room else None, {}
        w["already"] = bool(m)
        if not m:
            if not self.may(config(), o, c, w):  # read again: it may have been switched off a moment ago
                raise Refused("Slack posting was switched off")
            with tempfile.NamedTemporaryFile(
                "w", suffix=".json"
            ) as f:  # stdin holds the text. The file is readable for this user only and is gone afterwards
                json.dump(rich, f)
                f.flush()
                sent = self.run(
                    SEND,
                    "--recipient-id",
                    c,
                    *(["--thread-ts", w["thread"]] if w["thread"] else []),
                    "--message-file",
                    "-",
                    "--blocks",
                    "@" + f.name,
                    "--no-unfurl",
                    "--workspace",
                    t["team"],
                    text=text,
                )
            room = sent["channel_id"]
            if c == t["user"]:
                self.s.set("slack_dm", room)
            m = self.look(t, o, room, w["thread"], text)
        ts = sent.get("ts") or m["ts"]
        link = str(sent.get("permalink") or "")
        host = re.match(r"https://([\w-]+\.slack\.com)/archives/", link)
        if host:
            self.s.set("slack_host", host.group(1))
        else:
            link = f"https://{self.s.get('slack_host', 'app.slack.com')}/archives/{room}/p{ts.replace('.', '')}" + (
                f"?thread_ts={w['thread']}&cid={room}" if w["thread"] else ""
            )
        w.update(link=link, ts=ts, read_back=bool(m), preview=bool(m and m.get("attachments")))
