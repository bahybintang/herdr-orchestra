# GitHub PRs in Herdr

Clear your review queue without leaving the terminal. The pull requests that wait for you, and your own, in a window over Herdr: read the text, the checks and the diff, then review, comment or merge.

![GitHub PRs in Herdr](preview.png)

**Adding it from these files:** copy `mods/orchestra-prs` and merge `keys.json`. Nothing else is needed but `gh`, logged in. [SETUP.md](../../SETUP.md) does the same with an undo, as `./module install github-prs`.

**What it runs, reads and reaches:** `/usr/bin/python3` with its own `prs.py`, which runs `gh` with your login and so reaches GitHub; `open` for a link you click; `defaults` and `kill -0` for the refresh sign; `test -f` to see if Herdr Orchestra is there; `~/.crew/bin/crew` only if it is. It keeps its list in `~/.local/share/herdr-modules/github-prs`.

## What you see

- A dialog, 0.88 of the window wide and 0.9 high. On top search, filter and refresh in one row.
- The pull requests in three groups (waits for your review, yours, older than 30 days), up to 896 wide: title, repository and number, who, age, and the state of the checks. A chosen one stands at the right with its conversation, checks and files as tabs.
- Herdr's colors by their theme names, its font at 14, 12 and 11, code in its terminal font, corners 8 and 11.

## How it behaves

- It shows no agents, so no agent status.
- It reads when it is open and the list is older than 5 minutes, and when you press refresh. The ring turns while it reads.
- Approve, ask for changes, comment and merge take two clicks. They count only for the commit on screen: a newer one must be read first.
- Escape goes one step back: menu, field, pull request, window.

## Built from

- One mod, `orchestra-prs`, `place: none`, opened by `mod.open` or "Open PRs" in the palette.
- `prs.py` in the same folder: `read`, `list`, `show <link>`, `act`. It writes `data.json`, which the mod watches with `watchFolder`.
- From `herdr`: `exec`, `readTextFile`, `watchFolder`, `openOverlay`, `closeOverlay`, `nextCommand`, `shared`, `setShared`, `settings`, `layout`.
- The block `crew` in `mod.json` is for Herdr Orchestra. Herdr ignores it.

## Watch out

- Tie each write to the commit that was on screen, or an approval can land on code nobody read.
- The shared files (`ui.js`, `base.js`, `outside.js`, `outside.py`, icons) are copies of `kit/`; do not edit them here.
- GitHub only. macOS only: it uses `/usr/bin/python3`.

## Done when

- `herdr-app check` passes for `mods/orchestra-prs`.
- "Open PRs" shows your pull requests, or one line that says why not, such as a missing login.
- A pull request opens with its checks and files, and Escape closes it before the window.
- `python3 prs.py act` from an agent's terminal is refused.
