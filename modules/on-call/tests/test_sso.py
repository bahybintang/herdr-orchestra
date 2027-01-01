import json, os, signal, subprocess, sys, tempfile, unittest
from unittest import mock
from oncall_agent import sso, system, vpn_login
from oncall_agent.vpn_login import Stop

GOOD = "https://oidc.eu-west-1.amazonaws.com/authorize?client_id=x&state=SECRET"
GOOGLE = {"url": "https://accounts.google.com/v3/signin", "ready": True, "field": True, "button": True, "control": True}
BLANK = {
    "url": "https://eu-west-1.signin.aws/platform/d-acme/login",
    "ready": True,
    "field": False,
    "button": False,
    "control": False,
}


class Browser:
    """page: what every look shows. finish: a file whose existence lets the fake CLI end."""

    def __init__(self, page=BLANK, finish=None):
        self.page, self.finish, self.opened, self.closed = page, finish, [], 0

    def __call__(self, folder):
        self.folder = folder
        return self

    def open(self, url):
        self.opened.append(url)
        if self.finish:
            open(self.finish, "w").close()

    def js(self, code):
        if isinstance(self.page, Exception):
            raise self.page
        return self.page

    def close(self):
        self.closed += 1


class Login(unittest.TestCase):
    def setUp(self):
        self.t, self.flag, self.end = 1000, os.path.join(tempfile.mkdtemp(), "go"), 0

    def run1(self, b, link=GOOD, code=0, ends=5000, text="Open this:\\n\\n%s\\n"):
        def cli(session):
            self.p = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    f"import os,sys,time\nprint({text % link!r}.replace('\\\\n','\\n'),flush=True)\nwhile not os.path.exists({self.flag!r}): time.sleep(.02)\nsys.exit({code})",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
            return self.p

        def sleep(n):
            import time

            time.sleep(0.02)
            self.t += n if b.opened and not b.finish else 0.01

        seen = iter([0])
        return sso.login("acme", b, cli, lambda s: next(seen, ends), lambda: self.t, sleep)

    def fails(self, *a, **k):
        with self.assertRaises(Stop) as e:
            self.run1(*a, **k)
        self.assertNotIn("SECRET", e.exception.why)
        self.assertIsNotNone(self.p.poll())
        return e.exception

    def test_success(self):
        b = Browser(finish=self.flag)
        self.run1(b)
        self.assertEqual((b.opened, b.closed, b.folder), ([GOOD], 1, sso.FOLDER))
        self.assertIsNotNone(self.p.poll())

    def test_the_token_must_really_move(self):
        self.assertEqual(self.fails(Browser(finish=self.flag), ends=0).kind, "fail")

    def test_cli_says_no(self):
        self.assertEqual(self.fails(Browser(finish=self.flag), code=255).kind, "fail")

    def test_a_sign_in_page_needs_a_person(self):
        b = Browser(GOOGLE)
        e = self.fails(b)
        self.assertEqual((e.kind, b.closed), ("signin", 1))
        self.assertIn("accounts.google.com asks", e.why)
        self.assertEqual(self.fails(Browser({**GOOGLE, "field": False})).kind, "signin")  # an account to choose

    def test_a_slow_or_broken_page_is_only_a_failure(self):
        for page in (
            BLANK,
            {**BLANK, "control": True},
            {"url": "chrome-error://chromewebdata/", "ready": True, "field": False, "button": True, "control": True},
            RuntimeError("Runtime.evaluate was refused"),
            RuntimeError("Chrome ended"),
        ):
            b = Browser(page)
            self.assertEqual((self.fails(b).kind, b.closed), ("fail", 1), page)

    def test_an_aws_page_with_a_button_needs_a_click(self):
        e = self.fails(Browser({**BLANK, "button": True, "control": True}))
        self.assertEqual(e.kind, "signin")
        self.assertIn("waits for a click", e.why)

    def test_a_chrome_that_does_not_end_changes_nothing(self):
        b = Browser(GOOGLE)
        b.close = mock.Mock(side_effect=subprocess.TimeoutExpired("x", 5))
        self.assertEqual(self.fails(b).kind, "signin")

    def test_strange_addresses_are_not_opened(self):
        for u in (
            "https://evil.test/authorize?x=SECRET",
            "https://oidc.eu-west-1.amazonaws.com.evil.test/authorize?x=SECRET",
            "https://oidc.eu-west-1.amazonaws.com@evil.test/authorize?x=SECRET",
            "https://oidc.eu-west-1.amazonaws.com/other?x=SECRET",
        ):
            b = Browser()
            self.assertIn("not allowed", self.fails(b, u).why)
            self.assertEqual(b.opened, [])

    def test_no_address(self):
        open(self.flag, "w").close()
        self.assertIn("no login address", self.fails(Browser(), "nothing", 1).why)


