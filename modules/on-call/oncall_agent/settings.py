"""The settings page: every key of config.json and customers.json as a form. The files stay the source; the engineer may still edit them by hand."""

import hashlib, json, os, re, threading, time
from . import claude_models, customers, pagerduty, secret, store, vpn_login
from .system import MAC, ROOT, find

P = ("P1", "P2", "P3")
NAME, CHANNEL, HOSTPATH = r"[\w.-]+(/[\w.-]+)*", r"[CG][A-Z0-9]{6,}", r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(/[\w./-]+)?"
UNITS = {"minutes": "min", "seconds": "sec", "US dollars": "$"}
ONOFF = (("true", "On"), ("false", "Off"))
MODELS = tuple(claude_models.models(short=True))
EFFORTS = ((claude_models.STANDARD, "Standard"), *claude_models.EFFORTS)

EFFORT = "More effort thinks longer, costs more and uses your Claude limits faster. It can also reach the time and cost limit sooner."


def f(key, label, kind="text", help="", **k):
    return {"key": key, "label": label, "kind": kind, "help": help, **k}


# low and high: any number between them can be typed, step is only for - and +. Most are wide. These keep a page from
# being missed or late, so do not widen them:
# deadline_minutes (also how long PagerDuty stays silent when this computer dies, plus 10), poll_seconds (too often: the
# tool refuses; too seldom: a late page) and delay_minutes.
# laptop: decides what the agent may reach or who can read its messages, so a phone cannot change it.
GROUPS = [
    {
        "id": "work",
        "title": "Investigations",
        "laptop": False,
        "fields": [
            *[
                f(
                    f"deadline_minutes.{p}",
                    f"{p}: {'end as unsure' if p == 'P3' else 'page me'} when still unclear after (minutes)",
                    "number",
                    low=1,
                    high=120,
                )
                for p in P
            ],
            f("hard_limit_minutes", "End every investigation after (minutes)", "number", low=2, high=1440),
            f("max_parallel", "Investigations at the same time", "number", "A P1 may use two more.", low=1, high=99),
            f(
                "investigator",
                "Investigate in a Herdr tab",
                "choice",
                "You can open the tab and type in it. When a tab fails, the investigation goes on in the background.",
                options=(("headless", "Never, in the background"), ("p3", "P3 alerts only"), ("herdr", "All alerts")),
            ),
            *[
                x
                for p in P
                for x in (
                    f(f"model.{p}", f"Claude model for {p}", "choice", options=MODELS),
                    f(
                        f"effort.{p}",
                        f"Effort for {p}",
                        "choice",
                        EFFORT if p == "P1" else "",
                        options=EFFORTS,
                        beside=f"model.{p}",
                        both=f"Model and effort for {p}",
                    ),
                )
            ],
            f(
                "budget_usd",
                "Most that one investigation may cost (US dollars)",
                "number",
                "At the limit without an answer it pages you.",
                low=0.1,
                high=1000,
                step=1,
                decimals=2,
            ),
        ],
    },
    {
        "id": "less",
        "title": "Pages, repeats and handover",
        "laptop": False,
        "fields": [
            f(
                "group_pages",
                "One page for alerts of one customer within 10 minutes",
                "choice",
                "P1 and P2 that could not be settled. A real problem always pages.",
                options=ONOFF,
            ),
            f(
                "look_again",
                "Look once more before paging an unsure alert",
                "choice",
                "No page when it is closed by then.",
                options=ONOFF,
            ),
            f(
                "ask_repeats",
                "Ask at the third time of the same known bug",
                "choice",
                "Off also ends the mutes that you set there.",
                options=ONOFF,
            ),
            f("learn_from_close", "Closing an alert as proposed counts as right", "choice", options=ONOFF),
            f("loose_ends", "Handover text and Loose ends at the end of a shift", "choice", options=ONOFF),
        ],
    },
    {
        "id": "duty",
        "title": "On-call: Opsgenie and PagerDuty",
        "laptop": False,
        "fields": [
            f(
                "opsgenie_on",
                "Work Opsgenie alerts",
                "choice",
                "Off hands its open alerts back first and restores your rules there.",
                options=ONOFF,
            ),
            f(
                "pagerduty_on",
                "Work PagerDuty incidents",
                "choice",
                "Off hands its open incidents back first. It never changes your rules there.",
                options=ONOFF,
            ),
            f(
                "schedule",
                "On-call schedule",
                help="Its exact name in Opsgenie. It says when you are primary.",
                need=True,
            ),
            f(
                "pagerduty_schedule",
                "On-call schedule in PagerDuty",
                help="Its exact name there. Empty: the same name. Incidents count when their escalation policy calls it first.",
            ),
            f(
                "team",
                "Team whose alerts are worked, in Opsgenie",
                help="Its exact name in Opsgenie. With a wrong name no alert is found.",
                need=True,
                match=r'[^"\\]+',
            ),
            f("poll_seconds", "Look for new alerts every (seconds)", "number", low=10, high=60, step=5),
            f(
                "delay_minutes",
                "Your normal notifications wait (minutes)",
                "number",
                "While the agent is on duty. Used from the next time it goes on duty.",
                low=1,
                high=15,
            ),
        ],
    },
    {
        "id": "vpn",
        "title": "VPN login",
        "laptop": False,
        "fields": [
            f(
                "vpn_auto_login",
                "Log in to a VPN automatically",
                "choice",
                "With the login from the Keychain. Store one with: oncall vpn-store <customer>",
                options=ONOFF,
            )
        ],
    },
    {
        "id": "aws",
        "title": "AWS login",
        "laptop": True,
        "fields": [
            f(
                "sso_session",
                "SSO session",
                help="Its name in ~/.aws/config. Empty: the agent does not log in to AWS.",
                match=r"\w[\w.-]*",
            ),
            f(
                "sso_auto_login",
                "Renew the login automatically",
                "choice",
                "In a hidden Chrome. Sign in there once, under AWS login.",
                options=ONOFF,
            ),
            f(
                "sso_when_off",
                "Also while on-call is off",
                "choice",
                "Only where Herdr turns on-call on and off.",
                options=ONOFF,
            ),
        ],
    },
    {
        "id": "slack",
        "title": "Slack",
        "laptop": True,
        "fields": [
            f(
                "slack_post",
                "What it may post",
                "choice",
                options=(
                    ("off", "Nothing"),
                    ("dm_only", "The shift summary, to me"),
                    ("on", "Also replies in the internal alert threads"),
                ),
            ),
            f("slack.team", "Workspace ID", match=r"T[A-Z0-9]{6,}"),
            f("slack.user", "Your member ID", match=r"[UW][A-Z0-9]{6,}"),
            f(
                "slack.channels",
                "Internal alert channels",
                "lines",
                "Channel IDs, one per line, at most three.",
                match=CHANNEL,
                most=3,
            ),
        ],
    },
    {
        "id": "guidance",
        "title": "Rules and knowledge",
        "laptop": True,
        "fields": [
            f("guidance.notes", "Your notes", "lines", "Files or folders with *.md files, one per line."),
            f("guidance.skills", "Skill folders", "lines", "One per line, * is allowed."),
            f("guidance.inline", "Skills that every investigator gets in full", "lines", "Names, one per line."),
            f("guidance.skip", "Files to leave out", "lines", "File names, one per line."),
        ],
    },
    {
        "id": "computer",
        "title": "Jira, folders and this computer",
        "laptop": True,
        "fields": [
            f("jira_project", "Jira project", match=r"[A-Z][A-Z0-9_]+", need=True),
            f("jira_type", "Type of a new ticket", help="Task when empty."),
            f("agent_folder", "First folder for a new agent"),
            f(
                "opsgenie_keychain",
                "Keychain service with the Opsgenie keys",
                help="Both keys must be there before you save.",
                match=r"[\w.-]+",
                need=True,
            ),
            f("opsgenie_region", "Opsgenie region", "choice", options=(("eu", "EU"), ("us", "US"))),
            f(
                "pagerduty_keychain",
                "Keychain service with your PagerDuty key",
                help="Your own user token, as api_key.",
                match=r"[\w.-]+",
                need=True,
            ),
            f("pagerduty_region", "PagerDuty region", "choice", options=(("eu", "EU"), ("us", "US"))),
            f(
                "port",
                "Port of the web page",
                "number",
                "Used after a restart. The address changes with it.",
                low=1024,
                high=65535,
                plain=True,
            ),
            f(
                "web_settings",
                "Settings on the web page",
                "choice",
                "Only where Herdr turns on-call on and off. In Docker they are always there.",
                options=(("true", "Also there"), ("false", "Only in Herdr")),
            ),
        ],
    },
]
CUSTOMER = [
    f(
        "title",
        "Alert titles",
        "lines",
        "Patterns (regular expressions) for the start of the title, one per line.",
        regex=True,
    ),
    f(
        "integration",
        "Opsgenie integrations",
        "lines",
        "Patterns for the start of the integration name, one per line.",
        regex=True,
    ),
    f(
        "pagerduty",
        "PagerDuty services",
        "lines",
        "Patterns for the start of the service name, one per line. Empty: the short name of the customer and a hyphen.",
        regex=True,
    ),
    f(
        "aws",
        "AWS profiles",
        "lines",
        "Prefixes of the profiles that investigators may read with, one per line.",
        match=r"[\w.-]{2,}",
    ),
    f("kube", "Kubeconfig folder", help="Below ~/.kube/configs", match=NAME),
    f("bundle", "Knowledge folder", help="Below kb/customers", match=NAME),
    f("jira", "Name in Jira"),
    f("instana.url", "Instana address", match=r"https://[\w.-]+(:\d+)?/?"),
    f("instana.keychain", "Keychain service with the Instana token", match=r"[\w.-]+"),
    f(
        "slack.channel",
        "Slack channel for customer messages",
        help="Channel ID. A message goes there only after your click.",
        match=CHANNEL,
    ),
    f("slack.name", "Name of that channel", match=r"[\w-]+"),
    f("vpn", "VPN profiles", "lines", "Exact names, one per line."),
    f("vpn_keychain", "Keychain service with the VPN login", match=r"[\w.-]+"),
    f(
        "vpn_login_hosts",
        "Allowed VPN login pages",
        "map",
        "The password is typed on these pages only. One line for each profile: Profile = host/path",
        match=HOSTPATH,
    ),
    f(
        "vpn_clashes",
        "VPNs that cannot be up together",
        "map",
        "One line for each profile: Profile = other profile, other profile",
    ),
    f(
        "vpn_probe",
        "VPN test addresses",
        "map",
        "One line for each profile: Profile = host:port",
        match=r"[\w.-]+:\d+",
        one=True,
    ),
]


