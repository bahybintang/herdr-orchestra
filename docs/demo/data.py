#!/usr/bin/env python3
"""The invented work in the pictures: the lists of crew (~/.crew/view) and a terminal for each task. Only in a home that was made for the demo."""

import datetime as dt, json, os, subprocess, sys, time

H = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
V = f"{H}/.crew/view"
now = int(time.time())
if not os.path.exists(f"{H}/.demo"):
    sys.exit("Not a demo home: it has no file .demo")


def app(cmd, **a):
    r = subprocess.run(["herdr-app", "do", cmd, json.dumps(a)], capture_output=True, text=True)
    return json.loads(r.stdout or "{}")


def put(name, d):
    os.makedirs(V, exist_ok=True)
    json.dump(d, open(f"{V}/{name}.json", "w"), ensure_ascii=False)


ago = lambda m: now - m * 60
midnight = int(dt.datetime.now().replace(hour=0, minute=0, second=0).timestamp())
GH, JI = "https://github.com/", "https://northwind.atlassian.net/browse/"

TASKS = [  # id, project, title, group, minutes, now, asked, links
    (
        "c12",
        "Northwind",
        "SHOP-418 payment error: find the cause",
        "working",
        14,
        "Cause found: we stop at 10 seconds, two banks need 30",
        "Check SHOP-418 with priority",
        [JI + "SHOP-418"],
    ),
    (
        "c9",
        "Northwind",
        "SHOP-402 coupons: remove the old service",
        "needs",
        42,
        "3 unpaid orders use an old coupon",
        "Remove the old coupon service, ask before you delete anything",
        [JI + "SHOP-402"],
    ),
    (
        "c7",
        "Northwind",
        "PLAT-81 backups: keep 35 days",
        "review",
        65,
        "PR #91 is open, its checks pass",
        "Keep database backups for 35 days",
        [GH + "northwind/platform/pull/91"],
    ),
    (
        "c11",
        "Lumen",
        "PLAT-77 image cache: move to new cluster",
        "working",
        21,
        "Staging runs on the new cluster, comparing both",
        "Move the image cache like the ticket says, stop before production",
        [JI + "PLAT-77"],
    ),
    (
        "c13",
        "Lumen",
        "Delivery dates: answer Ines",
        "queued",
        3,
        "Waits for a free place",
        "Draft an answer for Ines",
        [GH + "lumen/website/pull/1043"],
    ),
]
QUESTION = dict(
    id="i31",
    source="task",
    kind="question",
    task="c9",
    title="Keep the old coupon service until 3 orders are paid, or close them now?",
    who="Northwind, SHOP-402 coupons",
    ask="Keep the old coupon service until 3 orders are paid, or close them now?",
    context="Nothing new uses the service. 3 unpaid orders from September still have one of its coupons, together $86. Keeping it costs about $2 a day.",
    options=[
        "Keep it until the 3 orders are paid, at most 14 days, then remove it",
        "Close the 3 orders now and remove it today",
    ],
    links=[JI + "SHOP-402"],
    ts=ago(38),
    got=ago(38),
    state="open",
    waiting=False,
    customer="Northwind",
    about="SHOP-402 coupons: remove the old service",
)


def slack(i, name, place, text, minutes, show, **k):
    return {
        **dict(
            id=i,
            source="slack",
            title=text[:60],
            who=f"{name} in {place}",
            ask=text,
            md=text,
            name=name,
            place=place,
            context="",
            options=[],
            links=["https://northwind.slack.com/archives/C01/p1"],
            key=f"C01/{i}",
            thread=["C01", i],
            ts=ago(minutes),
            got=ago(minutes),
            state="open",
            waiting=False,
            log=[],
            groups=[],
            before=[],
            until=None,
            show=show,
            sorted=ago(minutes),
            need="yes" if show == "needs" else "no",
            todo=None,
            why="",
        ),
        **k,
    }


INBOX = [
    slack(
        "i32",
        "Ines Vidal",
        "#website",
        "Could you look at the delivery dates PR today? I would like to ship it before the weekend. The open point is what we show when a supplier gives no date.",
        55,
        "needs",
    ),
    dict(
        id="i33",
        source="jira",
        title="New starter needs access to the reports",
        who="Marek Dvorak",
        ask="Since Monday we have a new colleague in support who needs to read the sales reports.",
        context="",
        options=[],
        links=[JI + "DESK-1290"],
        key="DESK-1290",
        ts=ago(95),
        got=ago(95),
        state="open",
        waiting=False,
        log=[],
        until=None,
        show="needs",
        sorted=ago(90),
        need="yes",
        todo=None,
        why="",
    ),
    dict(
        id="i34",
        source="note",
        title="Ask Tomasz about the new cluster's budget",
        who="you",
        ask="",
        context="",
        options=[],
        links=[],
        ts=ago(180),
        got=ago(180),
        state="open",
        waiting=False,
        log=[],
        until=now + 86400,
        show="later",
    ),
    slack("i35", "Priya Nair", "#payments", "Thanks, that fixed it! :tada:", 130, "aside", why="Only thanks"),
]
DONE = [
    ("c8", "Lumen", "Dark mode: review the PR", "Reviewed #34: two comments, both about contrast", 150, 21),
    ("c6", "Northwind", "Alert: disk full on staging", "Old build files removed, a weekly cleanup is on", 260, 34),
    ("c5", "Lumen", "Order history: slow on phones", "One query instead of 40. From 3.1 s to 0.4 s", 1560, 75),
    ("c4", "Northwind", "Status page for support", "It is live, and support has the link", 1700, 90),
    ("c3", "Northwind", "Monthly cost report", "Sent as a draft. 6% lower than November", 3000, 40),
]


