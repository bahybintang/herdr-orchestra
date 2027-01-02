# Modules

A module is one folder, `modules/<name>/`, in the form that Herdr asks of a shared mod. It works alone in any Herdr, and crew gives it a place when both are there. Neither needs the other.

| In the folder | What it is |
|---|---|
| `mods/<mod>/` | its Herdr mods. They hold copies of the shared parts in `kit/`, made by `./module build`, because a mod cannot read another mod's files |
| `keys.json` | its shortcuts, added to the user's own |
| `module.json` | everything else: other files and folders and where they go, background jobs, what is made during the install |
| `install.sh` | only for a module that installs itself. `./module install` then runs it |
| `tests/` | its tests. `./test.sh <name>` runs them |
| `RECIPE.md`, `preview.png` | Herdr's standard description of a shared mod, and its picture |
| `README.md` | what it is, what it needs, install, on, off, remove |

crew is the exception: it is the layout of this repository, so its Herdr part is at the top (`layouts/`, `mods/`, `themes/`, `keys.json`) and its program in `crew/`. A module's mod is called `orchestra-<name>`, so it cannot clash with one of Herdr or of somebody else.

`./module` lists the commands. An install keeps what it replaces and prints an undo script. Turning off or removing a module keeps its settings and data.

## The block `crew` in `mod.json`

A mod tells crew about its pages in its own `mod.json`. Herdr ignores the block, so the mod stays a normal mod.

```json
{
  "title": "Weather",
  "crew": { "version": 1, "pages": [{
    "id": "weather", "title": "Weather", "icon": "cloud", "order": 60, "words": "rain sun",
    "own": true,
    "feed": { "file": "~/.weather/feed.json" },
    "act": ["~/.local/bin/weather", "act"],
    "settings": { "read": ["~/.local/bin/weather", "form"], "save": ["~/.local/bin/weather", "act", "save"] }
  }] }
}
```

`version` is the version of what stands here. Without it, it is 1. crew leaves out a module that is made for a later one and says so. `kit/contract.py` has the exact rules: crew reads with it, and `./module check <name>` checks a module with it. A key that is wrong or not known is left out, the rest of the page goes on, and `crew pages` and `crew status` name it.