# When a change counts: while the service runs, and while on-call is off. Customers have one text for all.
NOW, START = "Used from now on, also while on-call is off.", "Used when you turn on-call on."
USED = {
    "work": (
        "Time limits and the number at the same time count at once, also for investigations that run now. The rest counts for new ones.",
        START,
    ),
    "duty": (
        "Used from now on. The wait of your normal notifications changes the next time it goes on duty.",
        "The schedule counts now, for the shift reminder. The rest is used when you turn on-call on.",
    ),
    "less": (
        "Used from now on.",
        "Loose ends and closing as proposed count now. The rest is used when you turn on-call on.",
    ),
    "vpn": ("Used at the next VPN login, also while on-call is off.",) * 2,
    "aws": (NOW, NOW),
    "slack": (NOW, NOW),
    "guidance": ("Used for new investigations.", START),
    "computer": (
        "Used from now on. A new port is used after a restart.",
        "Used from now on, also while on-call is off. A new port is used when you turn on-call on.",
    ),
    "customer": (
        "VPN, Slack and Jira use it from now on, investigations when they start.",
        "VPN, Slack and Jira use it from now on, investigations when you turn on-call on.",
    ),
}


def path(kind):
    return (
        customers.PATH if kind == "customers" else os.environ.get("ONCALL_CONFIG") or os.path.join(ROOT, "config.json")
    )


