#!/usr/bin/python3 -I
"""The user's pull requests, through `gh`. The page runs this; in a terminal:
  prs.py list [--mine] [--old] [--search X]   what waits for the user, or what they opened
  prs.py show <link>                          one pull request with its conversation
  prs.py read                                 read GitHub now
  prs.py proof                                crew gives links on standard input and gets back how they stand (docs/modules.md, Proof)
`act` is the user's own click and refuses agents."""

import argparse, contextlib, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from outside import Store, ago, ask_json, clean, die, finish, run_for_user, sh, show, stamp, tidy, user_only

OLD = 30 * 86400
PR_URL = r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)"
store = Store("github-prs")


def accounts():
    r = sh("gh", "auth", "status")
    if r.returncode == 127:
        raise RuntimeError("gh is not installed: brew install gh, then gh auth login")
    return re.findall(r"account (\S+) \(", r.stdout)


def token(name):
    return {"GH_TOKEN": sh("gh", "auth", "token", "--user", name).stdout.strip()}


def account_for(url, first=None):
    """The GitHub account that can see this pull request, and its environment."""
    for n in ([first] if first else []) + accounts():
        env = token(n)
        with contextlib.suppress(Exception):
            ask_json("gh", "pr", "view", url, "--json", "number", env=env)
            return n, env
    die("None of your GitHub accounts can open this pull request.")


def get():
    names = accounts()
    out = {"review": [], "mine": []}
    if not names:
        raise RuntimeError("gh is not logged in: gh auth login")
    for n in names:
        env = token(n)
        for k, flag in (("review", "--review-requested=@me"), ("mine", "--author=@me")):
            for x in ask_json(
                "gh",
                "search",
                "prs",
                flag,
                "--state=open",
                "--sort=updated",
                "--limit",
                "100",
                "--json",
                "number,title,url,repository,author,createdAt,updatedAt,isDraft",
                env=env,
            ):
                if all(x["url"] != y["url"] for y in out[k]):
                    out[k].append(
                        {
                            "account": n,
                            "n": x["number"],
                            "title": clean(x["title"]),
                            "url": x["url"],
                            "repo": x["repository"]["nameWithOwner"],
                            "who": x["author"]["login"],
                            "draft": x["isDraft"],
                            "created": stamp(x["createdAt"]),
                            "updated": stamp(x["updatedAt"]),
                        }
                    )
    return out


def for_crew(d):
    rows = {p["url"]: p for p in d.get("review", []) + d.get("mine", [])}.values()
    return {
        "at": d.get("at"),
        "brief": f"{len(d.get('review', []))} pull requests to review",
        "find": [
            {
                "id": p["url"],
                "group": "Pull requests",
                "icon": "git-pull-request",
                "tone": "ansi2",
                "title": p["title"],
                "sub": f"{p['repo']} #{p['n']}",
                "words": p["who"],
            }
            for p in rows
        ],
    }


def cmd_list(a):
    d = store.data()
    now = time.time()
    q = (a.search or "").lower()
    at = d.get("at")
    print(f"Read {ago(at)} ago." if at else "Not read yet.", f"Last try failed: {d['error']}" if d.get("error") else "")
    rows = [
        x
        for x in d.get("mine" if a.mine else "review", [])
        if (not a.old or now - x["created"] > OLD) and q in f"{x['repo']} {x['title']} {x['who']}".lower()
    ]
    print(f"{len(rows)} open pull requests " + ("the user opened" if a.mine else "waiting for the user's review"))
    for x in rows:
        print(
            f"  {x['repo']}#{x['n']}  {x['title'][:110]}  (by {x['who']}, opened {ago(x['created'])} ago, changed {ago(x['updated'])} ago{', draft' if x['draft'] else ''})\n    {x['url']}"
        )


def split(url):
    return (re.fullmatch(PR_URL, url) or die("Not a pull request link.")).groups()


