# Claude usage

Know what your agents burn. Claude limits with their reset times, estimated Claude Code spend at list prices, and the load of this Mac, in one window over Herdr.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../../docs/images/usage-alone-light.png">
  <img alt="Claude's limits and the load of this Mac" src="preview.png">
</picture>

It works in any Herdr. With [crew](../../crew) the limits also stand in the sidebar, and you see the cost of each task.

**Needs:** macOS, [Herdr](https://herdr.dev) and [Claude Code](https://claude.com/claude-code). The limits exist only with a Claude subscription; the costs work with every kind of account.

## Set it up

Paste this to an agent in Herdr:

```text
Add the Claude usage window to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module claude-usage only.
```

| | |
|---|---|
| Install, update | `./module install claude-usage`, from the top of this repository |
| Open | "Open Claude usage" in the command palette |
| Off, on | `./module off claude-usage`, `./module on claude-usage` |
| Remove | `./module remove claude-usage`. Its numbers stay in `~/.local/share/herdr-modules/claude-usage`; delete that folder to forget them |

## What it reads and does

- **Limits:** it asks Claude Code itself (`claude -p "/usage"`). No model is called and it costs nothing. It asks when the window is open and the numbers are older than 5 minutes; with crew, every 5 minutes.
- **Costs:** an estimate at list prices, from the transcripts that Claude Code keeps in `~/.claude/projects`. It keeps only ids, days, models and dollars, no text. Only chats on this Mac count, and background calls of Claude Code are not in them. With a subscription you do not pay these amounts.
- It changes nothing and sends nothing anywhere.

The prices are in `mods/orchestra-usage/prices.py`, with the date. They come from [Over9k](https://github.com/herunan/herdr-over9k) (MIT, see `LICENSE-over9k`).

Tests: `./test.sh claude-usage`.
