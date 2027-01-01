"""Keeps the AWS SSO login of this computer alive, in a hidden Chrome that is signed in to the identity provider. No AI, and nothing is ever typed.

The engineer signs in once, in a visible window on the same browser folder. After that `aws sso login` finishes there without a click.
The login address, the tokens and the cookies never go into a log, an event or an answer: only host names do."""

import configparser, hashlib, json, os, re, signal, subprocess, threading, time
from datetime import datetime
from urllib.parse import urlsplit
from . import system, vpn_login
from .store import DATA
from .system import PATH, find, need
from .vpn_login import Stop, host_of

NAME = r"\w[\w.-]*"
START = re.compile(r"https://oidc\.[a-z0-9-]+\.amazonaws\.com/authorize\?\S+")
AWS = re.compile(r"https://([a-z0-9-]+\.)*(signin\.aws|awsapps\.com|amazonaws\.com|aws\.amazon\.com)$")
FOLDER = os.path.join(DATA, "sso-browser")
EARLY, LIMIT, SETTLE, OPEN, PAUSES = 600, 60, 8, 900, (60, 300, 900)
LOOK = """(() => { const on = s => [...document.querySelectorAll(s)].some(e => !e.disabled && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden');
  return {url: location.origin + location.pathname, ready: document.readyState === 'complete', field: on('input'), button: on('button,[role=button]'), control: on('button,[role=button],[role=link],a[href]')}; })()"""


def token_file(session):
    return os.path.expanduser(
        f"~/.aws/sso/cache/{hashlib.sha1(session.encode()).hexdigest()}.json"
    )  # the name the AWS CLI gives it


def expires(session):
    """When the login ends, or 0. Nothing else of the file is used."""
    try:
        with open(token_file(session)) as f:
            return datetime.fromisoformat(json.load(f)["expiresAt"].replace("Z", "+00:00")).timestamp()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return 0


def portal(session):
    """The start page of the session in ~/.aws/config, or None."""
    c = configparser.RawConfigParser(strict=False)
    try:
        c.read(os.path.expanduser("~/.aws/config"))
        url = c.get("sso-session " + session, "sso_start_url").strip()
    except (configparser.Error, OSError, UnicodeDecodeError):
        return None
    return url if re.fullmatch(r"https://\S+", url) else None


def window():
    """The process id of the visible Chrome on our folder, or None. Read from Chrome's own lock, so it is also right after a restart of the service."""
    try:
        pid = int(os.readlink(os.path.join(FOLDER, "SingletonLock")).rpartition("-")[2])
        line = system.command_of(pid)
    except (OSError, ValueError):
        return None
    return pid if "--user-data-dir=" + FOLDER in line and "--headless" not in line else None