def changes(a):
    """The changed files, each as rows of [sign, line number, text]."""
    split(a.ref)
    _, env = account_for(a.ref, a.account)
    r = sh("gh", "pr", "diff", a.ref, timeout=60, env=env)
    files = []
    if r.returncode:
        die(r.stderr.strip()[:200] or "GitHub did not return the changes.")
    for part in re.split(r"(?m)^diff --git ", r.stdout)[1:]:
        rows, old, new, inside = [], 0, 0, False
        path = (
            re.search(r"(?m)^\+\+\+ b/(.+)$", part)
            or re.search(r"(?m)^--- a/(.+)$", part)
            or re.match(r"a/(.+?) b/", part)
        )
        for l in part.split("\n")[1:]:
            h = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", l)
            if h:
                old, new, inside = int(h[1]), int(h[2]), True
                rows.append(["@", None, l])
                continue
            if not inside or not l or l[0] == "\\":
                continue
            if l[0] == "-":
                rows.append(["-", old, l[1:]])
                old += 1
            elif l[0] == "+":
                rows.append(["+", new, l[1:]])
                new += 1
            else:
                rows.append([" ", new, l[1:]])
                old += 1
                new += 1
        files.append(
            {
                "path": path[1] if path else "?",
                "add": sum(x[0] == "+" for x in rows),
                "del": sum(x[0] == "-" for x in rows),
                "more": max(0, len(rows) - 500),
                "rows": [[k, n, clean(x)[:400]] for k, n, x in rows[:500]],
            }
        )
    print(json.dumps({"files": files[:150]}))


def standing(rollup):
    """(all checks, the names of the failed ones, the ones that run)."""
    checks = [
        {
            "name": c.get("name") or c.get("context") or "check",
            "state": (c.get("conclusion") or c.get("state") or "PENDING").upper(),
        }
        for c in rollup or []
    ]
    bad = ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE")
    wait = ("PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED")
    return checks, [c["name"] for c in checks if c["state"] in bad], [c for c in checks if c["state"] in wait]


def in_words(checks, bad, wait):
    return (
        None
        if not checks
        else f"{len(bad)} failed: {', '.join(bad)[:80]}"
        if bad
        else f"{len(wait)} running"
        if wait
        else f"{len(checks)} passed"
    )


# ---- proof: how the things that a worker names stand now. Only reads
GONE = re.compile(r"HTTP 4(04|10|22)|Could not resolve to|no commit found", re.I)


def as_any(get):
    """The answer of the first account that can see it, or None when none of them can."""
    names = accounts()
    if not names:
        raise RuntimeError("gh is not logged in")
    for n in names:
        try:
            return get(token(n), n)
        except RuntimeError as e:
            if not GONE.search(str(e)):
                raise
    return None


def judge(now, checks, want, over=False):
    """`now`: the words that are true of it. Failed checks count against it, and running ones leave it open, unless the worker said `red`. `over`: it ended, so nothing is waited for."""
    _, bad, wait = checks
    words = ", ".join([*now, *([f"checks: {x}"] if (x := in_words(*checks)) else [])])
    miss = [w for w in want if w not in (*now, "green", "red")]
    if miss:
        return "fails", f"not {' and not '.join(miss)}: {words}"
    if "red" in want:
        return "holds", words
    if bad:
        return "fails", words
    return ("wait" if wait and not over else "holds"), words


def proof_pr(url, want):
    f = as_any(
        lambda env, n: {
            **ask_json(
                "gh", "pr", "view", url, "--json", "state,isDraft,reviewDecision,statusCheckRollup,reviews", env=env
            ),
            "me": n,
        }
    )
    if f is None:
        return "fails", "none of your GitHub accounts can see it"
    last = {}
    for r in f.get("reviews") or []:
        if r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            last[(r.get("author") or {}).get("login")] = r["state"]
    now = [f["state"].lower()]
    if f.get("isDraft"):
        now.append("draft")
    if f.get("reviewDecision") == "APPROVED" or last.get(f["me"]) == "APPROVED":
        now.append("approved")
    if f.get("reviewDecision") == "REVIEW_REQUIRED":
        now.append("review still needed")
    return judge(now, standing(f.get("statusCheckRollup")), want, over=f["state"] != "OPEN")


def proof_commit(repo, sha, want):
    def get(env, _):
        at = f"repos/{repo}/commits/{sha}"
        c = ask_json("gh", "api", at, env=env)
        runs = ask_json("gh", "api", f"{at}/check-runs?per_page=100", env=env).get("check_runs") or []
        return c, runs + (ask_json("gh", "api", f"{at}/status", env=env).get("statuses") or [])

    got = as_any(get)
    if got is None:
        return "fails", "this commit is not on GitHub"
    c, all_ = got
    # a run that did not end has "status", and "conclusion" only after that
    checks = standing([{**x, "state": x.get("state") or x.get("status")} for x in all_])
    if not checks[0] and time.time() - stamp(c["commit"]["committer"]["date"]) < 300 and "red" not in want:
        return "wait", "on GitHub, its checks may not have started yet"
    return judge(["on github"], checks, want)


