"""MCP stdio server: the only tools an investigation agent has. Everything is read-only except its own log."""

import json, os, re, subprocess, sys, time, urllib.parse, urllib.request

if (
    __name__ == "__main__"
):  # the investigator's CLI starts this file by its path: look for the package, and not for modules beside this file
    sys.path[0] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from oncall_agent import guidance, secret, vpn
from oncall_agent import sources
from oncall_agent.ops import Ops, OpsError
from oncall_agent.pagerduty import Pager
from oncall_agent.customers import CUSTOMERS, VPN_GROUPS
from oncall_agent.policy import HOME, check, redact
from oncall_agent.store import ROOT, Store, config
from oncall_agent.system import PATH

ALERT, CUSTOMER = os.environ["ONCALL_ALERT"], os.environ["ONCALL_CUSTOMER"]
RUN, TAB = (
    os.environ.get("ONCALL_RUN", ""),
    os.environ.get("ONCALL_TAB"),
)  # TAB: the folder of an investigation in a Herdr tab
KNOWN = CUSTOMER in CUSTOMERS
S = Store()
ENV = {
    "HOME": HOME,
    "USER": os.environ.get("USER", ""),
    "TZ": "UTC",
    "AWS_PAGER": "",
    "LANG": "en_US.UTF-8",
    "PATH": PATH,
}
GET_OK = re.compile(r"^/api/(events|application-monitoring|infrastructure-monitoring)(/[A-Za-z0-9_.:/-]*)?$")
POST_OK = re.compile(
    r"^/api/(application-monitoring/(analyze/(call|trace)-groups|metrics/(applications|services|endpoints))|infrastructure-monitoring/metrics)$"
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def clip(t, n):
    n = max(500, min(int(n or 12000), 40000))
    return t if len(t) <= n else t[:n] + f"\n...[cut {len(t) - n} characters: narrow the query, or use grep or jq]"


def sh(argv, timeout=60, stdin=None):
    try:
        r = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=ENV,
            cwd=ROOT,
            **({"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}),
        )
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout}s"


def run_readonly(argv, jq=None, grep=None, max_chars=12000, timeout=60):
    ok, why = check(argv, CUSTOMER)
    if not ok:
        return "REFUSED: " + why
    code, out, err = sh(argv, min(int(timeout or 60), 120))
    if jq and code == 0:
        if re.search(r"\b(env|input_filename|include|import|\$ENV|\$__prog_args|\$__loc__)\b|\$ENV", jq):
            return "REFUSED: jq env, include and import are not allowed"
        code, out, err = sh(["jq", "-r", "--", jq], 20, out)
    if grep:
        try:
            rx = re.compile(grep, re.I)
        except re.error as e:
            return f"bad grep pattern: {e}"
        out = "\n".join(l for l in out.splitlines() if rx.search(l[:4000]))
    return redact(clip((out or "(no output)") + (f"\n[exit {code}] {err[-1500:]}" if code else ""), max_chars))


def instana(method, path, query=None, body=None, max_chars=12000):
    if not KNOWN or not CUSTOMERS[CUSTOMER]["instana"]:
        return "Instana is not set up here for this customer. Use the alert payload."
    if ".." in path or not (GET_OK if method == "GET" else POST_OK).match(path):
        return "REFUSED: only event, application and infrastructure monitoring reads"
    base, svc = (CUSTOMERS[CUSTOMER]["instana"][k] for k in ("url", "keychain"))
    url = base + path + ("?" + urllib.parse.urlencode(query, doseq=True) if query else "")
    req = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body or {}).encode() if method == "POST" else None,
        headers={
            "Authorization": "apiToken " + secret.read(svc, "api_token"),
            "Content-Type": "application/json",
            "User-Agent": "oncall-agent",
        },
    )
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=45) as r:
            return redact(clip(r.read(4_000_000).decode(errors="replace"), max_chars))
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}: {redact(e.read(800).decode(errors='replace'))}"


def bundle():
    return os.path.join(ROOT, "kb", "customers", CUSTOMERS[CUSTOMER]["bundle"])


def kb_search(query, limit=6):
    if not KNOWN:
        return "No customer was identified, so there is no knowledge bundle."
    c, o, e = sh(
        [
            "okf",
            "search",
            " ".join(re.findall(r"[\w.:/-]+", query)).lstrip("-"),
            bundle(),
            "--scope",
            "project",
            "--limit",
            str(min(int(limit), 15)),
        ]
    )
    return redact(clip(o or e, 10000))


