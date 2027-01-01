"""Local dashboard. 127.0.0.1 only, unless ONCALL_BIND says otherwise (containers); 'expose' adds a second listener on the Tailscale address, behind a login."""

import base64, hashlib, hmac, ipaddress, json, os, re, secrets, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .ops import OpsError
from . import after, answer, decide, feed, knowledge, phones, remote, repeats, settings, sources
from .store import config
from .system import MAC, find
from .store import DATA

SVC, EXPOSED = None, {"srv": None, "ip": None, "password": None, "sessions": set(), "fails": 0}
SWITCH = threading.RLock()
COLS = "id,tiny,priority,customer,title,resource,created,acked,state,lead,started,finished,verdict,severity,confidence,summary,paged,page_reason,answered,released,settled,page_failed,recommendation,feedback,cost,follow,tab"


HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(HERE, "static")  # built from ui/ with `make ui`; the agent itself needs no Node
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/text.woff2": ("text.woff2", "font/woff2"),
    "/mono.woff2": ("mono.woff2", "font/woff2"),
}


def tailscale_ip():
    r = subprocess.run([find("tailscale"), "ip", "-4"], capture_output=True, text=True, timeout=10)
    m = re.search(r"^100\.\d+\.\d+\.\d+$", r.stdout, re.M)
    return m.group(0) if m else None


def expose(on):
    """The engineer's switch. It stays as it is set, over shifts and restarts, until the engineer changes it."""
    with SWITCH:
        r = listen(on)
        if "error" not in r:
            SVC.s.set("phone_access", bool(on))
        return r


def reopen():
    """Opens the access again after a restart, or when Tailscale is back. Returns the problem, or None."""
    with SWITCH:
        return listen(True).get("error") if SVC.s.get("phone_access") and not EXPOSED["srv"] else None


def keep_open(health, sleep=time.sleep):
    while True:
        try:
            health("Phone access", reopen())
        except Exception as e:  # tried again in the next round
            print(f"phone access: {type(e).__name__}: {e}", flush=True)
        sleep(20)


def listen(on):
    if EXPOSED["srv"]:
        EXPOSED["srv"].shutdown()
        EXPOSED["srv"].server_close()
    EXPOSED.update(srv=None, ip=None, password=None, sessions=set(), fails=0)
    if not on:
        return {"exposed": False}
    if not find("tailscale"):
        return {"error": "Tailscale is not installed on this computer, so phone access is not available."}
    off = {"error": "Tailscale is off on this laptop. Turn it on, then try again."}
    try:  # a stopped Tailscale still names its address, but nothing can listen on it
        ip = tailscale_ip()
        if not ip:
            return off
        srv = ThreadingHTTPServer((ip, SVC.cfg["port"]), Handler)
    except (OSError, subprocess.TimeoutExpired):
        return off
    srv.daemon_threads, srv.remote = True, True
    EXPOSED.update(srv=srv, ip=ip, password=secrets.token_urlsafe(9))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return {
        "exposed": True,
        "url": f"http://{ip}:{SVC.cfg['port']}",
        "password": EXPOSED["password"],
        "phones": [p["name"] for p in SVC.s.get("phones") or []],
    }


PARTS = {"at": 0.0, "of": None, "has": {}}


def parts():
    """What this computer and the settings offer. The page leaves out the rest, without a gap or a dead button. Read again every 20 seconds, because it looks for programs."""
    if PARTS["of"] is not SVC or time.time() - PARTS["at"] > 20:

        def there(look):
            try:
                return bool(look())
            except Exception:  # the page must show the alerts, whatever a program answers
                return False

        PARTS.update(
            at=time.time(),
            of=SVC,
            has={
                k: there(look)
                for k, look in {
                    "vpn": lambda: SVC.vpn.present() and SVC.vpn.groups,
                    "aws": lambda: not SVC.sso.missing(),
                    "phone": lambda: MAC and find("tailscale"),
                    "screen": lambda: MAC and find("tailremote"),
                    "agents": lambda: find("crew") and find("claude"),
                    "slack": lambda: find("slackcli"),
                    "restart": lambda: os.environ.get("XPC_SERVICE_NAME") == "me.oncall-agent",
                }.items()
            },
        )
    return PARTS["has"]


