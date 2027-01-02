# Changelog

What changed for the people who use Herdr Orchestra. The on-call agent has [its own list](modules/on-call/CHANGELOG.md).

Update: `git pull`, then `./module install <name>` for each part you use. Each install prints how to go back.

## Not released yet

- **You see when a button waits for a second click.** The button, menu row, answer or switch you clicked turns orange (red when it ends something), shows a pointer, and has a bar that runs out in the 4 seconds you have. It stays under your mouse, so the second click needs no movement.
- Long text in a menu is no longer cut off at the lower edge: "Click again. This chat moves to History" goes on in a second line, and the menu grows with it. Folder and branch in the details also go on in a second line.

## 1.7.0, 2 January 2027

- **Proof behind "done".** A worker's report now says for each claim how it was checked and what that showed, and what was not checked. crew reads back itself what it can: pull requests, commits with their checks, workflow runs and releases on GitHub, Jira tickets, Slack messages and drafts, files, pages that need no login. Everything else, such as a cluster or a cloud account, is marked as the worker's word. You find it under "Proof" on the task's page and in History.
- A report with wrong or missing proof still arrives, with a mark, so that nothing gets lost. Checks that still run are read again until they end, also after the task is closed. The orchestrator can close a task with proof that does not hold only with a reason, which stays with the task.
- **What you correct again and again can become a rule.** On Mondays and Thursdays crew looks at your own words in its journal. What you corrected in three tasks or more becomes a question in the Inbox, with the tasks: make it a check, make it a rule, or neither. Nothing changes without your answer, and a "no" is not asked again. This is one call to Claude each time, with the model of your workers, and it counts in Usage. Until you have ten tasks, it does not run.
- Update the modules `github-prs`, `jira`, `slack` and `drafts` too: each reads back its own part. Without the update, that part is marked as the worker's word.
- For who writes a module: `proof` in [docs/modules.md](docs/modules.md).

## 1.6.0, 1 January 2027

- Nothing changes for you: same behaviour. The code is laid out in lines of at most 120, by ruff and prettier, and CI checks it. The two largest files of the window are now six. That each part is the same program as before was checked by comparing the parsed code.

## 1.5.0, 1 January 2027

- crew does less work for each change: about half at 100 tasks, a third at 3,000. The journal can grow for years without slowing it down, because only its end is read. A task from long ago loads its timeline when you open it.
- The window no longer draws the same lists again when nothing in them changed.
- The recorder's log keeps its last part when it passes 1 MB. Installs forget ways back that are older than 90 days, except the last five of each module. Your tasks, history and journal are never cut.
- A Slack message that was deleted is no longer an error when PR requests are checked.

## 1.4.0, 1 January 2027

- Slack, drafts and PR requests are modules now. An update of `crew` brings `slack` and `drafts` along when you used them, with your settings and without reading anything twice. Your Inbox, tasks and history stay as they are.
- "Read Slack" is now the switch of the module Slack in Settings. What was set for PR requests is under "GitHub PRs".
- Do you use Slack without the module `github-prs`? Then a message that asks for a review no longer leaves the Inbox by itself when the PR is merged. Install `github-prs` to have that back.
- A read that is stopped by a restart says so. Before, it said that it took too long.
- For who writes a module: `hidden`, `check` and messages (`news`, `ended`) in [docs/modules.md](docs/modules.md). Any module can now bring messages, or clear what is settled.

## 1.3.0, 1 January 2027

- Nothing changes for you: same commands, same data. crew's program, one file of 2,500 lines, is now 20 parts in `crew/lib/`, the largest under 300 lines. Starting, closing and reopening a task have tests.
- A command that runs while crew is updated waits for the update instead of failing.

## 1.2.0, 1 January 2027

- `./module list` shows the version of each part, and which one has a newer version in this folder.
- An install that was cut off can be run again. Before, the next one took its half-copied files for changes of yours and refused. It also prints how to go back.
- Two installs at the same time are refused.
- The tests also run with the Mac's own Python 3.9, which crew's recorder uses.

## 1.1.0, 1 January 2027

For who writes a module:

- What crew expects of a module has a version (1) and one set of rules, `kit/contract.py`. `./module check` tells what is wrong before the install; `crew pages` and `crew status` tell it after.
- A module's items in the Inbox bring their own name, colour, picture and ready answers, as Jira does. crew no longer knows Jira or on-call by name there.
- `crew look <page>` lets the orchestrator ask any module for its list.
- A mistake in one module or its feed no longer hides the page or the items of the others.

## 1.0.3, 1 January 2027

- When crew's recorder stops, the line above the icons says since when your work is not followed, with a button to start it again. `crew restart` does the same, and `crew status` says what is wrong.
- A task whose start was cut off starts once more, and you hear of it when that fails too. Before, it could stay without a tab and without a word.
- A damaged `state.json` or a typo in `config.json` no longer stops crew. It goes on with the last good version and names the file.
- History shows every task, not only the newest. Older ones load their full text when you open them.

## 1.0.2, 1 January 2027

On-call:

- A gap or a typo in its settings no longer stops a page. Missing values are filled in, and a broken file is replaced by its last good version, also for the watchdog.
- An error in one alert pages that alert. An error that stays makes the watchdog hand everything back.
- A full disk no longer keeps a page from going out.
- The README says what a power loss means for alerts that were acknowledged in Opsgenie.

## 1.0.1, 1 January 2027

- The text for the worker that approves pull requests (off by default) now names the switch in Settings as the user's word, and nothing else.
- Only the orchestrator and your own window can answer a worker. An agent that hides which terminal it runs in is refused too.
- Links in tickets, pull requests and module items open only as web pages. Remote pictures in such a text are shown as links, so that opening it does not tell the sender.
- The README names `gws`: crew uses it to see whether a Gmail draft that a task left was sent.
- The orchestrator's instructions are in `crew/orchestrator.md`. Claude Code no longer takes them as its own when somebody works in that folder. They are still installed as `~/.crew/CLAUDE.md`.

## 1.0.0, 1 January 2027

First public version.
