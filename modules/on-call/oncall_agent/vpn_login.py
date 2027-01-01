"""Finishes the browser login of a SAML VPN profile in a hidden Chrome. Plain code, no AI.

The user name, the password and the set-up key of the 6-digit code come from the Keychain at the moment they are typed. They go to Chrome through
a private pipe: never into an argument, a file, a log or the clipboard. The page is checked and the field is filled in one step inside the page, and
only when its address starts with an https address that is allowed for this profile. A refused password is never sent twice."""

import base64, fcntl, hashlib, hmac, json, os, re, select, signal, struct, subprocess, time
from urllib.parse import parse_qs, urlsplit
from . import secret
from .customers import CUSTOMERS
from .store import DATA
from .system import MAC

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
ENTRY = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/[A-Za-z0-9_-]+)*")
START = re.compile(
    r"https://portal\.sso\.[a-z0-9-]+\.amazonaws\.com/saml/assertion/"
)  # where the VPN client sends the browser
CALLBACK = re.compile(r"http://127\.0\.0\.1:35001(/|$)")  # the VPN client listens here
URL = re.compile(r'https://[^\s"\\]+')
NOT_UP = "the login finished but the VPN did not connect"
LIMIT = 75
KINDS = {"user": ("user name", "username"), "password": ("password", "password"), "code": ("code", "totp")}


class Stop(Exception):
    """kind: 'fail' may be tried once more, 'final' must not be tried again, 'aborted' something else goes first."""

    def __init__(self, kind, why):
        super().__init__(why)
        self.kind, self.why = kind, why


def login_hosts(profile):
    return next(
        (v for c in CUSTOMERS.values() for p, v in (c.get("vpn_login_hosts") or {}).items() if p == profile), []
    )


def keychain(profile):
    """(customer, Keychain service) of a profile. One login per customer, so no login can reach another customer's page."""
    return next(((k, c.get("vpn_keychain")) for k, c in CUSTOMERS.items() if profile in c["vpn"]), (None, None))


def prefixes(entries):
    """'host' or 'host/path' becomes 'https://host/' or 'https://host/path/'. The closing slash is what defeats lookalike hosts, ports and user:pass@."""
    if isinstance(entries, str) or not all(isinstance(e, str) and ENTRY.fullmatch(e) for e in entries):
        return []
    return ["https://" + e + "/" for e in entries]


def host_of(url):
    try:
        u = urlsplit(url)
        return re.sub(r"[^\w.:/-]", "?", f"{u.scheme}://{u.hostname}")[:120]
    except ValueError:
        return "an unreadable address"


