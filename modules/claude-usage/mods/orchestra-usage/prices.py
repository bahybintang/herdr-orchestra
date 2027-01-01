"""What one answer of Claude costs at list prices. An estimate, never the bill.

The prices by model and the sum come from Over9k (https://github.com/herunan/herdr-over9k), MIT License,
Copyright (c) 2026 the Over9k authors. The licence text is in LICENSE-over9k beside this file."""

import re

# Dollars per million tokens: input, output, cache read. A cache write is 1.25x input for 5 minutes, 2x for an hour.
# platform.claude.com/docs/en/about-claude/pricing, 2026-12-29. After a change here, raise VERSION: the costs already
# worked out are made again.
VERSION = 1
PRICES = {
    "Fable 5.2": (8, 40, 0.2),
    "Fable 5.1": (10, 50, 0.25),
    "Fable 5": (10, 50, 1),
    "Opus 5.6": (4, 20, 0.2),
    "Opus 5.5": (4, 20, 0.2),
    "Opus 5": (5, 25, 0.5),
    "Sonnet 5.6": (2, 10, 0.1),
    "Sonnet 5.5": (2, 10, 0.1),
    "Sonnet 5": (2, 10, 0.2),
    "Sonnet 4.6": (3, 15, 0.3),
    "Haiku 5.5": (0.1, 0.5, 0.01),
    "Haiku 4.5": (1, 5, 0.1),
}
FAMILY = {
    "fable": (10, 50, 1),
    "opus": (5, 25, 0.5),
    "sonnet": (3, 15, 0.3),
    "haiku": (1, 5, 0.1),
}  # a model that is not listed


def model_name(mid):
    """ "claude-opus-5-6" -> "Opus 5.6"; also in the longer names of Bedrock and Vertex."""
    m = re.search(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?![\d])", mid or "")
    return f"{m.group(1).capitalize()} {m.group(2)}{'.' + m.group(3) if m.group(3) else ''}" if m else None


def cost(name, u):
    p = PRICES.get(name) or FAMILY.get(name.split()[0].lower())
    if not p:
        return None
    hour = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    five = max((u.get("cache_creation_input_tokens") or 0) - hour, 0)
    return (
        (2 if u.get("speed") == "fast" else 1)
        * (
            (u.get("input_tokens") or 0) * p[0]
            + (u.get("output_tokens") or 0) * p[1]
            + (u.get("cache_read_input_tokens") or 0) * p[2]
            + five * p[0] * 1.25
            + hour * p[0] * 2
        )
        / 1e6
    )
