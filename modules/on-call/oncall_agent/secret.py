"""Reads a secret at the moment it is used. On a Mac that is the Keychain. Elsewhere, or when ONCALL_SECRETS_DIR is set, it is one file per secret,
named "<service>.<account>", for example /run/secrets/opsgenie.api_key. No value is ever logged or put into an environment."""

import os, re, stat, subprocess
from .system import MAC


class SecretError(OSError):
    pass


def folder():
    return os.environ.get("ONCALL_SECRETS_DIR") or (None if MAC else "/run/secrets")


def read(service, account):
    d = folder()
    return from_file(d, service, account) if d else from_keychain(service, account)


def from_keychain(service, account):
    try:
        r = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-s", service, "-a", account, "-w"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as e:  # a locked Keychain waits for a person
        raise SecretError(f"Keychain item {service}/{account} not readable ({type(e).__name__})") from None
    if r.returncode:
        raise SecretError(f"Keychain item {service}/{account} not readable (exit {r.returncode})")
    return r.stdout.strip()


def from_file(d, service, account):
    name = f"{service}.{account}"
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*", name):
        raise SecretError(f"{service}/{account} cannot be a file name: use letters, digits, '.', '_' and '-'")
    p = os.path.join(d, name)
    try:
        with open(p) as f:
            mode = os.fstat(f.fileno()).st_mode  # of the file that was opened, so it cannot be swapped in between
            if not stat.S_ISREG(mode):
                raise SecretError(f"secret file {p} is not a normal file")
            if mode & (stat.S_IROTH | stat.S_IWOTH):
                raise SecretError(f"secret file {p} is open to every user: chmod 600 it")
            v = f.read().strip()
    except SecretError:
        raise
    except (OSError, UnicodeDecodeError) as e:
        raise SecretError(f"secret file {p} not readable ({type(e).__name__})") from None
    if not v:
        raise SecretError(f"secret file {p} is empty")
    return v
