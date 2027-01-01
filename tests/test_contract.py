"""python3 tests/test_contract.py: the modules of this repository keep to what crew expects, and ./module check finds what does not."""

import importlib.util, json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("contract", f"{HERE}/kit/contract.py")
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)
read = lambda p: open(f"{HERE}/{p}", encoding="utf-8").read()


class T(unittest.TestCase):
    def check(self, root, *names):
        r = subprocess.run([sys.executable, f"{root}/module", "check", *names], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_every_module_here(self):
        self.assertEqual(self.check(HERE)[0], 0, self.check(HERE)[1])

    def test_a_bad_module_is_told_all_of_it(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        shutil.copy(f"{HERE}/module", d)
        shutil.copytree(f"{HERE}/kit", f"{d}/kit")
        os.makedirs(f"{d}/modules/w/mods/orchestra-w")
        with open(f"{d}/modules/w/module.json", "w") as f:
            json.dump({"title": "W", "files": {"gone": "{home}/x"}, "odd": 1}, f)
        with open(f"{d}/modules/w/mods/orchestra-w/mod.json", "w") as f:
            json.dump(
                {
                    "crew": {
                        "pages": [
                            {
                                "id": "w",
                                "title": "W",
                                "icon": "no-such",
                                "read": ["python3", "{mod}/w.py"],
                                "act": "x",
                                "tone": "pink",
                            },
                            {"id": "board", "title": "B", "icon": "cloud"},
                        ]
                    }
                },
                f,
            )
        code, said = self.check(d, "w")
        self.assertEqual(code, 1)
        for part in (
            "gone does not exist",
            "odd is not known",
            "no picture kit/icons/no-such.svg",
            "w.py, which does not exist",
            "act must be a command",
            "tone must be one of",
            "this id is taken by crew",
        ):
            self.assertIn(part, said)

    def test_the_documents_name_every_key(self):
        text = read("docs/modules.md")
        for k in contract.PAGE:
            self.assertIn(f"`{k}`", text, k)

    def test_feeds_and_rows(self):
        self.assertEqual(
            contract.feed(
                {
                    "live": True,
                    "title": "On",
                    "items": [
                        {
                            "id": "1",
                            "title": "A",
                            "ts": 1,
                            "buttons": [{"label": "Go", "args": ["x"]}, {"label": "Copy", "copy": ""}],
                        }
                    ],
                    "points": [],
                }
            ),
            [],
        )
        self.assertEqual(
            len(
                contract.feed(
                    {
                        "live": 1,
                        "items": [{"id": "1"}, 3, {"id": "2", "title": "B", "ts": 2, "buttons": [{"label": "Go"}]}],
                    }
                )
            ),
            7,
        )
        self.assertEqual(
            contract.rows({"open": [{"key": "A", "title": "T"}], "limits": [{"name": "5h", "used": 3}]}), []
        )
        self.assertEqual(len(contract.rows({"find": {}, "open": [{}]})), 3)


if __name__ == "__main__":
    unittest.main()