def state():
    s, now = SVC.s, time.time()
    last = s.q(
        "SELECT e.alert,e.kind,e.ts,e.text FROM events e JOIN (SELECT alert,MAX(n) n FROM events WHERE kind IN('note','step','tool','verdict','page') GROUP BY alert) m ON m.n=e.n WHERE e.ts>?",
        now - 7200,
    )
    more = after.state(s, SVC.cfg, now, getattr(SVC, "pushed", {}))
    more["grouped"] = [{**g, "refs": sources.listed(s, g["id"])} for g in more["grouped"]]
    return {
        **more,
        "parts": parts(),
        "sources": sources.view(s, config()),
        "who": sources.who(config()),
        "usual": sources.usual(config()),
        "now": now,
        "enabled": s.get("enabled", {"on": False}),
        "on_duty": s.get("on_duty", False),
        "ready": s.get("duty_ready", False),
        "primary": SVC.last_primary,
        "health": {k: v for k, v in s.get("health", {}).items() if v},
        "hold_vpn": s.get("hold_vpn", False),
        "slack_post": config()["slack_post"],
        "usage": (s.get("usage") or {}).get("unifiedWindows"),
        "exposed": EXPOSED["ip"],
        "phone_access": bool(s.get("phone_access")),
        "active": [
            {**r, "refs": sources.listed(s, r["id"])}
            for r in s.q(
                f"SELECT {COLS} FROM alerts WHERE state IN('queued','investigating','releasing') OR (paged IS NOT NULL AND settled IS NULL AND (released IS NULL OR page_failed IS NOT NULL)) ORDER BY priority,seen"
            )
        ],
        "follows": [
            {**r, "refs": sources.listed(s, r["id"])}
            for r in s.q(f"SELECT {COLS} FROM alerts WHERE follow IS NOT NULL ORDER BY follow")
        ],  # a question to the investigator runs, also on an alert that is over
        "outbox": [
            {**o, "goes": decide.where(o)}
            for o in s.q(
                "SELECT o.*,a.tiny,a.customer FROM outbox o LEFT JOIN alerts a ON a.id=o.alert WHERE o.status IN('waiting','posting','saving','failed') ORDER BY o.n DESC LIMIT 100"
            )
        ],
        "latest": {r["alert"]: r["text"][:300] for r in last},
        "activity": {r["alert"]: {"kind": r["kind"], "ts": r["ts"], "text": r["text"][:300]} for r in last},
        "heartbeat": s.get("heartbeat"),
        "duty_since": s.get("duty_since"),
        "shift": shift if (shift := s.get("shift")) and shift["to"] > now else None,
        "gap": gap if (gap := s.get("gap")) and gap["to"] > now - 86400 else None,
        "limits": {k: SVC.cfg.get(k) for k in ("deadline_minutes", "hard_limit_minutes", "max_parallel")},
        "customers": [
            r["customer"] for r in s.q("SELECT DISTINCT customer FROM alerts WHERE customer>'' ORDER BY customer")
        ],
        "timeline": s.q(
            "SELECT id,tiny,priority,customer,title,created,verdict,state,paged,lead,(SELECT group_concat(source) FROM refs WHERE alert=alerts.id) sources FROM alerts WHERE created>? ORDER BY created DESC LIMIT 1000",
            now - 86400,
        ),
        "today": s.q(
            "SELECT verdict,COUNT(*) n,SUM(paged IS NOT NULL) called FROM alerts WHERE created>? AND state NOT IN('queued','investigating','taken') GROUP BY verdict",
            now - 86400,
        ),
    }


def view(p, remote_=False):
    """What a page reads, or None. remote_: for a phone."""
    if p == "/api/state":
        return state()
    if p == "/api/feed":
        from . import power  # it imports this module

        s = SVC.s
        return feed.make(
            state(),
            {
                "managed": power.managed(),
                "power": s.get("power") or {"on": False},
                "enabled": s.get("enabled") or {"on": False},
                "shift": s.get("shift"),
            },
            True,
        )
    if p == "/api/vpn":
        return SVC.vpn.overview()
    if p == "/api/sso":
        return SVC.sso.overview()
    if p == "/api/settings":
        return settings.page(remote_, settings.absent())
    if p == "/api/remote":
        try:
            scr = remote.screen()
        except (OSError, subprocess.TimeoutExpired):
            scr = {"installed": True, "on": None, "url": None}
        return {
            "folders": remote.folders() if find("claude") else [],
            **remote.agents(SVC.s),
            "screen": scr,
            "phones": [] if remote_ else phones.listed(SVC.s),
        }