def totp(key, now):
    """(code, number of its time window). The key is the base32 set-up key, or the whole otpauth:// address."""
    q = {k: v[0] for k, v in parse_qs(urlsplit(key).query).items()} if key.startswith("otpauth://") else {"secret": key}
    k = re.sub(r"[\s-]", "", q.get("secret", "")).upper()
    digits, period, algo = int(q.get("digits", 6)), int(q.get("period", 30)), q.get("algorithm", "SHA1").lower()
    n = int(now // period)
    h = hmac.new(base64.b32decode(k + "=" * (-len(k) % 8)), struct.pack(">Q", n), getattr(hashlib, algo)).digest()
    o = h[-1] & 15
    return str((struct.unpack(">I", h[o : o + 4])[0] & 0x7FFFFFFF) % 10**digits).zfill(digits), n


class Helper:
    def __init__(
        self,
        cfg=None,
        log=print,
        hosts=login_hosts,
        items=keychain,
        read=secret.read,
        browser=None,
        now=time.time,
        sleep=time.sleep,
    ):
        self.cfg, self.log, self.hosts, self.items, self.read, self.now, self.sleep = (
            cfg or {},
            log,
            hosts,
            items,
            read,
            now,
            sleep,
        )
        self.browser, self.used = browser or Chrome, {}
        self.connected, self.abort, self.start = lambda: False, lambda: False, float('inf')

    def ready(self, prof, manual=False):
        """Why the login cannot run now, or None. Asked before any VPN is taken down."""
        if not manual and self.cfg.get("vpn_auto_login") is not True:
            return "automatic login is off"
        if not prefixes(self.hosts(prof)):
            return "no valid login host is configured for this profile"
        if self.browser is Chrome and not (MAC and os.path.exists(CHROME)):
            return "Google Chrome is not installed"
        customer, service = self.items(prof)
        if not service:
            return "no Keychain item is configured for this customer (vpn_keychain)"
        for _, account in KINDS.values():
            try:
                self.read(service, account)
            except OSError:
                return f"no {account} is stored: run oncall vpn-store {customer}"
        return None

    def login(self, prof, url, connected, abort=lambda: False):
        """Returns ('ok'|'fail'|'final'|'aborted', why)."""
        b, self.connected, self.abort, self.start = None, connected, abort, self.now()
        try:
            if not START.match(url or ""):
                raise Stop("final", f"the VPN client names a login address that is not allowed: {host_of(url or '')}")
            customer, service = self.items(prof)
            b = self.browser(
                os.path.join(DATA, "vpn-browser", re.sub(r"[^\w-]", "_", customer))
            )  # each customer has its own cookies
            b.open(url)
            self.run(b, prefixes(self.hosts(prof)), service)
            return "ok", ""
        except Stop as e:
            return e.kind, e.why
        except secret.SecretError as e:  # names the item, never its value
            return "final", str(e)
        except (
            OSError,
            RuntimeError,
            ValueError,
            subprocess.SubprocessError,
        ) as e:  # the text can hold page data, so only the type is told
            return "fail", f"Chrome could not be driven ({type(e).__name__})"
        finally:
            if b:
                b.close()

    def tick(self, t=0.4):
        if self.now() - self.start > LIMIT:
            raise Stop("fail", f"no login after {LIMIT} s")
        if self.abort():
            raise Stop("aborted", "stopped: something more urgent, or the VPN is on hold")
        self.sleep(t)

    def value(self, service, kind):
        v = self.read(service, KINDS[kind][1])
        if kind != "code":
            return v
        try:
            code, n = totp(v, self.now())
            while (
                n == self.used.get(service) or totp(v, self.now() + 3)[1] != n
            ):  # a code works once, and not when it is about to end
                self.tick(1)
                code, n = totp(v, self.now())
        except (ValueError, AttributeError, KeyError):
            raise Stop("final", "the stored set-up key of the code is not valid: run oncall vpn-store again") from None
        self.used[service] = n
        return code

    def run(self, b, allowed, service):
        done, last, sent, back, seen = set(), None, 0, None, self.now()
        while not self.connected():
            p = b.state()
            if CALLBACK.match(p["url"]):
                back = back or self.now()
                if self.now() - back > 25:
                    raise Stop("fail", NOT_UP)
            kind = p["kind"] if any(p["url"].startswith(a) for a in allowed) and p["ready"] else None
            if kind not in KINDS:
                if not back and self.now() - max(seen, sent) > 25:
                    raise Stop(
                        "final",
                        f"the page on {host_of(p['url'])} shows no field that is known"
                        + (f": {p['title'][:80]}" if p.get("title") else ""),
                    )
                self.tick()
                continue
            seen, name = self.now(), KINDS[kind][0]
            if kind == last:
                if self.now() - sent > 12:  # a second wrong password could lock the account
                    raise Stop("fail" if kind == "code" else "final", f"the page did not accept the {name}")
                self.tick()
                continue
            if kind in done:
                raise Stop("final", f"the page asks for the {name} again")
            r = b.fill(allowed, kind, self.value(service, kind))
            if r == "changed":
                self.tick()
                continue
            if r != "ok":
                raise Stop(
                    "final" if r == "wrong-host" else "fail",
                    {"wrong-host": "the page moved to an address that is not allowed"}.get(
                        r, f"the {name} could not be typed"
                    ),
                )
            b.enter()
            done.add(kind)
            last, sent = kind, self.now()
            self.log(f"VPN login: {name} sent")

    def check(self, prof):
        """Set-up check: opens no page and types nothing."""
        a = prefixes(self.hosts(prof))
        return "\n".join(
            [
                f"ready: {self.ready(prof, True) or 'yes'}",
                "automatic login: " + ("on" if self.cfg.get("vpn_auto_login") is True else "off"),
                "allowed login addresses: " + (", ".join(a) or "NONE VALID, the login will refuse"),
                f"Keychain item: {self.items(prof)[1]}",
            ]
        )


FIELD = r"""
const seen = e => !e.disabled && !e.readOnly && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
const find = () => { const all = [...document.querySelectorAll('input')].filter(e => ['text', 'email', 'tel', 'number', 'password'].includes(e.type) && seen(e)); return all.find(e => e.type === 'password') || all[0]; };
const kindOf = e => { if (!e) return 'none'; const t = [e.name, e.id, e.autocomplete, e.placeholder, e.getAttribute('aria-label'), ...[...(e.labels || [])].map(l => l.textContent)].join(' ').toLowerCase();
  if (/\bmfa|otp|one-time|\bcode\b|verification|authenticator/.test(t)) return 'code'; return e.type === 'password' ? 'password' : 'user'; };
"""
STATE = (
    "(() => {"
    + FIELD
    + "return {url: location.href, ready: document.readyState === 'complete', kind: kindOf(find()), title: (document.querySelector('h1,h2') || {textContent: document.title}).textContent.trim()}; })()"
)
FILL = (
    "((allowed, kind, value) => {"
    + FIELD
    + """
  if (!allowed.some(a => location.href.startsWith(a))) return 'wrong-host';
  const e = find(); if (kindOf(e) !== kind) return 'changed';
  e.focus(); e.select(); document.execCommand('insertText', false, value); return e.value === value ? 'ok' : 'not-filled'; })"""
)


class Chrome:
    """A hidden Chrome that is driven through a pipe, so no port is open for other programs."""

    def __init__(self, folder):
        os.makedirs(folder, mode=0o700, exist_ok=True)
        high = lambda fd: (fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 60), os.close(fd))[0]
        (r1, w1), (r2, w2) = os.pipe(), os.pipe()
        r1, w1, r2, w2 = high(r1), high(w1), high(r2), high(w2)
        self.w, self.r, self.n, self.buf, self.session = w1, r2, 0, b"", None
        try:
            self.p = subprocess.Popen(
                [
                    "/bin/sh",
                    "-c",
                    f'exec "$@" 3<&{r1} 4>&{w2} {r1}<&- {w2}>&-',
                    "sh",
                    CHROME,
                    "--headless=new",
                    "--remote-debugging-pipe",
                    "--user-data-dir=" + folder,
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-extensions",
                    "--disable-sync",
                    "--disable-background-networking",
                    "about:blank",
                ],
                pass_fds=(r1, w2),
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            os.close(self.w)
            os.close(self.r)
            raise
        finally:
            os.close(r1)
            os.close(w2)

    def call(self, method, timeout=15, **params):
        self.n += 1
        m = {"id": self.n, "method": method, "params": params, **({"sessionId": self.session} if self.session else {})}
        data, end = json.dumps(m).encode() + b"\0", time.monotonic() + timeout
        while data:
            data = data[os.write(self.w, data) :]
        while True:
            while b"\0" in self.buf:
                one, self.buf = self.buf.split(b"\0", 1)
                d = json.loads(one)
                if d.get("id") == self.n:
                    if "error" in d:
                        raise RuntimeError(method + " was refused")
                    return d["result"]
            if not select.select([self.r], [], [], max(0, end - time.monotonic()))[0]:
                raise RuntimeError(method + " did not answer")
            got = os.read(self.r, 65536)
            if not got:
                raise RuntimeError("Chrome ended")
            self.buf += got

    def open(self, url):
        t = self.call("Target.createTarget", url="about:blank")["targetId"]
        self.session = self.call("Target.attachToTarget", targetId=t, flatten=True)["sessionId"]
        self.call("Emulation.setFocusEmulationEnabled", enabled=True)
        self.call("Page.navigate", url=url, timeout=30)

    def js(self, code):
        return self.call("Runtime.evaluate", expression=code, returnByValue=True)["result"].get("value")

    def state(self):
        try:
            v = self.js(STATE)
        except RuntimeError as e:
            if "refused" not in str(e):
                raise
            v = None  # the page is just changing
        return v or {"url": "", "ready": False, "kind": "none", "title": ""}

    def fill(self, allowed, kind, value):
        return self.js(f"{FILL}({json.dumps(allowed)}, {json.dumps(kind)}, {json.dumps(value)})")

    def enter(self):
        for t in ("keyDown", "keyUp"):
            self.call(
                "Input.dispatchKeyEvent",
                type=t,
                key="Enter",
                code="Enter",
                windowsVirtualKeyCode=13,
                **({"text": "\r"} if t == "keyDown" else {}),
            )

    def close(self):
        try:
            self.session = None
            self.call("Browser.close", timeout=3)
            self.p.wait(5)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            pass
        try:
            os.killpg(self.p.pid, signal.SIGKILL)  # our own process group only
        except OSError:
            pass
        self.p.wait(5)
        for fd in (self.w, self.r):
            os.close(fd)
