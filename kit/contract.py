"""What crew and a module agree on, version 1: the block `crew` in a mod.json, the feed and the rows. crew reads with it, and `./module check` checks with it, so both say the same.
In words: docs/modules.md and docs/feed.md. A copy stands in crew/lib; change kit/contract.py, then ./module build."""

import re

# a mod.json without "version" is version 1. Higher only when an older crew would read a module wrongly; a new key that
# can be left out does not need it
VERSION = 1
# crew's own mod: only it may have a page with one of these names, which are commands of crew (orchestra.<id>)
OWN = "orchestra"
TAKEN = (
    "inbox",
    "history",
    "settings",
    "search",
    "note",
    "ticket",
    "main",
    "next",
    "fresh",
    "board",
    "sidebar",
    "fold",
    "work",
    "back",
    "esc",
    "session",
    "other",
)
TONES = ("blocked", "working", "idle", "dim", "accent", "muted", *(f"ansi{n}" for n in range(1, 7)))

text = lambda v: isinstance(v, str) and bool(v)
argv = lambda v: isinstance(v, list) and bool(v) and all(text(x) for x in v)
yes = lambda v: isinstance(v, bool)
number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
filed = lambda v: isinstance(v, dict) and text(v.get("file"))
pairs = lambda v: (
    isinstance(v, list) and all(isinstance(x, list) and len(x) == 2 and all(text(y) for y in x) for x in v)
)
form = lambda v: isinstance(v, dict) and argv(v.get("read")) and argv(v.get("save"))
looks = lambda v: (
    isinstance(v, dict)
    and argv(v.get("run"))
    and ("done" not in v or argv(v["done"]))
    and isinstance(v.get("after", []), list)
    and all(text(x) for x in v.get("after", []))
)

A_TEXT, A_COMMAND, A_FILE = "a text", "a command: a list of texts", "an object with a file"
# key: [is it right, what it must be]
PAGE = {
    "id": [lambda v: text(v) and bool(re.fullmatch(r"[a-z0-9-]{1,30}", v)), "small letters, digits and -, at most 30"],
    "title": [text, A_TEXT],
    "icon": [text, "the name of an icon"],
    "order": [number, "a number"],
    "words": [lambda v: isinstance(v, str), A_TEXT],
    "own": [yes, "true or false"],
    "window": [yes, "true or false"],
    "hidden": [yes, "true or false"],
    "check": [looks, "an object with the command run"],
    "tone": [text, A_TEXT],
    "mark": [text, "the path of a picture"],
    "new": [text, A_TEXT],
    "seek": [text, A_TEXT],
    "left": [text, A_TEXT],
    "act": [argv, A_COMMAND],
    "points": [argv, A_COMMAND],
    "status": [argv, A_COMMAND],
    "read": [argv, A_COMMAND],
    "proof": [argv, A_COMMAND],
    "ask": [argv, A_COMMAND],
    "cost": [argv, A_COMMAND],
    "feed": [filed, A_FILE],
    "rows": [filed, A_FILE],
    "settings": [form, "an object with the commands read and save"],
    "choices": [pairs, "a list of [button, message]"],
}
NEEDED = ("id", "title", "icon")


def page(p, mod=""):
    """(the page with only what is right, or None when it cannot be one; what is wrong)."""
    if not isinstance(p, dict):
        return None, ["a page is not an object"]
    name = p.get("id") if text(p.get("id")) else "a page"
    bad = [f"{name}: {k} is missing" for k in NEEDED if k not in p]
    out = {}
    for k, v in p.items():
        if k not in PAGE:
            bad.append(f"{name}: {k} is not known")
            continue
        if PAGE[k][0](v):
            out[k] = v
        else:
            bad.append(f"{name}: {k} must be {PAGE[k][1]}")
    if out.get("id") in TAKEN and mod != OWN:
        return None, [*bad, f"{name}: this id is taken by crew"]
    if out.get("tone") and out["tone"] not in TONES:
        bad.append(f"{name}: tone must be one of {', '.join(TONES)}")
        del out["tone"]
    return (out if all(k in out for k in NEEDED) else None), bad


def pages(manifest, mod=""):
    """The pages that a mod.json names, and what is wrong with it."""
    block = manifest.get("crew") if isinstance(manifest, dict) else None
    if block is None:
        return [], []
    if not isinstance(block, dict) or not isinstance(block.get("pages", []), list):
        return [], ["the block crew must be an object with a list of pages"]
    if (v := block.get("version", 1)) != VERSION:
        return [], [
            f"it is made for version {v} of the contract, this crew has version {VERSION}: update crew"
            if number(v) and v > VERSION
            else "version must be 1"
        ]
    got = [page(p, mod) for p in block.get("pages", [])]
    return [p for p, _ in got if p], [b for _, bad in got for b in bad]


def each(items, needs, name):
    if items is None:
        return []
    if not isinstance(items, list):
        return [f"{name} must be a list"]
    return [
        f"{name} {n + 1}: {k} is missing or wrong"
        for n, x in enumerate(items)
        for k, right in needs.items()
        if not isinstance(x, dict) or not right(x.get(k))
    ]


def feed(d):
    """What is wrong with a feed (docs/feed.md)."""
    if not isinstance(d, dict):
        return ["it is not an object"]
    items = d.get("items")
    bad = (
        each(items, {"id": text, "title": text, "ts": number}, "item")
        + each(d.get("cards"), {"id": text, "title": text}, "card")
        + each(d.get("points"), {"key": text, "text": text}, "point")
    )
    for i in items if isinstance(items, list) else []:
        for b in i.get("buttons") or [] if isinstance(i, dict) else []:
            if not (
                isinstance(b, dict) and text(b.get("label")) and (argv(b.get("args")) or isinstance(b.get("copy"), str))
            ):
                bad.append(f"item {i.get('id')}: a button needs a label, and args or copy")
    return bad + [
        f"{k} must be {w}"
        for k, right, w in (
            ("live", yes, "true or false"),
            ("count", number, "a number"),
            ("title", text, A_TEXT),
            ("word", text, A_TEXT),
            ("tone", text, A_TEXT),
        )
        if k in d and not right(d[k])
    ]


def rows(d):
    """What is wrong with the file of `rows` (docs/modules.md, Rows)."""
    if not isinstance(d, dict):
        return ["it is not an object"]
    return (
        each(d.get("find"), {"id": text, "title": text}, "find")
        + each(d.get("open"), {"key": text, "title": text}, "open")
        + each(d.get("news"), {"key": text, "title": text, "thread": lambda v: bool(v), "ts": number}, "news")
        + each(d.get("ended"), {"thread": lambda v: bool(v), "ts": number}, "ended")
        + each(d.get("limits"), {"name": text, "used": number}, "limit")
    )