def act(path, b):
    s = SVC.s
    if path == "/api/start":
        u = b.get("until")
        s.set("enabled", {"on": True, "until": float(u) if u else None})
    elif path == "/api/stop":
        s.set("enabled", {"on": False})
    elif path == "/api/duty":  # auto: the schedule decides; on, off: the engineer does, until a time
        mode, u = b["mode"], float(b["until"]) if b.get("until") else None
        if u and not time.time() < u < time.time() + 7 * 86400:
            return {"error": "The end must be within the next 7 days."}
        if mode == "on" and not u:
            return {"error": "Give an end time. Without one it would take the alerts of other people's shifts."}
        if mode not in ("auto", "on", "off"):
            return {"error": "mode is auto, on or off"}
        s.set(
            "enabled",
            {"on": True} if mode == "auto" else {"on": mode == "on", "force": mode == "on", "until": u, "then": "auto"},
        )
        s.event(
            "service",
            "service",
            "you set on-call to: "
            + {"auto": "follow the schedule", "on": "on", "off": "off"}[mode]
            + (time.strftime(" until %FT%TZ", time.gmtime(u)) if u else ""),
        )
    elif path == "/api/restart":
        if os.environ.get("XPC_SERVICE_NAME") != "me.oncall-agent":
            return {"error": "Restart it where it was started. Only the service on a Mac can restart itself."}
        s.set("restarting", time.time() + 1)
        threading.Timer(
            1,
            lambda: subprocess.Popen(
                ["/bin/launchctl", "kickstart", "-k", f"gui/{os.getuid()}/me.oncall-agent"], start_new_session=True
            ),
        ).start()
    elif path == "/api/vpn":
        return SVC.vpn.by_hand(str(b["profile"]), b["on"] is True, b.get("force") is True)
    elif path == "/api/sso":
        if b["do"] == "auto":
            return settings.save(
                SVC,
                {
                    "group": "aws",
                    "values": {"sso_auto_login": "true" if b["on"] is True else "false"},
                    "rev": settings.rev(),
                },
            )
        return SVC.sso.by_hand(b["do"])
    elif path == "/api/hold":
        s.set("hold_vpn", bool(b.get("on")))
    elif path == "/api/expose":
        return expose(b.get("on") is True)
    elif path in ("/api/answer", "/api/feedback", "/api/kill", "/api/settle", "/api/continue"):
        r = s.one(
            "SELECT * FROM alerts WHERE id=? OR tiny=? OR id=(SELECT alert FROM refs WHERE tiny=?)",
            b.get("id"),
            str(b.get("id")),
            str(b.get("id")),
        )
        if not r:
            return {"error": "no such alert"}
        if path == "/api/answer":
            return answer.take(s, SVC.o, r["id"])
        elif path == "/api/settle":  # an answered page stays "yours" until this, or until the alert closes
            if not r["paged"] or not r["answered"]:
                return {"error": "this alert is not yours"}
            s.update(r["id"], settled=time.time())
            s.event(r["id"], "step", "you said this is over")
        elif path == "/api/feedback":
            if b.get("value") not in ("right", "should_have_called", "should_not_have_called", "wrong"):
                return {"error": "feedback is right, wrong, should_have_called or should_not_have_called"}
            s.update(r["id"], feedback=b["value"], feedback_note=str(b.get("note") or "")[:1000])
            s.event(r["id"], "step", f"your feedback: {b['value']} {b.get('note') or ''}")
        elif path == "/api/continue":  # a follow-up question to a finished investigation, still read-only
            return SVC.go_on(r["id"], b.get("text"))
        elif r["follow"]:  # stops the follow-up; the alert itself was finished before
            s.event(r["id"], "step", "you stopped the follow-up")
            SVC.kill(r["id"])
        else:
            with answer.turn(r["id"]) as mine:
                r = s.one("SELECT * FROM alerts WHERE id=?", r["id"])  # it may be handed back by now
                if r["state"] not in ("queued", "investigating"):
                    return {"error": "it is not running"}
                if not mine or r["paged"] and not SVC.o.ack(r["id"]):
                    return {"error": answer.NOT_ACKED}
                s.event(r["id"], "step", "you stopped this investigation and took it over")
                s.update(
                    r["id"],
                    state="done",
                    finished=time.time(),
                    answered=time.time(),
                    verdict=r["verdict"] or "taken over",
                    summary=r["summary"] or "Taken over by you.",
                )
            SVC.free(r["id"])
            SVC.kill(r["id"])
    elif path == "/api/agent":  # a task in Herdr with the engineer's own permissions
        r = s.one("SELECT * FROM alerts WHERE id=?", str(b["alert"])) if b.get("alert") else None
        return (
            {"error": "no such alert"}
            if b.get("alert") and not r
            else remote.start(s, b.get("folder"), b.get("text"), r)
        )
    elif path == "/api/agent/stop":
        return remote.stop(s, str(b.get("id")))
    elif path == "/api/phone":  # which phone needs no password: only from the laptop
        return phones.approve(s, str(b["id"]), b.get("on") is True)
    elif path == "/api/screen":
        return remote.screen(bool(b.get("on")))
    elif path == "/api/slack":  # post or retry one draft; the allowlist still decides
        return SVC.slack.request(int(b["n"]))
    elif path == "/api/knowledge":  # the engineer accepts one finding; this is the only way it is saved
        return knowledge.accept(s, int(b["n"]))
    elif path == "/api/close":  # these three answer one draft, and only the engineer's click reaches them
        return decide.close(s, SVC.o, int(b["n"]))
    elif path == "/api/repeat":  # a bug that came three times: fix, mute, leave, or unmute
        return repeats.act(s, b)
    elif path == "/api/mute":
        return decide.mute(s, SVC.o, int(b["n"]), b.get("hours"))
    elif path == "/api/jira":
        return decide.jira(s, int(b["n"]))
    elif path == "/api/outbox":
        o = s.one("SELECT kind,status FROM outbox WHERE n=?", int(b["n"]))
        if not o or o["status"] not in ("waiting", "failed"):
            return {"error": "this draft is not waiting any more"}
        if b.get("done") and o["kind"] in ("knowledge", "internal_thread", "shift_summary", "close_alert"):
            return {
                "error": "this draft is accepted with its own button"
            }  # "done" would look saved or sent and be neither
        s.x(
            "UPDATE outbox SET status=? WHERE n=? AND status IN('waiting','failed')",
            "done" if b.get("done") else "dismissed",
            int(b["n"]),
        )
    else:
        return None
    return {"ok": True}


