"""Messages into a chat. One counts as sent only when the chat's own transcript has it, and none goes out while a menu is open or the user types."""

import os, re, subprocess, time
import chats, store, tasks, window


def hc_send(terminal, text):
    """While the user types there, `hc send` waits, and after a minute without a key it sends their text along. Ended before that, it sends nothing."""
    r = store.sh("hc", "send", terminal, "--", text, timeout=20)
    return r.returncode == 0, (r.stderr or r.stdout).strip()


# `hc send` types the text and presses Enter. With a menu open (/model, /config, /resume, /help) the menu takes both:
# the message is lost, the menu picks
# something, and hc still says that it worked. With a half-typed message in the box, both go out as one. So look first,
# and keep every message until
# the session's own transcript has it.
UNKNOWN, GRACE, TRIES = (
    600,
    30,
    3,
)  # seconds a screen without a box must stay the same, seconds to wait for a message to show up, times to send it
HINTS = re.compile(r'^(Try "|Press up to edit queued)')  # grey hints in an empty box
MENU = re.compile(r"▔{10}|\b[Ee]sc to |\b[Ee]nter to |❯ \d+\.")


def screen_of(terminal):
    r = store.sh("hc", "read", terminal, timeout=15)
    return r.stdout if r.returncode == 0 else None


def input_box(screen):
    """What stands in Claude's input box, "" when it is empty, None when there is no box: a menu or dialog is open."""
    ls = [l.strip() for l in (screen or "").splitlines() if l.strip()]
    low = next((n for n in range(len(ls) - 1, -1, -1) if ls[n].startswith("─" * 10)), 0)
    top = next(
        (n for n in range(low - 1, -1, -1) if re.match(r"─.*─$", ls[n])), None
    )  # in a narrow pane only "─ the title ─" is left of it
    if top is None or low - top < 2 or len(ls) - low > 12 or not ls[top + 1].startswith("❯"):
        return None
    text = "\n".join(ls[top + 1 : low])[1:].strip()
    return "" if HINTS.match(text) else text


CSI = re.compile(
    r"\x1b\[([0-9:;<=>?]*)[ -/]*([@-~])|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()*+][A-Za-z0-9]|\x1b.|([\x00-\x1f])|([^\x00-\x1f]+)",
    re.S,
)