def proof_run(repo, n, want):
    r = as_any(lambda env, _: ask_json("gh", "api", f"repos/{repo}/actions/runs/{n}", env=env))
    if r is None:
        return "fails", "none of your GitHub accounts can see this run"
    words = f"{r.get('name') or 'run'}: {(r.get('conclusion') or r.get('status') or '').replace('_', ' ')}"
    if r.get("status") != "completed":
        return "wait", words
    end = r.get("conclusion")
    right = lambda w: end == "success" if w in ("green", "success") else end != "success" if w == "red" else end == w
    return "holds" if all(map(right, want or ["green"])) else "fails", words


def proof_release(repo, tag, want):
    r = as_any(lambda env, _: ask_json("gh", "api", f"repos/{repo}/releases/tags/{tag}", env=env))
    if r is None:
        return "fails", "there is no such release"
    now = ["draft" if r.get("draft") else "published"]
    return judge(now, ([], [], []), want)


def cmd_proof(a):
    out = {}
    for x in json.load(sys.stdin).get("proof") or []:
        url, want = x["ref"].split("#")[0].split("?")[0].rstrip("/"), x.get("want") or []
        repo = r"https://github\.com/([\w.-]+/[\w.-]+)"
        try:
            if m := re.match(PR_URL + r"(/|$)", url):
                got = proof_pr(f"https://github.com/{m[1]}/pull/{m[2]}", want)
            elif m := re.fullmatch(repo + r"/commit/([0-9a-f]{7,40})", url):
                got = proof_commit(m[1], m[2], want)
            elif m := re.match(repo + r"/actions/runs/(\d+)(/|$)", url):
                got = proof_run(m[1], m[2], want)
            elif m := re.fullmatch(repo + r"/releases/tag/([^/\s]+)", url):
                got = proof_release(m[1], m[2], want)
            else:
                continue
        except Exception as e:
            got = "wait", f"GitHub could not be read: {clean(str(e))[:120]}"
        out[x["id"]] = {"state": got[0], "says": clean(got[1])}
    print(json.dumps({"proof": out}, ensure_ascii=False))


def cmd_show(a):
    repo, num = split(a.ref)
    acct, env = account_for(a.ref, a.account)
    f = ask_json(
        "gh",
        "pr",
        "view",
        a.ref,
        "--json",
        "body,additions,deletions,changedFiles,reviewDecision,statusCheckRollup,baseRefName,state,isDraft,mergeable,mergeStateStatus,headRefOid,author,comments,reviews,reviewRequests,autoMergeRequest",
        env=env,
    )
    rp = ask_json("gh", "api", f"repos/{repo}", env=env)
    lines = []
    with contextlib.suppress(Exception):
        lines = ask_json("gh", "api", f"repos/{repo}/pulls/{num}/comments?per_page=100", env=env)
    checks, bad, wait = standing(f.get("statusCheckRollup"))
    verdict = {"APPROVED": "Approved", "CHANGES_REQUESTED": "Asked for changes", "DISMISSED": "Review dismissed"}
    name = lambda c, k="author": (c.get(k) or {}).get("login") or "someone"
    talk = (
        [{"name": name(c), "ts": stamp(c["createdAt"]), "md": tidy(c["body"])[:6000]} for c in f["comments"]]
        + [
            {
                "name": name(c),
                "ts": stamp(c["submittedAt"]),
                "md": tidy(c["body"])[:6000],
                "tag": verdict.get(c["state"]),
            }
            for c in f["reviews"]
            if c["state"] != "PENDING" and (c["body"] or c["state"] in verdict)
        ]
        + [
            {
                "name": name(c, "user"),
                "ts": stamp(c["created_at"]),
                "md": tidy(c["body"])[:6000],
                "tag": f"{c['path']}:{c.get('line') or c.get('original_line') or ''}",
            }
            for c in lines
        ]
    )
    out = finish(
        {
            "md": f["body"] or "",
            "facts": [
                [
                    "Changes",
                    f"+{f['additions']} -{f['deletions']} in {f['changedFiles']} file{'s' * (f['changedFiles'] != 1)}",
                ],
                [
                    "Checks",
                    in_words(checks, bad, wait),
                ],
                [
                    "Review",
                    {
                        "REVIEW_REQUIRED": "Still needed",
                        "APPROVED": "Approved",
                        "CHANGES_REQUESTED": "Changes requested",
                    }.get(f.get("reviewDecision")),
                ],
                ["Into", f.get("baseRefName")],
            ],
            "state": f["state"],
            "draft": f["isDraft"],
            "head": f["headRefOid"],
            "base": f["baseRefName"],
            "conflict": f["mergeable"] == "CONFLICTING",
            "gate": f["mergeStateStatus"],
            "account": acct,
            "own": (f.get("author") or {}).get("login") == acct,
            "write": bool((rp.get("permissions") or {}).get("push")),
            "auto": bool(rp.get("allow_auto_merge")),
            "auto_on": bool(f.get("autoMergeRequest")),
            "methods": [
                m
                for m, k in (
                    ("squash", "allow_squash_merge"),
                    ("merge", "allow_merge_commit"),
                    ("rebase", "allow_rebase_merge"),
                )
                if rp.get(k)
            ],
            "talk": talk,
        }
    )
    print(json.dumps(out) if a.json else show(out))


