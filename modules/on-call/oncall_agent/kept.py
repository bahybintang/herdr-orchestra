"""The settings files, and a last good copy of each for when one is broken."""
import contextlib, json, os, threading
from .system import ROOT

GOOD = os.path.join(ROOT, "data", "good")
BROKEN = {}                             # file name -> what is wrong with it, while the last good copy is used


def read_kept(path):
    """A settings file, or its last good copy when somebody broke it: the watchdog reads the same files, and it must always be able to hand alerts back."""
    name = os.path.basename(path)
    kept = os.path.join(GOOD, name)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    try:
        d = json.loads(text)
        if not isinstance(d, dict):
            raise ValueError("it is not a JSON object")
    except ValueError as e:
        try:
            with open(kept, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            raise ValueError(f"{path} cannot be read: {e}") from None
        BROKEN[name] = f"{name} cannot be read ({e}). The last good version is used."
        return d
    BROKEN.pop(name, None)
    with contextlib.suppress(OSError):          # a full disk or a read-only folder: no copy, and nothing else
        old = None
        if os.path.exists(kept):
            with open(kept, encoding="utf-8") as f:
                old = f.read()
        if old != text:
            os.makedirs(os.path.dirname(kept), mode=0o700, exist_ok=True)
            tmp = f"{kept}.{os.getpid()}.{threading.get_ident()}"
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, kept)
    return d
