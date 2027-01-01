#!/usr/bin/env python3
"""Takes the pictures in the demo home, see pictures.sh. take.py [name …]"""

import json, os, subprocess, sys, time

H = os.path.expanduser("~")
A = f"{H}/.config/herdr-app"
OUT = os.environ["PICS"]
CREW = f"{A}/mods/orchestra/mod.json"
AWAY = f"{H}/crew-mod.json"
if not os.path.exists(f"{H}/.demo"):
    sys.exit("Not a demo home: it has no file .demo")


def do(cmd, **a):
    subprocess.run(["herdr-app", "do", cmd, *([json.dumps(a)] if a else [])], capture_output=True)


def drive(**d):
    json.dump(d, open(f"{A}/mods/demo-driver/driver.json", "w"))
    do("mod.open", name="demo-driver")


REPO = os.path.dirname(os.path.dirname(OUT))
OWN = {
    "crew": ".",
    "prs-alone": "modules/github-prs",
    "jira-alone": "modules/jira",
    "usage-alone": "modules/claude-usage",
    "on-call-alone": "modules/on-call",
}


def file(name):
    a, _, mode = name.rpartition("-")
    return (
        f"{REPO}/{OWN[a]}/preview.png" if mode == "dark" and a in OWN else f"{OUT}/{name}.png"
    )  # the picture that Herdr's form asks for


def shot(name):
    subprocess.run(["herdr-app", "shot", file(name)], capture_output=True)
    time.sleep(3)
    subprocess.run(
        ["herdr-app", "shot", file(name)], capture_output=True
    )  # a hidden window draws only for a picture: the first one makes the page read what it shows


def select(child):
    do("layout.select", stack="crew-body", child=child)


def home():
    do("overlay.close")
    select("crew-home")


def page(title, block, item):
    drive(
        shared={"crew.page": {"page": title, "more": {"show": item}}},
        run=[["layout.select", {"stack": "crew-body", "child": block}]],
    )


def alone(mod, title=None, item=None):
    """A page as it looks in a Herdr without crew: a window over Herdr's own layout."""
    do("layout.switch", name="main")
    time.sleep(2)
    os.path.exists(CREW) and os.rename(CREW, AWAY)
    time.sleep(1)
    do("mod.open", name=mod)
    time.sleep(3)  # a page looks for crew by this file
    if item:
        drive(shared={"crew.page": {"page": title, "more": {"show": item}}})


def worker():
    t = next(x for x in json.load(open(f"{H}/.crew/view/board.json"))["tasks"] if x["id"] == "c12")["terminal"]
    do("agent.focus", terminal=t)
    select("crew-worker")


def settings():
    do("orchestra.settings")
    time.sleep(2)
    do("overlay.close")
    drive(
        overlay={
            "mod": "orchestra",
            "kind": "dialog",
            "width": 880,
            "props": {"role": "settings", "at": "crew:modules"},
        }
    )


SHOTS = {  # name: (what opens it, seconds until it stands still)
    "crew": (home, 2),
    "worker": (worker, 2),
    "inbox": (lambda: do("orchestra.inbox"), 2),
    "history": (lambda: do("orchestra.history"), 3),
    "prs": (lambda: page("PRs", "page-prs", "https://github.com/northwind/checkout/pull/212"), 6),
    "jira": (lambda: page("Jira", "page-jira", "SHOP-418"), 6),
    "on-call": (lambda: page("On-call", "page-oncall", "demo-4114"), 7),
    "prs-alone": (lambda: alone("orchestra-prs", "PRs", "https://github.com/northwind/checkout/pull/212"), 6),
    "jira-alone": (lambda: alone("orchestra-jira", "Jira", "SHOP-418"), 6),
    "on-call-alone": (lambda: alone("orchestra-oncall", "On-call", "demo-4114"), 9),
    "usage-alone": (lambda: alone("orchestra-usage"), 5),
    "settings": (settings, 4),
    "usage": (lambda: do("orchestra.usage"), 5),
}
want = sys.argv[1:] or list(SHOTS)
if "on-call" in want:
    page("On-call", "page-oncall", "demo-4114")
    time.sleep(12)  # the page says "does not answer" until it has read the agent once
for mode in ("dark", "light"):
    p = f"{A}/settings.json"
    d = json.load(open(p))
    d["appearance"] = mode
    json.dump(d, open(p, "w"), indent=1)
    time.sleep(3)
    for n in want:
        home()
        time.sleep(1)
        SHOTS[n][0]()
        time.sleep(SHOTS[n][1])
        shot(f"{n}-{mode}")
        if n.endswith("-alone"):
            do("overlay.close")
            os.rename(AWAY, CREW)
            time.sleep(2)
            do("layout.switch", name="herdr-orchestra")
            time.sleep(3)
home()
r = json.loads(subprocess.run(["herdr-app", "status"], capture_output=True, text=True).stdout)
print("Errors in Herdr:", r.get("errors") or "none")
