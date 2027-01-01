"""python3 -m oncall_agent [command]

  (nothing)                run the service: one per on-call engineer
  watchdog [--loop]        hand everything back if the service is silent; once, or every minute with --loop
  health [port|watchdog]   exit 0 when the service (or the looping watchdog) is alive; for container health checks
  set-user <user name>     look up your Opsgenie user and remember its id; needed once
  power on|off|tick ...    the switch: loads and removes the launchd jobs of a Mac (docs/operations.md)
  act <ref> <action> ...  one click of the user in Herdr; form: the settings as a form (docs/feed.md)
  desk get|post <path>     the controls of the web page, also while on-call is off; Herdr uses it
  demo [mode] [port]       the dashboard with invented alerts: calm, busy, alarm, mine or off; port 8801
  version"""
import json, os, runpy, sys, time, urllib.request


def health(what):
    """The same age limit as the watchdog. No answer, or an old heartbeat, is a failure."""
    try:
        if what == "watchdog":
            from .store import Store
            at = Store().get("watchdog", 0)
        else:
            from .store import port
            with urllib.request.urlopen(f"http://127.0.0.1:{int(what or port())}/api/state", timeout=5) as r:
                at = json.load(r)["heartbeat"] or 0
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"not healthy: {type(e).__name__}: {e}")
    if not at:
        sys.exit("no sign of life yet")
    age = time.time() - at
    print(f"last sign of life {age:.0f} s ago")
    return 0 if age < 150 else 1


def set_user(name):
    from .ops import Ops, OpsError
    from .store import Store
    try:
        uid = Ops().user_id(name)
    except OpsError as e:
        sys.exit(str(e))
    Store().set("uid", uid)
    print("Saved. The agent works alerts while this user is primary on call.")


def main(a):
    c, rest = (a[0], a[1:]) if a else ("", [])
    if sys.version_info < (3, 12):
        sys.exit("Python 3.12 or newer is needed")
    if c == "demo":                                     # it sets its own database and config before anything else is loaded
        sys.argv = a
        runpy.run_module(__package__ + ".demo", run_name="__main__")
    elif c == "health" and len(rest) < 2:
        return health(*rest or [None])
    elif c == "version":
        from . import __version__
        print(__version__)
    elif c == "power":
        os.umask(0o077)
        from . import power
        return power.main(rest)
    elif c == "desk":
        os.umask(0o077)
        from . import desk
        return desk.main(rest)
    elif c in ("act", "form"):
        os.umask(0o077)
        from . import click
        return click.main(rest) if c == "act" else click.form()
    elif c == "set-user" and len(rest) == 1:
        os.umask(0o077)
        set_user(rest[0])
    elif c == "watchdog" and rest in ([], ["--loop"]):
        os.umask(0o077)
        from . import service
        service.watch() if rest else service.watchdog()
    elif not c:
        os.umask(0o077)
        from . import service
        service.main()
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
