#!/usr/bin/env python3
"""An invented chat in a terminal, for the pictures: chat.py main|c12|c9|c7|c11. It draws again when the terminal changes size, and does nothing else."""

import re, shutil, signal, sys, textwrap, time

B, D, N, A, G, Y = "\033[1m", "\033[2m", "\033[0m", "\033[34m", "\033[32m", "\033[33m"
CHATS = {
    "main": [
        ("you", "good morning. what needs me?"),
        (
            "say",
            "Three things, all in your Inbox:\n- **SHOP-402 coupons** (c9): 3 orders still use an old coupon. Keep the service until they are paid, or close them now?\n- **Ines** asks for a look at the delivery dates PR.\n- **DESK-1290**: a new colleague in support needs access to the reports.\n\nFinished overnight: **Backups: keep 35 days** (c7). The PR is open and its checks pass.\n\n**Needs you: 3**",
        ),
        (
            "you",
            "check SHOP-418 with priority, and move the lumen image cache like the ticket says. stop before production",
        ),
        (
            "tool",
            "crew start --customer Northwind --title \"SHOP-418 payment error: find the cause\" --urgent",
            "Started c12 in Northwind",
        ),
        (
            "tool",
            "crew start --customer Lumen --title \"PLAT-77 image cache: move to new cluster\"",
            "Started c11 in Lumen, in its own worktree",
        ),
        (
            "say",
            "Started both:\n- **SHOP-418 payment error: find the cause** (c12), first in line\n- **PLAT-77 image cache: move to new cluster** (c11), up to staging. It asks you before production.\n\n**Needs you: 3**",
        ),
        ("note", "c12 reports: the bank answers after 20 to 30 seconds, we stop at 10"),
        (
            "say",
            "**SHOP-418:** the cause is clear. Two banks answer late, and we give up after 10 seconds while the payment goes through. Priya's open PR retries with the same payment id and fixes it. The worker now lists the orders that are still open.\n\n**Needs you: 3**",
        ),
    ],
    "c12": [
        ("you", "Shoppers see an error while the card was charged (SHOP-418). Find the cause. Read only, no changes."),
        ("tool", "Read src/payments/charge.ts", "142 lines"),
        ("tool", "Bash: bank log of Tuesday, answers over 10 s", "31 of 6,204 payments, 2 banks"),
        (
            "say",
            "The cause is the time limit. `bank.send` stops after 10 seconds, and two banks answer after 20 to 30. The payment goes through, and the order stays **open**.",
        ),
        ("tool", "crew report update \"cause found: we stop at 10 s, two banks need 30\"", "Reported."),
        ("busy", "Listing the orders that are still open"),
    ],
    "c9": [
        ("you", "Remove the old coupon service (SHOP-402). Ask before you delete anything."),
        ("tool", "Bash: search for callers of coupons-v1", "1 left: checkout, for orders from before October"),
        ("say", "Nothing new uses the old service. **3 unpaid orders** still have one of its coupons."),
        (
            "tool",
            "crew report question \"3 unpaid orders use an old coupon. Keep the service until they are paid, or close them now?\"",
            "Reported. The answer comes here.",
        ),
    ],
    "c7": [
        ("you", "Keep database backups for 35 days instead of 7. Up to the pull request."),
        ("tool", "Edit terraform/database.tf", "1 line changed"),
        ("tool", "gh pr create", "northwind/platform#91"),
        ("say", "The pull request is open and its checks pass. It costs about $14 a month more."),
    ],
    "c11": [
        ("you", "Move the image cache to the new cluster (PLAT-77), up to staging."),
        ("tool", "Bash: helm diff on staging", "2 resources added, 0 removed"),
        ("say", "Staging runs on the new cluster. I compare the hit rate of both for 30 minutes."),
        ("busy", "Comparing: old 94.1%, new 93.8%"),
    ],
}


def styled(s):
    return re.sub(r"`(.+?)`", A + r"\1" + N, re.sub(r"\*\*(.+?)\*\*", B + r"\1" + N, s))


def wrap(s, w, first="", rest="  "):
    bare = lambda x: re.sub(r"[*`]", "", x)
    out, line = [], ""  # the marks take no room
    for word in s.split(" "):
        if line and len(bare(line)) + 1 + len(bare(word)) > w:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    return [(first if n == 0 else rest) + styled(x) for n, x in enumerate([*out, line])]


def draw(*_):
    w, h = shutil.get_terminal_size()
    w -= 6
    out = []
    for kind, text, *more in CHATS[sys.argv[1]]:
        if kind == "you":
            out += [
                "",
                *[f"{A}❯{N} {B}{x}{N}" if n == 0 else f"  {B}{x}{N}" for n, x in enumerate(textwrap.wrap(text, w))],
            ]
        elif kind == "tool":
            out += ["", *wrap(text, w, f"{G}●{N} "), f"  {D}⎿  {more[0]}{N}"]
        elif kind == "note":
            out += ["", *[f"{D}{x}{N}" for x in wrap(text, w, "◆ ")]]
        elif kind == "busy":
            out += ["", f"{Y}✻{N} {text}… {D}(2m 14s){N}"]
        else:
            out.append("")
            for n, p in enumerate(text.split("\n")):
                out += (
                    [""]
                    if not p
                    else wrap(p[2:], w - 2, "  - ", "    ")
                    if p.startswith("- ")
                    else wrap(p, w, "● " if n == 0 else "  ")
                )
    foot = ["", D + "─" * (w + 4) + N, f"❯ ", D + "─" * (w + 4) + N]
    out = [*out, *foot][-(h - 1) :]
    sys.stdout.write("\033[2J\033[H\033[?25l" + "\n" * max(0, h - 1 - len(out)) + "\n".join(out))
    sys.stdout.flush()


if __name__ == "__main__":
    signal.signal(signal.SIGWINCH, draw)
    draw()
    while True:
        time.sleep(3600)