class Loop(unittest.TestCase):
    def setUp(self):
        self.t, self.end, self.pid, self.health, self.logs, self.tries, self.result, self.quits, self.shown = (
            10000,
            0,
            None,
            {},
            [],
            0,
            None,
            [],
            [],
        )
        self.cfg = {"sso_session": "acme", "sso_auto_login": True}

        def login(s):
            self.tries += 1
            if self.result:
                raise self.result
            self.end = self.t + 3600

        def quit(pid, sig):
            self.quits.append((pid, sig))
            self.pid = None

        self.make = lambda **k: sso.Sso(
            self.logs.append,
            self.health.__setitem__,
            self.cfg,
            lambda: self.t,
            login,
            lambda s: self.end,
            lambda s: "https://acme.example/start",
            lambda: self.pid,
            self.shown.append,
            quit,
            **{"chrome": lambda: True, **k},
        )
        p = mock.patch.object(sso, "find", lambda n: "/x/" + n)
        p.start()
        self.addCleanup(p.stop)
        self.v = self.make()

    def go(self, after=0):
        self.t += after
        self.v.step()

    def test_renews_early_and_only_then(self):
        self.go()
        self.assertEqual(self.tries, 1)
        self.go(2900)
        self.assertEqual(self.tries, 1)
        self.go(200)
        self.assertEqual(self.tries, 2)
        self.assertIsNone(self.health["AWS login"])

    def test_signed_out_stops_the_tries_and_tells_once(self):
        self.result = Stop("signin", "https://accounts.google.com asks you to sign in")
        self.go()
        self.assertIn("asks you to sign in", self.health["AWS login"])
        for _ in range(5):
            self.go(3600)
        self.assertEqual(self.tries, 1)
        self.assertTrue(self.v.overview()["signed_out"])

    def test_a_failure_stays_while_the_old_login_is_still_good(self):
        self.end = self.t + 2400
        self.result = Stop("signin", "x asks")
        self.v.by_hand("login")
        self.go()
        self.go(5)
        self.go(5)
        self.assertIn("x asks", self.health["AWS login"])
        self.assertEqual((self.tries, self.v.overview()["problem"]), (1, "x asks"))
        self.cfg["sso_auto_login"] = False
        self.go(5)
        self.assertIsNone(self.health["AWS login"])
        self.cfg["sso_auto_login"] = True
        self.end = self.t + 3600
        self.go(5)
        self.assertIsNone(self.health["AWS login"])
        self.assertIsNone(self.v.overview()["problem"])

    def test_a_short_token_makes_no_loop(self):
        self.v.login = lambda s: setattr(self, "tries", self.tries + 1) or setattr(self, "end", self.t + 500)
        self.go()
        self.go(5)
        self.go(200)
        self.assertEqual(self.tries, 1)
        self.go(100)
        self.assertEqual(self.tries, 2)

    def test_no_login_by_hand_while_signed_out(self):
        self.result = Stop("signin", "x")
        self.go()
        self.assertIn("sign in first", self.v.by_hand("login")["error"])
        self.go()
        self.assertEqual(self.tries, 1)

    def test_a_bug_waits_too(self):
        self.result = KeyError("SECRET")
        self.go()
        self.go(5)
        self.assertEqual(self.tries, 1)
        self.assertNotIn("SECRET", " ".join(self.logs))

    def test_a_forgotten_chrome_is_closed_and_the_login_tried(self):
        self.pid = 77
        self.go()
        self.go(800)
        self.assertEqual((self.quits, self.tries), ([], 0))
        self.go(200)
        self.assertEqual(self.quits, [(77, signal.SIGTERM)])
        self.go()
        self.assertEqual(self.tries, 1)

    def test_done_waits_until_chrome_has_ended(self):
        self.v.quit = lambda *a: self.quits.append(a)
        self.pid = 77
        self.go()
        self.v.by_hand("done")
        self.go()
        self.assertEqual(self.tries, 0)
        self.pid = None
        self.go()
        self.assertEqual(self.tries, 1)

    def test_the_session_changes_while_a_window_is_open(self):
        self.pid = 77
        self.go()
        self.cfg["sso_session"] = "other"
        self.go()
        self.assertEqual((self.v.session, self.tries), ("other", 0))
        self.pid = None
        self.go()
        self.assertEqual(self.tries, 1)

    def test_other_failures_wait_and_tell_after_three(self):
        self.result = Stop("fail", "no login after 60 s")
        self.go()
        self.go(59)
        self.assertEqual(self.tries, 1)
        self.go(1)
        self.go(299)
        self.assertEqual(self.tries, 2)
        self.assertNotIn("AWS login", self.health)
        self.go(1)
        self.assertEqual(self.tries, 3)
        self.assertIn("cannot be renewed", self.health["AWS login"])
        self.go(900)
        self.assertEqual(self.tries, 4)
        self.result = None
        self.go(900)
        self.assertIsNone(self.health["AWS login"])
        self.assertIsNone(self.v.overview()["problem"])

    def test_a_login_in_a_terminal_ends_the_problem(self):
        self.result = Stop("signin", "x")
        self.go()
        self.end = self.t + 3600
        self.go()
        self.assertIsNone(self.health["AWS login"])
        self.assertFalse(self.v.overview()["signed_out"])

    def test_window(self):
        self.result = Stop("signin", "x")
        self.go()
        self.v.show = lambda u: self.shown.append(u) or mock.Mock()
        self.v.by_hand("window")
        self.v.by_hand("window")
        self.assertEqual(self.shown, ["https://acme.example/start"] * 2)
        self.pid = 77
        self.go(60)
        self.assertEqual(self.tries, 1)
        self.assertTrue(self.v.overview()["window"])
        self.assertIn("window is open", self.v.by_hand("login")["error"])
        self.result = None
        self.v.by_hand("done")
        self.assertEqual(self.quits, [(77, signal.SIGTERM)])
        self.go()
        self.assertEqual(self.tries, 2)
        self.assertIsNone(self.health["AWS login"])

    def test_a_window_closed_by_hand_is_tried_too(self):
        self.end = self.t + 3600
        self.pid = 77
        self.go()
        self.pid = None
        self.go()
        self.go()
        self.assertEqual(self.tries, 1)

    def test_off(self):
        self.cfg["sso_auto_login"] = False
        self.go()
        self.assertEqual(self.tries, 0)
        self.v.by_hand("login")
        self.assertTrue(self.v.overview()["busy"])
        self.assertIn("error", self.v.by_hand("login"))
        self.go()
        self.assertEqual(self.tries, 1)
        self.assertFalse(self.v.overview()["busy"])

    def test_not_available(self):
        self.cfg["sso_session"] = ""
        self.go()
        self.assertIsNone(self.health["AWS login"])
        self.assertIn("error", self.v.by_hand("login"))
        self.assertFalse(self.v.overview()["available"])
        self.cfg["sso_session"] = "--profile"
        self.go()
        self.assertEqual(self.v.session, "")
        self.cfg["sso_session"] = "acme"
        self.v = self.make(chrome=lambda: False)
        self.go()
        self.assertIn("Chrome", self.health["AWS login"])
        self.assertEqual(self.tries, 0)

    def test_unknown_wish(self):
        self.assertIn("error", self.v.by_hand("x"))


