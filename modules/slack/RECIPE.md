# Slack for Herdr Orchestra

Your Slack mentions, in the same Inbox as your agents: messages that name you, or a group you are in, become items in the Inbox of Herdr Orchestra.

![A Slack message in the Inbox](preview.png)

**Adding it from these files:** copy `mods/orchestra-slack`. It does something only beside Herdr Orchestra, and needs `slackcli`, logged in. [SETUP.md](../../SETUP.md) does the same with an undo, as `./module install slack`.

**What it runs, reads and reaches:** `/usr/bin/python3` with its own `slack.py`, which runs `slackcli` with your login and so reaches Slack. It reads `~/.crew/config.json` and `~/.crew/state.json` once, to take over older settings. It keeps its list and settings in `~/.local/share/herdr-modules/slack`.

## What you see

- No window and no icon of its own. In the Inbox a group "Slack": who wrote, where, and the message in their own words, with a violet mark.
- In Settings a page "Slack messages".

## How it behaves

- It shows no agents, so no agent status.
- crew runs the read every few minutes. A new message becomes an item; an item leaves when you answered in its thread.
- It only reads. Nothing is sent to Slack.

## Built from

- One mod, `orchestra-slack`, `place: none`. Its `main.js` draws nothing.
- `slack.py` in the same folder: `read`, `list`, `show <key>`, `form`, `act`. `read` writes `rows.json`.
- The block `crew` in `mod.json` tells Herdr Orchestra about it: [docs/modules.md](../../docs/modules.md). Herdr ignores it.

## Watch out

- Slack's search is late by a few seconds, so a message can come with the next read.
- `outside.py` is a copy of `kit/`; do not edit it here.
- macOS only: it uses `/usr/bin/python3`.

## Done when

- `herdr-app check` passes for `mods/orchestra-slack`.
- `python3 slack.py read` ends without a word, or says in one line what is missing, such as the login.
- A message that names you is in the Inbox after the next read.
