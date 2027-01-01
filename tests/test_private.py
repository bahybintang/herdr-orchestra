"""python3 tests/test_private.py: nothing of the user's own settings and data comes into the repo, and crew's install leaves the on-call agent alone."""

import os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK = "PRIVATE-MARK"


def put(path, text="{}"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class T(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        self.addCleanup(shutil.rmtree, self.repo)
        self.env = {**os.environ, "HOME": self.home}
        [self.env.pop(k, None) for k in ("HERDR_APP_HOME", "CREW_HOME")]
        self.app = f"{self.home}/.config/herdr-app"
        os.makedirs(self.app)
        shutil.copy(f"{HERE}/.gitignore", self.repo)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        for f in (
            "config.json",
            "crew/config.json",
            "customers.json",
            "customers/acme.md",
            "data/oncall.db",
            "guidance/x.md",
        ):
            put(f"{self.home}/.oncall-agent/{f}", MARK)

    def test_pull_takes_only_program_files(self):
        shutil.copy(f"{HERE}/module", self.repo)
        [
            shutil.copytree(f"{HERE}/{d}", f"{self.repo}/{d}")
            for d in ("kit", "crew", "mods", "layouts", "themes", "modules")
        ]
        shutil.copy(f"{HERE}/keys.json", self.repo)
        run = lambda *a: (
            subprocess.run(
                [sys.executable, f"{self.repo}/module", *a], env=self.env, check=True, capture_output=True, text=True
            ).stdout
        )
        run("install", "crew")
        crew = f"{self.home}/.crew"
        for f in ("config.json", "state.json", "journal/events.jsonl", "view/board.json", ".claude/settings.json"):
            put(f"{crew}/{f}", MARK)
        with open(f"{self.app}/mods/orchestra/base.js", "a") as f:
            f.write("// changed where it runs\n")
        self.assertIn("mods/orchestra/base.js", run("pull", "crew"))
        self.assertIn("// changed where it runs", open(f"{self.repo}/mods/orchestra/base.js").read())
        self.assertEqual(subprocess.run(["grep", "-rl", MARK, self.repo], capture_output=True, text=True).stdout, "")

    def test_git_ignores_them_when_somebody_copies_them(self):
        for f in (
            "config.json",
            "crew/config.json",
            "customers.json",
            "modules/on-call/config.json",
            "modules/on-call/customers.json",
            "modules/on-call/customers/acme.md",
            "modules/on-call/data/oncall.db",
        ):
            put(f"{self.repo}/{f}")
            self.assertEqual(subprocess.run(["git", "check-ignore", "-q", f], cwd=self.repo).returncode, 0, f)
        self.assertNotEqual(
            subprocess.run(
                ["git", "check-ignore", "-q", "modules/on-call/config/customers.example.json"], cwd=self.repo
            ).returncode,
            0,
        )

    def test_none_of_them_is_in_the_repo(self):
        names = subprocess.run(["git", "ls-files"], cwd=HERE, capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(
            [
                n
                for n in names
                if os.path.basename(n) == "customers.json" or n.endswith(".db") or n == "modules/on-call/config.json"
            ],
            [],
        )

    def test_the_first_install_only_writes_examples(self):
        shutil.rmtree(f"{self.home}/.oncall-agent")
        r = subprocess.run(["sh", f"{HERE}/install.sh", "on-call"], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(os.listdir(f"{self.home}/.oncall-agent")), ["config.json", "customers.json"])
        self.assertEqual(os.stat(f"{self.home}/.oncall-agent/config.json").st_mode & 0o777, 0o600)

    def test_an_unknown_part_changes_nothing(self):
        self.assertEqual(
            subprocess.run(["sh", f"{HERE}/install.sh", "nonsense"], env=self.env, capture_output=True).returncode, 2
        )


if __name__ == "__main__":
    unittest.main()
