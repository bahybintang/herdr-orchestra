"""The program for a test: all parts of crew/lib as one object, in a home of its own. Reading a name finds the part that has it; setting one puts the stand-in there, and a stand-in for `time` or
`subprocess` in every part."""

import importlib, os, sys, tempfile

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
PARTS = sorted(f[:-3] for f in os.listdir(LIB) if f.endswith(".py"))


def no_claude():
    """A test, or a job that it starts in the background, must never ask the real Claude: that costs money."""
    if os.path.basename(os.environ["PATH"].split(os.pathsep)[0]).startswith("no-claude"):
        return
    d = tempfile.mkdtemp(prefix="no-claude")
    with open(f"{d}/claude", "w") as f:
        f.write("#!/bin/sh\necho 'a test called claude' >&2\nexit 1\n")
    os.chmod(f"{d}/claude", 0o755)
    os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]


class Crew:
    def __init__(self, home):
        os.environ.update(CREW_HOME=home, HERDR_APP_HOME=home)
        no_claude()
        if LIB not in sys.path:
            sys.path.insert(0, LIB)
        for n in PARTS:
            sys.modules.pop(n, None)
        self.__dict__["parts"] = {n: importlib.import_module(n) for n in PARTS}
        self.__dict__["models"] = self.parts["claude_models"]
        self.__dict__["contract"] = self.parts["contract"]

    def having(self, name):
        return [
            m
            for n, m in self.parts.items()
            if n not in ("claude_models", "contract") and name in vars(m) and vars(m)[name] not in self.parts.values()
        ]

    def __getattr__(self, name):
        for m in self.having(name):
            return getattr(m, name)
        raise AttributeError(f"no part of crew has {name}")

    def __setattr__(self, name, value):
        for m in self.having(name):
            setattr(m, name, value)
        if not self.having(name):
            self.__dict__[name] = value