def painted(terminal, wait=2):
    """The screen with its colors, as Herdr paints it for someone who only watches. `hc read` gives the letters alone."""
    import select

    try:
        p = subprocess.Popen(
            ["hc", "attach", "--observe", terminal],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return ""
    out, end = b"", time.time() + wait
    try:
        while (left := end - time.time()) > 0 and select.select([p.stdout], [], [], min(left, 0.15) if out else left)[
            0
        ]:
            if not (x := os.read(p.stdout.fileno(), 1 << 16)):
                break
            out += x
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
    return out.decode(errors="ignore")


def faint(paint):
    """(the screen, the same without its faint letters, where the cursor stands), or None when this is not a whole paint."""
    full, bare, dim, cursor, begun = [""], [""], False, None, False
    for m in CSI.finditer(paint[paint.rfind("\x1b[2J") + 4 :] if "\x1b[2J" in paint else ""):
        args, cmd, ctl, text = m.groups()
        begun = begun or bool(text) or ctl == "\n"
        if text:
            full[-1] += text
            bare[-1] += " " * len(text) if dim else text
        elif ctl == "\n":
            full.append("")
            bare.append("")
        elif cmd == "m":
            ps = (args or "0").split(";")
            n = 0
            while n < len(ps):
                if ps[n] in ("38", "48", "58"):
                    n += 3 if ps[n + 1 : n + 2] == ["5"] else 5
                    continue  # the numbers of a color: a 2 there is not "faint"
                dim = True if ps[n] == "2" else False if ps[n] in ("", "0", "22") else dim
                n += 1
        elif not begun:
            continue  # it sets the tab stops first
        elif cmd == "C":
            full[-1] += " " * int(args or 1)
            bare[-1] += " " * int(args or 1)
        elif cmd == "H" and args:
            cursor = tuple(int(x or 1) for x in args.split(";")[:2])
            break  # the last thing of a paint; what follows is news
        elif cmd in ("A", "B", "D", "E", "F", "G", "H", "d", "f"):
            return None  # written here and there, not line by line
    return ("\n".join(full), "\n".join(bare), cursor) if cursor and len(cursor) == 2 else None


def suggested(terminal, box):
    """True only when this text is Claude's grey suggestion: all of it is faint, and the cursor stands before it. What the user typed is never faint."""
    got = faint(painted(terminal))
    if not got:
        return False
    screen, bare, (row, col) = got
    line = (screen.split("\n") + [""] * row)[row - 1]
    return (
        input_box(screen) == box
        and input_box(bare) == ""
        and line.lstrip().startswith("❯")
        and col == line.index("❯") + 3
    )


DRAFT, OPEN_MENU, UNREAD, USING, BEFORE, AGAIN = (
    "text in its input box",
    "a menu or dialog is open there",
    "its screen could not be read",
    "the user is using its tab",
    "the message before it is still on its way",
    "it did not arrive, it goes out again",
)


def not_now(terminal, mem=None):
    """Why nothing can be typed there now, or None. A text that the user typed holds it for as long as it stands there: it would go out along with the
    message. `mem` is the recorder's memory: only it can see for how long a screen without a box stays the same."""
    screen = screen_of(terminal)
    if screen is None:
        return UNREAD
    box = input_box(screen)
    seen = (mem if mem is not None else {}).setdefault("boxes", {})
    now = time.time()
    if box is not None:
        seen.pop(terminal, None)
        return None if box == "" or suggested(terminal, box) else DRAFT
    sign = "menu" if MENU.search(screen) else "?"
    if seen.get(terminal, ("",))[0] != sign:
        seen[terminal] = (sign, now)
    return (
        None if sign == "?" and now - seen[terminal][1] > UNKNOWN else OPEN_MENU
    )  # no box and no menu either: a Claude Code that looks different


def post(key, terminal, sid, take, apart=False):
    """Sends one message and keeps it in the state until it is known to have arrived. `key` is "main" or the task. `take(state)` gives the text, and the
    parts it took out of the state, in one step, so that nothing is lost in between; they go back when it cannot be sent. Returns (sent or on its way, why not)."""
    sid = chats.live_sid(terminal) or sid
    sizes = {x: os.path.getsize(x) for x in chats.transcripts(sid)}
    now = time.time()
    with store.state() as s:
        text, parts = take(s)
        p = {
            "terminal": terminal,
            "sid": sid,
            "text": text,
            "at": now,
            "last": now,
            "tries": 1,
            "from": sizes,
            "parts": parts,
        }
        s.setdefault("posts", {})[key] = p
    ok, err = hc_send(terminal, ("\n\n" if apart else "") + text)  # apart from what stands in the box
    end = time.time() + 5
    got = chats.arrived(p)
    while (ok or "timed out" in err) and sizes and not got and time.time() < end:
        time.sleep(0.4)
        got = chats.arrived(p)
    if not sizes:
        got = got or ok  # no transcript to look in: the word of hc has to do
    if got or not ok:
        with store.state() as s:
            s["posts"].pop(key, None)
            if not got:
                put_back(s, key, p)
    return ok or got, err


def put_back(s, key, p):
    q = p["parts"]
    to = s if key == "main" else s["tasks"][key]
    if key != "main" and to["state"] != "active":
        return
    for k in ("outbox", "asks"):
        if q.get(k):
            to[k] = q[k] + to.get(k, [])
    if q.get("did"):
        s["did"] = {**q["did"], **s.get("did", {})}  # a newer click about the same thing counts


def check_posts(terms, mem):
    """What was sent and not seen yet: it came after all, or it goes out again, never while it can still be on its way."""
    now = time.time()
    for key, p in list(store.peek_state().get("posts", {}).items()):
        here = p["terminal"] in terms
        main = store.peek_state()["main"] or {}
        end = None
        if chats.arrived(p, chats.live_sid(p["terminal"]) if here else None):
            end = "arrived"
        elif not here or (key == "main" and main.get("terminal") != p["terminal"]):
            end = "gone"
        elif (
            now - p["last"] < GRACE
            or window.status_of(terms[p["terminal"]]) not in ("idle", "done", "working")
            or not_now(p["terminal"], mem)
        ):
            continue
        elif p["tries"] >= TRIES:
            # the box was free each time: more likely the look at the transcript fails than the sending
            end = "not confirmed"
        else:
            print(f"{key}: not in the chat, sent again: {p['text'][:80]!r}", flush=True)
            with store.state() as s:
                if q := s.get("posts", {}).get(key):
                    q.update(tries=q["tries"] + 1, last=now)
            hc_send(p["terminal"], ("\n\n" if p["terminal"] in mem.get("boxes", {}) else "") + p["text"])
            continue
        with store.state() as s:
            s["posts"].pop(key, None)
            if end == "gone":
                put_back(s, key, p)
        if end != "arrived":
            print(f"{key}: {end}: {p['text'][:80]!r}", flush=True)
        if end != "arrived" and key != "main":
            store.event(key, "not confirmed", p["text"])


def hands_off(t):
    """True while the user is using this worker themselves."""
    if t.get("driver") != "you":
        return False
    return t.get("status") == "working" or time.time() - t.get("user_end", 0) < store.config()["hands_off_minutes"] * 60


def deliver(tid, text, force=False, mem=None, held=0):
    """Send to a worker, or hold it until the user is out of its terminal, and until nothing there would take the text or be sent along with it.
    `held`: so many of the waiting messages are in this text; they leave the list as it goes out."""
    term = store.peek_state()["tasks"][tid].get("terminal")
    busy_there = not_now(term, mem) if term else None
    with store.state() as s:
        t = s["tasks"][tid]
        if not t.get("terminal"):
            return False, "it has no running terminal; use `crew resume` first"
        if t.get("status") == "blocked":
            return False, "it is on a permission prompt or dialog; only the user answers those, in its tab"
        why = USING if hands_off(t) and not force else BEFORE if tid in s.get("posts", {}) else busy_there
        if why:
            if not held:
                t["outbox"].append(text)
            t["waits"] = {
                "why": why,
                "since": (t.get("waits") or {}).get("since") or int(time.time()),
                "now": force or (t.get("waits") or {}).get("now", False),
            }
        else:
            t["expect"] = int(time.time()) + 180
            t["waits"] = None
        t["sent_at"] = int(time.time())  # it has more to do, so an earlier "done" no longer asks to be closed
        term = t["terminal"]
    if why:
        if not held:
            store.event(tid, "held", text)
        return True, f"held: {why}; it goes out by itself after that"
    msg = f"[from the orchestrator (main agent), task {tid}] {text}"
    if tid not in ("",) and t.get("source") == "adopted" and not t.get("briefed"):
        msg += "\n\n" + tasks.REPORTING

    def take(s):
        b = s["tasks"][tid]["outbox"]
        s["tasks"][tid]["outbox"] = b[held:]
        return msg, {"outbox": b[:held]}

    ok, err = post(tid, term, t.get("session"), take, apart=mem is not None and term in mem.get("boxes", {}))
    with store.state() as s:
        t = s["tasks"][tid]
        if ok:
            t.update(briefed=True, review=False)
        else:
            t["expect"] = 0
            late = "timed out" in err  # the user began to type in between
            if late and not held:
                t["outbox"].append(text)
            if late or held:
                t["waits"] = {"why": DRAFT if late else AGAIN, "since": int(time.time()), "now": force}
    if not ok and late and not held:
        store.event(tid, "held", text)
        return True, f"held: {DRAFT}; it goes out by itself after that"
    if ok:
        store.event(tid, "sent", text, by="main")
    return ok, "sent" if ok else f"not confirmed ({err}); read it with `crew peek {tid}` before retrying"


def tell_main(s, text):
    s["outbox"].append(store.clean(text)[:3000])
