# Drafts

Closes the loop on your drafts. An agent leaves a Slack message or a mail for you to send, and [crew](../../crew) keeps "unsent draft" as an open point. This module detects when you sent it, and takes the point off your list.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../../docs/images/inbox-light.png">
  <img alt="The Inbox of crew, where open points stand on their day" src="preview.png">
</picture>

It has no window of its own, and does nothing without crew.

**Needs:** macOS, [Herdr](https://herdr.dev), crew, and the tool of the drafts you have: `slackcli` for Slack, `gws` for Gmail, logged in. Without one of them its drafts stay on the list.

## Set it up

Paste this to an agent in Herdr:

```text
Add Drafts to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module drafts only.
```

| | |
|---|---|
| Install, update | `./module install drafts`, from the top of this repository |
| Off, on | `./module off drafts`, `./module on drafts`, or the switch in crew's Settings. Points then stay until you tick them |
| Remove | `./module remove drafts` |

## What it reads and does

- Only when an open point is about an unsent draft: your list of drafts in Slack or Gmail, and the conversation the draft was for.
- A draft that is gone counts as sent only when a message of yours with nearly the same words is there. Else the point stays.
- It sends, changes and deletes nothing.

Tests: `./test.sh drafts`.
