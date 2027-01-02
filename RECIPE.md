# Herdr Orchestra

Stop babysitting terminals. One orchestrator runs your whole agent swarm: it dispatches a Claude Code worker per task, queues the overflow, clears blockers and escalates only what needs a human. Triage it all from one Inbox with one-click answers. PRs, Jira, Slack, cost tracking and AI on-call plug right in.

![Herdr Orchestra](preview.png)

**Adding it from these files:** copy `layouts/` and `mods/`, **and `themes/` too**: the layout is refused without its two themes. Merge `keys.json`. Then the window works, and says "Not set up yet": a layout cannot bring the program `crew`, which starts and follows the workers. [SETUP.md](SETUP.md) installs it, and can do all of this in one step. Ask the person before you go on with it.

**What the mods run, read and reach:**

| Mod | Runs | Reads outside its folder | Network |
|---|---|---|---|
| `orchestra` | `~/.crew/bin/crew`; `open` for a link you click; `sh` with `pbcopy` to copy; `defaults` (Reduce Motion); `kill -0` (is the reader alive?); the commands that an installed module names in its `mod.json` | `~/.crew/view`; the lists of installed modules | none itself. `crew` starts `claude`. The modules you add bring their own tools, such as `slackcli`, `gh` and `acli` |
| `orchestra-side` | `~/.crew/bin/crew`; `git` for the branch and its state | `~/.crew/view` | none |
| `orchestra-machine-add` | `ssh` to a machine you add, `sh`, `open` | your SSH config and host names | the machine you add |

## What you see

- **Sidebar**, 296 wide, `#101114` in dark. On top the name, a search row and two icons (filter, new). Then a tree: "Orchestrator" with a blue diamond, then each project, 32 high, with its tasks below it. A task has two lines: title with age or sign, then state, id, branch and cost. At the bottom one line with Claude's limits and a row of icons: Settings, Inbox, then a page for each installed module, History. Counts sit on the icons.
- **Top bar**, 52 high: the project, then the title or the tabs; at the right icons for details, terminal below and files.
- **Main area**, `#17191d`: the orchestrator's chat, or a worker's tab with its splits, or a page such as the Inbox. Under each terminal a strip of 36 says who reads what you type there.
- **Details**, 336 wide, at the right of the chat and of a worker: cards `#1d1f24`, corner 11, border 1. In the chat they show the next question, with its facts and its answers as buttons; on a worker its task, cost and latest message.
- Text is Herdr's own font, 14, 12 and 11. Icons are Lucide, 16. The one blue is `#346bf1` in dark.

## How it behaves

- **Working:** a turning ring in blue on the task. **Blocked:** a violet dot, "Needs you", a count on the Inbox icon, and a card in the details. **Done:** a green sign until you looked. **Idle:** gray, with its age.
- A click on a task opens its tab, on the orchestrator the chat, on a project folds it. Folded, it still counts what needs you, works and is done. Projects can be dragged.
- An answer is one click. What is sent in your name or ends something takes two: the second says what it will do.
- The sidebar button folds the sidebar to 76, only icons, or hides it: the layout's option "Sidebar button". Other options: "Pane gaps", and "Keep the details open".
- `cmd-,` Settings, `cmd-shift-i` Inbox, `cmd-shift-j` the next question, `cmd-shift-h` the chat and back, `cmd-shift-n` a new chat. Escape goes one step back and never reaches the terminal behind.
- Settings is as large as Herdr's own and stands in the same place. Its group "Herdr" opens Herdr's pages over it.
- Only the ring moves. The one on a refresh button stands still with Reduce Motion.

## Built from

```
root (row)
  sidebar (column, 296, 76 to 420)
    sidebar-top    orchestra-side {part: top}, 52
    sidebar-list   orchestra-side {part: list}
    sidebar-foot   orchestra {role: foot}, 80
  desk (column)
    crew-top       orchestra {role: top}, 52
    crew-body (stack)
      crew-home (row)     chat: orchestra {role: start}, later a terminal; chat-line: {role: line}, 36; crew-board: {role: board}, 336
      crew-worker (row)   main: the active tab, pane header {role: pane}, 36, at the bottom; panel, hidden: files, changes; crew-task: {role: board}, 336
      crew-page           orchestra {role: page}
      page-<id>           added by the recorder for each installed module that draws its own page
```

- **Mods:** `orchestra` (top bar, details, Inbox, History, Settings, search), `orchestra-side` (the tree), `orchestra-machine-add` (Herdr's `machine-add` with one command changed). Shipped ones used as they are: `files`, `changes`, and Herdr's toast and menus.
- **Windows:** `openOverlay` with `role` `settings` (880 wide), `search` and `menu`.
- **From `herdr`:** `panes`, `spaces`, `machines`, `focused`, `hc`, `home`, `keys`, `layout`, `layoutOptions`, `props`, `settings`, `theme`, `updates`, `window`, `shared`, `setShared`, `openOverlay`, `closeOverlay`, `nextCommand`, `notify`, `exec`, `run`, `readTextFile`, `watchFolder`.
- **Commands:** `agent.focus`, `app.settings`, `app.palette`, `layout.select`, `layout.show`, `layout.hide`, `layout.toggle`, `layout.resize`, `pane.focus`, `pane.split`, `pane.zoom`, `space.select`, `space.new`, `space.move`, `tab.new`, `tab.select`, `tab.rename`, `tab.close`, `mod.open`.
- **Program:** `crew` (Python, in `crew/`): a command, and a background job that follows the sessions and writes `~/.crew/view/*.json`. The mods draw those files and send every click to `crew act`.
- **Art:** Lucide icons in `mods/orchestra/icons`, one drawn preview, `layouts/herdr-orchestra.svg`.

## Watch out

- The themes are files of their own. Without `themes/herdr-orchestra.json` and `themes/herdr-orchestra-light.json` Herdr refuses the layout.
- `chat` starts as a mod. The recorder replaces it in the layout file with the orchestrator's terminal. Copy a layout from this repository, not one that is in use.
- A field that an option pins with `set` cannot be shown or hidden by a click. "Keep the details open" therefore takes away the details button.
- Herdr closes a dialog on Escape before the mod sees the key. `"mod:orchestra": {"escape": "orchestra.esc"}` in `keys.json` gives it back.
- A mod cannot read another mod's files, so `ui.js`, `util.js`, `base.js` and the icons are copies of `kit/`, made by `./module build`. A test keeps them equal.
- `app.settings` toggles: asked for twice, it closes.
- macOS only, with Claude Code. Made with Herdr 0.1.21.

## Done when

- `herdr-app check` passes for the three mods, and `herdr-app status` has no errors after `layout.switch {"name": "herdr-orchestra"}`.
- Without `~/.crew/bin/crew` the chat says "Not set up yet" with the prompt and a Copy button, and Settings says the same.
- With it, a click on "Start your orchestrator" opens a chat, and a task given there shows in the tree within a few seconds.
- A question of a worker shows in the details and counts on the Inbox icon. A click on an answer makes it go.
- Settings and Herdr's Settings have the same size and place, in dark and light. Closing Herdr's brings ours back, with text that was not saved.
- `cmd-shift-l` goes back to the layout of before.
