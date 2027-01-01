"""The documents hold together: one address everywhere, pictures and files that exist, and a setup prompt and both pictures for each module."""

import os, pathlib, re, subprocess, unittest

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
read = lambda p: pathlib.Path(R, p).read_text()
URL = read("ADDRESS").strip()
DOCS = [
    p
    for p in subprocess.run(
        ["git", "-C", R, "ls-files", "-co", "--exclude-standard", "*.md"], capture_output=True, text=True
    ).stdout.split()
    if os.path.exists(os.path.join(R, p))
]
MODULES = ["crew"] + [m for m in sorted(os.listdir(f"{R}/modules")) if os.path.isdir(f"{R}/modules/{m}")]


class T(unittest.TestCase):
    def test_one_address(self):
        for p in DOCS:
            for u in re.findall(r"https://github\.com/[\w.-]+/herdr-orchestra\b(?!\.)", read(p)):
                self.assertEqual(u, URL, p)

    def test_every_module_has_its_prompt(self):
        for m in MODULES:
            line = f"clone {URL} and follow its SETUP.md for the module {m} only."
            for p in ("README.md", "crew/README.md" if m == "crew" else f"modules/{m}/README.md"):
                self.assertIn(line, read(p), p)
            self.assertIn(f"| `{m}` |", read("SETUP.md"))
        self.assertIn(f"clone {URL} and follow its SETUP.md for everything.", read("README.md"))

    def test_links_and_pictures_exist(self):
        for p in DOCS:
            s = re.sub(r"```.*?```", "", read(p), flags=re.S)
            for l in re.findall(r"\]\(([^)#\s]+)[^)]*\)", s) + re.findall(r'(?:src|srcset)="([^"]+)"', s):
                if not re.match(r"[a-z]+:", l):
                    self.assertTrue(
                        os.path.exists(os.path.normpath(os.path.join(R, os.path.dirname(p), l))), f"{p}: {l}"
                    )

    def test_every_picture_is_dark_and_light_and_used(self):
        have = set(os.listdir(f"{R}/docs/images"))
        used = set(re.findall(r"docs/images/([\w-]+\.png)", "".join(map(read, DOCS))))
        own = {
            "crew-dark.png",
            *(f"{n}-alone-dark.png" for n in ("prs", "jira", "usage", "on-call")),
        }  # those are the preview.png of each part
        self.assertEqual(have, used)
        have |= own
        self.assertEqual(
            {f.replace("-dark", "") for f in have if "-dark" in f},
            {f.replace("-light", "") for f in have if "-light" in f},
        )

    def test_herdrs_form(self):
        """What herdr.dev asks of a shared layout or mod: the folders, RECIPE.md with its parts in order, and a picture."""
        for d in (".", *(f"modules/{m}" for m in MODULES if m != "crew")):
            s = read(f"{d}/RECIPE.md")
            at = [
                s.index(h)
                for h in (
                    "# ",
                    "](preview.png)",
                    "\n## What you see",
                    "\n## How it behaves",
                    "\n## Built from",
                    "\n## Watch out",
                    "\n## Done when",
                )
            ]
            self.assertEqual(at, sorted(at), d)
            self.assertTrue(os.path.exists(f"{R}/{d}/preview.png"))
            for m in os.listdir(f"{R}/{d}/mods"):
                self.assertTrue(m.startswith("orchestra"))
                self.assertIn(f"`{m}`", s)
                self.assertTrue(os.path.exists(f"{R}/{d}/mods/{m}/mod.json"))
            self.assertEqual(os.path.isdir(f"{R}/{d}/layouts"), d == ".")

    def test_a_mod_calls_only_mods_that_exist(self):
        js = subprocess.run(
            ["git", "-C", R, "ls-files", "-co", "--exclude-standard", "mods/*.js", "modules/*/mods/*.js"],
            capture_output=True,
            text=True,
        ).stdout.split()
        mods = {p.split("mods/")[1].split("/")[0] for p in js if os.path.exists(f"{R}/{p}")}
        for p in js:
            for m in re.findall(r"""run\(["`]([a-z-]+)\.""", read(p)) if os.path.exists(f"{R}/{p}") else []:
                self.assertIn(m, mods | {"agent", "app", "layout", "mod", "pane", "space", "tab", "terminal"}, p)


if __name__ == "__main__":
    unittest.main()