# The colours and sizes of ui/src/index.css.
LOGIN_CSS = """:root{color-scheme:light dark;--bg:#fcfcfc;--fg:#18181b;--muted:#6b6b74;--field:#d4d4d8;--accent:#1b4ed8;--bad:#b91c1c}@media(prefers-color-scheme:dark){:root{--bg:#17191d;--fg:#eeeeef;--muted:#a0a1a4;--field:#ffffff24;--accent:#346bf1;--bad:#f87171}}
@font-face{font-family:Text;src:url(/text.woff2) format("woff2");font-weight:100 900}*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;font:14px/20px Text,system-ui,sans-serif;background:var(--bg);color:var(--fg)}form{width:min(320px,100%)}h1{font-size:16px;line-height:22px;font-weight:600;margin:0 0 16px}label{display:block;margin-bottom:6px;color:var(--muted)}
input,button{font:inherit;width:100%;height:44px;padding:0 12px;border-radius:8px;border:1px solid var(--field);background:transparent;color:inherit}input{font-size:16px}button{margin-top:12px;border-color:transparent;background:var(--accent);color:#fff;font-weight:500;cursor:pointer}:focus-visible{outline:2px solid var(--accent);outline-offset:2px}p{color:var(--bad);margin:12px 0 0}"""
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'sha256-"
    + base64.b64encode(hashlib.sha256(LOGIN_CSS.encode()).digest()).decode()
    + "'; font-src 'self'; img-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)


