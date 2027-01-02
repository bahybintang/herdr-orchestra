"""The proof behind "done": what is claimed, how it was checked and what that showed. What can be read back, crew and its modules read themselves; the rest stays the worker's word, and is called that."""

import concurrent.futures, json, os, re, subprocess, time
import delivery, modules, store, tasks

# holds and fails: read back. wait: it still runs, or could not be reached; read again later. unread: nobody here can
# read it. said: the worker's word
STATES = ("holds", "fails", "wait", "unread")
DAY = 86400
LATE = 120  # seconds after which a report whose reading was cut off goes out without the worker
SECRET = re.compile(
    r"(?i)((?:bearer|basic)\s+|://[^\s/:@]+:|--?(?:password|passwd|token|secret|api-?key)[\s=]+|(?:x-amz-(?:signature|credential|security-token)|sig|signature|aws_secret_access_key|aws_session_token)\s*[=:]\s*)[^\s\"'@&|]+"
)
KEY_BLOCK = re.compile(r"-----BEGIN[^-]*PRIVATE KEY-----.*?(-----END[^-]*-----|$)", re.S)


def hide(text, most=300):
    """Command lines and output carry secrets in more forms than a message does."""
    text = SECRET.sub(lambda m: m[1] + "[removed]", KEY_BLOCK.sub("[removed]", text or ""))
    return " ".join(store.clean(text).split())[:most]


def parts(a):
    """The rows of a report, from its --proof, --check and --link."""
    rows = []
    for x in a.proof:
        p = [hide(y) for y in re.split(r"\s+\|\s+", x.strip(), maxsplit=2)]
        if len(p) != 3 or not all(p):
            store.die(
                f'Not recorded. Each --proof is "<claim> | <how you checked> | <what it showed>", and this one is not: {hide(x, 120)}'
            )
        rows.append({"what": p[0], "how": p[1], "shows": p[2], "ref": None, "want": [], "state": "said"})
    for x in a.check:
        ref, _, want = x.strip().partition(" = ")
        rows.append(row(ref, [hide(w, 40).lower() for w in want.split(",") if w.strip()]))
    have = {r["ref"] for r in rows}
    return rows + [{**row(l, []), "auto": True} for l in dict.fromkeys(a.link) if hide(l) not in have]


def row(ref, want):
    ref = hide(ref, 500)
    return {
        "what": ref + (f" is {', '.join(want)}" if want else ""),
        "how": "",
        "shows": "",
        "ref": ref,
        "want": want,
        "state": "wait",
    }


def ask_proof(rows):
    """What the modules know of these: {number: {state, says}}. Each answers only what it can read (docs/modules.md, Proof)."""
    body = json.dumps({"proof": [{"id": str(n), "ref": r["ref"], "want": r["want"]} for n, r in enumerate(rows)]})

    def one(p):
        try:
            r = subprocess.run(
                [os.path.expanduser(p["proof"][0]), *p["proof"][1:]],
                input=body,
                capture_output=True,
                text=True,
                timeout=45,
            )
            return json.loads(r.stdout)["proof"].items()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
            return []

    out = {}
    ps = [p for p in modules.pages() if p.get("proof")]
    with concurrent.futures.ThreadPoolExecutor(max(1, len(ps))) as pool:
        for got in pool.map(one, ps):
            for k, x in got:
                if k.isdigit() and int(k) < len(rows) and isinstance(x, dict):
                    out[int(k)] = {"state": x.get("state"), "says": hide(str(x.get("says") or ""))}
    return out


def look_up(url):
    """(The answer's number, where it ended): its head only, without a login, a cookie or anything of this Mac."""
    r = store.sh(
        *("curl", "-q", "-sIL", "--max-time", "10", "--max-redirs", "5", "--proto", "=http,https"),
        *("-o", "/dev/null", "-w", "%{http_code} %{url_effective}", "--", url),
        timeout=20,
    )
    code, _, end = r.stdout.partition(" ")
    return int(code) if code.isdigit() else 0, end or url


def own_look(ref):
    """What crew reads without a module: a file, a commit on any git host, a page that is open to everybody."""
    if m := re.fullmatch(r"([~/].*)@([0-9a-f]{7,40})", ref):
        return on_remote(os.path.expanduser(m[1]), m[2])
    if ref[:1] in "~/":
        path = os.path.expanduser(ref)
        if not os.path.exists(path):
            return "fails", "there is no such file"
        size = os.path.getsize(path)
        return "holds", "the folder is there" if os.path.isdir(
            path
        ) else f"the file is there, {max(1, size // 1024)} KB"
    if "[removed]" in ref:
        return "unread", "the link holds a secret, so it is not opened"
    if not re.match(r"https?://", ref):
        return "unread", "no module that is on can read this"
    if re.match(r"https?://github\.com/", ref):
        return "unread", "the module for GitHub does not read this, or is off"
    code, end = look_up(ref)
    if not code:
        return "wait", "no answer"
    if code in (404, 410):
        return "fails", f"answers {code} without a login"
    host = lambda u: re.sub(r"^https?://([^/:?#]+).*", r"\1", u).lower()
    if 200 <= code < 300 and host(end) == host(ref) and not re.search(r"(?i)log-?in|sign-?in|sso|auth", end[8:]):
        return "holds", "the page answers"
    return "unread", "it asks for a login or does not say"


