"""Folder trust: a worker in a folder that the user trusts never stops on "Trust this folder?"."""

import contextlib, json, os, re, time
import store

CLAUDE_JSON = os.environ.get("CREW_CLAUDE_JSON") or f"{store.HOME}/.claude.json"


def trusted():
    return [
        *(
            os.path.expanduser(p).rstrip("/")
            for p in store.config()["trusted_folders"] or []
            if p and os.path.expanduser(p).rstrip("/") not in ("", store.HOME)
        ),
        f"{store.HOME}/.config/herdr-app",
        store.ROOT,
    ]


def trust_key(folder):
    """The folder Claude Code records trust on: the repository's main checkout, or the folder itself outside git."""
    r = store.sh(
        "git", "-C", folder, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir", "--git-common-dir"
    )
    if r.returncode or len(r.stdout.splitlines()) != 3:
        return os.path.realpath(folder)
    top, own, common = r.stdout.splitlines()
    linked = os.path.realpath(own) != os.path.realpath(common) and os.path.basename(common) == ".git"
    return os.path.realpath(os.path.dirname(common) if linked else top)


def trust(folder):
    """Record folder trust before Claude starts, only in the user's own work areas, so a worker never stops on
    "Trust this folder?". Changes one key, under Claude Code's own lock. Returns a message if it failed."""
    try:
        key = trust_key(folder)
        mine = lambda p: any(p == r or p.startswith(r + "/") for r in map(os.path.realpath, trusted()))
        if not (mine(os.path.realpath(folder)) and mine(key)):
            return None  # Claude asks, as before
        path = os.path.realpath(CLAUDE_JSON)
        lock = path + ".lock"
        done = lambda d: d.get("projects", {}).get(key, {}).get("hasTrustDialogAccepted") is True
        for _ in range(3):
            if done(json.load(open(path, encoding="utf-8"))):
                return None
            end = time.time() + 15
            while True:
                try:
                    os.mkdir(lock)
                    break
                except FileExistsError:
                    if time.time() > end:
                        raise RuntimeError(f"{lock} stayed locked for 15 seconds")
                    time.sleep(0.05)
            tmp = f"{path}.crew.{os.getpid()}.tmp"
            try:
                st = os.stat(path)
                with open(path, "rb") as f:
                    raw = f.read()
                d = json.loads(raw)
                if done(d):
                    return None
                keep = f"{store.ROOT}/backup/claude.json.before-trust"
                if not os.path.exists(keep):
                    os.makedirs(os.path.dirname(keep), exist_ok=True)
                    with open(os.open(keep, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                        f.write(raw)
                d.setdefault("projects", {}).setdefault(key, {})["hasTrustDialogAccepted"] = True
                out = re.sub(
                    "[\ud800-\udfff]", lambda m: f"\\u{ord(m.group()):04x}", json.dumps(d, indent=2, ensure_ascii=False)
                )
                with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
                    f.write(out)
                    f.flush()
                    os.fsync(f.fileno())
                os.chmod(tmp, st.st_mode & 0o777)
                now = os.stat(path)
                if (now.st_ino, now.st_mtime_ns, now.st_size) == (st.st_ino, st.st_mtime_ns, st.st_size):
                    os.replace(tmp, path)
            finally:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp)
                os.rmdir(lock)
        if done(json.load(open(path, encoding="utf-8"))):
            return None
        raise RuntimeError("other Claude sessions kept changing the file")
    except Exception as e:
        return f"Could not record folder trust ({e}). Claude may ask \"Trust this folder?\" in its tab; the user answers that once."