def kb_show(concept):
    if not KNOWN or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_/.-]*", concept) or ".." in concept:
        return "REFUSED: give a concept id from kb_search"
    root = os.path.realpath(bundle())
    p = os.path.realpath(os.path.join(root, concept if concept.endswith(".md") else concept + ".md"))
    if not p.startswith(root + os.sep) or not os.path.isfile(p):
        return "not found"
    with open(p, errors="replace") as f:
        return redact(clip(f.read(), 24000))


def history(text="", days=90):
    since, words = time.time() - min(int(days), 365) * 86400, re.findall(r"[\w.-]{3,}", text.lower())
    rows = S.q(
        "SELECT tiny,priority,title,resource,created,verdict,confidence,summary,cause,impact,recommendation,feedback,feedback_note,paged,state "
        "FROM alerts WHERE customer=? AND created>? AND id<>? ORDER BY created DESC LIMIT 400",
        CUSTOMER,
        since,
        ALERT,
    )
    score = lambda r: sum(w in (str(r["title"]) + str(r["resource"]) + str(r["cause"])).lower() for w in words)
    rows = [r for r in rows if not words or score(r)]
    rows.sort(key=lambda r: (-score(r), -r["created"]))
    for r in rows:
        r["created"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(r["created"]))
        r["paged"] = bool(r["paged"])
    return redact(
        clip(json.dumps(rows[:15], indent=1) if rows else "No earlier investigations for this customer match.", 14000)
    )


def recent_alerts():
    """The team's alerts of the last days, newest first, cached for an hour and shared by all agents."""
    c = S.get("alert_cache")
    if c and time.time() - c["at"] < 3600:
        return c["rows"]
    from oncall_agent.triage import customer_of

    o, rows, bad = Ops(), [], []
    page = lambda off: o.call(
        "GET",
        "/alerts",
        {"query": f'teams: "{config()["team"]}"', "limit": 100, "offset": off, "sort": "createdAt", "order": "desc"},
    )["data"]
    row = lambda a: [
        customer_of(a),
        a["tinyId"],
        a["priority"],
        a["createdAt"][:16],
        a["status"],
        (a.get("report") or {}).get("closeTime"),
        a["message"][:200],
    ]
    try:
        for off in (
            range(0, 800, 100) if sources.on("opsgenie") else ()
        ):  # slowly, one page at a time: acks share Opsgenie's rate limit
            rows += map(row, page(off))
            time.sleep(0.7)
    except OpsError as e:
        bad.append(e)
    try:  # the same alert can be in both, so a count of both together is too high: the number says which tool
        rows += map(
            row,
            Pager().recent(config().get("pagerduty_schedule") or config()["schedule"])
            if sources.on("pagerduty")
            else (),
        )
    except OpsError as e:
        bad.append(e)
    if bad and not rows:
        raise bad[0]
    rows.sort(key=lambda r: r[3], reverse=True)
    S.set("alert_cache", {"at": time.time(), "rows": rows})
    return rows


def opsgenie_history(title_words):
    if not KNOWN:
        return "No customer was identified."
    ws = [w.lower() for w in re.findall(r"[A-Za-z0-9_-]{3,}", title_words)][:8]
    allrows = recent_alerts()
    rows = [r for r in allrows if r[0] == CUSTOMER and all(w in r[6].lower() for w in ws)]
    out = [f"{len(rows)} alerts with all of these words since {allrows[-1][3] if allrows else '?'} UTC"]
    out += [
        f"#{t} {p} {c} {st}" + (f" closed after {ct // 60000}m" if ct else "") + f" | {m}"
        for _, t, p, c, st, ct, m in rows[:30]
    ]
    return redact("\n".join(out))


def active():
    rows = S.q(
        "SELECT tiny,priority,title,state,started,verdict,summary FROM alerts WHERE customer=? AND id<>? AND "
        "(state IN('queued','investigating') OR finished>?) ORDER BY seen DESC LIMIT 20",
        CUSTOMER,
        ALERT,
        time.time() - 3600,
    )
    return redact(json.dumps(rows, indent=1)) if rows else "No other investigation for this customer in the last hour."


