"""What Claude Code itself keeps of a chat: its session, its transcript, and what was typed there."""

import contextlib, datetime as dt, glob, json, os, re
import store

# No grey suggestions in the chats that crew starts: their box is then empty unless the user typed. Only there; the
# user's own Claude settings stay.
QUIET = ["--settings", '{"env":{"CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION":"false"}}']


def remote(name):
    """Remote Control, so that the user can follow and answer an agent from the phone. The = keeps the next argument from being read as the name."""
    return [f"--remote-control={name}"] if store.config().get("remote_control", True) else []


def last_said(path):
    """The first line of an agent's latest message, from the end of its session file."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 4194304))
        lines = f.read().decode(errors="ignore").splitlines()
    for line in reversed(lines):
        if '"assistant"' not in line or '"text"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        c = (d.get("message") or {}).get("content")
        if d.get("type") != "assistant" or d.get("isSidechain") or not isinstance(c, list):
            continue
        for b in c:
            for row in (b.get("text", "") if isinstance(b, dict) and b.get("type") == "text" else "").splitlines():
                row = re.sub(
                    r"\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"[*`]+", "", re.sub(r"^[#>\s|-]+", "", row))
                ).strip()
                if len(row) > 2:
                    return store.clean(row)[:300], store.clean(
                        "\n\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
                    )[:4000]
    return None, None


def last_asked(sid):
    """What the user typed last in this chat, and when."""
    path = next(iter(glob.glob(f"{store.HOME}/.claude/projects/*/{glob.escape(sid or '-')}.jsonl")), None)
    if not path:
        return None, 0
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 8388608))
        lines = f.read().decode(errors="ignore").splitlines()
    for line in reversed(lines):
        if '"user"' not in line or "tool_result" in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        c = (d.get("message") or {}).get("content")
        if isinstance(c, list):
            c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
        if (
            d.get("type") != "user"
            or d.get("isMeta")
            or d.get("isSidechain")
            or d.get("isCompactSummary")
            or not isinstance(c, str)
            or not c.strip()
            or c.lstrip().startswith(("<", "[", "Tool loaded"))
        ):
            continue
        with contextlib.suppress(ValueError, KeyError):
            return store.clean(c.strip())[:600], int(
                dt.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
            )
    return None, 0


def typed(t):
    """What the user typed last in this task's own tab, also while the worker was busy, and when. Not what crew sent, and not the brief."""
    path = next(iter(glob.glob(f"{store.HOME}/.claude/projects/*/{glob.escape(t.get('session') or '-')}.jsonl")), None)
    if not path:
        return None
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 1048576))
        lines = f.read().decode(errors="ignore").splitlines()
    flat = lambda x: re.sub(r"\s+", "", x or "")
    own = [flat(t.get(k))[:80] for k in ("brief", "ask") if t.get(k)]
    for line in reversed(lines):
        if ('"user"' not in line and '"enqueue"' not in line) or "tool_result" in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        c = (
            d.get("content")
            if d.get("operation") == "enqueue"
            else (d.get("message") or {}).get("content")
            if d.get("type") == "user"
            else None
        )
        if isinstance(c, list):
            c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
        if (
            not isinstance(c, str)
            or not c.strip()
            or d.get("isMeta")
            or d.get("isSidechain")
            or d.get("isCompactSummary")
            or c.lstrip().startswith(("<", "[", "/", "Tool loaded"))
        ):
            continue
        if any(x in flat(c) for x in own):
            return None
        with contextlib.suppress(ValueError, KeyError):
            return {
                "at": int(dt.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()),
                "text": c.strip(),
            }
    return None


