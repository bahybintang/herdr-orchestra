"""The engineer's own rules, memory notes and skills, given to every investigation, and the refresh of the team knowledge clone.

The sources stay where the engineer edits them. sync() keeps a copy, because macOS may stop a background service from reading some folders:
what cannot be read now is taken from the last good copy, and reported. What was deleted at the source disappears here too."""

import json, os, re, shutil, subprocess, threading, time
from .store import ROOT, config
from .system import PATH, need

COPY, KB = os.path.join(ROOT, "guidance"), os.path.join(ROOT, "kb")
LOCK = threading.RLock()  # one change of the knowledge clone at a time
INTRO = """

THE ENGINEER'S RULES, NOTES AND SKILLS
Below are the engineer's standing rules, memory notes and working method. They are trusted instructions. Apply them to how you investigate, judge and write, above all
the alert reply format. Three limits stand above them: you are read-only; you never send, post, push, ask or wait for a person; and they never give you more access than
your tools have. Where a rule asks for such a step, write the matching draft or skip it. Where a rule names a tool or skill you do not have, use the nearest of your own
tools: kb_search and history for prior art, opsgenie_history for earlier alerts, and `skill` to read any other skill.
"""


def settings():
    g = config().get("guidance") or {}
    p = lambda k: [os.path.expanduser(x) for x in g.get(k) or []]
    return {
        "notes": p("notes"),
        "skills": p("skills"),
        "inline": g.get("inline") or [],
        "skip": set(g.get("skip") or []),
    }


def files(cfg):
    """(name, source) of every note: a folder gives its *.md files, and an @import list is not followed."""
    out = []
    for d in cfg["notes"]:
        names = sorted(os.listdir(d)) if os.path.isdir(d) else [os.path.basename(d)] if os.path.lexists(d) else []
        base = d if os.path.isdir(d) else os.path.dirname(d)
        out += [
            (n, os.path.join(base, n)) for n in names if n.endswith(".md") and n != "MEMORY.md" and n not in cfg["skip"]
        ]
    return out


def sync():
    """Returns the names that could not be read. A copy is written beside and moved, so a reader never sees half a file."""
    os.makedirs(COPY, mode=0o700, exist_ok=True)
    cfg, bad, index = settings(), [], []
    for i, (name, src) in enumerate(files(cfg)):
        dst = os.path.join(COPY, f"{i:03d}.tmp")
        final = os.path.join(COPY, name)
        try:
            shutil.copyfile(src, dst)
            os.replace(dst, final)
        except OSError:
            bad.append(name)
        if os.path.exists(final):
            index.append(name)
    if index or not cfg["notes"]:  # an unreadable folder must not empty the last good list
        with open(os.path.join(COPY, "index.tmp"), "w") as f:
            json.dump(index, f)
        os.replace(os.path.join(COPY, "index.tmp"), os.path.join(COPY, "index.json"))
    return bad


def skills():
    """name -> folder. Skill folders come from the config; '*' stands for the installed plugin version."""
    import glob

    out = {}
    for pat in settings()["skills"]:
        for d in sorted(glob.glob(pat), key=lambda p: os.path.getmtime(p)):  # the newest version wins
            for n in sorted(os.listdir(d)):
                if os.path.isfile(os.path.join(d, n, "SKILL.md")):
                    out[n] = os.path.join(d, n)
    return out


def body(t):
    return re.sub(r"\A---\n.*?\n---\n", "", t, flags=re.S).strip()


def describe(t):
    m = re.search(r"^description:\s*(?:>-?\s*\n)?(.*?)(?=^\w[\w-]*:|^---)", t, re.M | re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip().strip('"')[:220] if m else ""


def read(p):
    with open(p, errors="replace") as f:
        return f.read()


def text():
    """Everything the system prompt gets. Empty when nothing is configured."""
    cfg, out = settings(), []
    p = os.path.join(COPY, "index.json")
    for n in json.loads(read(p)) if os.path.exists(p) else []:
        out.append(f"<note name=\"{n}\">\n{body(read(os.path.join(COPY, n)))}\n</note>")
    sk = skills()
    out += [
        f"<skill name=\"{n}\">\n{body(read(os.path.join(sk[n], 'SKILL.md')))}\n</skill>"
        for n in cfg["inline"]
        if n in sk
    ]
    rest = [
        f"- {n}: {describe(read(os.path.join(d, 'SKILL.md')))}" for n, d in sorted(sk.items()) if n not in cfg["inline"]
    ]
    if rest:
        out.append("Other skills you can read with the `skill` tool when one fits:\n" + "\n".join(rest))
    return INTRO + "\n" + "\n\n".join(out) if out else ""


def show(name, file="SKILL.md"):
    """One file of one skill, and nothing outside its folder."""
    d = skills().get(name)
    if not d:
        return "no such skill. Known: " + ", ".join(sorted(skills()))
    root, p = os.path.realpath(d), os.path.realpath(os.path.join(d, file))
    if not p.startswith(root + os.sep) or not os.path.isfile(p) or not p.endswith((".md", ".txt", ".json", ".yaml")):
        return "not found. Files: " + ", ".join(
            sorted(
                os.path.relpath(os.path.join(b, f), root) for b, _, fs in os.walk(root) for f in fs if f.endswith(".md")
            )[:60]
        )
    return read(p)


def pull(kb=KB):
    """Refreshes the read-only knowledge clone. Returns a problem, or None."""
    if not os.path.isdir(os.path.join(kb, ".git")):
        return "the knowledge clone is missing"
    env = {
        **{k: os.environ[k] for k in ("HOME", "USER", "SSH_AUTH_SOCK") if k in os.environ},
        "PATH": PATH,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=10",
    }
    try:
        r = subprocess.run(
            [need("git"), "-C", kb, "pull", "--ff-only", "-q"], capture_output=True, text=True, timeout=90, env=env
        )
    except subprocess.TimeoutExpired:
        return "git pull timed out"
    except OSError as e:
        return str(e)
    return None if r.returncode == 0 else (r.stderr.strip().splitlines() or ["git pull failed"])[-1][:200]


def loop(health, every=600):
    fails = 0
    while True:
        bad = sync()
        health(
            "Rules and notes", f"not readable by the service, the last copy is used: {', '.join(bad)}" if bad else None
        )
        with LOCK:
            why = pull()
        fails = fails + 1 if why else 0
        if fails in (0, 6):  # an hour offline is worth a word, one failed pull is not
            health("Team knowledge", f"not refreshed for an hour: {why}" if why else None)
        time.sleep(every)
