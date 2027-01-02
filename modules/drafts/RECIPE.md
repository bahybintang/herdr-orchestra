# Drafts for Herdr Orchestra

Closes the loop on your drafts: it detects when the Slack message or the mail was sent, and takes "unsent draft" off your open points.

![The Inbox of Herdr Orchestra, where open points stand on their day](preview.png)

**Adding it from these files:** copy `mods/orchestra-drafts`. It does something only beside Herdr Orchestra. [SETUP.md](../../SETUP.md) does the same with an undo, as `./module install drafts`.

**What it runs, reads and reaches:** `/usr/bin/python3` with its own `drafts.py`, which runs `slackcli` and `gws` with your logins and so reaches Slack and Gmail. It reads your drafts and the conversation of a draft.

## What you see

- Nothing of its own. An open point about a draft gets a link to it, and leaves the list when the draft was sent.

## How it behaves

- It shows no agents, so no agent status.
- crew runs the check after each read, and only when there is such a point.
- When it cannot be sure, the point stays.

## Built from

- One mod, `orchestra-drafts`, `place: none`. Its `main.js` draws nothing.
- `drafts.py check`: open points in, as JSON; what it found out, as JSON.
- The block `crew` in `mod.json` tells Herdr Orchestra about it: [docs/modules.md](../../docs/modules.md). Herdr ignores it.

## Watch out

- A draft that you changed a lot before sending is not recognised. Tick the point yourself.
- `outside.py` is a copy of `kit/`; do not edit it here.
- macOS only: it uses `/usr/bin/python3`.

## Done when

- `herdr-app check` passes for `mods/orchestra-drafts`.
- `echo '{}' | python3 drafts.py check` prints `{}`.