| Key | Meaning |
|---|---|
| `id`, `title`, `icon` | needed. The id has small letters, digits and `-`, and is not a command of crew such as `search` or `board`. The icon is the name of a picture in crew's `icons/` |
| `order`, `words` | place among the icons (crew's own are 10 to 70), and more words that Search finds it by |
| `own` | the mod draws the page itself. crew puts it in the main area. Its `mod.open` must also work, for a Herdr without crew |
| `hidden` | true: no page and no icon. The module is only a source for the Inbox (`modules/slack`) or a check (`modules/drafts`) |
| `tone`, `mark` | colour and picture of its items in the Inbox. Without `mark` it is the icon |
| `choices` | ready answers under its items from `rows`: `[["Start a worker", "Start a worker on this ticket."]]`, the button and what the orchestrator then gets |
| `left` | who left its open points (`points` in the feed), such as "Your shift". Without it, the title |
| `feed` | what waits for the user: [feed.md](feed.md) |
| `act` | the command behind the buttons of the feed. It must refuse to run for an agent |
| `settings` | its part of the Settings window, see below |
| `points` | a command that gets the key of an open point that the user marked as done |
| `read` | a command that reads the other system now and keeps the result. crew runs it every few minutes, with the limits; `--fresh` means: after a change, so do not reuse a read that runs. Exit code 1 and one line when it fails |
| `rows` | `{"file": "…", "inbox": true}`: what that read found, for Search and the Inbox, see below |
| `check` | a command that looks after each read which items of the Inbox are settled, see below |
| `proof` | a command that reads back what a worker claims in its done report, see below |
| `ask` | a command for the orchestrator. It gets `list` or `show -- <id>` and prints text. The orchestrator runs it with `crew look <id of the page>` |
| `new`, `seek` | the name of the action that makes a new one ("New ticket"), and the word for its rows in the hint of Search ("tickets") |
| `window` | true: the page opens as a window of the mod over everything. It gets `props()`: `held`, a name in the shared state to empty when it closes, and `after`, what to open after Escape. `modules/claude-usage` does both |
| `cost` | a command that works out what chats cost, see below |
| `status` | a command that prints its state in one or a few lines, for the orchestrator |

crew runs only these commands, with `~` as the home folder, `{mod}` as the folder of the mod, and no shell. Within a minute after a module is turned on or off, its icon, items and settings come or go.

## Rows

A module that lists things from another system writes them in the file of `rows`:

```json
{"at": 1767240000, "brief": "3 open tickets",
 "find": [{"id": "SHOP-1", "group": "Tickets", "title": "Broken link", "sub": "SHOP-1, To do", "icon": "ticket", "tone": "ansi4", "words": "more to find it by"}],
 "open": [{"key": "SHOP-1", "title": "SHOP-1 Broken link", "ask": "Broken link", "who": "Assigned to you", "link": "https://…"}]}
```

`brief` is for the orchestrator's first message. Search shows `find`; a click opens the page, which gets `{"page": "<title>", "more": {"show": "<id>"}}` in Herdr's shared state `crew.page`. With `"inbox": true`, a new key in `open` becomes an item in the Inbox, and the item leaves when the key is gone. What is there at the first read is no news.

### Messages

A module that brings messages uses `news` and `ended` in place of `open`:

```json
{"at": 1767240000, "warn": "",
 "news": [{"key": "C01/1767239000.1", "title": "Could you look at this?", "name": "Kim Park", "place": "#website", "who": "Kim Park in #website", "ask": "…", "md": "…", "link": "https://…", "thread": ["C01", "1767239000.1"], "ts": 1767239000.1, "groups": []}],
 "ended": [{"thread": ["C01", "1767239000.1"], "ts": 1767239900, "how": "you replied"}]}
```

Each message comes into the Inbox once, and stays when it leaves the list. A newer one in the same thread takes the place of the older. `ended` closes what was open in that thread up to `ts`, with `how` as the reason. `groups` has the names of the groups it was for, empty when it was for the user. Keep messages in the list for a few days, so that a read that crew missed costs nothing. `warn` is shown as an error beside what was found.

`more` can also have `add` (open the field for a new one) or `end` (an open point of the feed, for the item that it was about).

`kit/outside.py` and `kit/outside.js` have all of this for a list of things in another system: the files, one read at a time, the page, the conversation, and two clicks for each write. `modules/jira` is the short example.

`"limits": [{"name": "5h", "used": 31, "resets": "3pm"}]` in the file, and `"limits": true` in `rows`, give the line with Claude's limits above crew's icons.

## Checks

`check` has `run`, and if needed `done` and `after`. crew runs `run` after the reads (`after` names the pages whose read it waits for) with this on standard input: `items`, the open items of the Inbox; `points`, the open points of closed tasks that wait for something; `tasks`, the open tasks. It prints what it found out, and each part may be missing:

```json
{"clear": {"i12": "site#7 merged"},
 "points": {"l4": {"draft": {"id": "…"}, "link": "https://…", "sent": 1767239900}},
 "start": {"title": "…", "ask": "…", "brief": "…", "folder": "~/work", "items": {"i12": "C01/1767239000.1"}},
 "error": "Gmail: gws is not installed",
 "say": "text for crew tidy"}
```

`clear` takes items out of the Inbox with a reason; the user can bring them back, and what they keep is left alone. `points` notes the link of a draft, and with `sent` closes the point. `start` starts one task for those items: only for a choice that the user switched on, and only when each item still has that key. `done` is the command behind `crew pr-done`. `modules/drafts` is the short example, `asked.py` in `modules/github-prs` the long one.

## Proof

A worker names things in its done report: `crew report done "…" --check "SHOP-1 = Done"`. crew gives all of them to each `proof` on standard input, and a module answers only for what is its own:

```json
{"proof": [{"id": "0", "ref": "SHOP-1", "want": ["done"]}]}
{"proof": {"0": {"state": "fails", "says": "In Progress, assigned to Kim Park"}}}
```

`ref` is what the worker named: a link, a key, an id. `want` has the words that must be true of it, in small letters, or is empty. `state` is `holds`, `fails` (it was read and is not so), `wait` (it still runs, or the other system did not answer: crew asks again every few minutes, for a day) or `unread`. `says` is how it stands now, in a few words, never the text of a message. Only read, and answer within 45 seconds. `modules/jira` is the short example.

## Costs

crew runs `cost` every minute. Standard input has the open tasks: `{"items": [{"id": "c1", "sessions": ["<Claude Code session>"], "group": "Open tasks", "name": "…", "sub": "…", "space": "…"}], "more": 0.12}`. An item without a `group` is only counted, not shown; `more` is what crew itself spent today. It prints `{"items": {"c1": 1.5}, "today": 3.5}` in dollars.

## Settings

`read` prints a form as JSON: `{"rev": "…", "groups": [{"id", "title", "icon", "fields": [{"key", "label", "help", "kind", "value", …}]}]}`. `modules/on-call/oncall_agent/settings.py` shows every type of field. A number with `range` (`[lowest, highest, step, unit, what stands before it, decimals]`) is a field with minus and plus; your `save` checks the same limits. A `list` can have `known` (what can be added), `names` and `kinds` (what to call each and its kind), `find` (the hint in its search field) and `free` (what a typed text becomes; without it only `known` can be added).

`"stuck": ["why", tone]` in the form means that nothing can be saved now; the window asks again after 10 seconds.

`"with": "crew"` in `settings` puts the groups under crew's own heading.

`save` gets `--text=<JSON>` with `group`, `values`, `was` (the values on screen before) and `rev`. It checks everything itself and saves all or nothing. Exit code 0 means saved; otherwise the text it printed is shown to the user.

## What a page shares with crew

Only needed by a module that does not use `kit/page.js`, which has all of it.

| Name | Meaning |
|---|---|
| `page-<id>` | the block of a page with `own` in the layout. crew puts it there and takes it away |
| `crew.page` in Herdr's shared state | `{"page", "more", "at"}`: the page that is open, and what it was asked to show |
| `crew.keys` in the shared state | changes when a window closed, so the page takes the keys back |
| `orchestra.back` | the command that goes back to where the page was opened from |

## Rules

- A module writes only in its own folder. crew reads the feed and keeps no copy of an item.
- What changes something outside needs two clicks of the user. Agents are refused.
- No names of people, companies or computers in a module. They belong in its settings, outside this repo.
- A part that the computer does not have is left out, without an empty row.