def jira_search(words):
    if not KNOWN:
        return "No customer was identified."
    ws = " ".join(re.findall(r"[A-Za-z0-9_.-]{2,}", words)[:6])
    jql = (
        f'project = {config()["jira_project"]} AND issuetype in ("[System] Problem", "[System] Incident") AND text ~ "{CUSTOMERS[CUSTOMER]["jira"]}" '
        f'AND text ~ "{ws}" ORDER BY updated DESC'
    )
    c, o, e = sh(
        [
            "acli",
            "jira",
            "workitem",
            "search",
            "--jql",
            jql,
            "--limit",
            "10",
            "--csv",
            "--fields",
            "key,issuetype,status,summary",
        ],
        45,
    )
    return redact(clip(o if c == 0 else f"Jira search failed: {e[-400:]}", 6000))


def vpn_connect(profile):
    return vpn.ask(S, ALERT, profile)


def note(text):
    S.event(ALERT, "note", text)
    return "logged"


VERDICTS = ("real", "known", "noise", "recovered", "unsure")


def submit_verdict(verdict, severity, confidence, summary, cause, impact, recommendation, evidence, drafts=None):
    if verdict not in VERDICTS:
        return f"verdict must be one of {VERDICTS}"
    j = lambda v: redact(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))[:8000]
    new = dict(
        severity=j(severity),
        confidence=j(confidence),
        summary=j(summary),
        cause=j(cause),
        impact=j(impact),
        recommendation=j(recommendation),
        evidence=j(evidence),
        verdict=verdict,
    )
    if not S.x(
        f"UPDATE alerts SET {','.join(k + '=?' for k in new)} WHERE id=? AND (?='' OR run=?)",
        *new.values(),
        ALERT,
        RUN,
        RUN,
    ):
        return "REFUSED: another investigator has taken over this alert. Stop here."
    if drafts:  # a new verdict replaces the drafts of the one before
        S.x("DELETE FROM outbox WHERE alert=? AND status='waiting'", ALERT)
    for d in (drafts or [])[:6]:
        if d.get("kind") in (
            "internal_thread",
            "customer_message",
            "close_alert",
            "mute",
            "jira",
            "knowledge",
            "command",
        ):
            S.x(
                "INSERT INTO outbox(alert,ts,kind,text,finding,changes,hours) VALUES(?,?,?,?,?,?,?)",
                ALERT,
                time.time(),
                d["kind"],
                redact(str(d.get("text", "")))[:6000],
                str(d.get("finding") or "")[:20],
                int(d["kind"] == "command" and d.get("changes") is not False),
                d["hours"] if d["kind"] == "mute" and type(d.get("hours")) in (int, float) else None,
            )
    S.event(ALERT, "verdict", f"{verdict} ({confidence}): {summary}")
    return "recorded. If you learn something that changes it, submit again. Otherwise stop here."


def get_alert():
    with open(os.path.join(TAB, "task")) as f:
        return f.read()


def mark(name):
    open(os.path.join(TAB, name), "a").close()


def log(kind, text):
    """In a tab nobody reads Claude's output, so the live log is written here."""
    if TAB:
        S.event(ALERT, kind, text)


def P(req, **props):
    return {"type": "object", "properties": props, "required": req}