def read(kind):
    p = path(kind)
    if not os.path.exists(p):
        return {}
    with open(p) as h:
        return json.load(h)


def rev():
    h = hashlib.sha256()
    for k in ("config", "customers"):
        if os.path.exists(path(k)):
            with open(path(k), "rb") as x:
                h.update(x.read())
        h.update(b"|")
    return h.hexdigest()[:16]


def groups_of(c):
    """The keys with a value for each priority, filled up with the defaults."""
    return {k: {**store.DEFAULTS[k], **(c.get(k) or {})} for k in ("deadline_minutes", "model", "effort")}


def fits(fd, c):
    """An effort field offers only what the model beside it has."""
    return {**fd, "options": tuple(claude_models.efforts(dig(c, fd["beside"])))} if fd.get("beside") else fd


def dig(d, key):
    for k in key.split("."):
        d = d.get(k) if isinstance(d, dict) else None
    return d


def show(fd, v):
    """A value as the text that the form shows."""
    if fd["kind"] == "lines":
        return "\n".join([v] if isinstance(v, str) else v or [])
    if fd["kind"] == "map":
        return "\n".join(f"{k} = {x if isinstance(x, str) else ', '.join(x)}" for k, x in (v or {}).items())
    return "" if v is None else str(v).lower() if isinstance(v, bool) else str(v)


