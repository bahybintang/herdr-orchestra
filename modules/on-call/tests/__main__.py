"""python3 -m tests: every test file in a process of its own, all at the same time. Name one or more (web vpn) to run only those."""

import glob, os, re, subprocess, sys, time
from . import REPO

names = [f"tests.test_{a}" for a in sys.argv[1:]] or sorted(
    "tests." + os.path.basename(p)[:-3] for p in glob.glob(os.path.join(REPO, "tests", "test_*.py"))
)
t, bad = time.time(), 0
runs = [
    (
        n,
        subprocess.Popen(
            [sys.executable, "-m", n], cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True
        ),
    )
    for n in names
]
for n, p in runs:
    err = p.communicate()[1]
    ran = int(
        (re.findall(r"^Ran (\d+) tests?", err, re.M) or [0])[-1]
    )  # without unittest.main() a file ends well and tests nothing
    ok = p.returncode == 0 and ran
    print("ok  " if ok else "FAIL", n, f"({ran} tests)")
    if not ok:
        bad += 1
        print("\n".join(err.splitlines()[-60:]))
print(f"{len(runs) - bad} of {len(runs)} test files passed in {time.time() - t:.0f} s")
sys.exit(bool(bad))
