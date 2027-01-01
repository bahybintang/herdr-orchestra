"""python3 tests/test_module.py: ./module with a small module of its own, in a home of its own. It never reaches the user's Herdr or login items."""

import glob, json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text if isinstance(text, str) else json.dumps(text))


def read(path):
    with open(path) as f:
        return f.read()


class T(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.home, self.repo = os.path.realpath(tempfile.mkdtemp()), os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        self.addCleanup(shutil.rmtree, self.repo)
        self.env = {**os.environ, "HOME": self.home, "PYTHONDONTWRITEBYTECODE": "1"}
        [self.env.pop(k, None) for k in ("HERDR_APP_HOME", "CREW_HOME")]
        self.app = f"{self.home}/.config/herdr-app"
        self.mod = f"{self.app}/mods/hello"
        self.src = f"{self.repo}/modules/hello"
        shutil.copy(f"{HERE}/module", self.repo)
        put(f"{self.src}/mods/hello/main.js", "one")
        put(f"{self.src}/mods/hello/icons/a.svg", "<svg/>")
        put(f"{self.src}/mods/hello/mod.json", {"place": "none", "crew": {"pages": []}})
        put(f"{self.src}/keys.json", {"global": {"cmd-1": "hello.open", "cmd-2": "hello.shut"}})
        put(f"{self.src}/tool", "#!/bin/sh\n")
        put(f"{self.src}/config.example.json", {"a": 1})
        put(
            f"{self.src}/module.json",
            {
                "title": "Hello",
                "files": {"tool": "{home}/.hello/tool"},
                "once": {"config.example.json": "{home}/.hello/config.json"},
                "links": {"{home}/.local/bin/hello": "{home}/.hello/tool"},
            },
        )
        self.layout = {
            "id": "root",
            "type": "row",
            "children": [
                {
                    "id": "body",
                    "type": "stack",
                    "active": "hello-page",
                    "children": [
                        {"id": "main", "type": "block", "content": {"tab": "active"}},
                        {"id": "hello-page", "type": "block", "content": {"mod": "hello"}, "size": {"px": 9}},
                    ],
                }
            ],
        }
        put(f"{self.app}/keys.json", {"global": {"cmd-2": "mine", "cmd-3": "too"}, "mod:x": {"a": "b"}})
        put(f"{self.app}/layouts/own.json", self.layout)

    def run_(self, *a, ok=True):
        r = subprocess.run([sys.executable, f"{self.repo}/module", *a], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def keys(self):
        return json.loads(read(f"{self.app}/keys.json"))

    def tree(self):
        out = {}
        for d, _, fs in os.walk(self.home):
            if "herdr-modules" in d:
                continue
            for f in fs:
                p = os.path.join(d, f)
                out[p] = read(p)
        return out

    def test_install_off_on(self):
        said = self.run_("install", "hello")
        self.assertEqual(read(f"{self.mod}/main.js"), "one")
        self.assertTrue(os.path.islink(f"{self.home}/.local/bin/hello"))
        self.assertIn("cmd-2 (mine)", said)
        self.assertEqual(self.keys()["global"], {"cmd-1": "hello.open", "cmd-2": "mine", "cmd-3": "too"})
        put(f"{self.home}/.hello/config.json", {"a": 2})
        before = self.tree()
        self.assertIn(" on ", self.run_("list"))
        self.run_("off", "hello")
        self.assertFalse(os.path.exists(self.mod))
        self.assertEqual(self.keys(), {"global": {"cmd-2": "mine", "cmd-3": "too"}, "mod:x": {"a": "b"}})
        d = json.loads(read(f"{self.app}/layouts/own.json"))
        self.assertEqual(
            ([c["id"] for c in d["children"][0]["children"]], d["children"][0]["active"]), (["main"], "main")
        )
        self.assertEqual(json.loads(read(f"{self.home}/.hello/config.json")), {"a": 2})
        self.assertIn("off", self.run_("list"))
        self.run_("off", "hello")
        self.assertIn("is off", self.run_("install", "hello", ok=False))
        self.run_("on", "hello")
        after = self.tree()
        lay = f"{self.app}/layouts/own.json"
        a, b = json.loads(before.pop(lay)), json.loads(after.pop(lay))
        self.assertEqual(a["children"][0]["children"], b["children"][0]["children"])
        self.assertEqual(
            {k: json.loads(v) if k.endswith(".json") else v for k, v in before.items()},
            {k: json.loads(v) if k.endswith(".json") else v for k, v in after.items()},
        )
        self.run_("on", "hello")

    def test_on_and_off_without_the_repo(self):
        self.run_("install", "hello")
        shutil.rmtree(self.repo)
        program = [sys.executable, f"{self.home}/.local/share/herdr-modules/program/module"]
        go = lambda *a: subprocess.run([*program, *a], env=self.env, capture_output=True, text=True)
        self.assertEqual(
            json.loads(go("list", "--json").stdout),
            [{"name": "hello", "title": "Hello", "version": None, "on": True, "asks": False}],
        )
        self.assertEqual(go("off", "hello").returncode, 0)
        self.assertFalse(os.path.exists(self.mod))
        self.assertFalse(json.loads(go("list", "--json").stdout)[0]["on"])
        self.assertEqual(go("on", "hello").returncode, 0)
        self.assertTrue(os.path.exists(f"{self.mod}/main.js"))
        self.assertIn("in the repository", go("install", "hello").stderr)
        self.assertTrue(os.path.exists(f"{self.mod}/main.js"))
        self.assertEqual(go("remove", "hello").returncode, 0)
        self.assertEqual(json.loads(go("list", "--json").stdout), [])
        os.makedirs(self.repo)

    def test_an_update_and_the_way_back(self):
        self.run_("install", "hello")
        put(f"{self.home}/.hello/config.json", {"a": 2})
        before = self.tree()
        put(f"{self.src}/mods/hello/main.js", "two")
        put(f"{self.src}/mods/hello/new.js", "n")
        os.remove(f"{self.src}/mods/hello/icons/a.svg")
        said = self.run_("install", "hello")
        self.assertEqual(
            (
                read(f"{self.mod}/main.js"),
                os.path.exists(f"{self.mod}/new.js"),
                os.path.exists(f"{self.mod}/icons/a.svg"),
            ),
            ("two", True, False),
        )
        self.assertEqual(json.loads(read(f"{self.home}/.hello/config.json")), {"a": 2})
        subprocess.run(["sh", said.split("To go back: sh ")[1].strip()], check=True, capture_output=True)
        self.assertEqual(self.tree(), before)

    def test_what_became_a_module_of_its_own_comes_along(self):
        names = ("part", "chat", "left", "page")
        [
            put(f"{self.repo}/modules/{n}/{p}", t)
            for n in names
            for p, t in (
                (f"mods/{n}/main.js", n),
                (f"mods/{n}/mod.json", {"place": "none"}),
                ("module.json", {"title": n}),
            )
        ]
        here = lambda: [n for n in names if os.path.exists(f"{self.app}/mods/{n}")]
        put(f"{self.repo}/VERSION", "1.0.0")
        self.run_("install", "hello")
        put(f"{self.home}/.crew/config.json", {"space": "T1"})
        was = self.tree()
        d = json.loads(read(f"{self.src}/module.json"))
        put(
            f"{self.src}/module.json",
            {
                **d,
                "moved_out": {
                    "1.4.0": {
                        "part": {},
                        "chat": {"set": "space", "not_off": "chat"},
                        "left": {"set": "nothing"},
                        "page": {"only_if_on": True},
                    }
                },
            },
        )
        put(f"{self.repo}/VERSION", "1.4.0")
        said = self.run_("install", "hello")
        self.assertEqual(here(), ["part", "chat"])
        self.assertNotIn(" 1.0.0", self.run_("list"))
        undo = said.split("To go back: sh ")[-1].split()[0]
        subprocess.run(["sh", undo], env=self.env, check=True, capture_output=True)
        self.assertEqual(self.tree(), was)
        self.run_("install", "page")
        put(f"{self.home}/.crew/config.json", {"space": "T1", "chat": False})
        self.run_("install", "hello")
        self.assertEqual(here(), ["part", "page"])
        self.run_("remove", "part")
        self.run_("install", "hello")
        self.assertEqual(here(), ["page"], "only once: what the user took away stays away")

    def test_old_ways_back_are_forgotten(self):
        self.run_("install", "hello")
        b = f"{self.home}/.local/share/herdr-modules/backup"
        mine = f"{b}/hello-20200101-000000"
        others = [f"{b}/{x}" for x in ("data-20200101-000000", "hello-two-20200101-000000", "hello-notes")]
        [os.makedirs(x) for x in (mine, *others)]
        [os.makedirs(f"{b}/hello-2020010{n}-000000") for n in range(2, 6)]
        self.run_("install", "hello")
        left = [x for x in sorted(os.listdir(b)) if x.startswith("hello-2")]
        self.assertEqual(len(left), 5)
        self.assertFalse(os.path.exists(mine))
        self.assertTrue(all(map(os.path.exists, others)), "only this module's own")
        self.run_("install", "hello")
        self.assertEqual(len([x for x in os.listdir(b) if x.startswith("hello-2")]), 5)

    def test_a_new_install_brings_nothing_along(self):
        put(f"{self.repo}/modules/part/mods/part/main.js", "x")
        put(f"{self.repo}/modules/part/module.json", {"title": "x"})
        d = json.loads(read(f"{self.src}/module.json"))
        put(f"{self.src}/module.json", {**d, "moved_out": {"1.4.0": {"part": {}}}})
        put(f"{self.repo}/VERSION", "1.4.0")
        self.run_("install", "hello")
        self.assertFalse(os.path.exists(f"{self.app}/mods/part"))

    def test_an_install_that_was_cut_off_can_be_run_again(self):
        put(f"{self.repo}/VERSION", "1.0.0")
        self.run_("install", "hello")
        self.assertIn("1.0.0", self.run_("list"))
        was = self.tree()
        put(f"{self.repo}/VERSION", "2.0.0")
        self.assertIn("(here: 2.0.0", self.run_("list"))
        put(f"{self.src}/mods/hello/icons/a.svg", "<svg>new</svg>")
        put(f"{self.src}/mods/hello/main.js", "two")
        os.makedirs(f"{self.mod}/main.js.new/x")  # the copy of main.js fails, the picture is there already
        said = self.run_("install", "hello", ok=False)
        self.assertIn("stopped half-way", said)
        self.assertEqual((read(f"{self.mod}/icons/a.svg"), read(f"{self.mod}/main.js")), ("<svg>new</svg>", "one"))
        self.assertIn("half installed", self.run_("list"))
        undo = said.split("go back: sh ")[1].split()[0]
        shutil.rmtree(f"{self.mod}/main.js.new")
        self.run_("install", "hello")
        self.assertEqual(read(f"{self.mod}/main.js"), "two")
        self.assertNotIn("half", self.run_("list"))
        self.assertNotIn("here:", self.run_("list"))
        subprocess.run(["sh", undo], env=self.env, check=True, capture_output=True)
        self.assertEqual({k: v for k, v in self.tree().items() if "main.js.new" not in k}, was)

    def test_your_own_change_still_stops_an_install_after_a_cut_off_one(self):
        self.run_("install", "hello")
        put(f"{self.src}/mods/hello/main.js", "two")
        os.makedirs(f"{self.mod}/main.js.new/x")
        self.run_("install", "hello", ok=False)
        shutil.rmtree(f"{self.mod}/main.js.new")
        put(f"{self.mod}/main.js", "mine")
        self.assertIn("were changed after", self.run_("install", "hello", ok=False))
        self.assertEqual(read(f"{self.mod}/main.js"), "mine")

    def test_one_at_a_time(self):
        import fcntl

        at = f"{self.home}/.local/share/herdr-modules/.lock"
        put(at, "")
        own = open(at, "w")
        fcntl.flock(own, fcntl.LOCK_EX)
        self.assertIn("at work", self.run_("install", "hello", ok=False))
        own.close()
        self.run_("install", "hello")

    def test_a_change_where_it_runs_is_not_lost(self):
        self.run_("install", "hello")
        put(f"{self.mod}/main.js", "by hand")
        self.assertIn("main.js", self.run_("install", "hello", ok=False))
        self.assertEqual(read(f"{self.mod}/main.js"), "by hand")
        self.run_("pull", "hello")
        self.assertEqual(read(f"{self.src}/mods/hello/main.js"), "by hand")
        self.assertEqual(self.run_("pull", "hello")[:2], "0 ")
        self.run_("install", "hello", "--force")

    def test_remove_keeps_settings_and_a_copy(self):
        self.run_("install", "hello")
        self.run_("remove", "hello")
        self.assertEqual(sorted(os.listdir(f"{self.home}/.hello")), ["config.json"])
        self.assertFalse(os.path.lexists(f"{self.home}/.local/bin/hello"))
        self.assertTrue(glob.glob(f"{self.home}/.local/share/herdr-modules/backup/hello-*/*kept*"))
        self.assertIn("not installed", self.run_("list"))
        self.run_("install", "hello")

    def test_a_module_with_a_part_outside_herdr(self):
        a = json.loads(read(f"{self.src}/module.json")) | {
            "needs": "{home}/.hello/program",
            "may_stop": ["{home}/.hello/program"],
            "services": {"x.hello.minute": None},
            "made": ["{home}/.hello/app"],
        }
        put(f"{self.src}/module.json", a)
        put(
            f"{self.src}/install.sh",
            'echo "installing $*"\n[ "$1" = fail ] && exit 1\n[ "$1" = first ] && exit 0\nmkdir -p "$HOME/.hello/app" "$HOME/Library/LaunchAgents"\necho x >"$HOME/.hello/app/a"\necho plist >"$HOME/Library/LaunchAgents/x.hello.minute.plist"\nprintf "#!/bin/sh\\n[ ! -e $HOME/busy ] || { echo It is at work. >&2; exit 1; }\\n" >"$HOME/.hello/program"\nchmod +x "$HOME/.hello/program"\n',
        )
        job = f"{self.home}/Library/LaunchAgents/x.hello.minute.plist"
        self.run_("install", "hello", "fail", ok=False)
        self.assertFalse(os.path.exists(self.mod))
        self.assertIn("run this again", self.run_("install", "hello", "first"))
        self.assertFalse(os.path.exists(self.mod))
        self.assertIn("installing on-demand", self.run_("install", "hello", "on-demand"))
        self.assertTrue(os.path.exists(self.mod))
        before = self.tree()
        put(f"{self.home}/busy", "")
        self.assertIn("at work", self.run_("off", "hello", ok=False))
        self.assertEqual(self.tree(), before | {f"{self.home}/busy": ""})
        os.remove(f"{self.home}/busy")
        self.run_("off", "hello")
        self.assertFalse(os.path.exists(job))
        self.run_("on", "hello")
        self.assertEqual(read(job), "plist\n")
        self.run_("remove", "hello")
        self.assertEqual((os.path.exists(f"{self.home}/.hello/app"), os.path.exists(job)), (False, False))
        self.assertTrue(os.path.exists(f"{self.home}/.hello/config.json"))

    def test_the_page_of_another_module_stays_in_the_layout(self):
        lay = lambda *more: {
            "id": "root",
            "children": [
                {"id": "body", "type": "stack", "active": "a", "children": [{"id": "a", "type": "block"}, *more]}
            ],
        }
        page = {"id": "page-x", "type": "block", "content": {"mod": "x"}}
        put(f"{self.src}/layouts/l.json", lay())
        a = json.loads(read(f"{self.src}/module.json"))
        a["files"]["layouts/l.json"] = "{app}/layouts/l.json"
        put(f"{self.src}/module.json", a)
        at = f"{self.app}/layouts/l.json"
        self.run_("install", "hello")
        put(at, lay(page))
        self.run_("install", "hello")
        self.assertEqual(json.loads(read(at)), lay(page))
        self.run_("pull", "hello")
        self.assertEqual(json.loads(read(f"{self.src}/layouts/l.json")), lay())

    def test_a_name_taken_while_it_was_off(self):
        self.run_("install", "hello")
        self.run_("off", "hello")
        put(f"{self.mod}/main.js", "another")
        self.assertIn("Something else", self.run_("on", "hello", ok=False))
        self.assertEqual(read(f"{self.mod}/main.js"), "another")

    def test_a_broken_file_changes_nothing(self):
        put(f"{self.app}/keys.json", "{oops")
        self.assertIn("not valid JSON", self.run_("install", "hello", ok=False))
        self.assertFalse(os.path.exists(self.mod))

    def test_a_layout_keeps_its_terminal(self):
        lay = {"id": "root", "children": [{"id": "chat", "type": "block", "content": {"terminal": "t0"}}]}
        put(f"{self.src}/layouts/l.json", lay)
        a = json.loads(read(f"{self.src}/module.json"))
        a["files"]["layouts/l.json"] = "{app}/layouts/l.json"
        put(f"{self.src}/module.json", a)
        self.run_("install", "hello")
        at = f"{self.app}/layouts/l.json"
        lay["children"][0]["content"]["terminal"] = "t77"
        put(at, lay)
        lay["width"] = 3
        put(
            f"{self.src}/layouts/l.json",
            lay | {"children": [{"id": "chat", "type": "block", "content": {"terminal": "t0"}}]},
        )
        self.run_("install", "hello")
        self.assertEqual(json.loads(read(at)), lay)

    def test_the_first_terminal_is_no_change_by_hand(self):
        start = {"id": "chat", "type": "block", "content": {"mod": "hello", "props": {"role": "start"}}}
        put(f"{self.src}/layouts/l.json", {"id": "root", "children": [start]})
        a = json.loads(read(f"{self.src}/module.json"))
        a["files"]["layouts/l.json"] = "{app}/layouts/l.json"
        put(f"{self.src}/module.json", a)
        self.run_("install", "hello")
        at = f"{self.app}/layouts/l.json"
        self.assertEqual(json.loads(read(at))["children"][0], start)
        put(at, {"id": "root", "children": [{**start, "content": {"terminal": "t5"}}]})
        self.run_("install", "hello")
        self.assertEqual(json.loads(read(at))["children"][0]["content"], {"terminal": "t5"})
        self.run_("pull", "hello")
        self.assertEqual(json.loads(read(f"{self.src}/layouts/l.json"))["children"][0], start)

    def test_new_names_lose_nothing(self):
        lay = lambda mod, theme: {
            "id": "root",
            "theme": {"light": "paper", "dark": theme},
            "children": [
                {
                    "id": "body",
                    "type": "stack",
                    "active": "a",
                    "children": [{"id": "a", "type": "block", "content": {"mod": mod}}],
                },
                {"id": "chat", "type": "block", "content": {"mod": mod, "props": {"role": "start"}}},
            ],
        }
        os.remove(f"{self.app}/layouts/own.json")
        put(f"{self.src}/layouts/old.json", lay("hello", "old-dark"))
        put(f"{self.src}/themes/old-dark.json", {"background": "#000000"})
        put(f"{self.src}/keys.json", {"layout:old": {"cmd-1": "hello.open"}, "mod:hello": {"escape": "hello.esc"}})
        put(f"{self.app}/shared.json", {"layout": "mine"})
        put(f"{self.app}/layouts/mine.json", {"id": "root"})
        self.run_("install", "hello")
        # what the user does with it
        d = lay("hello", "old-dark")
        d["children"][1]["content"] = {"terminal": "t7"}
        d["children"][0]["children"].append({"id": "page-x", "type": "block", "content": {"mod": "x"}})
        d["children"][0]["active"] = "page-x"
        put(f"{self.app}/layouts/old.json", d)
        put(
            f"{self.app}/layouts/.state/old.json",
            {"nodes": {"a": {"size": {"px": 372.0}}}, "theme": {"dark": "old-dark"}},
        )
        put(f"{self.app}/shared.json", {"layout": "old", "x": 1})
        put(f"{self.app}/settings.json", {"zoom": 1.2, "layouts": {"old": {"gap": "4"}, "main": {"b": "c"}}})
        put(f"{self.app}/data/hello/store.json", {"shut": "a"})
        put(
            f"{self.app}/layouts/two.json",
            {"id": "r", "theme": "old-dark", "children": [{"id": "h", "content": {"mod": "hello"}}]},
        )
        k = self.keys()
        k["layout:old"]["cmd-9"] = "hello.more"
        k["global"]["cmd-8"] = {"command": "mod.open", "args": {"name": "hello"}}
        put(f"{self.app}/keys.json", k)
        before = self.tree()
        # the next version, in which all of it is called something else
        for a, b in (("mods/hello", "mods/hi"), ("themes/old-dark.json", "themes/new.json")):
            os.rename(f"{self.src}/{a}", f"{self.src}/{b}")
        os.remove(f"{self.src}/layouts/old.json")
        put(f"{self.src}/layouts/new.json", lay("hi", "new"))
        put(f"{self.src}/layouts/new.svg", "<svg/>")
        put(f"{self.src}/keys.json", {"layout:new": {"cmd-1": "hi.open"}, "mod:hi": {"escape": "hi.esc"}})
        a = json.loads(read(f"{self.src}/module.json")) | {
            "leave_layout": True,
            "renamed": {"layouts": {"old": "new"}, "themes": {"old-dark": "new"}, "mods": {"hello": "hi"}},
        }
        put(f"{self.src}/module.json", a)
        said = self.run_("install", "hello")
        at = lambda p: json.loads(read(f"{self.app}/{p}"))
        want = lay("hi", "new")
        want["children"][1]["content"] = {"terminal": "t7"}
        want["children"][0]["children"].append({"id": "page-x", "type": "block", "content": {"mod": "x"}})
        want["children"][0]["active"] = "page-x"
        self.assertEqual(at("layouts/new.json"), want)
        self.assertEqual(
            at("layouts/.state/new.json"), {"nodes": {"a": {"size": {"px": 372.0}}}, "theme": {"dark": "new"}}
        )
        self.assertEqual(at("shared.json"), {"layout": "new", "x": 1})
        self.assertEqual(at("settings.json"), {"zoom": 1.2, "layouts": {"new": {"gap": "4"}, "main": {"b": "c"}}})
        self.assertEqual(at("data/hi/moved.json"), {"shut": "a"})
        self.assertEqual(
            self.keys(),
            {
                "global": {"cmd-2": "mine", "cmd-3": "too", "cmd-8": {"command": "mod.open", "args": {"name": "hi"}}},
                "mod:x": {"a": "b"},
                "layout:new": {"cmd-1": "hi.open", "cmd-9": "hi.more"},
                "mod:hi": {"escape": "hi.esc"},
            },
        )
        self.assertEqual(
            at("layouts/two.json"), {"id": "r", "theme": "new", "children": [{"id": "h", "content": {"mod": "hi"}}]}
        )
        self.assertEqual(
            [
                p
                for p in self.tree()
                if "/old" in p.replace(self.home, "") or "/hello/" in p.split("herdr-app")[-1] and "herdr-app" in p
            ],
            [],
        )
        self.assertEqual(
            json.loads(read(f"{self.home}/.local/share/herdr-modules/hello/record.json"))["before"], "mine"
        )
        after = self.tree()
        self.run_("install", "hello")
        self.assertEqual(self.tree(), after)
        subprocess.run(["sh", said.split("To go back: sh ")[1].strip()], check=True, capture_output=True)
        self.assertEqual(
            {p: json.loads(v) if p.endswith("shared.json") else v for p, v in self.tree().items()},
            {p: json.loads(v) if p.endswith("shared.json") else v for p, v in before.items()},
        )

    def test_the_page_alone(self):
        put(f"{self.src}/install.sh", "exit 1\n")
        self.run_("install", "hello", ok=False)
        self.run_("install", "hello", "--page")
        self.assertTrue(os.path.exists(f"{self.mod}/main.js"))

    def test_words_that_are_no_module(self):
        for a in (
            ("install", "nothing"),
            ("install", "../x"),
            ("off",),
            ("fly", "hello"),
            ("install", "hello", "--odd"),
        ):
            self.run_(*a, ok=False)

    def test_the_shared_parts_are_equal(self):
        r = subprocess.run([sys.executable, f"{HERE}/module", "build", "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_crew_in_a_new_home(self):
        r = subprocess.run(
            [sys.executable, f"{HERE}/module", "install", "crew"], env=self.env, capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("was not started", r.stdout)
        p = subprocess.run(
            [
                "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable,
                "-I",
                f"{self.home}/.crew/bin/crew",
                "pages",
            ],
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual([l.split()[0] for l in p.stdout.splitlines()], ["inbox", "history", "settings"], p.stderr)
        for w in (self.env.get("USER") or "-",):
            self.assertEqual(
                subprocess.run(
                    ["grep", "-rl", w, f"{self.home}/.crew/config.json", f"{self.home}/.crew/bin"],
                    capture_output=True,
                    text=True,
                ).stdout,
                "",
                w,
            )


if __name__ == "__main__":
    unittest.main()
