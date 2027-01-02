# GitHub PRs

Clear your review queue without leaving the terminal. The pull requests that wait for your review, and the ones you opened, on one page in Herdr. Read the description, the conversation and the diff, then comment (also on a line), approve, request changes, add a reviewer, merge or close.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../../docs/images/prs-alone-light.png">
  <img alt="A pull request in Herdr" src="preview.png">
</picture>

It works in any Herdr. With [crew](../../crew) it gets an icon in the sidebar, Search finds your pull requests, and you can hand one to a worker.

**Needs:** macOS, [Herdr](https://herdr.dev) and [`gh`](https://cli.github.com), logged in (`gh auth login`). Several GitHub accounts are fine: it finds the one that can see a pull request.

## Set it up

Paste this to an agent in Herdr:

```text
Add the GitHub PRs page to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module github-prs only.
```

| | |
|---|---|
| Install, update | `./module install github-prs`, from the top of this repository |
| Open | "Open PRs" in the command palette |
| Off, on | `./module off github-prs`, `./module on github-prs` |
| Remove | `./module remove github-prs`. The list it read stays in `~/.local/share/herdr-modules/github-prs`; delete that folder to forget it |

## What it reads and does

- It reads GitHub with your own login when the page is open and the list is older than 5 minutes. With crew, every 5 minutes. No AI, and nothing goes anywhere else.
- It never writes by itself. Every action takes two clicks, and an approval or merge is for the commit you have on screen: when somebody pushed in the meantime, it is refused.
- An agent that tries an action is refused. It may read: `prs.py list` and `prs.py show <link>`.
- A comment with `/apply` can start a real change in some repositories. The page says so before you post it.

With crew and the module [Slack](../slack), a Slack message that asks for a review leaves your Inbox when its PRs are merged, closed or approved by you. It reads only. Settings, GitHub PRs, turns that off, and can let a worker review and approve such PRs in your name: that is off until you click twice.

Tests: `./test.sh github-prs`.