class Files(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        p = mock.patch.object(sso.os.path, "expanduser", lambda p: p.replace("~", self.d))
        p.start()
        self.addCleanup(p.stop)
        os.makedirs(self.d + "/.aws/sso/cache")

    def test_expires(self):
        self.assertEqual(sso.expires("acme"), 0)
        for text, want in (
            ('{"expiresAt": "1970-01-01T01:00:00Z"}', 3600),
            ("{", 0),
            ("{}", 0),
            ("[]", 0),
            ('{"expiresAt": 5}', 0),
        ):
            with open(sso.token_file("acme"), "w") as f:
                f.write(text)
            self.assertEqual(sso.expires("acme"), want, text)

    def test_portal(self):
        self.assertIsNone(sso.portal("acme"))
        with open(self.d + "/.aws/config", "w") as f:
            f.write(
                "[profile a]\nregion=x\n[profile a]\nregion=y\n[sso-session acme]\nsso_start_url = https://acme.awsapps.com/start\n[sso-session bad]\nsso_start_url = file:///etc\n"
            )
        self.assertEqual(
            (sso.portal("acme"), sso.portal("bad"), sso.portal("none")), ("https://acme.awsapps.com/start", None, None)
        )

    def test_window_is_only_our_visible_chrome(self):
        with mock.patch.object(sso, "FOLDER", self.d):
            self.assertIsNone(sso.window())
            os.symlink("host-name-42", self.d + "/SingletonLock")
            for line, want in (
                (f"Chrome --user-data-dir={self.d} --no-first-run", 42),
                (f"Chrome --headless=new --user-data-dir={self.d}", None),
                ("vim notes", None),
                ("", None),
            ):
                with mock.patch.object(system, "command_of", lambda p: line):
                    self.assertEqual(sso.window(), want, line)


@unittest.skipUnless(os.path.exists(vpn_login.CHROME), "needs Google Chrome on a Mac")
class RealChrome(unittest.TestCase):
    def test_look(self):
        b = vpn_login.Chrome(os.path.join(tempfile.mkdtemp(), "p"))
        try:
            b.open("data:text/html,<input type=hidden><p>wait</p>")
            v = sso.look(b)
            self.assertEqual((v["field"], v["control"]), (False, False))
            b.js("document.body.innerHTML = '<input><button>Next</button>'")
            v = sso.look(b)
            self.assertEqual((v["ready"], v["field"], v["control"]), (True, True, True))
        finally:
            b.close()


if __name__ == "__main__":
    unittest.main()