def cmd_act(a):
    """The user's own click. --dry-run only prints the command."""
    if not a.dry_run:
        user_only()
    text, body, sha = a.text.strip(), None, a.head or ""
    repo, num = split(a.ref)
    pr = ["gh", "pr"]
    if a.action in ("approve", "changes", "merge", "auto", "line") and not re.fullmatch(r"[0-9a-f]{40}", sha):
        die("Open the pull request again first: the commit you looked at is not known.")
    if a.action in ("comment", "changes", "line") and not text:
        die("Write something first.")
    if a.action in ("merge", "auto") and a.value not in ("squash", "merge", "rebase"):
        die("Unknown way to merge.")
    if a.action == "comment":
        cmd, body = [*pr, "comment", a.ref, "--body-file", "-"], text
    elif a.action in ("approve", "changes"):
        cmd, body = (
            ["gh", "api", "-X", "POST", f"repos/{repo}/pulls/{num}/reviews", "--input", "-"],
            json.dumps(
                {
                    "event": "APPROVE" if a.action == "approve" else "REQUEST_CHANGES",
                    "commit_id": sha,
                    **({"body": text} if text else {}),
                }
            ),
        )
    elif a.action == "line":
        path, side, line = a.value.rsplit(":", 2)
        cmd, body = (
            ["gh", "api", "-X", "POST", f"repos/{repo}/pulls/{num}/comments", "--input", "-"],
            json.dumps({"body": text, "commit_id": sha, "path": path, "side": side, "line": int(line)}),
        )
    elif a.action == "merge":
        cmd = [*pr, "merge", a.ref, f"--{a.value}", "--match-head-commit", sha]
    elif a.action == "auto":
        cmd = [*pr, "merge", a.ref, "--auto", f"--{a.value}", "--match-head-commit", sha]
    elif a.action == "auto-off":
        cmd = [*pr, "merge", a.ref, "--disable-auto"]
    elif a.action in ("close", "reopen", "ready"):
        cmd = [*pr, a.action, a.ref]
    elif a.action == "draft":
        cmd = [*pr, "ready", a.ref, "--undo"]
    elif a.action == "update":
        cmd = [*pr, "update-branch", a.ref]
    elif a.action == "reviewer":
        cmd = [*pr, "edit", a.ref, "--add-reviewer", a.value or die("Who?")]
    else:
        die("Unknown action.")
    if a.dry_run:
        print(json.dumps({"cmd": cmd, "stdin": body}))
        return
    acct, env = account_for(a.ref, a.account)
    run_for_user(cmd, body, env)
    store.log(a.action, a.ref, a.value, f"as {acct}")
    print("Done.")


def cmd_read(a):
    if why := store.read(get, for_crew, a.fresh):
        die(why)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        x = sub.add_parser(name)
        x.set_defaults(fn=fn)
        return x

    x = add("list", cmd_list)
    x.add_argument("--mine", action="store_true")
    x.add_argument("--old", action="store_true")
    x.add_argument("--search")
    x = add("show", cmd_show)
    x.add_argument("ref")
    x.add_argument("--account")
    x.add_argument("--json", action="store_true")
    x = add("diff", changes)
    x.add_argument("ref")
    x.add_argument("--account")
    x.add_argument("--json", action="store_true")
    x = add("read", cmd_read)
    x.add_argument("--fresh", action="store_true")
    add("proof", cmd_proof)
    x = add("act", cmd_act)
    x.add_argument("ref")
    x.add_argument("action")
    [x.add_argument(f"--{n}", default="") for n in ("text", "value", "head")]
    x.add_argument("--account")
    x.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    try:
        a.fn(a)
    except RuntimeError as e:
        die(clean(str(e)))


if __name__ == "__main__":
    main()
