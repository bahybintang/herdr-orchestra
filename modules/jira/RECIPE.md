# Jira in Herdr

Work your Jira queue without leaving the terminal. Your open tickets, in a window over Herdr: read a ticket and its conversation, and comment, move, assign, rename or create one.

![Jira in Herdr](preview.png)

**Adding it from these files:** copy `mods/orchestra-jira` and merge `keys.json`. Nothing else is needed but `acli`, logged in. [SETUP.md](../../SETUP.md) does the same with an undo, as `./module install jira`.

**What it runs, reads and reaches:** `/usr/bin/python3` with its own `jira.py`, which runs Atlassian's `acli` with your login and so reaches your Jira site; `open` for a link you click; `defaults` and `kill -0` for the refresh sign; `test -f` to see if Herdr Orchestra is there; `~/.crew/bin/crew` only if it is. It keeps its list and setting in `~/.local/share/herdr-modules/jira`.

## What you see

- A dialog, 0.88 of the window wide and 0.9 high. On top search, filter, "New ticket", Settings and refresh in one row.
- The tickets in groups by state, up to 896 wide: key, title, project, age. A chosen ticket stands at the right: title, state, people, text and comments, and a field to answer.
- Herdr's colors by their theme names, its font at 14, 12 and 11, corners 8 and 11.

## How it behaves

- It shows no agents, so no agent status.
- It reads when it is open and the list is older than 5 minutes, and when you press refresh. The ring turns while it reads.
- Each write takes two clicks; the second says what will happen. On a service desk ticket it says that the customer sees the comment.
- Escape goes one step back: menu, field, ticket, window.

## Built from

- One mod, `orchestra-jira`, `place: none`, opened by `mod.open` or "Open Jira" in the palette. `props().role` is `page` or `settings`.
- `jira.py` in the same folder: `read`, `list`, `show <KEY>`, `act`, `form`. It writes `data.json`, which the mod watches with `watchFolder`.
- From `herdr`: `exec`, `readTextFile`, `watchFolder`, `openOverlay`, `closeOverlay`, `nextCommand`, `shared`, `setShared`, `settings`, `layout`.
- The block `crew` in `mod.json` is for Herdr Orchestra. Herdr ignores it.

## Watch out

- `acli` cannot write internal notes: every comment on a service desk ticket is public.
- Jira's search leaves out what was changed a second ago, so a change is read again right after it.
- The shared files (`ui.js`, `base.js`, `outside.js`, `outside.py`, icons) are copies of `kit/`; do not edit them here.
- Jira Cloud only. macOS only: it uses `/usr/bin/python3`.

## Done when

- `herdr-app check` passes for `mods/orchestra-jira`.
- "Open Jira" shows your open tickets, or one line that says why not, such as a missing login.
- A ticket opens with its comments, and Escape closes it before the window.
- `python3 jira.py act` from an agent's terminal is refused.
