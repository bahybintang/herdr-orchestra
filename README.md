# Herdr Orchestra

Stop babysitting terminals. One orchestrator runs your whole agent swarm: it dispatches a Claude Code worker per task, queues the overflow, clears blockers and escalates only what needs a human. Triage it all from one Inbox with one-click answers. PRs, Jira, Slack, cost tracking and AI on-call plug right in.

Multi-agent orchestration for [Claude Code](https://claude.com/claude-code), inside [Herdr](https://herdr.dev), a terminal app for macOS.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/crew-light.png">
  <img alt="The orchestrator's chat, with the projects and their tasks on the left and a question with its answers on the right" src="preview.png">
</picture>

## Set it up

Paste this to Claude Code, or another agent in Herdr:

```text
Set up Herdr Orchestra on this Mac: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for everything.
```

It looks for the tools it needs, asks you a few questions, installs, checks that it works, and gives you the command that undoes it. Want the orchestration alone, without the pages for PRs, Jira and usage? Paste this instead:

```text
Add the crew orchestrator to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module crew only.
```

You need a Mac, Herdr, Claude Code and Python 3.9 or newer, which comes with Apple's command line tools.

## How it works

### 1. Drop your backlog into one chat

Several things in one message are fine: each becomes a task with a worker of its own. The orchestrator writes the brief, picks the folder and keeps the list. It edits no files itself, so it stays free to talk to you.

### 2. Parallel workers, each in its own tab

A worker is a normal Claude Code session in a terminal tab. Open it, read along, type in it. Two workers in one repository each get a git worktree. You set how many work at the same time; the rest wait in line.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/worker-light.png">
  <img alt="A worker in its tab, with its task, cost and latest message beside it" src="docs/images/worker-dark.png">
</picture>

### 3. Human in the loop, only when it counts

A worker that is stuck asks. The orchestrator answers what it can, and the rest waits in the Inbox, with the facts you need and answers to click. Slack mentions and Jira tickets can come here too, sorted into "needs you" and "can wait".

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/inbox-light.png">
  <img alt="The Inbox: a worker's question with two answers, a Slack message and a Jira ticket" src="docs/images/inbox-dark.png">
</picture>

### 4. Every run on the record

Every task stays in the history, with its outcome and its estimated cost.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/history-light.png">
  <img alt="History: a timeline and every past task with its cost" src="docs/images/history-dark.png">
</picture>

The orchestration is the module [crew](crew/README.md), and its command line tool has the same name: `crew`.

## Optional modules

Each adds a page or a source beside the orchestrator. Turn it off if you do not need it, or use it alone in your own Herdr. A module may need one more tool, such as `gh` for PRs: its README says which.

| | What it adds | Only this one: paste this |
|---|---|---|
| [GitHub PRs](modules/github-prs/README.md) | Your review queue in Herdr: review, comment and merge | `Add the GitHub PRs page to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module github-prs only.` |
| [Jira](modules/jira/README.md) | Your open tickets in Herdr: read, comment, move and create | `Add the Jira page to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module jira only.` |
| [Slack](modules/slack/README.md) | Your mentions, triaged in the Inbox | `Add Slack to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module slack only.` |
| [Drafts](modules/drafts/README.md) | Sees when a Slack or Gmail draft of a task was sent, and takes it off your list | `Add Drafts to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module drafts only.` |
| [Claude usage](modules/claude-usage/README.md) | Cost tracking: limits, estimated spend, and the load of the Mac | `Add the Claude usage window to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module claude-usage only.` |
| [On-call agent](modules/on-call/README.md) | AI first responder: investigates your alerts, and pages you when it must. Never installed unasked | `Add the on-call agent to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module on-call only.` |

| | |
|---|---|
| <picture><source media="(prefers-color-scheme: light)" srcset="docs/images/prs-light.png"><img alt="A pull request" src="docs/images/prs-dark.png"></picture> | <picture><source media="(prefers-color-scheme: light)" srcset="docs/images/jira-light.png"><img alt="A Jira ticket" src="docs/images/jira-dark.png"></picture> |
| <picture><source media="(prefers-color-scheme: light)" srcset="docs/images/usage-light.png"><img alt="Claude's limits and the load of this Mac" src="docs/images/usage-dark.png"></picture> | <picture><source media="(prefers-color-scheme: light)" srcset="docs/images/on-call-light.png"><img alt="The On-call page in Herdr with an alert that needs you" src="docs/images/on-call-dark.png"></picture> |

## Turn parts on and off

In Settings (`cmd-,`), Modules. Or in a terminal, in the folder it was cloned to (`~/.local/share/herdr-orchestra`):

```bash
./module list                                  # what is on, and its version
./module off jira                              # out of Herdr; its settings and data stay
./module on jira
./module remove jira                           # the program goes too
git pull && ./module install jira              # update
```

An install keeps everything it replaces and prints the command that puts it back.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/settings-light.png">
  <img alt="Settings, Modules: a switch for each part" src="docs/images/settings-dark.png">
</picture>

| Shortcut | |
|---|---|
| `cmd-shift-h` | the orchestrator, and back |
| `cmd-shift-i` | Inbox |
| `cmd-shift-j` | the next question |
| `cmd-shift-n` | a new orchestrator chat |
| `cmd-,` | Settings |

Settings has what Herdr Orchestra and its modules keep. Colors, text size, machines and alerts are Herdr's own; they stand in the same list and open in Herdr's window. The choices for this layout are there too, under Look: gaps between panes, what the sidebar button does, and whether the details stay open.

## What it reads, and what it never does by itself

- **It reads with your own logins,** through the command line tools you already use: `gh`, `acli`, `slackcli`, `claude`, and `gws` for one thing: with the module Drafts, when a closed task left an unsent Gmail draft, it looks in your drafts and that thread to see whether it was sent. It never asks for a password or keeps a token. The on-call agent reads its keys from the Mac's Keychain.
- **It never comments, approves, merges, changes a ticket or sends a message by itself.** Those take your two clicks, and the commands behind them refuse an agent. The exception is the on-call agent, which you switch on yourself: on duty it acknowledges alerts and pages you, and it posts in the alert's internal Slack thread only if you allow that.
- **Claude Code's own permissions stay as they are.** A worker that needs your yes waits for it, and the question is in your Inbox.
- **Everything stays on your Mac:** tasks, chats and history are files in `~/.crew`, in `~/.oncall-agent` and in Herdr's own folder. Herdr Orchestra has no server and no telemetry of its own. What an agent reads goes to Claude, as in every Claude Code session. So do new Slack and Jira items when crew sorts them; you can turn that off. Twice a week crew also sends your own words from its journal, with your rule files, to find what you correct again and again.

## Limits

- macOS only. The on-call agent alone also runs in Docker on Linux.
- Agents spend your Claude limits. You set how many work at the same time.
- Costs are estimates at list prices, not a bill.
- Jira Cloud only, and GitHub only.
- Herdr changes quickly. This was made with Herdr 0.1.21, and a later version can need an update here.

## For developers

| Path | What it is |
|---|---|
| `layouts`, `mods`, `themes`, `keys.json` | the window, in the form of Herdr's own home folder. [RECIPE.md](RECIPE.md) describes it in Herdr's standard form |
| `crew` | what a layout cannot bring: the command, its background job and the orchestrator's rules |
| `modules/<name>` | one folder for each optional module, its mod in the same form. [docs/modules.md](docs/modules.md) says how to write one |
| `module` | installs all of it, turns a part on or off, updates, removes, and writes the undo |
| `kit` | the shared buttons, rows and icons. `./module build` copies them into each module |
| `tests/clean` | proves the setup prompts: a new agent in an empty home gets one prompt and nothing else |
| `docs/demo` | makes the pictures above, from invented data |

`./test.sh` runs all tests, `./test.sh crew` those of one module. They need Python 3.12 or newer and Node.

## License and credits

[Apache License 2.0](LICENSE). Parts come from [Herdr](https://herdr.dev) and [Over9k](https://github.com/herunan/herdr-over9k), the icons are [Lucide](https://lucide.dev), and the arrangement follows [T3 Code](https://github.com/pingdotgg/t3code): [NOTICE](NOTICE) has the details. This project is not made or approved by the makers of Herdr, Claude, GitHub, Jira, Slack, Opsgenie or PagerDuty.
