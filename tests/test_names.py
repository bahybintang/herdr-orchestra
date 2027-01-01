"""python3 tests/test_names.py: every program of this repo only uses names that exist. Python itself finds a missing one when the line runs, which can be weeks later."""
import builtins, os, subprocess, symtable, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def missing(text, name):
    top = symtable.symtable(text, name, "exec"); known = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()} | set(dir(builtins)) | {"__file__", "__doc__"}; out = set()
    def walk(t):
        for s in t.get_symbols():
            if s.is_referenced() and (s.is_global() or t is top) and s.get_name() not in known: out.add(s.get_name())
            if s.is_declared_global() and s.is_assigned(): known.add(s.get_name())
        for c in t.get_children(): walk(c)
    walk(top); return out - known

class T(unittest.TestCase):
    def test_it_finds_one(self): self.assertEqual(missing("import os\ndef f(a): return [os.path.join(a, b, lost) for b in a]\n", "x"), {"lost"})
    def test_every_program(self):
        files = subprocess.run(["git", "-C", REPO, "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True).stdout.split("\n"); n = 0
        for f in files:
            p = f"{REPO}/{f}"
            if not f or not os.path.isfile(p): continue
            with open(p, "rb") as h: text = h.read()
            if f.endswith(".py") or (text[:2] == b"#!" and b"python" in text[:40]):
                n += 1
                with self.subTest(f): self.assertEqual(missing(text.decode(), f), set())
        self.assertGreater(n, 30)

if __name__ == "__main__": unittest.main()