T, I, L = {"type": "string"}, {"type": "integer"}, {"type": "array", "items": {"type": "string"}}
TOOLS = {
    "run_readonly": (
        run_readonly,
        "Run one read-only aws or kubectl command, given as an argv list. There is no shell: no pipes, no variables. "
        "aws: ['aws','cloudwatch','describe-alarms','--profile','<p>','--region','<r>',...]. kubectl: ['kubectl','get','pods','-n','x','--kubeconfig','<file>','--context','<ctx>']. "
        "Prometheus: kubectl get --raw '/api/v1/namespaces/<ns>/services/<svc>:9090/proxy/api/v1/query?query=<urlencoded>'. Filter with jq or grep.",
        P(["argv"], argv=L, jq=T, grep=T, max_chars=I, timeout=I),
    ),
    "instana": (
        instana,
        "Instana REST read, for customers that have it. GET /api/events/<eventId>, or POST /api/application-monitoring/analyze/call-groups with a body.",
        P(
            ["method", "path"],
            method={"type": "string", "enum": ["GET", "POST"]},
            path=T,
            query={"type": "object"},
            body={"type": "object"},
            max_chars=I,
        ),
    ),
    "kb_search": (
        kb_search,
        "Search the team's knowledge bundle for this customer: known issues, guardrails, access.",
        P(["query"], query=T, limit=I),
    ),
    "kb_show": (kb_show, "Read one knowledge concept in full, by the id kb_search printed.", P(["concept"], concept=T)),
    "skill": (
        lambda name, file="SKILL.md": clip(guidance.show(name, file), 30000),
        "Read one of the engineer's or team's skills by name. Another file of the skill: give its relative path.",
        P(["name"], name=T, file=T),
    ),
    "history": (
        history,
        "Earlier investigations by these agents for this customer, with verdicts and the engineer's feedback. An empty text lists the latest.",
        P([], text=T, days=I),
    ),
    "opsgenie_history": (
        opsgenie_history,
        "How often alerts whose title has all of these words fired for this customer recently, and how long each lasted. A number with PD is a PagerDuty incident; the same alert can be in Opsgenie too, so do not add them up. Use 1 to 3 distinctive words.",
        P(["title_words"], title_words=T),
    ),
    "active": (active, "Other investigations for this customer that are running now or ended in the last hour.", P([])),
    "jira_search": (jira_search, "Search the MSP incidents and problems of this customer.", P(["words"], words=T)),
    "vpn_connect": (
        vpn_connect,
        "Ask the service to connect a VPN. Needed only for private cluster endpoints; the AWS APIs and Instana need none.",
        P(
            ["profile"],
            profile={"type": "string", "enum": sorted(p for p, c in VPN_GROUPS.items() if c == CUSTOMER) or ["none"]},
        ),
    ),
    "note": (
        note,
        "Write one short line to the live log the engineer watches: what you found or what you check next.",
        P(["text"], text=T),
    ),
    "submit_verdict": (
        submit_verdict,
        "Record the result. Call it as soon as you are sure, and again if it changes.",
        P(
            ["verdict", "severity", "confidence", "summary", "cause", "impact", "recommendation", "evidence"],
            verdict={"type": "string", "enum": list(VERDICTS)},
            severity={"type": "string", "enum": ["SEV1", "SEV2", "SEV3", "none"]},
            confidence={"type": "string", "enum": ["high", "medium", "low"]},
            summary=T,
            cause=T,
            impact=T,
            recommendation=T,
            evidence=T,
            drafts={
                "type": "array",
                "items": P(
                    ["kind", "text"],
                    kind={
                        "type": "string",
                        "enum": [
                            "internal_thread",
                            "customer_message",
                            "close_alert",
                            "mute",
                            "jira",
                            "knowledge",
                            "command",
                        ],
                    },
                    text=T,
                    finding={
                        "type": "string",
                        "enum": ["root_cause", "impact", "action", "monitoring_gap"],
                        "description": "internal_thread only: the important finding it reports",
                    },
                    changes={
                        "type": "boolean",
                        "description": "command only: false when it only reads, true when it changes anything",
                    },
                    hours={"type": "number", "description": "mute only: for how many hours, 1 to 168"},
                ),
            },
        ),
    ),
}
if TAB:
    TOOLS["get_alert"] = (get_alert, "The alert to investigate, with the access you have. Call it first.", P([]))


def main():
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if "id" not in m:
            continue
        meth, p, res, err = m.get("method"), m.get("params") or {}, None, None
        if meth == "initialize":
            res = {
                "protocolVersion": p.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "oncall", "version": "1"},
            }
        elif meth == "tools/list":
            res = {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (_, d, s) in TOOLS.items()]}
            if TAB:
                mark("ready")  # the service types its first sentence only now: without tools Claude gives up
        elif meth == "tools/call":
            loud = p.get("name") not in ("note", "submit_verdict", "get_alert")
            try:
                if TAB:
                    mark("begun")
                if loud:
                    i = p.get("arguments") or {}
                    log(
                        "tool",
                        f"{p.get('name')} "
                        + (" ".join(map(str, i["argv"])) if isinstance(i.get("argv"), list) else json.dumps(i)),
                    )
                text, bad = TOOLS[p["name"]][0](**(p.get("arguments") or {})), False
            except (OpsError, OSError, KeyError, TypeError, ValueError, AttributeError) as e:
                text, bad = f"error: {redact(str(e))[:500]}", True
            if loud:
                log("result", str(text)[:1500])
            res = {"content": [{"type": "text", "text": str(text)}], "isError": bad}
        elif meth == "ping":
            res = {}
        else:
            err = {"code": -32601, "message": "unknown method"}
        sys.stdout.write(
            json.dumps({"jsonrpc": "2.0", "id": m["id"], **({"error": err} if err else {"result": res})}) + "\n"
        )
        sys.stdout.flush()


if __name__ == "__main__":
    main()
