# Jira

Work your Jira queue without leaving the terminal. The open tickets that are assigned to you, on one page in Herdr. Read a ticket and its conversation, and comment, move, assign, rename or create one.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../../docs/images/jira-alone-light.png">
  <img alt="A Jira ticket in Herdr" src="preview.png">
</picture>

It works in any Herdr. With [crew](../../crew) it gets an icon in the sidebar, a new ticket shows up in your Inbox, Search finds your tickets, and you can hand one to a worker.

**Needs:** macOS, [Herdr](https://herdr.dev), Jira Cloud, and Atlassian's [`acli`](https://developer.atlassian.com/cloud/acli/), logged in (`acli jira auth login --web`).

## Set it up

Paste this to an agent in Herdr:

```text
Add the Jira page to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module jira only.
```

| | |
|---|---|
| Install, update | `./module install jira`, from the top of this repository |
| Open | "Open Jira" in the command palette |
| Settings | the gear on the page, or crew's Settings. There is one: your Jira site. It is found by itself |
| Off, on | `./module off jira`, `./module on jira` |
| Remove | `./module remove jira`. The list and the setting stay in `~/.local/share/herdr-modules/jira`; delete that folder to forget them |

## What it reads and does

- It reads Jira with your own login when the page is open and the list is older than 5 minutes. With crew, every 5 minutes. No AI, and nothing goes anywhere else.
- It never writes by itself. Every action takes two clicks. An agent that tries one is refused; it may read: `jira.py list` and `jira.py show <KEY>`.
- On a service desk ticket your comment is visible to the customer, and the page says so. `acli` cannot write internal notes: use Open in Jira for those.

Tests: `./test.sh jira`.
