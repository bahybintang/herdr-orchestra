"""A home of its own and stand-ins for command-line programs, for the tests of a module's program. Nothing real is read or written."""

import json, os, stat, subprocess, sys, tempfile, time

PY = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
FAKE = f"""#!{PY}
import json, os, sys, time
d = os.environ["FAKES"]; name = os.path.basename(sys.argv[0]); args = sys.argv[1:]; body = sys.stdin.read() if not sys.stdin.isatty() else ""
files = [open(a).read() for a in args if a.endswith(".txt") and os.path.exists(a)]
open(d + "/calls.jsonl", "a").write(json.dumps([name, *args, {{"in": body, "files": files, "token": os.environ.get("GH_TOKEN")}}]) + "\\n")
for words, code, out, err, wait in json.load(open(d + "/answers.json")).get(name, []):
    if all(w in args for w in words.split()): time.sleep(wait); print(out if isinstance(out, str) else json.dumps(out)); print(err, file=sys.stderr); sys.exit(code)
print("no answer for " + " ".join(args), file=sys.stderr); sys.exit(1)
"""


class Fakes:
    def __init__(self, program, module):
        self.home = tempfile.mkdtemp()
        self.program = program
        self.dir = f"{self.home}/.local/share/herdr-modules/{module}"
        os.makedirs(f"{self.home}/bin")
        self.answers = {}
        self.env = {
            "HOME": self.home,
            "FAKES": self.home,
            "PATH": f"{self.home}/bin:/usr/bin:/bin",
            "LANG": "en_US.UTF-8",
        }

    def program_(self, name):
        p = f"{self.home}/bin/{name}"
        with open(p, "w") as f:
            f.write(FAKE)
        os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)
        self.answers.setdefault(name, [])

    def say(self, name, words, out="", code=0, err="", wait=0):
        """`name` answers this when all of these words are in its arguments. The newest answer wins."""
        self.program_(name)
        self.answers[name].insert(0, [words, code, out, err, wait])
        with open(f"{self.home}/answers.json", "w") as f:
            json.dump(self.answers, f)

    def start(self, *args, **env):
        return subprocess.Popen(
            [PY, "-I", self.program, *args],
            env={**self.env, **env},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
        )

    def run(self, *args, **env):
        p = self.start(*args, **env)
        out, err = p.communicate(timeout=60)
        return p.returncode, out.strip(), err.strip()

    def feed(self, text, *args):
        """Runs it with this on standard input."""
        r = subprocess.run(
            [PY, "-I", self.program, *args], input=text, env=self.env, capture_output=True, text=True, timeout=60
        )
        return r.returncode, r.stdout.strip(), r.stderr.strip()

    def prove(self, *refs):
        """What its `proof` says of each reference, in order; (ref, want, ...) when more is claimed. None: not its own."""
        refs = [r if isinstance(r, tuple) else (r,) for r in refs]
        rows = [{"id": str(n), "ref": r[0], "want": list(r[1:])} for n, r in enumerate(refs)]
        code, out, err = self.feed(json.dumps({"proof": rows}), "proof")
        assert code == 0, err
        got = json.loads(out)["proof"]
        return [got.get(str(n)) and (got[str(n)]["state"], got[str(n)]["says"]) for n in range(len(refs))]

    # The user's own click: the program looks at its parents, and a test may itself run below an agent.
    def click(self, *args):
        code = f"import sys, runpy; sys.path.insert(0, {os.path.dirname(self.program)!r}); import outside; outside.by_agent = lambda: False; sys.argv = {[self.program, *args]!r}; runpy.run_path({self.program!r}, run_name='__main__')"
        p = subprocess.run(
            [PY, "-I", "-B", "-c", code], env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL
        )
        return p.returncode, p.stdout.strip(), p.stderr.strip()

    def calls(self, *words):
        try:
            with open(f"{self.home}/calls.jsonl") as f:
                got = [json.loads(l) for l in f]
        except FileNotFoundError:
            return []
        return [c for c in got if all(w in c for w in words)]

    def file(self, name):
        with open(f"{self.dir}/{name}") as f:
            return json.load(f)

    def until(self, ok):
        end = time.time() + 10
        while time.time() < end:
            try:
                if ok():
                    return True
            except (OSError, ValueError):
                pass
            time.sleep(0.02)
        return False
