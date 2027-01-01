"""One click of the engineer, from a page in Herdr: oncall act <ref> <action> [--value V] [--text T] [--dry-run]

ref: an alert id, a draft number, the key of a repeated bug, a phone, or - . An agent is refused: these actions answer alerts, send messages and turn on-call on."""

import argparse, json, os, re, subprocess, sys, time
from . import desk, power
from .policy import redact
from .store import DATA

YES = {
    "customer_message": "/api/slack",
    "internal_thread": "/api/slack",
    "shift_summary": "/api/slack",
    "close_alert": "/api/close",
    "mute": "/api/mute",
    "jira": "/api/jira",
    "knowledge": "/api/knowledge",
}
AGENT = re.compile(r"(^|/)(claude|codex|gemini|opencode|herdr-core|hc)( |$)|/claude/versions/")


def by_agent(env=os.environ, run=subprocess.run):
    """True inside a Herdr terminal, or below an agent, whatever its environment says."""
    if env.get("HC_TERMINAL_ID"):
        return True
    lines = [
        x.split(None, 2)
        for x in run(["ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True).stdout.splitlines()
    ]
    ps, pid = {int(x[0]): (int(x[1]), x[2]) for x in lines if len(x) == 3}, os.getppid()
    while pid in ps and pid > 1:
        if AGENT.search(ps[pid][1]):
            return True
        pid = ps[pid][0]
    return False


def no(why):
    raise desk.Failed(why)


def plan(ref, action, v="", text="", state=None):
    """What a click asks for: ("post", path, body) for the page of the agent, or ("power", [arguments]) for the switch."""
    alert = lambda: {"id": ref if re.fullmatch(r"[A-Za-z0-9-]{1,80}", ref) else no("Not an alert.")}
    if action in ("answer", "settle", "kill"):
        return "post", f"/api/{action}", alert()
    if action == "feedback":
        return "post", "/api/feedback", {**alert(), "value": v, "note": text}
    if action == "follow":
        return "post", "/api/continue", {**alert(), "text": text or no("Write something first.")}
    if action in ("yes", "no", "ran"):
        n = int(ref) if ref.isdigit() else no("Not a draft.")
        d = next((o for o in state()["outbox"] if o["n"] == n and o["status"] in ("waiting", "failed")), None) or no(
            "This draft is not waiting any more."
        )
        if f"{d['kind']}|{d.get('goes') or ''}" != v:  # the kind and where it goes, as on screen
            no("This draft changed since you saw it. Look at it again.")
        return (
            (
                "post",
                YES.get(d["kind"]) or no("The agent cannot do this one."),
                {"n": n, **({"hours": text} if text and d["kind"] == "mute" else {})},
            )
            if action == "yes"
            else ("post", "/api/outbox", {"n": n, **({"done": True} if action == "ran" else {})})
        )
    if action in ("on", "off", "skip"):
        at = re.fullmatch(
            r"until ([0-9T:. -]{4,20}|[0-9]{1,5} ?[mhd])", v
        )  # 3h, HH:MM, YYYY-MM-DD HH:MM or Unix seconds
        if v and not at and v not in (("stay", "shift") if action == "on" else ()):
            no("Give the time as 3h, HH:MM or YYYY-MM-DD HH:MM.")
        return "power", [action, *(["--stay"] if v == "stay" else ["--until", at[1]] if at else [])]
    if action in (
        "handed",
        "done",
    ):  # the handover text was posted, or a loose end is ticked: both work while on-call is off
        key = f"draft:{ref}" if action == "handed" else ref
        return "power", [
            "done",
            key if re.fullmatch(r"(alert:[A-Za-z0-9-]{1,80}|draft:\d+)", key) else no("Not a loose end."),
        ]
    if action == "repeat" and re.fullmatch(r"[0-9a-f]{16}", ref) and v in ("fix", "mute", "leave", "unmute"):
        return "post", "/api/repeat", {"key": ref, "do": v, **({"hours": text} if text and v == "mute" else {})}
    if action in ("start", "stop", "restart"):
        return "post", f"/api/{action}", {}
    if action == "sso" and v in ("login", "window", "done"):
        return "post", "/api/sso", {"do": v}
    if action in ("hold", "release"):
        return "post", "/api/hold", {"on": action == "hold"}
    if action == "vpn" and v in ("up", "down", "up-force", "down-force"):
        return (
            "post",
            "/api/vpn",
            {"profile": text or no("Which VPN?"), "on": v.startswith("up"), "force": v.endswith("force")},
        )
    if action == "phone" and v in ("on", "off"):
        return (
            ("post", "/api/expose", {"on": v == "on"})
            if ref == "-"
            else ("post", "/api/phone", {"id": ref, "on": v == "on"})
        )
    if action == "screen" and v in ("on", "off"):
        return "post", "/api/screen", {"on": v == "on"}
    if action == "agent-stop":
        return "post", "/api/agent/stop", {"id": ref}
    if action == "settings":
        try:
            return "post", "/api/settings", json.loads(text)
        except ValueError:
            no("Not the settings form.")
    no("Unknown action.")


def log(line):
    with open(os.path.join(DATA, "clicks.log"), "a") as h:
        h.write(f"{time.strftime('%F %T')} {line}\n")


def main(argv, mine=None, d=None, p=None):
    a = argparse.ArgumentParser(prog="oncall act")
    a.add_argument("ref")
    a.add_argument("action")
    a.add_argument("--value", default="")
    a.add_argument("--text", default="")
    a.add_argument("--dry-run", action="store_true")
    a = a.parse_args(argv)
    if not a.dry_run and (mine or by_agent)():
        sys.exit("Only the user's own click in Herdr can do this. Ask the user instead.")
    try:
        d = d or desk.Desk()
        kind, *what = plan(a.ref, a.action, a.value, a.text.strip(), lambda: d.get("/api/state"))
        if a.dry_run:
            print(json.dumps({kind: what[0], **({"body": what[1]} if what[1:] else {})}))
            return 0
        if kind == "power":
            try:
                return power.main(what[0], p)
            finally:
                power.publish(p or d.p)
                log(" ".join(what[0]))
        path, body = what
        r = d.post(path, body)
        if r.get("off"):  # the pages show the last state that was written
            power.publish(d.p)
        log(f"{a.action} {a.ref} {a.value or (body.get('group', '') if a.action == 'settings' else '')}".rstrip())
        if a.action == "answer" and r.get("warn"):  # yours, but one tool did not confirm it yet
            print(redact(r["warn"])[:300])
        else:  # the page shows these answers; a phone password is in no log
            print(json.dumps(r) if a.action in ("settings", "vpn", "phone") else "Done.")
    except (desk.Failed, ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as e:
        sys.exit(redact(str(e))[:400])
    return 0


# How the groups look in a settings window: a short name for the list at its left, an icon, and what asks for a second
# click: [the value that asks, what the click does].
LOOK = {
    "work": (None, "search"),
    "less": ("Pages and handover", "bell"),
    "duty": ("Opsgenie and PagerDuty", "phone"),
    "slack": (None, "message-square"),
    "vpn": (None, "network"),
    "aws": (None, "cloud"),
    "guidance": (None, "book-open"),
    "computer": ("Jira and folders", "laptop"),
}
SURE = {
    "opsgenie_on": [
        "false",
        "Click again to turn it off. Open alerts go back to Opsgenie, and it notifies you about every new one",
    ],
    "pagerduty_on": [
        "false",
        "Click again to turn it off. Open incidents go back to PagerDuty, and it notifies you about every new one",
    ],
    "slack_post": ["on", "Click again to turn it on. It then also writes in the internal alert threads"],
}


def form(d=None):
    """oncall form: the settings, for a window that knows nothing else about the agent. A save is `oncall act - settings --text <JSON>`."""
    try:
        r = (d or desk.Desk()).get("/api/settings")
    except (desk.Failed, OSError, ValueError) as e:
        sys.exit(redact(str(e))[:400])
    money = lambda x: x.get("unit") == "$"
    span = lambda x: (
        {
            "range": [
                x["low"],
                x["high"],
                x.get("step", 1),
                "" if money(x) else x.get("unit", ""),
                "$" if money(x) else "",
                x.get("decimals", 0),
            ]
        }
        if "low" in x and not x.get("plain")
        else {}
    )
    pick = lambda u: u[1 if r.get("off") else 0] if isinstance(u, (list, tuple)) else u
    for g in r["groups"]:
        short, icon = LOOK.get(g["id"], (None, None))
        g.update(
            used=pick(g.get("used")),
            short=short,
            icon=icon,
            fields=[{**x, **({"ask": SURE[x["key"]]} if x["key"] in SURE else {}), **span(x)} for x in g["fields"]],
        )
    print(json.dumps({**r, "used": pick(r.get("used")), "blank_title": "New customer", "many": "Customers"}))
    return 0
