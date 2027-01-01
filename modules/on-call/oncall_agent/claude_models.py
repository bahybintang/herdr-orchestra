"""The Claude models and effort levels that a setting can choose from: one list for crew and for the on-call agent.
The same file stands in crew/bin and in oncall_agent. Change both; a test compares them when both are there.
Each model, each short name and its standard effort were started once with Claude Code 2.1.358 on 1 January 2027.
Levels for each model: https://code.claude.com/docs/en/model-config"""

import re

MODELS = (
    "claude-opus-5-6",
    "claude-opus-5-5",
    "claude-sonnet-5-6",
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
    "claude-fable-5-2",
)
NEWEST = {
    "opus": "claude-opus-5-6",
    "sonnet": "claude-sonnet-5-6",
    "haiku": "claude-haiku-5-5",
    "fable": "claude-fable-5-2",
}  # a short name always starts the newest one: what that is now
EFFORTS = (("low", "Low"), ("medium", "Medium"), ("high", "High"), ("xhigh", "Extra high"), ("max", "Maximum"))
STANDARD = "auto"  # no --effort: Claude Code takes the model's own level


def parts(model):
    m = re.match(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)", NEWEST.get(model, model or ""))
    return (m[1], (int(m[2]), int(m[3] or 0))) if m else (None, (0, 0))


def name(model):
    """Opus 5.6, or Newest Opus (now 5.6) for a short name."""
    family, (a, b) = parts(model)
    if not family:
        return model
    v = f"{a}.{b}" if b else str(a)
    return f"Newest {family.capitalize()} (now {v})" if model in NEWEST else f"{family.capitalize()} {v}"


def levels(model):
    """The effort levels that this model has. None are known for a model that is not in the table of the docs."""
    family, v = parts(model)
    if family == "fable" or v >= {"opus": (4, 7), "sonnet": (5, 0), "haiku": (5, 5)}.get(family, (99, 0)):
        return [k for k, _ in EFFORTS]
    return ["low", "medium", "high", "max"] if family in ("opus", "sonnet") and v == (4, 6) else []


def standard(model):
    """The level that the model takes by itself, or None when it is not known."""
    return "medium" if NEWEST.get(model, model) in MODELS else None


def models(short=False):
    return [(m, name(m)) for m in (*(NEWEST if short else ()), *MODELS)]


def efforts(model):
    s = standard(model)
    return [(STANDARD, f"Standard ({s})" if s else "Standard"), *(e for e in EFFORTS if e[0] in levels(model))]


def flags(effort):
    """The arguments for `claude`. Nothing for the standard, so that it starts as it did without the setting."""
    return ["--effort", effort] if effort and effort != STANDARD else []


def start(cfg, priority):
    """The model and the effort of an investigation."""
    return ["--model", cfg["model"][priority], *flags((cfg.get("effort") or {}).get(priority))]
