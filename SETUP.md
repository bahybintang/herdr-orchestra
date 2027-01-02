# Setup

For the agent that installs Herdr Orchestra on somebody's Mac. Follow it from top to bottom. The person asked for **everything** or for one or more modules by name. The main part is `crew`, the multi-agent orchestration: one orchestrator, a Claude Code worker per task, one Inbox. The others are optional and plug into it.

| Name | What it is | It needs |
|---|---|---|
| `crew` | the orchestration: one chat, its workers, the sidebar and the Inbox | `claude`, logged in |
| `github-prs` | optional: the PRs page | `gh`, logged in |
| `jira` | optional: the Jira page | `acli`, logged in to Jira Cloud |
| `slack` | optional, needs `crew`: Slack messages that name them, in the Inbox | `slackcli`, logged in |
| `drafts` | optional, needs `crew`: sees when a draft of a task was sent | `slackcli` or `gws`, logged in |
| `claude-usage` | optional: limits and estimated costs | `claude`, logged in |
| `on-call` | optional, and only when asked for: the on-call agent | `claude`, Python 3.12 or newer, `terminal-notifier`, and an Opsgenie or PagerDuty account |

The folder has the form of Herdr's own home, so the window alone could be added with Herdr's steps for a shared layout. `./module` does that part too, and adds what a layout cannot bring: the program `crew`, its background job and the undo. Was the layout added by hand before, and is it not in `./module list`? Then the same commands take it over.

Each one works without the others. Only `slack` and `drafts` do nothing without `crew`. "Everything" means `crew`, `github-prs`, `jira` and `claude-usage`, then a question about `slack` (with `drafts`), and another: do they also want `on-call`? That one acknowledges real alerts, so nobody gets it unasked.

## Rules

- Ask only what you cannot find out. Put your questions in one message, each with the answer you recommend.
- Ask before you install a program. Use Homebrew. A missing tool takes out its own module only: name it, offer the command, and go on with the rest.
- A login is the person's own. Give them the command, and never ask for, read or print a password, token or key.
- Write nothing to GitHub, Jira, Slack, Opsgenie or PagerDuty, also not as a test.
- No `sudo`. Do not edit the installed files: change a setting, or tell the person what does not work.

## 1. Get the files

Clone the repository to `~/.local/share/herdr-orchestra`, unless the person names another folder. Is it there already? Then `git pull --ff-only` in it. Run everything below in that folder.

## 2. Check what is there

```bash
ls ~/.config/herdr-app/keys.json ~/.config/herdr-app/mods   # Herdr was opened once
herdr-app status                                            # its errors before you start
python3 --version                                           # 3.9 or newer
claude auth status; gh auth status; acli jira auth status   # only for the modules you install
```

- Herdr is not there: get it from https://herdr.dev, open it once, then go on.
- Not logged in: `claude auth login`, `gh auth login`, `acli jira auth login --web`. The person runs these.
- `~/.local/bin` must be on the `PATH` of their shell. If it is not, offer to add it to `~/.zprofile`.

## 3. Install

```bash
./module install <name>     # once for each module, crew first
```

Each install keeps what it replaces and prints the command that puts it back. Save those lines for your report. A shortcut that the person already uses for something else stays theirs; the install says which.

For `on-call`, do the next section first.

### on-call

1. Ask, in one message: Opsgenie, PagerDuty or both; the name of their team and schedule there; their user name there; the region of the account, EU or US (`opsgenie_region`, `pagerduty_region`); whether the agent runs always or only when they turn it on (recommend: only when they turn it on).
2. Run `./module install on-call`. The first time it only writes example settings to `~/.oncall-agent` and stops.
3. Fill in `~/.oncall-agent/config.json`, and `customers.json` with the systems that the alerts are about. [modules/on-call/docs/configuration.md](modules/on-call/docs/configuration.md) explains every key. Leave `slack_post` on `off`.
4. Give the person the commands that store their keys in the Keychain (modules/on-call/README.md, "Install on a Mac"). They run them themselves.
5. Run `./module install on-call on-demand`, or `always` if they chose that.
6. Do not turn it on and do not go on duty. That is the person's own click, on the On-call page.

Somebody who only wants to look first: `cd modules/on-call && python3 -m oncall_agent demo alarm 8801` shows it with invented alerts at http://127.0.0.1:8801. It reaches nothing real.

## 4. Settings

- **crew:** ask which folders workers may open without Claude's question "Do you trust this folder?", such as `~/code`. Put them in `~/.crew/config.json` as `"trusted_folders": ["~/code"]`. Everything else has a good default and a place in Settings (cmd-,).
- **crew, their own rules:** where their work lives on disk and how they name things goes in `~/.crew/CLAUDE.local.md`. One line is enough to start. The orchestrator reads it in every new chat, and no update touches it.
- **slack:** it needs the ID of the workspace (`T…`) and its address, in `~/.local/share/herdr-modules/slack/config.json`: `{"workspace": "T…", "host": "<name>.slack.com"}`. Or the person types them in Settings, "Slack messages".
- **jira:** the site is found by itself. **github-prs** has three choices for requests that come by Slack, all with a good default. **drafts** and **claude-usage** have no settings.

## 5. Turn it on and check

With `crew`, switch to its layout first. The layout they had stays; `cmd-shift-l` goes back. Its choices are in Herdr's Settings, Look: gaps between panes, what the sidebar button does, and whether the details stay open.

```bash
herdr-app do layout.switch '{"name":"herdr-orchestra"}'
herdr-app status                       # no errors that were not there in step 2
crew status                            # the recorder is running
crew fetch; crew prs; crew jira; crew usage
```

Skip the last three for a module that is not installed. Without `crew`, read once and open the page:

| Module | Read | Open |
|---|---|---|
| `github-prs` | `python3 ~/.config/herdr-app/mods/orchestra-prs/prs.py read` | `herdr-app do mod.open '{"name":"orchestra-prs"}'` |
| `jira` | `python3 ~/.config/herdr-app/mods/orchestra-jira/jira.py read` | `herdr-app do mod.open '{"name":"orchestra-jira"}'` |
| `slack` | `python3 ~/.config/herdr-app/mods/orchestra-slack/slack.py read` | none: it is in crew's Inbox |
| `claude-usage` | `python3 ~/.config/herdr-app/mods/orchestra-usage/usage.py read` | `herdr-app do mod.open '{"name":"orchestra-usage"}'` |
| `on-call` | `oncall status` | `herdr-app do mod.open '{"name":"orchestra-oncall"}'` |

Something failed: read its message, fix the cause, and check again. `~/.crew/logs/recorder.log` has what the recorder says.

## 6. Tell them

In a few lines: what works, what does not and why, how to open each page, and the undo lines. With `crew`: the orchestrator is the first row in the sidebar; they can tell it in plain words what they want done. To turn a part off: Settings, Modules, or `./module off <name>`.

## Update, off, remove

```bash
git pull --ff-only && ./module install <name>   # update
./module list                                   # what is on, its version, and if this folder has a newer one
./module off <name>                             # out of Herdr, settings and data stay
./module on <name>
./module remove <name>                          # the program goes too, settings and data stay
```