def field(fd, v):
    out = (
        {k: fd.get(k) for k in ("key", "label", "kind", "help")}
        | {k: fd[k] for k in ("beside", "both", "low", "high", "step", "decimals", "plain") if k in fd}
        | ({"unit": UNITS[u[1]]} if (u := re.search(r" \((minutes|seconds|US dollars)\)$", fd["label"])) else {})
        | {"value": show(fd, v)}
    )
    if "options" in fd:
        out["options"] = [list(o) for o in fd["options"]] + (
            [[out["value"]] * 2] if out["value"] not in dict(fd["options"]) else []
        )
    return out


SAVING = threading.Lock()


def moved():
    """Where Herdr turns on-call on and off, it also has the settings, and the web page only says so. Docker keeps them on the web page."""
    return os.path.isdir(os.path.join(ROOT, "launchd")) and read("config").get("web_settings") is not True


def absent():
    """What this computer cannot do has no settings either. Each word is a group, a key or the start of a key."""
    return [
        k
        for k, there in (
            ("vpn", find("aws-vpn-client")),
            ("aws", find("aws") and (not MAC or os.path.exists(vpn_login.CHROME))),
            ("slack", find("slackcli")),
            ("investigator", find("hc")),
        )
        if not there
    ]


def page(remote=False, without=()):
    skip = lambda k: any(k == w or k.startswith(w + "_") or k.startswith(w + ".") for w in without)
    fields = [
        x for x in CUSTOMER if not skip(x["key"]) or x["key"] == "aws"
    ]  # the AWS profiles of a customer are for reading, with any login
    c, cu = {**store.DEFAULTS, **read("config")}, {} if remote else read("customers")
    c.update(groups_of(c))
    return {
        "rev": rev(),
        "remote": remote,
        "moved": moved(),
        "used": USED["customer"],
        "blank": [] if remote else [field(x, None) for x in fields],
        "groups": [
            {
                "id": g["id"],
                "title": g["title"],
                "used": USED.get(g["id"]),
                "fields": [field(fits(x, c), dig(c, x["key"])) for x in g["fields"] if not skip(x["key"])],
            }
            for g in GROUPS
            if not skip(g["id"]) and not (remote and (g["laptop"] or moved()))
        ]
        + [
            {
                "id": "customer:" + k,
                "title": k,
                "customer": True,
                "used": USED["customer"],
                "fields": [field(x, dig(v, x["key"])) for x in fields],
            }
            for k, v in cu.items()
        ],
    }


