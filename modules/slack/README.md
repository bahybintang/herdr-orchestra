# Slack

Your Slack mentions, in the same Inbox as your agents. Messages that name you, or a group you are in, land in the Inbox of [crew](../../crew). An item shows the person's own words, and it leaves when you answered in the thread.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../../docs/images/inbox-light.png">
  <img alt="A Slack message in the Inbox" src="preview.png">
</picture>

It has no window of its own: without crew it is only a command that lists your messages.

**Needs:** macOS, [Herdr](https://herdr.dev), crew, and `slackcli`, logged in (`slackcli auth login-auto`).

## Set it up

Paste this to an agent in Herdr:

```text
Add Slack to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module slack only.
```

| | |
|---|---|
| Install, update | `./module install slack`, from the top of this repository |
| Settings | crew's Settings, "Slack messages": your workspace, who to leave out, which groups, posts by apps to a group |
| Off, on | `./module off slack`, `./module on slack`, or the switch in crew's Settings. What is in the Inbox stays |
| Remove | `./module remove slack`. Its settings and what it knows stay in `~/.local/share/herdr-modules/slack`; delete that folder to forget them |

## What it reads and does

- It reads Slack with your own login, every 5 minutes. It looks for your name and your groups, back to the last read, at most 3 days.
- It never writes: no message, no mark, no "read".
- The list of your groups comes from Slack once a day. A group that cannot be read is named in the Inbox; messages to you go on.
- An agent may read: `slack.py list` and `slack.py show <key>`.
- From crew before version 1.4.0 it takes over your settings and the time of the last read, once. crew's own files are only read.

Tests: `./test.sh slack`.
