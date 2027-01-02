"""The commands, one line each."""

import checks, argparse, sys
import choices, corrections, inbox, leftover, modules, orchestrator, reading, recorder, sorter, store, tasks


def main():
    p = argparse.ArgumentParser(prog="crew", description="One orchestrator, many workers.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help, *args):
        q = sub.add_parser(name, help=help)
        q.set_defaults(fn=fn)
        for names, kw in args:
            q.add_argument(*names, **kw)

    o = lambda *n, **k: (n, k)
    flag = lambda n, h: ((n,), {"action": "store_true", "help": h})
    task = o("task", help="id, terminal, or part of its name")
    links = o("--link", action="append", default=[])
    add(
        "start",
        tasks.cmd_start,
        "start a worker on one task",
        o("--customer", required=True, help="the space it goes in"),
        o("--title", required=True, help="ticket first, e.g. 'ACME-12 prod check'"),
        o("--folder", required=True),
        o("--ask", required=True, help="the user's request in their words"),
        o("--brief", required=True, help="self-contained brief, or - to read stdin"),
        o("--model"),
        flag("--simple", "simple job: the cheaper model"),
        flag("--urgent", "skip the queue"),
        flag("--worktree", "own git worktree"),
        flag("--shared", "no worktree even if the repo is in use (read-only work)"),
        flag("--overlap-ok", "the user agreed to the overlap"),
        flag("--mkdir", "create the folder"),
        flag(
            "--web", "(the on-call web page) the user's own click there; --customer - takes the space from the folder"
        ),
    )
    add("web", tasks.cmd_web, "(the on-call web page) the state of tasks started there", o("tasks", nargs="*"))
    add(
        "send",
        tasks.cmd_send,
        "message a worker",
        task,
        o("text"),
        flag("--now", "even while the user is using it; only if they said so"),
    )
    add(
        "ask",
        tasks.cmd_ask,
        "put a worker's question to the user",
        task,
        o("text"),
        o("--option", action="append", default=[], help="a ready-made answer, the recommended one first"),
        o("--context", help="what they need to decide"),
    )
    add(
        "inbox",
        inbox.cmd_inbox,
        "what waits in the Inbox",
        o("item", nargs="?"),
        flag("--all", "also what is not for the user now, and what was settled"),
        flag("--cleared", "items that left by themselves, and why"),
        flag("--back", "put this item back"),
    )
    add(
        "fill",
        inbox.cmd_fill,
        "add context and choices to an Inbox item, or reword it",
        o("item"),
        o("--title"),
        o("--context"),
        o("--option", action="append", default=[]),
        links,
    )
    add(
        "settings",
        choices.cmd_settings,
        "crew's settings, to read; only the user changes them, in the Settings window",
        flag("--json", "for the panel"),
    )
    add("needs", inbox.cmd_needs, "the last line of each chat message: how many things need the user")
    add(
        "sort",
        sorter.cmd_sort,
        "sorting of new Slack and Jira items",
        o("do", nargs="?", default="status", choices=["status", "on", "off", "now", "tick"]),
    )
    add(
        "corrections",
        corrections.cmd_corrections,
        "what the user corrected in several tasks: a question each, twice a week, and what they decided",
        o("do", nargs="?", default="status", choices=["status", "now", "tick"]),
        flag("--dry-run", "only show what it would ask"),
    )
    add(
        "later",
        inbox.cmd_later,
        "put an Inbox item off",
        o("item"),
        o("when", help="2h, 3d, 14:00, 2027-01-04 09:00, or now to bring it back"),
    )
    add(
        "dismiss",
        inbox.cmd_dismiss,
        "settle an Inbox item",
        o("item"),
        o("why", nargs="?", help="what the user decided or what was done"),
    )
    add(
        "add",
        inbox.cmd_add,
        "ask the user for a decision: it goes in the Inbox",
        o("title", help="the question, in one short sentence"),
        o("--task", help="the task it is about"),
        o("--later", help="show it from then on: 2h, 14:00, 2027-01-04 09:00"),
        flag("--separate", "it is another question than the one that is there already"),
        o("--text"),
        o("--context"),
        o("--option", action="append", default=[], help="a full instruction, the recommended one first"),
        links,
    )
    add(
        "prs",
        modules.cmd_prs,
        "pull requests waiting for the user",
        flag("--mine", "the ones they opened"),
        flag("--old", "open for over 30 days"),
        o("--search"),
    )
    add("jira", modules.cmd_jira, "the user's open tickets", o("--search"))
    add(
        "look",
        modules.cmd_look,
        "what any module says: its list, or one thing in it",
        o("page", help="its page: crew pages"),
        o("do", nargs="?", default="list", choices=["list", "show"]),
        o("ref", nargs="?"),
    )
    add("usage", modules.cmd_usage, "Claude limits and estimated costs")
    add(
        "open",
        modules.cmd_open,
        "show a page or task on the user's screen; only when they ask",
        o("page", help="inbox, oncall, prs, jira, history, settings, usage, board, board-off or a task"),
    )
    add(
        "wrong-tab",
        inbox.cmd_wrong_tab,
        "(panel) the last message typed to this worker was for the orchestrator",
        o("task"),
    )
    add("say", inbox.cmd_say, "(panel) the user's message to the orchestrator", o("text"), o("--about"), o("--task"))
    add("note", inbox.cmd_note, "(panel) a quick note", o("text"))
    add("pick", inbox.cmd_pick, "(panel) the user's answer to an item", o("item"), o("text"))
    add("context", inbox.cmd_context, "(panel) ask for context", o("item"))
    add(
        "detail",
        modules.cmd_detail,
        "one ticket (key) or pull request (link) in full",
        o("kind", choices=["jira", "pr", "diff"]),
        o("ref"),
        o("--account"),
        flag("--json", "for the panel"),
    )
    add(
        "fetch",
        reading.cmd_fetch,
        "read Jira, GitHub, Slack and the Claude limits now",
        o("only", nargs="?", help="one of them: slack, usage or a module's page, such as prs"),
    )
    add(
        "act",
        choices.cmd_act,
        "(panel) the user's own change of a crew setting",
        o("kind", choices=["crew"]),
        o("ref"),
        o("action"),
        o("--text", default=""),
        flag("--dry-run", "check only, save nothing"),
    )
    add("cost", reading.cmd_cost, "work out the costs now")
    add(
        "answer",
        tasks.cmd_answer,
        "answer a worker and log the decision",
        task,
        o("text"),
        o("--by", choices=["you", "main"], required=True, help="you = the user decided"),
        o("--why"),
        flag("--now", "even while the user is using it"),
        flag("--board", "(the board's buttons) also tell the orchestrator"),
    )
    add(
        "report",
        tasks.cmd_report,
        "(workers) report to the orchestrator",
        o("kind", choices=["update", "question", "done"]),
        o("text"),
        o("--task"),
        links,
        o(
            "--check",
            action="append",
            default=[],
            help="(done) what crew reads back itself: '<link, key, id or path> = <state>'",
        ),
        o("--proof", action="append", default=[], help="(done) '<claim> | <how it was checked> | <what it showed>'"),
        o("--unchecked", action="append", default=[], help="(done) what was not checked"),
    )
    add("review", tasks.cmd_review, "mark a finished task as reviewed", task)
    add(
        "close",
        tasks.cmd_close,
        "end a task: record the outcome, close its tab",
        task,
        o("outcome", nargs="?"),
        o(
            "--open",
            action="append",
            default=[],
            help="one point that is still open; repeat for more. Start it with who it waits for and its day: \"@Sam 2027-01-11 | text\"",
        ),
        links,
        flag("--force", "even if it is working"),
        flag("--keep-open", "leave its tab open"),
        o("--unproven", help="why it is done although its proof does not hold"),
    )
    for name in ("points", "loose"):
        add(
            name,
            leftover.cmd_points,
            "open points of closed tasks" if name == "points" else "the old name of points",
            o("do", nargs="?", default="list", choices=["list", "set", "done", "remove", "back", "add"]),
            o("ref", nargs="?", help="its id, several with commas, or the text to add"),
            o("why", nargs="?", help="how it was settled"),
            o("--task", help="the task it belongs to (add)"),
            o("--on", help="the day it comes to the user, or none"),
            o("--who", help="the person it waits for"),
            o("--about", help="the subject; points with the same subject come as one"),
            flag("--undated", "only those without a day"),
            links,
            flag("--all", "settled ones too"),
        )
    add("tidy", checks.cmd_tidy, "what the recorder would clear or start for pull request items; changes nothing")
    add(
        "pr-done",
        checks.cmd_pr_done,
        "(pull request workers) add the check mark, confirm it, clear the item",
        o("item"),
        o("--pr", action="append", default=[], help="a PR link; needed when the message itself has none"),
        flag("--dry-run", "check only, change nothing"),
    )
    add("resume", tasks.cmd_resume, "reopen a task or a past orchestrator chat", task, flag("--focus", "and show it"))
    add("peek", tasks.cmd_peek, "read a worker's terminal", task, o("--lines", type=int, default=60))
    add("edit", tasks.cmd_edit, "fix a task's customer or title", task, o("--customer"), o("--title"))
    add("board", orchestrator.cmd_board, "what is open", flag("--json", "as JSON"))
    add("brief", orchestrator.cmd_brief, "the opening brief")
    add("history", tasks.cmd_history, "the journal", o("--customer"), o("--search"), o("--days", type=int, default=14))
    add("show", tasks.cmd_show, "one task in full", task, flag("--json", "for the panel"))
    add("fresh", orchestrator.cmd_fresh, "start a new orchestrator chat", flag("--force", "even if it is working"))
    add("status", recorder.cmd_status, "is it running")
    add("pages", modules.cmd_pages, "the pages of the modules that are on")
    add("recorder", recorder.cmd_recorder, "(the background recorder)")
    a = p.parse_args()
    piped = [k for k in ("text", "outcome", "context", "why", "ask") if getattr(a, k, None) == "-"]
    if len(piped) > 1:
        store.die("Only one argument can be read from stdin.")
    for k in piped:
        setattr(a, k, sys.stdin.read().strip())
        if not getattr(a, k):
            store.die(f"Nothing on stdin for {k}.")
    a.fn(a)