def on_remote(folder, sha):
    """Is this commit on `origin`? Asks the server for its branches and fetches nothing."""
    git = lambda *a: store.sh("git", "-C", folder, *a, timeout=30)
    full = git("rev-parse", "--verify", "-q", f"{sha}^{{commit}}").stdout.strip()
    if not full:
        return "fails", "no such commit in this folder"
    r = git("ls-remote", "--heads", "--tags", "origin")
    if r.returncode:
        return "wait", "its remote does not answer"
    heads = [l.split("\t") for l in r.stdout.splitlines() if "\t" in l]
    strange = False
    for at, name in heads:
        if at == full or (ok := git("merge-base", "--is-ancestor", full, at).returncode) == 0:
            return "holds", f"on the remote, in {re.sub(r'^refs/[^/]+/', '', name)}"
        strange = strange or ok > 1
    return (
        ("unread", "the remote has branches that this folder does not know")
        if strange
        else ("fails", "not on the remote")
    )


def read_proof(rows):
    """Reads back what can be read, and fills in state and shows. A link nobody asked about stays only when a module knows it."""
    todo = [r for r in rows if r["ref"] and r["state"] in ("wait", "fails")]
    got = ask_proof(todo) if todo else {}
    for n, r in enumerate(todo):
        x = got.get(n)
        if x is None and r.get("auto"):
            r["state"] = "unread"
            continue
        state, says = (x["state"], x["says"]) if x else own_look(r["ref"])
        r["state"] = state if state in STATES else "unread"
        r["shows"] = says or ("" if state in STATES else "its module gave no usable answer")
    return [r for r in rows if not (r.get("auto") and r["state"] == "unread")]


def marks(p):
    """The rows by state, and whether there is no proof at all."""
    of = lambda *s: [r for r in p["rows"] if r["state"] in s]
    return of("fails"), of("wait"), of("holds"), of("said"), of("unread")


def none(t):
    """A done report without any proof. Work that a module started has its own check at its end (crew pr-done)."""
    return bool(t.get("proof")) and not t["proof"]["rows"] and not t.get("kind")


def proof_text(t):
    """For whoever must judge it: what does not hold first."""
    p = t.get("proof")
    if not p:
        return ""
    bad, wait, good, said, unread = marks(p)
    line = lambda r: r["what"] + (f": {r['shows']}" if r["shows"] else "")
    return "\n".join(
        [f"DOES NOT HOLD, crew read it itself: {line(r)}" for r in bad]
        + [f"not settled yet, crew reads it again and tells you: {line(r)}" for r in wait]
        + [f"holds, crew read it itself: {line(r)}" for r in good]
        + [f"worker's word: {r['what']} ({r['how']}): {r['shows']}" for r in said]
        + [f"worker's word, crew cannot read it: {line(r)}" for r in unread]
        + (["NO PROOF was given. Ask for it, or look yourself, before you close it."] if none(t) else [])
        + ([f"Not checked: {'; '.join(p['unchecked'])}"] if p["unchecked"] else [])
    )


def proof_card(t):
    """For the task's page."""
    p = t.get("proof")
    return p and {**{k: p.get(k) for k in ("rows", "unchecked", "why", "at")}, "none": none(t)}


def prove(tid):
    """Reads the proof of a task and keeps the result. The orchestrator gets the report together with it, once. Returns the task."""
    was = (store.peek_state()["tasks"].get(tid) or {}).get("proof")
    if not was:
        return None
    rows = read_proof([dict(r) for r in was["rows"]])
    with store.state() as s:
        t = s["tasks"].get(tid)
        if not t or not t.get("proof") or t["proof"]["at"] != was["at"]:
            return t  # a newer report took its place
        p = t["proof"]
        p["rows"] = rows
        first = p.get("due")
        if first:
            delivery.tell_main(
                s,
                f"{tid} {tasks.label(t)} reports done: {(t.get('outcome') or '')[:1500]}"
                + (f"\nLinks: {' '.join(p['links'])}" if p.get("links") else "")
                + f"\n{proof_text(t)}",
            )
        p["due"] = None
    if first:
        store.event(tid, "proof", proof_text(t), by="crew")
    return t


def proof_again(now):
    """Each few minutes: what still ran is read once more, and a report whose reading was cut off goes out."""
    for tid, t in store.peek_state()["tasks"].items():
        p = t.get("proof")
        if not p:
            continue
        if p.get("due"):
            if now - p["due"] > LATE:
                prove(tid)
            continue
        if not marks(p)[1]:
            continue
        if now - p["at"] > DAY:
            with store.state() as s:
                if (q := s["tasks"][tid]["proof"])["at"] == p["at"]:
                    for r in marks(q)[1]:
                        r.update(state="unread", shows=f"{r['shows']}, still after a day".strip(", "))
                    tell_end(s, s["tasks"][tid])
            continue
        t = prove(tid)
        if t and not marks(t["proof"])[1]:
            with store.state() as s:
                tell_end(s, s["tasks"][tid])


def tell_end(s, t):
    delivery.tell_main(
        s,
        f"The proof of {t['id']} {tasks.label(t)}{', closed already,' if t['state'] == 'closed' else ''} is complete now.\n{proof_text(t)}",
    )


def may_close(t, why):
    """Before the orchestrator closes it: what did not hold is read again, and needs a reason when it still does not."""
    if not t.get("proof") or not any(marks(t["proof"])[:2]):
        return
    t = prove(t["id"]) or t
    if (bad := marks(t["proof"])[0]) and not why:
        store.die(
            f"{t['id']} stays open, its proof does not hold: "
            + "; ".join(f"{r['what']}: {r['shows']}" for r in bad)
            + f'. Send it back to the worker, or say why it is done all the same: crew close {t["id"]} --unproven "<why>"'
        )
