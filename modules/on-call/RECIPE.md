# On-call agent in Herdr

Your AI first responder: an agent that takes your page, investigates each alert first, writes down what it found, and wakes you only when it must. This mod is its page in Herdr: turn the agent on or off, read what it found for each alert, and answer what needs you.

![On-call agent in Herdr](preview.png)

**Adding it from these files:** the page alone does nothing: it shows the agent, which is a program of its own. Do not copy the mod; follow [SETUP.md](../../SETUP.md) for `on-call`. It asks the questions that are needed, and it acknowledges real alerts once it is on duty, so nobody gets it unasked.

**What it runs, reads and reaches:** `~/.local/bin/oncall` for clicks; it reads the agent's own web server on `127.0.0.1`; `open` for a link you click; `sh` with `pbcopy` to copy; `defaults`, `kill -0` and `test -f`; `~/.crew/bin/crew` only if Herdr Orchestra is there. It reads `~/.oncall-agent/data`. The agent itself reaches Opsgenie or PagerDuty, and the tools you allow.

## What you see

- A dialog, 0.88 of the window wide and 0.9 high. On top the state of the agent: off, ready, on duty, with its switch. Below it what needs you, then alerts that run, then the last ones.
- A chosen alert stands at the right: what happened, what the agent found with its evidence, and a draft for each thing it may not do itself.
- Herdr's colors by their theme names, its font at 14, 12 and 11, corners 8 and 11.

## How it behaves

- **Working:** an alert that the agent looks into has a turning ring. **Blocked:** one that needs you is red and comes first. **Done:** closed alerts move to the history. **Idle:** it says "Nothing is being investigated."
- Turning it on, going on duty, and everything that leaves the Mac takes your click; what is sent or closed takes two.
- Escape goes one step back: menu, field, alert, window.

## Built from

- One mod, `orchestra-oncall`, `place: none`, opened by `mod.open` or "Open On-call" in the palette. `props().role` is `page` or `settings`.
- The agent in `oncall_agent/` (Python), its web page in `ui/`, and `install.sh`. The mod reads the agent's own small web server.
- From `herdr`: `exec`, `readTextFile`, `openOverlay`, `closeOverlay`, `nextCommand`, `shared`, `setShared`, `settings`, `layout`, `run`.
- The block `crew` in `mod.json` is for Herdr Orchestra. Herdr ignores it.

## Watch out

- Text of an alert comes from outside: show it as text, never as markup or a command.
- While the agent is off its server does not answer; the page then shows the last state and the switch.
- To try it, use the demo (`python3 -m oncall_agent demo alarm 8801`), never a real account.
- The shared files are copies of `kit/`; do not edit them here.

## Done when

- `herdr-app check` passes for `mods/orchestra-oncall`.
- "Open On-call" shows the state of the agent and its switch, and "off" after a new install.
- With the demo, the alert that needs you is first, and its answer takes two clicks.
