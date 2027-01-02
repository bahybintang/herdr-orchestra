# Crew

The orchestration engine of Herdr Orchestra. One orchestrator runs your agent swarm from a single chat: it dispatches a Claude Code worker per task, queues the overflow, clears blockers and escalates only what needs a human, to one Inbox.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../docs/images/crew-light.png">
  <img alt="The orchestrator's chat with the task tree and the next question" src="../preview.png">
</picture>

It works alone. The other modules ([PRs](../modules/github-prs), [Jira](../modules/jira), [Slack](../modules/slack), [drafts](../modules/drafts), [Claude usage](../modules/claude-usage), [on-call](../modules/on-call)) each add a page or a source when they are on.

**Needs:** macOS, [Herdr](https://herdr.dev), [Claude Code](https://claude.com/claude-code), logged in, and Python 3.9 or newer.

## Set it up

Paste this to an agent in Herdr:

```text
Add the crew orchestrator to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module crew only.
```

| | |
|---|---|
| Install, update | `./module install crew`, from the top of this repository |
| Open | `cmd-shift-l` switches between Herdr's own layout and this one |
| Off, on | `./module off crew`, `./module on crew`. Off brings back the layout you had |
| Remove | `./module remove crew`. Tasks, history and settings stay in `~/.crew`; delete that folder to forget them |

## How it works

- **The orchestrator** is a Claude Code session with the command `crew`. It cannot edit files: work goes to a worker. Your own rules for it go in `~/.crew/CLAUDE.local.md`, which no update touches.
- **A worker** is a Claude Code session in a tab of its own. It reports with `crew report`.
- **Proof:** "done" comes with what was checked, how, and what it showed. crew reads back what it can, such as a pull request, a ticket or a file, and marks the rest as the worker's word.
- **Corrections:** twice a week, what you corrected in three tasks or more becomes a question in the Inbox: make it a check, a rule, or neither. It sends your own words from the journal, and the rules that Claude reads on this Mac, to Claude.
- **The recorder** is a small background job. It follows the sessions and keeps the lists that the window shows.
- **The Inbox** has worker questions, permission prompts, things you put off, and the Slack and Jira items that need you. A small model sorts new Slack and Jira items; it only labels them, and what it sets aside stays visible with the reason.

## What it never does by itself

- It answers no permission prompt of Claude Code. Those come to you.
- It is told to ask you before anything is sent, pushed, merged, deployed or deleted. That is an instruction to an agent, not a lock: your own Claude Code permissions are the lock.
- It sends nothing to Slack, GitHub or Jira. It only reads them.

Settings: `cmd-,`. How many workers run at once, their models, and what is read. Tests: `./test.sh crew`. Before you change something: [AGENTS.md](AGENTS.md).