def open_window(url):
    os.makedirs(FOLDER, mode=0o700, exist_ok=True)
    os.chmod(FOLDER, 0o700)  # also when the folder came from somewhere else
    # Without remote control: Google often refuses a sign-in in a browser that a program drives.
    return subprocess.Popen(
        [
            vpn_login.CHROME,
            "--user-data-dir=" + FOLDER,
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            url,
        ],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def start_cli(session):
    env = {
        "HOME": os.path.expanduser("~"),
        "USER": os.environ.get("USER", ""),
        "PATH": PATH,
        "LANG": "en_US.UTF-8",
        "PYTHONUNBUFFERED": "1",
    }
    return subprocess.Popen(
        [need("aws"), "sso", "login", "--sso-session", session, "--no-browser"],
        env=env,
        text=True,  # in our process group, so launchd ends it with the service
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def login(session, browser=vpn_login.Chrome, cli=start_cli, ends=expires, now=time.time, sleep=time.sleep):
    """One hidden login. Raises Stop: 'signin' when a person must sign in, 'fail' when it may be tried again."""
    p = b = reader = None
    try:
        before, begin, found = ends(session), now(), []
        p = cli(session)

        def read():  # to the end, so that the CLI never blocks on a full pipe
            for line in p.stdout:
                if not found and "https://" in line:
                    found.append(line[line.index("https://") :].strip())

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        while not found:
            if now() - begin > 20 or p.poll() is not None and not reader.is_alive():
                raise Stop("fail", "the AWS CLI gave no login address")
            sleep(0.2)
        if not START.fullmatch(found[0]):
            raise Stop("fail", f"the AWS CLI names a login address that is not allowed: {host_of(found[0])}")
        b, page, since = browser(FOLDER), None, now()
        b.open(found[0])
        while p.poll() is None:
            v = look(b)
            if v["url"] != page:
                page, since = v["url"], now()
            origin = "/".join(page.split("/")[:3])
            waits = (
                v["ready"] and page.startswith("https://") and (v["field"] or v["control"] and not AWS.match(origin))
            )
            if waits and now() - since > SETTLE:
                raise Stop(
                    "signin", f"{urlsplit(page).hostname} asks you to sign in. Do that under AWS login, on the laptop"
                )
            if now() - begin > LIMIT and v["button"] and AWS.match(origin):
                raise Stop(
                    "signin",
                    f"{host_of(page)} waits for a click. Run this once in a terminal: aws sso login --sso-session {session}",
                )
            if now() - begin > LIMIT:
                raise Stop(
                    "fail",
                    f"no login after {LIMIT} s"
                    + (f", the last page was on {host_of(page)}" if page.startswith("https://") else ""),
                )
            sleep(0.4)
        if p.returncode or ends(session) <= max(before, now()):
            raise Stop("fail", "the AWS CLI did not accept the login")
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ) as e:  # the text can hold the address, so only the type is told
        raise Stop("fail", f"the login could not run ({type(e).__name__})") from None
    finally:
        if p:
            p.kill()  # first: a Chrome that hangs must not leave it behind
            p.wait()
            p.stdout.close() if reader and not reader.is_alive() else None
        if b:
            try:
                b.close()
            except (OSError, subprocess.SubprocessError):
                pass  # it must not replace the result


def look(b):
    try:
        v = b.js(LOOK)
    except RuntimeError as e:
        if "refused" not in str(e):
            raise
        v = None  # the page is just changing
    return v or {"url": "", "ready": False, "field": False, "button": False, "control": False}


class Sso:
    """One thread does every login. The dashboard only leaves a wish and reads the state."""

    def __init__(
        self,
        log,
        health,
        cfg,
        now=time.time,
        login=login,
        ends=expires,
        portal=portal,
        window=window,
        show=open_window,
        quit=os.kill,
        chrome=None,
    ):
        (
            self.log,
            self.health,
            self.cfg,
            self.now,
            self.login,
            self.ends,
            self.portal,
            self.window,
            self.show,
            self.quit,
        ) = log, health, cfg, now, login, ends, portal, window, show, quit
        self.chrome = chrome or (lambda: system.MAC and os.path.exists(vpn_login.CHROME))
        self.lock, self.wake, self.child, self.session = threading.RLock(), threading.Event(), None, None
        self.reset()

    def reset(self):
        (
            self.wish,
            self.busy,
            self.opened,
            self.seen,
            self.failed_end,
            self.fails,
            self.next,
            self.signed_out,
            self.problem,
            self.renewed,
        ) = False, False, 0, 0, 0, 0, 0, False, None, None

    def loop(self):
        while True:
            try:
                self.step()
            except Exception as e:  # the loop must survive anything Chrome or the AWS CLI does
                self.log(f"AWS login step failed: {type(e).__name__}")
            self.wake.wait(5)
            self.wake.clear()

    def missing(self):
        """Why no login can run here, or None."""
        if not self.session:
            return "no SSO session is set. Give its name in Settings, under AWS login"
        if not self.chrome():
            return "Google Chrome is not installed on this computer"
        if not find("aws"):
            return "the AWS CLI is not installed on this computer"
        if not self.portal(self.session):
            return f"~/.aws/config has no sso-session {self.session} with a start page"
        return None

    def auto(self):
        return self.cfg.get("sso_auto_login") is True

    def follow(self):
        with self.lock:
            s = self.cfg.get("sso_session") or ""
            s = s if re.fullmatch(NAME, s) else ""
            if s != self.session and not self.busy:
                self.session = s
                self.reset()

    def is_open(self):
        """The window counts as open for a moment before Chrome has written its lock."""
        if self.child:
            self.child.poll()  # takes the ended process away
        return bool(self.window()) or self.now() - self.opened < 10

    def step(self):
        self.follow()
        if self.missing():
            self.wish = False
            return self.health("AWS login", self.missing() if self.session and self.auto() else None)
        with self.lock:
            if self.is_open():
                self.seen = self.seen or self.now()
                if (
                    self.now() - self.seen > OPEN
                ):  # on a Mac, Chrome goes on without a window and keeps the folder locked
                    self.close()
                return
            wish, self.wish = self.wish or bool(self.seen), False  # Chrome has ended, so the engineer is done: try it
            self.seen = 0
            if not wish:
                if self.ends(self.session) - self.now() > EARLY:
                    if self.problem and self.ends(self.session) <= self.failed_end:
                        return (
                            None if self.auto() else self.health("AWS login", None)
                        )  # the old login is still good, but it cannot be renewed: keep saying so
                    self.fails, self.next, self.signed_out, self.problem = 0, 0, False, None
                    return self.health("AWS login", None)
                if not self.auto():
                    return self.health("AWS login", None)
                if self.signed_out or self.now() < self.next:
                    return
            self.busy = True
        try:
            self.login(self.session)
            self.fails, self.next, self.signed_out, self.problem, self.renewed = (
                0,
                self.now() + 300,
                False,
                None,
                self.now(),
            )  # a short token must not make a loop
            self.log("AWS login renewed")
        except Exception as e:
            if not isinstance(e, Stop):  # a bug must wait between two tries as well
                e = Stop("fail", f"the login could not run ({type(e).__name__})")
            self.failed_end = self.ends(self.session)
            self.fails, self.signed_out, self.problem = self.fails + 1, e.kind == "signin", e.why
            self.next = self.now() + PAUSES[min(self.fails, len(PAUSES)) - 1]
            self.log(f"AWS login failed: {e.why}")
        finally:
            self.busy = False
        if not self.problem:
            self.health("AWS login", None)
        elif self.auto() and self.signed_out:
            self.health("AWS login", f"{self.problem}. Investigations go on without AWS")
        elif self.auto() and self.fails >= len(PAUSES):
            self.health(
                "AWS login",
                "it cannot be renewed and is tried again every 15 minutes. Investigations go on without AWS",
            )

    def close(self):
        pid = self.window()
        if pid:
            try:
                self.quit(pid, signal.SIGTERM)  # Chrome saves its cookies before it ends
            except OSError:
                pass
        self.opened, self.seen = 0, self.seen or self.now()

    # ---------------------------------------------------------------- the dashboard and oncall sso-login
    def overview(self):
        self.follow()
        why, end = self.missing(), self.ends(self.session) if self.session else 0
        return {
            "available": not why,
            "why": why,
            "session": self.session,
            "auto": self.auto(),
            "until": end if end > self.now() else None,
            "renewed": self.renewed,
            "busy": self.busy or self.wish,
            "window": not why and self.is_open(),
            "signed_out": self.signed_out,
            "problem": self.problem,
        }

    def by_hand(self, what):
        """login: now. window: the visible sign-in. done: the engineer has signed in, so close that window; the loop then tries a login."""
        self.follow()
        if self.missing():
            return {"error": self.missing()}
        with self.lock:
            if self.busy or self.wish:
                return {"error": "a login is running"}
            up = self.is_open()
            if what == "login":
                if up:
                    return {"error": "the sign-in window is open on the laptop. Finish there first"}
                if self.signed_out:  # it can only fail, and each try opens the sign-in page again
                    return {"error": "sign in first: press Sign in under AWS login, on the laptop"}
                self.wish = True
            elif what == "window":
                try:  # a running Chrome opens another window
                    child = self.show(self.portal(self.session))
                except OSError as e:
                    return {"error": f"Chrome did not start ({type(e).__name__})"}
                self.child, self.opened, self.seen = self.child if up else child, self.now(), self.now()
            elif what == "done":
                self.close()
            else:
                return {"error": "do is login, window or done"}
        self.wake.set()
        return {"ok": True}
