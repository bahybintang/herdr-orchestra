"""python3 crew/tests/test_settings.py: crew's settings, read, checked and saved. Only in a folder of its own."""

import argparse, contextlib, glob, io, json, os, re, subprocess, sys, tempfile, threading, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_fetch import HERE, crew

WAS = {
    "trusted_folders": ["~/Documents/Work", "~/Documents/Personal"],
    "max_working": 10,
    "worker_model": "claude-opus-5-6",
    "simple_model": "claude-odd-1",
    "remote_control": True,
    "slack_skip": ["bot hub"],
    "mine": {"kept": [1]},
}
GOOD = {
    "max_working": ("3", 3),
    "worker_model": ("claude-sonnet-5-6", None),
    "simple_model": ("claude-haiku-5-5", None),
    "hands_off_minutes": ("20", 20),
    "adopt": ("true", True),
    "main_model": ("claude-opus-5-5", None),
    "main_effort": ("max", None),
    "worker_effort": ("xhigh", None),
    "simple_effort": ("low", None),
    "auto_fresh": ("true", True),
    "away_hours": ("5", 5),
    "remote_control": ("false", False),
    "fetch_minutes": ("15", 15),
    "sort": ("false", False),
    "sort_minutes": ("60", 60),
    "sort_model": ("claude-sonnet-5-6", None),
}
WRONG = {
    "max_working": ["0", "1000", "", "ten", "1.5", "-1", "1e2"],
    "worker_model": ["", "claude-opus-99", "x"],
    "simple_model": [""],
    "hands_off_minutes": ["0", "1441"],
    "adopt": ["yes", ""],
    "main_model": [""],
    "main_effort": ["", "huge"],
    "worker_effort": ["", "huge"],
    "simple_effort": [""],
    "auto_fresh": ["1"],
    "away_hours": ["0", "169"],
    "remote_control": ["on"],
    "fetch_minutes": ["0", "1441", "2,5"],
    "sort": ["no"],
    "sort_minutes": ["0", "1441"],
    "sort_model": [""],
}


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        [os.makedirs(f"{self.d}/{x}") for x in ("view", "journal", "logs")]
        self.c = crew(self.d)
        self.c.by_agent = lambda: False
        self.write(WAS)
        json.dump(
            {"next": 1, "tasks": {}, "main": None, "mains": [], "outbox": [], "inbox": {}}, open(self.c.STATE, "w")
        )

    def write(self, d):
        open(self.c.CONFIG, "w").write(d if isinstance(d, str) else json.dumps(d, indent=2) + "\n")

    def file(self):
        return json.load(open(self.c.CONFIG))

    def raw(self):
        return open(self.c.CONFIG, "rb").read()

    def set(self, values, was=None, **k):
        out, err = io.StringIO(), io.StringIO()
        a = argparse.Namespace(
            **{
                "kind": "crew",
                "ref": "-",
                "action": "settings",
                "text": json.dumps({"values": values, "was": was or {}}),
                "value": "",
                "head": None,
                "account": None,
                "dry_run": False,
                **k,
            }
        )
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                self.c.cmd_act(a)
                code = 0
            except SystemExit as e:
                code = e.code
        return code, out.getvalue() + err.getvalue()

    def form(self):
        return {f["key"]: f for g in self.c.settings_form()["groups"] for f in g["fields"]}

    def test_each_setting_is_saved_and_read_back(self):
        self.assertEqual(set(GOOD), set(self.c.FIELDS))
        self.assertEqual(set(GOOD), set(self.c.DEFAULTS))
        for k, (text, want) in GOOD.items():
            with self.subTest(k):
                before = self.file()
                self.assertEqual(self.set({k: text}, {k: self.form()[k]["value"]})[0], 0)
                want = text if want is None else want
                self.assertEqual(self.file(), {**before, k: want})
                self.assertEqual(self.form()[k]["value"], self.c.as_text(self.c.FIELDS[k], want))
                self.assertEqual(self.c.config()[k], want)
        self.assertEqual(self.file()["mine"], {"kept": [1]})

    def test_each_setting_is_refused_when_wrong(self):
        self.assertEqual(set(WRONG), set(self.c.FIELDS))
        raw = self.raw()
        for k, texts in WRONG.items():
            for x in texts:
                with self.subTest(k, text=x):
                    code, said = self.set({k: x})
                    self.assertEqual(code, 1)
                    self.assertIn(self.c.FIELDS[k]["label"], said)
                    self.assertEqual(self.raw(), raw)
        self.assertEqual(self.set({"max_working": "5", "sort_minutes": ""})[0], 1)
        self.assertEqual(self.raw(), raw)  # all or nothing
        self.assertEqual(self.set({"other": "1"})[0], 1)
        self.assertEqual(self.set({})[0], 1)
        self.assertEqual(self.raw(), raw)

    def test_agents_are_refused(self):
        self.c.by_agent = lambda: True
        raw = self.raw()
        code, said = self.set({"max_working": "5"})
        self.assertEqual(code, 1)
        self.assertIn("Only the user", said)
        self.assertEqual(self.raw(), raw)
        env = {**os.environ, "CREW_HOME": self.d, "HERDR_APP_HOME": self.d, "HC_TERMINAL_ID": "t1"}
        r = subprocess.run(
            [
                sys.executable,
                f"{HERE}/bin/crew",
                "act",
                '--text={"values":{"max_working":"5"}}',
                "--",
                "crew",
                "-",
                "settings",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("Only the user", r.stderr)
        self.assertEqual(self.raw(), raw)

    def test_what_changed_meanwhile_is_not_overwritten(self):
        self.write({**WAS, "max_working": 4})
        code, said = self.set({"max_working": "11"}, {"max_working": "10"})
        self.assertEqual(code, 1)
        self.assertIn("changed in the meantime", said)
        self.assertEqual(self.file()["max_working"], 4)
        self.assertEqual(self.set({"adopt": "true"}, {"adopt": "false"})[0], 0)
        self.assertEqual(self.file()["max_working"], 4)  # another key is no conflict

    def test_a_file_that_cannot_be_read_or_written(self):
        self.write('{"max_working": 5,,}')
        raw = self.raw()
        code, said = self.set({"max_working": "6"})
        self.assertEqual(code, 1)
        self.assertIn("cannot be read", said)
        self.assertEqual(self.raw(), raw)
        self.write(WAS)
        real = self.c.save

        def full(p, *a):
            if p == self.c.CONFIG:
                raise OSError(28, "No space left on device")
            return real(p, *a)

        self.c.save = full
        code, said = self.set({"max_working": "6"})
        self.assertEqual(code, 1)
        self.assertIn("No space left", said)
        self.assertEqual(self.file(), WAS)

    def test_the_modules_have_a_switch(self):
        now, ran = {"jira": True, "on-call": True, "crew": True}, []

        def program(*a):
            ran.append(a)
            if a[0] == "list":
                return subprocess.CompletedProcess(
                    a,
                    0,
                    json.dumps(
                        [
                            {
                                "name": n,
                                "title": {"jira": "Jira: your open tickets"}.get(n, n),
                                "on": on,
                                "asks": n == "on-call",
                            }
                            for n, on in now.items()
                        ]
                    ),
                    "",
                )
            if a == ("off", "on-call"):
                return subprocess.CompletedProcess(a, 1, "", "An alert is in work.")
            now[a[1]] = a[0] == "on"
            return subprocess.CompletedProcess(a, 0, "", "")

        self.c.module_program = program
        f = self.form()
        raw = self.raw()
        self.assertEqual(
            (f["module:jira"]["label"], f["module:jira"]["help"], f["module:jira"]["value"]),
            ("Jira", "Your open tickets.", "true"),
        )
        self.assertIn("ask", f["module:on-call"])
        self.assertNotIn("ask", f["module:jira"])
        self.assertNotIn("module:crew", f)
        self.assertEqual(self.set({"module:jira": "false"}, {"module:jira": "true"})[0], 0)
        self.assertEqual(self.form()["module:jira"]["value"], "false")
        self.assertEqual(self.raw(), raw)
        code, said = self.set({"module:on-call": "false"})
        self.assertEqual(code, 1)
        self.assertIn("in work", said)
        ran.clear()
        [
            self.assertEqual(self.set(v, w)[0], 1)
            for v, w in (
                ({"module:crew": "false"}, {}),
                ({"module:jira": "x"}, {}),
                ({"module:jira": "true"}, {"module:jira": "true"}),
            )
        ]
        self.c.by_agent = lambda: True
        self.assertEqual(self.set({"module:jira": "true"})[0], 1)
        self.assertEqual({a[0] for a in ran}, {"list"})

    def test_no_other_service_is_named(
        self,
    ):  # those settings are in the modules, and what is left of them in the file stays
        self.assertFalse([k for k in self.c.FIELDS if re.search("slack|pr_|jira|mail", k)])
        self.set({"max_working": "4"})
        self.assertEqual(self.file()["slack_skip"], ["bot hub"])

    def test_effort_beside_its_model(self):
        f = self.form()
        self.assertEqual(
            (
                f["worker_effort"]["value"],
                f["worker_effort"]["beside"],
                f["worker_effort"]["options"][0],
                len(f["worker_effort"]["options"]),
            ),
            ("auto", "worker_model", ["auto", "Standard (medium)"], 6),
        )
        self.assertEqual(f["simple_effort"]["options"], [["auto", "Standard"]])  # a model it does not know
        raw = self.raw()
        code, said = self.set({"simple_effort": "low"})
        self.assertEqual((code, self.raw()), (1, raw))
        self.assertIn("does not have the level Low", said)
        self.assertEqual(self.set({"simple_effort": "low", "simple_model": "claude-haiku-5-5"})[0], 0)

    def test_effort_is_used_at_each_start(self):
        c, ran = self.c, []
        c.open_tab = lambda where, title, folder, argv, first=None: ran.append(argv) or "t1"
        c.trust = lambda f: None
        c.app = lambda *a, **k: None
        c.remote = lambda n: []

        def start(simple):
            with contextlib.redirect_stdout(io.StringIO()):
                c.cmd_start(
                    argparse.Namespace(
                        brief="b",
                        folder=self.d,
                        mkdir=False,
                        title=f"Job {len(ran)} {simple}",
                        customer="Acme",
                        overlap_ok=True,
                        worktree=False,
                        shared=True,
                        urgent=False,
                        ask="a",
                        model=None,
                        simple=simple,
                        web=False,
                    )
                )
            return ran[-1]

        self.set({"simple_model": "claude-haiku-5-5"})
        a = start(False)
        self.assertNotIn("--effort", a)
        self.assertEqual(a[a.index("--model") + 1], "claude-opus-5-6")  # as before the setting existed
        self.set({"worker_effort": "xhigh", "simple_effort": "low"})
        a, b = start(False), start(True)
        self.assertEqual([x[x.index("--effort") + 1] for x in (a, b)], ["xhigh", "low"])
        self.set({"worker_effort": "max"})
        for tid, want in (
            ("c1", None),
            ("c2", "xhigh"),
            ("c3", "low"),
        ):  # opened again: with its own, not with what is set now
            with c.state() as s:
                s["tasks"][tid].update(state="done", terminal=None)
            with contextlib.redirect_stdout(io.StringIO()):
                c.cmd_resume(argparse.Namespace(task=tid, focus=False))
            r = ran[-1]
            self.assertIn("--resume", r)
            self.assertEqual(r[r.index("--effort") + 1] if "--effort" in r else None, want)

    def test_one_list_for_both(self):
        mine = os.path.join(os.path.dirname(self.c.__file__), "claude_models.py")
        other = glob.glob(os.path.join(HERE, "..", "*", "oncall_agent", "claude_models.py"))
        for o in other:
            self.assertEqual(open(mine).read(), open(o).read())

    def test_saved_is_said_when_only_the_board_failed(self):
        def broken(s):
            raise KeyError("ended")

        self.c.render = broken
        self.assertEqual(self.set({"max_working": "6"})[0], 0)
        self.assertEqual(self.file()["max_working"], 6)

    def test_many_at_once_lose_nothing(self):
        keys = {
            "max_working": "7",
            "hands_off_minutes": "9",
            "away_hours": "8",
            "fetch_minutes": "6",
            "sort_minutes": "50",
        }
        run = f"import sys; sys.path.insert(0, {HERE + '/tests'!r}); import test_fetch as T, argparse; c = T.crew({self.d!r}); c.by_agent = lambda: False; c.main()"
        ps = [
            subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    run,
                    "act",
                    "--text=" + json.dumps({"values": {k: v}}),
                    "--",
                    "crew",
                    "-",
                    "settings",
                ],
                stdout=subprocess.DEVNULL,
            )
            for k, v in keys.items()
        ]
        self.assertEqual([p.wait(30) for p in ps], [0] * 5)
        d = self.file()
        self.assertEqual({k: str(d[k]) for k in keys}, keys)
        self.assertEqual(d["mine"], WAS["mine"])

    def test_the_form(self):
        f = self.form()
        self.assertEqual(f["simple_model"]["options"][-1], ["claude-odd-1"] * 2)  # by hand, not in the list
        self.write({**WAS, "max_working": 2})
        self.assertEqual(self.form()["max_working"]["value"], "2")

    def test_sort_off_keeps_the_rest(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.c.cmd_sort(argparse.Namespace(do="off"))
        self.assertEqual(self.file(), {**WAS, "sort": False})


if __name__ == "__main__":
    unittest.main(warnings="ignore")