def login(problem=""):
    return f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>On-call agent</title><style>{LOGIN_CSS}</style>
<form method=post action=/login><h1>On-call agent</h1><label for=p>Password shown on the laptop</label><input id=p type=password name=p autocomplete=current-password autofocus required>{problem and f"<p role=alert>{problem}</p>"}<button>Open</button></form></html>""".encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=(), cache="no-store", csp=None):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (
            ("Content-Type", ctype),
            ("Content-Length", str(len(body))),
            ("Cache-Control", cache),
            ("X-Frame-Options", "DENY"),
            ("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy", csp or CSP),
            ("Referrer-Policy", "no-referrer"),
            *extra,
        ):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        m = re.search(r"oncall=([\w-]+)", self.headers.get("Cookie") or "")
        return bool(m and m.group(1) in EXPOSED["sessions"]) or phones.known(SVC.s, self.client_address[0])

    def gate(self):
        """The Host check stops DNS rebinding; the exposed listener also needs a session or an approved phone."""
        remote, port = getattr(self.server, "remote", False), SVC.cfg["port"]
        if self.headers.get("Host") not in (
            [f"{EXPOSED['ip']}:{port}"] if remote else [f"127.0.0.1:{port}", f"localhost:{port}"]
        ):
            self.close_connection = True  # a refused POST leaves its body unread
            self.send(403, {"error": "wrong host"})
            return False
        if remote and self.path != "/login":
            if not self.allowed():
                self.close_connection = True
                self.send(200 if self.path == "/" else 401, login(), "text/html; charset=utf-8")
                return False
        return True

    def do_GET(self):
        if not self.gate():
            return
        p, _, q = self.path.partition("?")
        arg = dict(re.findall(r"(\w+)=([^&]*)", q))
        s = SVC.s
        if p in STATIC:  # a fixed list: nothing from the URL reaches the file system
            name, ctype = STATIC[p]
            with open(os.path.join(PAGES, name), "rb") as f:
                body = f.read()
            if (
                name == "index.html"
            ):  # the component library adds <style> elements at run time: they need this nonce. Scripts have no nonce.
                nonce = secrets.token_urlsafe(16)
                return self.send(
                    200,
                    body.replace(b"__NONCE__", nonce.encode()),
                    ctype,
                    csp=CSP.replace("style-src 'self'", f"style-src 'self' 'nonce-{nonce}'"),
                )
            return self.send(200, body, ctype, cache="max-age=86400" if name.endswith(".woff2") else "no-store")
        if p in ("/api/state", "/api/feed", "/api/vpn", "/api/sso", "/api/settings", "/api/remote"):
            return self.send(200, view(p, getattr(self.server, "remote", False)))
        if p == "/api/history":
            from urllib.parse import unquote_plus

            w, a = ["1=1"], []
            for k in ("customer", "verdict", "priority"):
                if arg.get(k):
                    w.append(f"{k}=?")
                    a.append(unquote_plus(arg[k]))
            if arg.get("q"):
                w.append("(title LIKE ? OR resource LIKE ? OR cause LIKE ? OR tiny=?)")
                t = unquote_plus(arg["q"])
                a += [f"%{t}%"] * 3 + [t]
            if re.fullmatch(r"\d+(\.\d+)?", arg.get("before", "")):
                w.append("created<?")
                a.append(float(arg["before"]))
            return self.send(
                200, s.q(f"SELECT {COLS} FROM alerts WHERE {' AND '.join(w)} ORDER BY created DESC LIMIT 200", *a)
            )
        if p.startswith("/api/alert/"):
            r = s.one("SELECT * FROM alerts WHERE id=?", p[11:])
            if not r:
                return self.send(404, {"error": "not found"})
            r["refs"] = sources.listed(s, r["id"])
            r["outbox"] = [
                {**o, "goes": decide.where({**o, "customer": r["customer"]})}
                for o in s.q("SELECT * FROM outbox WHERE alert=?", r["id"])
            ]
            return self.send(200, r)
        if p.startswith("/api/events/"):  # the log so far, for a reader that cannot follow the stream
            return self.send(
                200,
                s.q(
                    "SELECT * FROM (SELECT n,ts,kind,text FROM events WHERE alert=? ORDER BY n DESC LIMIT 200) ORDER BY n",
                    p[12:],
                ),
            )
        if p.startswith("/api/stream/"):
            return self.stream(p[12:])
        self.send(404, {"error": "not found"})

    def stream(self, aid):
        self.send_response(200)
        for k, v in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-store"), ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()
        last, idle = int(self.headers.get("Last-Event-ID") or 0), 0
        try:
            while not getattr(self.server, "remote", False) or (
                self.server is EXPOSED["srv"] and self.allowed()
            ):  # closing the phone access ends its open logs too
                rows = SVC.s.q(
                    "SELECT n,ts,kind,text FROM events WHERE alert=? AND n>? ORDER BY n LIMIT 500", aid, last
                )
                for r in rows:
                    last = r["n"]
                    self.wfile.write(f"id: {last}\ndata: {json.dumps(r)}\n\n".encode())
                idle = 0 if rows else idle + 1
                if idle % 15 == 14:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
                time.sleep(1)
        except OSError:
            self.close_connection = True

    def do_POST(self):
        if not self.gate():
            return
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20000:
            self.close_connection = True
            return self.send(413, {"error": "too large"})
        body = self.rfile.read(n)
        if self.path == "/login" and getattr(self.server, "remote", False):
            from urllib.parse import parse_qs

            time.sleep(1)
            if EXPOSED["fails"] < 20 and hmac.compare_digest(
                parse_qs(body.decode(errors="replace")).get("p", [""])[0].encode(), (EXPOSED["password"] or "").encode()
            ):
                t = secrets.token_urlsafe(32)
                EXPOSED["sessions"].add(t)
                return self.send(
                    303,
                    b"",
                    "text/plain",
                    (("Location", "/"), ("Set-Cookie", f"oncall={t}; HttpOnly; SameSite=Strict; Path=/")),
                )
            EXPOSED["fails"] += 1
            return self.send(
                401,
                login(
                    "Too many wrong passwords. Close Tailscale access on the laptop and open it again."
                    if EXPOSED["fails"] >= 20
                    else "Wrong password."
                ),
                "text/html; charset=utf-8",
            )
        if self.headers.get("X-Oncall") != "1":  # a custom header cannot be sent cross-site without CORS
            return self.send(403, {"error": "missing header"})
        if self.path in ("/api/expose", "/api/phone", "/api/restart") and getattr(self.server, "remote", False):
            return self.send(403, {"error": "change this on the laptop"})
        try:
            b = json.loads(body or b"{}")
            if (
                self.path == "/api/sso"
                and b.get("do") not in ("login", "auto")
                and getattr(self.server, "remote", False)
            ):
                return self.send(403, {"error": "the sign-in window opens on the laptop, so do this there"})
            r = (
                settings.save(SVC, b, getattr(self.server, "remote", False))
                if self.path == "/api/settings"
                else act(self.path, b)
            )
        except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired, OpsError) as e:
            return self.send(400, {"error": str(e)})
        self.send(404 if r is None else 400 if "error" in r else 200, r or {"error": "not found"})


def bind(want=None, mac=MAC):
    """The address to listen on. The local page has no login, so another address than loopback is for a container, whose port is published on 127.0.0.1."""
    want = want or os.environ.get("ONCALL_BIND") or "127.0.0.1"
    try:
        ip = ipaddress.IPv4Address(want)
    except ValueError:
        raise SystemExit(f"ONCALL_BIND must be an IPv4 address, not {want!r}")
    if not ip.is_loopback:
        if mac:
            raise SystemExit(
                "ONCALL_BIND: on a Mac the dashboard listens on 127.0.0.1 only. For your phone use: oncall expose on"
            )
        print(f"The dashboard listens on {ip} and has no login: publish its port on 127.0.0.1 only.", flush=True)
    return str(ip)


def start(svc):
    global SVC
    SVC = svc
    srv = ThreadingHTTPServer((bind(), svc.cfg["port"]), Handler)
    srv.daemon_threads = True
    os.makedirs(DATA, mode=0o700, exist_ok=True)
    with open(os.path.join(DATA, "port"), "w") as f:  # for store.port and the panel
        f.write(str(svc.cfg["port"]))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