def value(fd, text):
    """The text of one field as its value, or a ValueError that names the field."""
    text, bad = str(text).strip(), lambda why: ValueError(f"{fd['label']}: {why}")
    ok = lambda x: not fd.get("match") or (re.fullmatch(fd["match"], x) and ".." not in x)
    if fd["kind"] == "number":
        n = text.replace(",", ".") if fd.get("decimals") else text
        if (
            not re.fullmatch(r"[0-9]{1,6}" + (rf"(\.[0-9]{{1,{fd['decimals']}}})?" if fd.get("decimals") else ""), n)
            or not fd["low"] <= float(n) <= fd["high"]
        ):
            raise bad(f"enter a {'number' if fd.get('decimals') else 'whole number'} from {fd['low']} to {fd['high']}.")
        return int(float(n)) if float(n).is_integer() else float(n)
    if fd["kind"] == "choice":
        if text not in dict(fd["options"]) and not (
            fd["options"] is MODELS and re.fullmatch(r"[a-z0-9][a-z0-9.-]*(\[1m\])?", text)
        ):
            raise bad("choose one of the options.")
        return text == "true" if set(dict(fd["options"])) == {"true", "false"} else text
    if fd["kind"] == "lines":
        xs = list(dict.fromkeys(x.strip() for x in text.splitlines() if x.strip()))
        for x in xs:
            if fd.get("regex"):
                try:
                    if re.compile(x).match(""):
                        raise bad(f"{x} matches every alert.")
                except re.error as e:
                    raise bad(f"{x} is not a pattern ({e}).")
            elif not ok(x):
                raise bad(f"{x} does not look right.")
        if len(xs) > fd.get("most", 99):
            raise bad(f"at most {fd['most']}.")
        return xs
    if fd["kind"] == "map":
        out = {}
        for line in filter(None, (x.strip() for x in text.splitlines())):
            k, v = line.partition("=")[0].strip(), line.partition("=")[2].strip()
            xs = [x.strip() for x in v.split(",") if x.strip()]
            if not k or not xs or not all(map(ok, xs)) or (fd.get("one") and len(xs) > 1):
                raise bad(f"“{line}” does not look right.")
            out[k] = xs[0] if fd.get("one") else xs
        return out
    if not text and fd.get("need"):
        raise bad("this cannot be empty.")
    if text and (not ok(text) or "\n" in text):
        raise bad(f"{text} does not look right.")
    return text


def put(d, key, v):
    *up, last = key.split(".")
    for k in up:
        d[k] = d[k] if isinstance(d.get(k), dict) else {}
        d = d[k]
    if v in ("", [], {}) and v is not False:
        d.pop(last, None)
    else:
        d[last] = v


def write(kind, d):
    """Keeps the old file, then replaces it in one step."""
    p = path(kind)
    if os.path.exists(p):
        keep = os.path.join(ROOT, "backup", "settings")
        os.makedirs(keep, mode=0o700, exist_ok=True)
        with (
            open(p, "rb") as a,
            open(
                os.open(
                    os.path.join(keep, f"{kind}-{time.strftime('%Y%m%dT%H%M%S')}-{time.time_ns() % 10**6:06}.json"),
                    os.O_WRONLY | os.O_CREAT,
                    0o600,
                ),
                "wb",
            ) as b,
        ):
            b.write(a.read())
    tmp = p + ".new"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as h:
        json.dump(d, h, indent=1, ensure_ascii=False)
        h.write("\n")
    os.replace(tmp, p)


def swap(old, new):
    """In place, because every module holds the same dict."""
    old.update(new)
    for k in set(old) - set(new):
        old.pop(k)


def apply(svc):
    """What the service uses from now on. The port stays until a restart: it is already open."""
    swap(svc.cfg, {**store.config(), "port": svc.cfg["port"]})
    new = customers.load(customers.PATH)
    swap(customers.CUSTOMERS, new)
    swap(customers.VPN_GROUPS, {p: k for k, c in new.items() for p in c["vpn"]})
    if getattr(svc, "vpn", None):
        svc.vpn.saml = None
    if hasattr(svc.o, "forget"):
        svc.o.forget()


def save(svc, b, remote=False):
    with SAVING:  # two at once would write the same temporary file
        r = save_group(svc, b, remote)
        return {**r, "rev": rev()} if "ok" in r else r


