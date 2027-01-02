# Claude usage in Herdr

Know what your agents burn. Claude limits with their reset times, estimated Claude Code spend at list prices, and the load of this Mac, in one window over Herdr.

![Claude usage in Herdr](preview.png)

**Adding it from these files:** copy `mods/orchestra-usage` and merge `keys.json`. Nothing else is needed but `claude`, logged in. [SETUP.md](../../SETUP.md) does the same with an undo, as `./module install claude-usage`.

**What it runs, reads and reaches:** `/usr/bin/python3` with its own `usage.py`, which runs `claude -p "/usage"` (no model call) and reads Claude Code's transcripts in `~/.claude/projects` to count tokens; `sh` with `sysctl`, `ps`, `vm_stat` and `df` for the Mac; `open`, `defaults` and `kill -0`. Only `claude` reaches the network. It keeps numbers, never text of a chat, in `~/.local/share/herdr-modules/claude-usage`.

## What you see

- A dialog, 0.88 of the window wide and 0.9 high, with two parts: Limits, with "This Mac" below them, and Cost.
- Limits as bars with the time they start again. Cost as today, 7 and 30 days, then by model for the last 30 days. The Mac's processor, memory and disk.
- Herdr's colors by their theme names, its font at 14, 12 and 11, corners 8 and 11.

## How it behaves

- It shows no agents, so no agent status.
- It reads when it is open and the numbers are old, and when you press refresh. The costs are added up only when you look at them.
- A bar turns to the warning color when little is left. Nothing else moves.
- Escape closes the window.

## Built from

- One mod, `orchestra-usage`, `place: none`, opened by `mod.open` or "Open Claude usage" in the palette.
- `usage.py` and `prices.py` in the same folder: `read`, `days`, `cost`. Counted files are remembered in a small database, so a second look is fast.
- From `herdr`: `exec`, `readTextFile`, `watchFolder`, `closeOverlay`, `nextCommand`, `shared`, `setShared`, `settings`.
- The block `crew` in `mod.json` is for Herdr Orchestra. Herdr ignores it.

## Watch out

- Costs are estimates at list prices, not a bill. A new model needs a line in `prices.py`.
- The first sum reads 30 days of transcripts and can take a minute.
- The shared files are copies of `kit/`; do not edit them here. `LICENSE-over9k` belongs to the price list and must stay.
- macOS only.

## Done when

- `herdr-app check` passes for `mods/orchestra-usage`.
- "Open Claude usage" shows the limits that `claude` says with `/usage`, or one line that says why not.
- Cost shows a sum for today after a session with Claude Code.