def listen(s):
    """Keep each open task's latest message and when it last wrote anything."""
    for t in s["tasks"].values():
        if t["state"] != "active" or not t.get("session"):
            continue
        path = next(iter(glob.glob(f"{store.HOME}/.claude/projects/*/{glob.escape(t['session'])}.jsonl")), None)
        if not path:
            continue
        at = int(os.path.getmtime(path))
        if at == t.get("wrote"):
            continue
        line, full = last_said(path)
        t["wrote"] = at
        if line:
            t["said"], t["said_md"] = line, full
        if (x := typed(t)) and x["at"] > (t.get("typed") or {}).get("at", 0):
            had = t.get("typed") or {}
            text = store.clean(x["text"])[:300]
            t["typed"] = {
                "at": x["at"],
                "text": text,
                **({"moved": x["at"]} if had.get("moved") and had.get("text") == text else {}),
            }  # one that waited in the queue is written down twice
    m = s["main"]
    path = next(iter(glob.glob(f"{store.HOME}/.claude/projects/*/{m['session']}.jsonl")), None) if m else None
    if path and int(os.path.getmtime(path)) != m.get("wrote"):
        m["wrote"] = int(os.path.getmtime(path))
        m["said"] = last_said(path)[0] or m.get("said")


def session_of(term):
    """Claude Code's own record of the session running in this terminal."""
    fg = term.get("foreground") or {}
    d = store.load(f"{store.HOME}/.claude/sessions/{fg.get('pid')}.json", {}) if fg.get("pid") else {}
    argv = fg.get("argv") or []
    sid = d.get("sessionId") or next(
        (argv[i + 1] for i, a in enumerate(argv[:-1]) if a in ("--resume", "-r", "--session-id")), None
    )
    return sid, d.get("name"), d.get("cwd") or fg.get("cwd") or term.get("cwd")


def first_prompt(sid):
    for path in glob.glob(f"{store.HOME}/.claude/projects/*/{glob.escape(sid)}.jsonl"):
        with open(path, errors="ignore") as f:
            for line in f:
                if '"user"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                c = (d.get("message") or {}).get("content")
                if isinstance(c, list):
                    c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
                if (
                    d.get("type") == "user"
                    and not d.get("isMeta")
                    and isinstance(c, str)
                    and c.strip()
                    and not c.lstrip().startswith("<")
                ):
                    return store.clean(c.strip())[:1500]
    return None


def live_sid(terminal):
    try:
        return session_of(json.loads(store.sh("hc", "get", terminal, "--json", timeout=15).stdout))[0]
    except (ValueError, AttributeError, TypeError):
        return None


def transcripts(*sids):
    return [
        p
        for x in dict.fromkeys(sids)
        if x
        for p in glob.glob(f"{store.HOME}/.claude/projects/*/{glob.escape(x)}.jsonl")
    ]


def arrived(post, *sids):
    """True once the session has the message: read, or waiting in its queue."""
    flat = lambda x: re.sub(r"\s+", "", x or "")
    want = flat(post["text"])
    head, tail = want[:120], want[-120:]
    for path in transcripts(post.get("sid"), *sids):
        try:
            with open(path, "rb") as f:
                f.seek(post["from"].get(path, 0))
                lines = f.read().decode(errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            if '"user"' not in line and '"enqueue"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            c = (
                d.get("content")
                if d.get("operation") == "enqueue"
                else (d.get("message") or {}).get("content")
                if d.get("type") == "user" and not d.get("isSidechain")
                else None
            )
            if isinstance(c, list):
                c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
            if not isinstance(c, str):
                continue
            try:
                at = dt.datetime.fromisoformat((d.get("timestamp") or "").replace("Z", "+00:00")).timestamp()
            except ValueError:
                at = post["at"]
            c = flat(c)
            if at >= post["at"] - 2 and head in c and tail in c:
                return True
    return False


def session_link(sid):
    """Where the user opens a running session in the Claude app. It exists some seconds after the start, with Remote Control on."""
    for path in glob.glob(f"{store.HOME}/.claude/sessions/*.json"):
        with contextlib.suppress(ValueError, OSError):
            d = store.load(path, {})
            if sid and d.get("sessionId") == sid:
                m = re.fullmatch(r"(?:cse|session)_(\w+)", str(d.get("bridgeSessionId") or ""))
                return m and f"https://claude.ai/code/session_{m[1]}"