def save_group(svc, b, remote=False):
    gid, vals = str(b.get("group")), b.get("values") or {}
    if b.get("rev") != rev():
        return {"error": "The settings changed in the meantime. Close this and open it again."}
    if remote and moved():
        return {"error": "The settings are in Herdr, on the laptop."}
    if gid.startswith("customer:"):
        return {"error": "change this on the laptop"} if remote else save_customer(svc, gid[9:], vals, b)
    g = next((g for g in GROUPS if g["id"] == gid), None)
    if not g or (remote and g["laptop"]):
        return {"error": "change this on the laptop" if g else "no such settings"}
    d, was = read("config"), {**store.DEFAULTS, **read("config")}
    for k in ("deadline_minutes", "model", "effort"):
        if any(x["key"].startswith(k + ".") for x in g["fields"]):
            d[k] = {**store.DEFAULTS[k], **(d.get(k) or {})}
    for x in g["fields"]:
        if x["key"] in vals:
            put(d, x["key"], value(x, vals[x["key"]]))
    new = {**store.DEFAULTS, **d}
    for x in g["fields"]:
        if (
            x.get("beside")
            and {x["key"], x["beside"]} & set(vals)
            and (e := dig(new, x["key"])) != claude_models.STANDARD
            and e not in claude_models.levels(m := dig(new, x["beside"]))
        ):
            return {
                "error": f"{x['label']}: {claude_models.name(m)} does not have the level {dict(EFFORTS).get(e, e)}. Choose another one, or Standard."
            }
    if max(new["deadline_minutes"].values()) >= new["hard_limit_minutes"]:
        return {
            "error": "An investigation must end later than it pages you: raise the end, or lower the minutes for P1 to P3."
        }
    if new["slack_post"] != "off" and not all((new["slack"] or {}).get(k) for k in ("team", "user")):
        return {"error": "To post, it needs the workspace ID and your member ID."}
    if not new["opsgenie_on"] and not new["pagerduty_on"]:
        return {"error": "At least one of Opsgenie and PagerDuty must be on."}
    changed = lambda *ks: any(new[k] != was[k] for k in ks)
    if new["opsgenie_on"] and changed("schedule", "opsgenie_on"):
        getattr(svc.o, "c", {"opsgenie": svc.o})["opsgenie"].on_call_ids(
            new["schedule"]
        )  # an OpsError when there is no such schedule
    if new["pagerduty_on"] and changed(
        "pagerduty_on",
        "pagerduty_schedule",
        "pagerduty_keychain",
        "pagerduty_region",
        *(() if new["pagerduty_schedule"] else ("schedule",)),
    ):
        p = pagerduty.Pager(lambda: new)  # an OpsError when the key, the schedule or your app alert there is not right
        p.on_call_ids(new["pagerduty_schedule"] or new["schedule"])
        p.enter_duty(p.me(), 0)
    if changed("schedule", "pagerduty_schedule", "opsgenie_on", "pagerduty_on"):
        svc.s.set("shift_next", 0)  # read the shift again at the next tick, not in an hour
    if new["opsgenie_keychain"] != was["opsgenie_keychain"]:
        for a in ("api_key", "sre_automation_api_key"):
            if not secret.read(new["opsgenie_keychain"], a):
                return {"error": f"The Keychain has no {a} in {new['opsgenie_keychain']}."}
    write("config", d)
    apply(svc)
    svc.s.event("service", "service", f"you changed the settings: {g['title']}")
    return {"ok": True, "restart": new["port"] != svc.cfg["port"]}


def save_customer(svc, name, vals, b):
    d = read("customers")
    if b.get("remove"):
        if name not in d:
            return {"error": "no such customer"}
        d.pop(name)
    else:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", name):
            return {"error": "A customer's short name has lower case letters, digits and hyphens."}
        if b.get("add") and name in d:
            return {"error": f"{name} exists already."}
        if not b.get("add") and name not in d:
            return {"error": "no such customer"}
        c = d.setdefault(name, {})
        for x in CUSTOMER:
            if x["key"] in vals:
                put(c, x["key"], value(x, vals[x["key"]]))
        for k, parts, what in (
            ("instana", ("url", "keychain"), "Instana needs both the address and the Keychain service."),
            ("slack", ("channel", "name"), "The Slack channel needs both its ID and its name."),
        ):
            have = [p for p in parts if (c.get(k) or {}).get(p)]
            if have and len(have) < 2:
                return {"error": what}
            if not have:
                c.pop(k, None)
        if not c.get("title") and not c.get("integration"):
            return {
                "error": "Give at least one pattern for the alert title or the integration, or no alert is matched to this customer."
            }
        for k in ("vpn_login_hosts", "vpn_clashes", "vpn_probe"):
            for p in c.get(k) or {}:
                if p not in (c.get("vpn") or []):
                    return {"error": f"{p} is not one of the VPN profiles of this customer."}
        for o, v in d.items():
            both = set(c.get("vpn") or []) & set(v.get("vpn") or []) if o != name else ()
            if both:
                return {"error": f"{sorted(both)[0]} already belongs to {o}."}
    write("customers", d)
    apply(svc)
    svc.s.event("service", "service", f"you {'removed' if b.get('remove') else 'changed'} the customer {name}")
    return {"ok": True}
