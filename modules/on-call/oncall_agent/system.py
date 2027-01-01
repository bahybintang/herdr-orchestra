"""This computer: where the agent keeps its files, where programs are found, and what exists only on a Mac."""

import fcntl, os, shutil, subprocess, sys

MAC = sys.platform == "darwin"
ROOT = os.path.abspath(os.path.expanduser(os.environ.get("ONCALL_HOME") or "~/.oncall-agent"))
# Fixed: the caller's PATH never decides which program runs. The last folder is where the claude installer and small
# team tools go.
PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + os.path.expanduser("~/.local/bin")
SETTINGS = (
    "ONCALL_HOME",
    "ONCALL_CONFIG",
    "ONCALL_CUSTOMERS",
    "ONCALL_SECRETS_DIR",
)  # file locations only, never a secret

# What the agent does without when a program is missing. The rest of it goes on.
OPTIONAL = (
    ("terminal-notifier", "Mac notifications"),
    ("caffeinate", "keeping the computer awake"),
    ("aws-vpn-client", "VPN switching"),
    ("tailscale", "phone access over Tailscale"),
    ("slackcli", "posting to Slack"),
)


def find(name):
    return shutil.which(name, path=PATH)


def need(name):
    p = find(name)
    if not p:
        raise FileNotFoundError(f"{name} is not installed here")  # an OSError, which every caller handles
    return p


def off():
    """One line that names the features this computer cannot offer, or None."""
    out = [f"{what} ({name} not found)" for name, what in OPTIONAL if not find(name)]
    return "not available on this computer: " + ", ".join(out) if out else None


def command_of(pid):
    """The command line of a process, or ''. Containers often have no `ps`."""
    if os.path.isdir("/proc/self"):
        try:
            with open(f"/proc/{int(pid)}/cmdline", "rb") as f:
                return f.read().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            return ""
    return subprocess.run(["/bin/ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout


def only_one(folder):
    """A lock that lives as long as this process. Two services on one data folder would handle every alert twice. Returns None when it is taken."""
    os.makedirs(folder, mode=0o700, exist_ok=True)
    f = open(os.path.join(folder, "service.lock"), "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f
