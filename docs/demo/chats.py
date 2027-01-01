#!/usr/bin/env python3
"""Invented Claude Code chats of 30 days, for the costs in the pictures. Writes in $HOME/.claude/projects, so only for a home that was made for the demo."""

import datetime as dt, json, os, random, sys

if not os.path.exists(os.path.expanduser("~/.demo")):
    sys.exit("Not a demo home: it has no file .demo")
random.seed(7)
now = dt.datetime.now(dt.timezone.utc)
at = os.path.expanduser("~/.claude/projects/-demo")
os.makedirs(at, exist_ok=True)
NAMED = {
    "d0000000-main": 24,
    "d0000000-c12": 14,
    "d0000000-c9": 11,
    "d0000000-c7": 19,
    "d0000000-c11": 16,
    "d0000000-c8": 8,
    "d0000000-c6": 9,
}  # the chats of the demo's tasks


def chat(name, day, n, model):
    with open(f"{at}/{name}.jsonl", "w") as f:
        for i in range(n):
            t = (now - dt.timedelta(days=day, minutes=i)).isoformat().replace("+00:00", "Z")
            u = {
                "input_tokens": random.randint(200, 3000),
                "output_tokens": random.randint(300, 4000),
                "cache_read_input_tokens": random.randint(40000, 180000),
                "cache_creation_input_tokens": random.randint(500, 9000),
            }
            f.write(
                json.dumps(
                    {
                        "type": "assistant",
                        "timestamp": t,
                        "requestId": f"{name}-{i}",
                        "message": {"model": model, "usage": u},
                    }
                )
                + "\n"
            )


for name, n in NAMED.items():
    chat(name, 0, n, "claude-opus-5-6")
for day in range(30):
    for k in range(random.randint(1, 3)):
        chat(
            f"old{day:02d}{k}xx",
            day,
            random.randint(10, 50),
            random.choice(["claude-opus-5-6", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"]),
        )
