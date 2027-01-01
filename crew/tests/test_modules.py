"""python3 crew/tests/test_modules.py: which pages there are comes from the modules in Herdr's mods/, and what belongs to one user from config.json."""

import argparse, json, os, sys, tempfile, time, unittest
from test_fetch import crew


class T(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp())
        os.makedirs(f"{self.d}/view", exist_ok=True)
        self.c = crew(self.d)

    def mod(self, name, block):
        os.makedirs(f"{self.d}/mods/{name}", exist_ok=True)
        with open(f"{self.d}/mods/{name}/mod.json", "w") as f:
            f.write(block if isinstance(block, str) else json.dumps({"place": "none", "crew": block}))

    def conf(self, **k):
        with open(f"{self.d}/config.json", "w") as f:
            json.dump(k, f)

    def test_pages(self):
        self.mod("b", {"pages": [{"id": "two", "title": "Two", "icon": "x", "order": 20}]})
        self.mod("a", {"pages": [{"id": "one", "title": "One", "icon": "x", "order": 30, "words": "w"}, {"id": "bad"}]})
        self.mod("half", '{"crew": ')
        self.mod("odd", ["no"])
        self.mod("plain", None)
        self.assertEqual([(p["id"], p["mod"]) for p in self.c.show_pages()], [("two", "b"), ("one", "a")])
        at = f"{self.d}/view/pages.json"
        was = os.stat(at).st_mtime_ns
        self.c.show_pages()
        self.assertEqual(os.stat(at).st_mtime_ns, was)
        os.remove(f"{self.d}/mods/b/mod.json")
        self.c.show_pages()
        self.assertEqual([p["id"] for p in json.load(open(at))["pages"]], ["one"])
        os.remove(f"{self.d}/mods/a/mod.json")
        self.c.show_pages()
        self.assertEqual(len(json.load(open(at))["pages"]), 1)  # nothing to read: the last list stays

    LAYOUT = {
        "id": "root",
        "children": [
            {
                "id": "crew-body",
                "type": "stack",
                "active": "page-x",
                "children": [{"id": "crew-home"}, {"id": "crew-page"}],
            }
        ],
    }

    def test_a_page_of_its_own_gets_a_block_and_loses_it(self):
        self.c.LAYOUT = f"{self.d}/layout.json"
        self.c.save(self.c.LAYOUT, self.LAYOUT)
        body = lambda: self.c.load(self.c.LAYOUT, {})["children"][0]
        self.c.place_pages()
        self.assertEqual(len(body()["children"]), 2)  # no pages at all is a read that failed
        self.mod("orchestra", {"pages": [{"id": "inbox", "title": "Inbox", "icon": "x"}]})
        self.mod("m", {"pages": [{"id": "x", "title": "X", "icon": "x", "own": True}]})
        self.c.place_pages()
        self.assertEqual(body()["children"][-1], {"id": "page-x", "type": "block", "content": {"mod": "m"}})
        was = os.stat(self.c.LAYOUT).st_mtime_ns
        self.c.place_pages()
        self.assertEqual(os.stat(self.c.LAYOUT).st_mtime_ns, was)
        os.remove(f"{self.d}/mods/m/mod.json")
        self.c.place_pages()
        self.assertEqual(
            ([c["id"] for c in body()["children"]], body()["active"]), (["crew-home", "crew-page"], "crew-home")
        )

    def test_a_module_that_goes_loses_its_page_first(self):
        self.mod("m", {"pages": [{"id": "x", "title": "X", "icon": "x", "own": True}]})
        self.c.HOME = self.d
        at = f"{self.d}/.local/share/herdr-modules/mm"
        os.makedirs(at)
        for on, n in ((True, 1), (False, 0)):
            with open(f"{at}/record.json", "w") as f:
                json.dump({"on": on, "files": {f"{self.d}/mods/m/main.js": "1"}}, f)
            self.assertEqual(len(self.c.pages()), n)

    def test_a_bad_command_or_id_is_left_out(self):
        self.mod(
            "m",
            {
                "pages": [
                    {"id": "../x", "title": "X", "icon": "x"},
                    {
                        "id": "y",
                        "title": "Y",
                        "icon": "x",
                        "act": "rm -rf",
                        "points": ["a", 1],
                        "feed": "f",
                        "settings": {"read": ["a"]},
                        "status": ["a", "b"],
                    },
                ]
            },
        )
        p = self.c.pages()
        self.assertEqual(
            [(x["id"], "act" in x, "points" in x, "feed" in x, "settings" in x, x["status"]) for x in p],
            [("y", False, False, False, False, ["a", "b"])],
        )

    def test_what_is_wrong_in_a_module_is_named_and_the_others_go_on(self):
        import contextlib, io

        ok = {"id": "x", "title": "X", "icon": "x"}
        self.mod("good", {"version": 1, "pages": [{**ok, "rows": {"file": f"{self.d}/rows.json"}}]})
        self.mod("newer", {"version": 9, "pages": [{**ok, "id": "n"}]})
        self.mod("same", {"pages": [ok]})
        self.mod("taken", {"pages": [{**ok, "id": "board"}]})
        self.mod("typo", '{"crew": ')
        self.mod("key", {"pages": [{**ok, "id": "k", "feeed": 1, "act": "rm"}]})
        ps, bad = self.c.read_pages()
        self.assertEqual([p["id"] for p in ps], ["x", "k"])
        self.assertEqual(set(bad), {"newer", "same", "taken", "typo", "key"})
        self.assertIn("update crew", bad["newer"][0])
        self.assertEqual(len(bad["key"]), 2)
        with open(f"{self.d}/rows.json", "w") as f:
            json.dump({"open": [{"key": "A-1"}]}, f)
        with contextlib.redirect_stdout(io.StringIO()) as o:
            self.c.cmd_status(None)
            self.c.cmd_look(argparse.Namespace(page="x", do="list", ref=None)) if "ask" in ps[0] else None
        self.assertIn("! Module good: its rows: open 1: title is missing", o.getvalue())
        self.assertIn("! Module typo: mod.json cannot be read", o.getvalue())

    def test_open_points_of_two_modules_stay_apart(self):
        page = lambda i, **k: {"id": i, "title": i.title(), "icon": "x", "feed": {"file": f"{self.d}/{i}.json"}, **k}
        self.mod("a", {"pages": [page("oncall", left="Your shift")]})
        self.mod("b", {"pages": [page("garden")]})
        os.makedirs(f"{self.d}/journal", exist_ok=True)
        for i in ("oncall", "garden"):
            with open(f"{self.d}/{i}.json", "w") as f:
                json.dump({"points": [{"key": "1", "text": f"One of {i}"}, {"key": "2", "text": f"Two of {i}"}]}, f)
        self.c.feed_points()
        got = {(i["page"], i["title"]) for i in self.c.peek_state()["inbox"].values()}
        self.assertEqual(
            got,
            {
                ("oncall", "Your shift left these open: 2 open points"),
                ("garden", "Garden left these open: 2 open points"),
            },
        )

    def test_open_says_what_is_off(self):
        self.mod("orchestra", {"pages": [{"id": "inbox", "title": "Inbox", "icon": "x"}]})
        ran = []
        self.c.sh = lambda *a, **k: ran.append(a) or argparse.Namespace(returncode=0, stdout="", stderr="")
        self.c.cmd_open(argparse.Namespace(page="inbox"))
        self.assertEqual(ran, [("herdr-app", "do", "orchestra.inbox")])
        with self.assertRaises(SystemExit):
            self.c.cmd_open(argparse.Namespace(page="jira"))
        self.assertEqual(len(ran), 1)

    def tool(self, name, page, rows, inbox=True):
        """A module that reads: its program writes `rows` and says how it was called."""
        self.mod(
            name,
            {
                "pages": [
                    {
                        "id": page,
                        "title": name,
                        "icon": "x",
                        "own": True,
                        "read": ["/usr/bin/python3", "-I", "{mod}/tool.py", "read"],
                        "ask": ["/usr/bin/python3", "-I", "{mod}/tool.py"],
                        "rows": {"file": f"{self.d}/{name}.json", "inbox": inbox},
                    }
                ]
            },
        )
        with open(f"{self.d}/mods/{name}/tool.py", "w") as f:
            f.write(
                f"import json, sys\nif 'read' in sys.argv: json.dump({rows!r}, open({self.d + '/' + name + '.json'!r}, 'w'))\nelse: print(' '.join(sys.argv[1:]))\n"
            )

    def test_a_module_that_reads_brings_its_new_things_in_the_inbox(self):
        os.makedirs(f"{self.d}/journal", exist_ok=True)
        os.makedirs(f"{self.d}/logs", exist_ok=True)
        row = lambda k: {"key": k, "title": f"{k} T", "ask": "T", "who": "Kim", "link": "u"}
        inbox = lambda: [(i["source"], i["key"], i["state"]) for i in self.c.peek_state().get("inbox", {}).values()]
        self.tool("list", "l", {"open": [row("A-1")]})
        self.tool("quiet", "q", {"open": [row("Q-1")]}, inbox=False)
        self.assertEqual(self.c.fetch(None), {})
        self.assertEqual(inbox(), [])  # what was there at the first read is no news
        self.tool("list", "l", {"open": [row("A-1"), row("A-2")]})
        self.c.fetch(None)
        self.assertEqual(inbox(), [("l", "A-2", "open")])
        self.tool("list", "l", {"open": [row("A-1")]})
        self.c.fetch(None)
        self.assertEqual(inbox(), [("l", "A-2", "done elsewhere")])
        self.assertEqual(set(self.c.load(f"{self.d}/view/sources.json", {})["at"]), {"l", "q"})
        os.remove(f"{self.d}/mods/list/tool.py")
        self.assertEqual(set(self.c.fetch(None)), {"l"})
        self.assertEqual(len(inbox()), 1)

    def test_the_orchestrator_asks_the_module(self):
        import contextlib, io

        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as e:
            self.c.cmd_prs(argparse.Namespace(mine=False, old=False, search=None))
        self.assertIn("off or not installed", e.getvalue())
        self.tool("p", "prs", {})
        self.tool("j", "jira", {})
        with contextlib.redirect_stdout(io.StringIO()) as o:
            self.c.cmd_prs(argparse.Namespace(mine=True, old=False, search="x"))
            self.c.cmd_detail(argparse.Namespace(kind="diff", ref="u", account="me", json=False))
            self.c.cmd_detail(argparse.Namespace(kind="jira", ref="A-1", account=None, json=True))
        self.assertEqual(
            o.getvalue().splitlines(), ["list --mine --search=x", "diff --account=me -- u", "show --json -- A-1"]
        )

    def test_costs_and_limits_come_from_the_module_that_has_them(self):
        os.makedirs(f"{self.d}/journal", exist_ok=True)
        view = lambda n: self.c.load(f"{self.d}/view/{n}.json", {})
        self.c.cmd_cost(None)
        self.assertEqual((view("costs"), self.c.limits()), ({"tasks": {}}, []))
        self.tool("u", "usage", {"limits": [{"name": "5h", "used": 31, "resets": "3pm"}]}, inbox=False)
        p = f"{self.d}/mods/u/mod.json"
        d = self.c.load(p, {})
        d["crew"]["pages"][0].update(cost=["/usr/bin/python3", "-I", "{mod}/cost.py"])
        d["crew"]["pages"][0]["rows"]["limits"] = True
        self.c.save(p, d)
        with open(f"{self.d}/mods/u/cost.py", "w") as f:
            f.write(
                f"import json, sys\nd = json.load(sys.stdin); json.dump(d, open({self.d + '/asked.json'!r}, 'w')); print(json.dumps({{'items': {{'main': 2, 'c1': 1.5}}, 'today': 3.5}}))\n"
            )
        tasks = {
            "c1": {"id": "c1", "title": "Import", "customer": "Acme", "session": "s1", "state": "active"},
            "c2": {
                "id": "c2",
                "title": "Old",
                "customer": "Acme",
                "session": "s2",
                "state": "closed",
                "ended": time.time(),
            },
            "c3": {"id": "c3", "title": "Older", "customer": "Acme", "session": "s3", "state": "closed", "ended": 1},
        }
        self.c.peek_state = lambda: {"tasks": tasks, "mains": [{"session": "m1"}]}
        self.c.cmd_cost(None)
        self.assertEqual(view("costs"), {"tasks": {"c1": 1.5}, "today": 3.5, "main": 2, "sort": 0})
        asked = self.c.load(f"{self.d}/asked.json", {})["items"]
        self.assertEqual(
            [(x["id"], x["sessions"], x.get("group")) for x in asked],
            [("main", ["m1"], "Today"), ("c1", ["s1"], "Open tasks"), ("c2", ["s2"], None)],
        )
        self.c.read_module(self.c.pages()[0])
        self.assertEqual(self.c.limits()[0]["used"], 31)

    def test_trust_only_where_the_user_said(self):
        own = [f"{self.c.HOME}/.config/herdr-app", self.c.ROOT]
        self.assertEqual(self.c.trusted(), own)
        self.conf(trusted_folders=["~/Work/", "", "~", "/"])
        self.assertEqual(self.c.trusted(), [f"{self.c.HOME}/Work", *own])

    def test_messages_come_in_once_and_the_newest_of_a_thread_stays(self):
        [os.makedirs(f"{self.d}/{x}", exist_ok=True) for x in ("journal", "logs")]
        msg = lambda k, ts, th="T1", **m: {
            "key": k,
            "title": f"Text {k}",
            "thread": ["C1", th],
            "ts": ts,
            "name": "Kim",
            "place": "#x",
            "md": f"Text {k}",
            "link": "https://example.com/1",
            **m,
        }
        box = lambda: [(i["key"], i["state"]) for i in self.c.peek_state().get("inbox", {}).values()]
        give = lambda *news, ended=(), **k: (
            self.tool("m", "slack", {"news": list(news), "ended": list(ended), **k}),
            self.c.fetch(None),
        )[1]
        old = {"slack": 50.5, "slack_groups": {"S1": 9.5}}
        with self.c.state() as s:
            s["seen"] = dict(old)
            self.c.add_item(
                s, "slack", "Before", key="C1/0", thread=["C1", "T0"], ts=40
            )  # as a crew before version 1.4.0 left it
        give(msg("a", 60))
        self.assertEqual(box(), [("C1/0", "open"), ("a", "open")])
        give(msg("a", 60), msg("b", 70))
        self.assertEqual(box(), [("C1/0", "open"), ("b", "open")], "the newer one takes its place")
        give(msg("b", 70), msg("c", 80, groups=["ops"]))
        self.assertEqual(box()[1], ("b", "open"), "one to a group does not replace one to the user")
        self.assertEqual(len(box()), 3)
        give(msg("b", 70))
        self.assertEqual(box()[1], ("b", "open"), "a message that is no longer listed is still open")
        with self.c.state() as s:
            s["inbox"]["i2"].update(state="answered", ended=int(time.time()))
        give(msg("b", 70), msg("c", 80))
        self.assertEqual(box()[1], ("b", "answered"), "what was settled stays settled")
        give(
            ended=[
                {"thread": ["C1", "T0"], "ts": 45, "how": "you replied"},
                {"thread": ["C1", "T1"], "ts": 75, "how": "you replied"},
            ]
        )
        self.assertEqual(box(), [("C1/0", "you replied"), ("b", "answered"), ("c", "open")])
        s = self.c.peek_state()["seen"]
        self.assertEqual((s["slack"], s["slack_groups"]), (80, old["slack_groups"]))
        self.assertEqual(
            give(msg("c", 80), warn="only a part"), {"slack": "only a part"}
        )  # an older crew goes on from there after an undo

    def checker(self, answer, page="drafts", **more):
        self.mod(
            page,
            {
                "pages": [
                    {
                        "id": page,
                        "title": page,
                        "icon": "x",
                        "hidden": True,
                        "check": {
                            "run": ["/usr/bin/python3", "-I", "{mod}/c.py"],
                            "done": ["/usr/bin/python3", "-I", "{mod}/c.py", "done"],
                            "after": ["slack"],
                        },
                        **more,
                    }
                ]
            },
        )
        with open(f"{self.d}/mods/{page}/c.py", "w") as f:
            f.write(
                f"import json, sys\nd = json.load(sys.stdin); json.dump(d, open({self.d + '/asked.json'!r}, 'w'))\n{answer}\n"
            )

    def test_a_check_clears_items_and_settles_points(self):
        [os.makedirs(f"{self.d}/{x}", exist_ok=True) for x in ("journal", "logs")]
        c = self.c
        with c.state() as s:
            s["tasks"]["c1"] = {"id": "c1", "title": "T", "customer": "A", "state": "closed", "ended": 1}
            [c.add_item(s, "slack", "x", key=f"C/{n}", thread=["C", str(n)], ts=1) for n in range(3)]
            s["inbox"]["i2"]["keep"] = True
            s["loose"] = {
                "l1": {
                    "id": "l1",
                    "task": "c1",
                    "customer": "A",
                    "title": "T",
                    "text": "Unsent draft",
                    "unsent": True,
                    "draft": None,
                    "links": [],
                    "state": "open",
                    "ts": 1,
                    "log": [],
                    "ended": None,
                    "why": "",
                }
            }
        self.checker(
            "print(json.dumps({'clear': {'i1': 'merged', 'i2': 'merged', 'i9': 'x'}, 'points': {'l1': {'draft': {'id': 'D1'}, 'link': 'https://x/1', 'sent': 5}}, 'error': 'Gmail: no login'}))"
        )
        self.assertEqual(c.fetch(None), {})
        s = c.peek_state()
        self.assertEqual([i["state"] for i in s["inbox"].values()], ["cleared", "open", "open"])
        self.assertEqual(s["inbox"]["i1"]["cleared"], "merged")
        l = s["loose"]["l1"]
        self.assertEqual((l["state"], l["links"], l["draft"]), ("sent", ["https://x/1"], {"id": "D1"}))
        asked = c.load(f"{self.d}/asked.json", {})
        self.assertEqual(
            ([i["id"] for i in asked["items"]], asked["points"][0]["text"]), (["i1", "i2", "i3"], "Unsent draft")
        )
        errors = lambda: c.load(f"{self.d}/view/sources.json", {})["errors"]
        self.assertEqual(errors(), {"drafts check": "Gmail: no login"})
        self.checker("print('{}')")
        c.fetch(None)
        self.assertEqual(errors(), {})
        self.checker("sys.exit('broken')")
        c.fetch(None)
        self.assertEqual(errors(), {"drafts check": "broken"})
        self.assertEqual(len(c.peek_state()["inbox"]), 3)
        import shutil

        shutil.rmtree(f"{self.d}/mods/drafts")
        self.mod("z", {"pages": [{"id": "z", "title": "z", "icon": "x"}]})
        c.fetch(None)
        self.assertEqual(errors(), {}, "a module that is off leaves no error")

    def test_a_check_starts_one_task_for_its_items(self):
        import contextlib, io

        c = self.c
        [os.makedirs(f"{self.d}/{x}", exist_ok=True) for x in ("journal", "logs")]
        ran = []
        c.launch = ran.append
        with c.state() as s:
            [c.add_item(s, "slack", "x", key=f"C/{n}", thread=["C", str(n)], ts=1) for n in range(2)]
        work = lambda k: (
            f"print(json.dumps({{'start': {{'title': 'Review', 'ask': 'a', 'brief': 'b', 'folder': {self.d + '/work'!r}, 'items': {{'i1': 'C/0', 'i2': {k!r}}}, 'prs': ['u']}}}}))"
        )
        self.checker(work("C/9"), page="prs")
        c.fetch(None)
        self.assertEqual(ran, [], "an item that changed meanwhile: the next check asks again")
        self.checker(work("C/1"), page="prs")
        c.fetch(None)
        c.fetch(None)
        self.assertEqual(ran, ["c1"])
        t = c.peek_state()["tasks"]["c1"]
        self.assertEqual((t["kind"], t["items"], t["prs"], t["title"]), ("prs", ["i1", "i2"], ["u"], "Review"))
        self.checker(
            "print(json.dumps({'why': 'x#1 merged', 'note': ', check mark added', 'say': 'Check mark confirmed.'})) if 'done' in sys.argv else print('{}')",
            page="prs",
        )
        a = argparse.Namespace(item="i1", pr=[], dry_run=False)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as e:
            c.cmd_pr_done(a)
        self.assertIn("Only the pull request worker", e.getvalue())
        os.environ["HC_TERMINAL_ID"] = "t7"
        self.addCleanup(os.environ.pop, "HC_TERMINAL_ID", None)
        with c.state() as s:
            s["tasks"]["c1"]["terminal"] = "t7"
        with contextlib.redirect_stdout(io.StringIO()) as o:
            c.cmd_pr_done(a)
        self.assertIn("Check mark confirmed", o.getvalue())
        self.assertEqual(c.peek_state()["inbox"]["i1"]["state"], "answered")


if __name__ == "__main__":
    unittest.main()