def costs(card, done):
    """Real sums of the invented chats (chats.py), by crew itself."""
    sys.path.insert(0, f"{H}/.crew/lib")
    import reading, store

    rows = [(t["id"], t["title"], t["customer"], "active") for t in card] + [
        (i, t, name, "closed") for i, name, t, *_ in done
    ]
    store.peek_state = lambda: {
        "tasks": {
            i: dict(id=i, title=t, customer=n, session=f"d0000000-{i}", state=s, ended=ago(200)) for i, t, n, s in rows
        },
        "mains": [{"session": "d0000000-main"}],
    }
    reading.cmd_cost(None)


def main():
    terms, card = {}, []
    for tid, name, title, group, mins, line, ask, links in TASKS:
        if group != "queued":
            sp = next(
                (
                    x
                    for x in json.loads(subprocess.run(["herdr-app", "ls"], capture_output=True, text=True).stdout)[
                        "spaces"
                    ]
                    if x["name"] == name
                ),
                None,
            )
            folder = f"{H}/code/{name.lower()}"
            os.makedirs(folder, exist_ok=True)
            a = dict(folder=folder, argv=[sys.executable, f"{HERE}/chat.py", tid], focus=False)
            d = (
                app("tab.new", space=sp["id"], name=title, **a)
                if sp
                else app("space.new", name=name, tab=title, machine="", **a)
            )
            terms[tid] = d.get("terminal")
        card.append(
            dict(
                id=tid,
                customer=name,
                title=title,
                group=group,
                now=line,
                ask=ask,
                links=links,
                terminal=terms.get(tid),
                source="crew",
                since=ago(mins // 2),
                created=ago(mins),
                wrote=ago(1 if group == "working" else mins // 2),
                model="claude-opus-5-6",
                folder=f"{H}/code/{name.lower()}",
                options=QUESTION["options"] if tid == "c9" else [],
                context=QUESTION["context"] if tid == "c9" else "",
                outcome=line if group == "review" else None,
                said_md=line,
                typed=None,
                tags=[],
                held=None,
                question=tid == "c9",
            )
        )
    r = subprocess.run(
        [
            "hc",
            "run",
            "--json",
            "--bg",
            "--keep",
            "--no-parent",
            "--cwd",
            f"{H}/.crew",
            "--",
            sys.executable,
            f"{HERE}/chat.py",
            "main",
        ],
        capture_output=True,
        text=True,
    )
    chat = json.loads(r.stdout)["address"]
    at = f"{H}/.config/herdr-app/layouts/herdr-orchestra.json"
    d = json.load(open(at))

    def walk(n):
        if n.get("id") == "chat":
            n["content"] = {"terminal": chat}
        for c in n.get("children", []):
            walk(c)

    walk(d)
    json.dump(d, open(at, "w"), indent=1)
    put(
        "board",
        dict(
            tasks=card,
            main=dict(
                terminal=chat,
                session="d0000000-main",
                started=ago(70),
                active=ago(1),
                status="done",
                wrote=ago(1),
                said="SHOP-418: the cause is clear. Two banks answer late",
                held=None,
            ),
            max=5,
            colors={"Northwind": 0, "Lumen": 1},
            inbox=INBOX,
            follow=[QUESTION],
            settled=[],
            loose=[],
            cleared=[],
            closed=[
                dict(id=i, customer=c, title=t, outcome=o, ended=ago(m), closed_by="main", links=[])
                for i, c, t, o, m, _ in DONE
            ],
            finished=2,
        ),
    )
    hist = [
        dict(
            id=c["id"],
            customer=c["customer"],
            title=c["title"],
            ask=c["ask"],
            state="active",
            created=c["created"],
            ended=None,
            outcome=None,
            links=c["links"],
            spans=[[c["created"], None if c["group"] == "working" else c["since"]]],
            events=[],
            decisions=[],
        )
        for c in card
        if c["group"] != "queued"
    ]
    hist += [
        dict(
            id=i,
            customer=c,
            title=t,
            ask=t,
            state="closed",
            created=ago(m + n),
            ended=ago(m),
            outcome=o,
            links=[],
            spans=[[ago(m + n), ago(m)]],
            events=[],
            decisions=[],
        )
        for i, c, t, o, m, n in DONE
    ]
    put(
        "history",
        dict(
            tasks=hist,
            mains=[dict(session="d0000000-main", started=ago(70), ended=None)],
            colors={"Northwind": 0, "Lumen": 1},
        ),
    )
    costs(card, DONE)
    put("sources", dict(errors={}, at={k: now for k in ("jira", "prs", "slack", "usage")}))
    put("fetch", dict(pid=0, start=now - 9, only=None, now=None, failed={}, end=now - 2))


main()
