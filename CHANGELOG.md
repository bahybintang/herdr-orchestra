# Changelog

What changed for the people who use Herdr Orchestra. The on-call agent has [its own list](modules/on-call/CHANGELOG.md).

Update: `git pull`, then `./module install <name>` for each part you use. Each install prints how to go back.

## 1.0.1, 1 January 2027

- The text for the worker that approves pull requests (off by default) now names the switch in Settings as the user's word, and nothing else.
- Only the orchestrator and your own window can answer a worker. An agent that hides which terminal it runs in is refused too.
- Links in tickets, pull requests and module items open only as web pages. Remote pictures in such a text are shown as links, so that opening it does not tell the sender.
- The README names `gws`: crew uses it to see whether a Gmail draft that a task left was sent.
- The orchestrator's instructions are in `crew/orchestrator.md`. Claude Code no longer takes them as its own when somebody works in that folder. They are still installed as `~/.crew/CLAUDE.md`.

## 1.0.0, 1 January 2027

First public version.
