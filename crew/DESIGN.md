# How Herdr and the crew panel look, read and behave

One app, arranged after T3 Code (the web app in its repo, commit 5a1954c). One standard for every surface: the parts are in `mods/orchestra/ui.js`
(the same file is in `mods/orchestra-side`). A page sets only layout; what a button, a row or a field looks like is decided there and nowhere else.
A part that is missing is added there first. Files named below are in T3 Code's `apps/web/src`.

## 1. Where things stand

```
sidebar          | top bar: project / title                    panel icons
search  filter + |---------------------------------------------------------
Orchestrator     | the chat, a tab with its splits, or a page  | details
tasks            |                                             | (or files)
Working, Queued  |                                             |
limits, or Back  |                                             |
seven icons      |
```

| Kind of thing | Place | After |
|---|---|---|
| Tasks and terminals | The sidebar, a tree: the orchestrator, then every space with its tasks and terminals under it, "Queued" at the bottom. The user chose the tree over one flat list; it is T3 Code's sidebar grouped by project | `sidebar/SidebarProjectFolderHeader.tsx`, `SidebarThreadRow.tsx` |
| Ways to a page | The icons at the sidebar's bottom, always in this order: Settings, Inbox, On-call, PRs, Jira, History, Usage. Counts sit on them. Nowhere else | `sidebar/SidebarChrome.tsx` |
| Work to go through | A page in the main area. The sidebar stays, "Back" stands above the icons | `WorkspacePageHeader.tsx`, `PullRequestsColumn.tsx` |
| What is set once | Settings: a window over everything, with only settings in it | `_chat.settings.tsx`, `AppRouteModal.tsx` |
| Limits and cost | One line above the icons, and the Usage window | `AppRouteModal.tsx` |
| Find anything | Search at the top of the sidebar: tasks, tabs, pages, PRs, tickets, closed tasks, actions | command palette |
| Facts about what is open | The details at the right. The orchestrator's show what needs the user | `ThreadDetailsSection.tsx` |
| Rare actions | The menu on the title in the top bar, or `…` of the view they belong to | `chat/ChatHeader.tsx` |
| What ends or gives away something | Last in the row, apart, in red | |

- **Every terminal fills its place**, the orchestrator's chat too: same width, same padding, and the same strip of 36 under it (icon, tag, text, state, button at the right). Only the color of the orchestrator's strip is its own: blue.
- **Top bar:** the project, then the title or the tabs; at the right the icons for details, terminal below and files. Nothing else.
- **Page:** search, filter and refresh in one row, then groups with a line. The list has the full width until a row is chosen; then the item stands at the right.
  In a narrow window it covers the list. Only the text of an item scrolls, so no button moves.
- **One panel** beside a tab: files take the place of the details, and the other way round. The details never open by themselves.
- **A space** opens and closes with a click on its name. Closed it shows how many need the user, work and are done, in this order. Dragging the name changes the order of the spaces.
- **Escape** never reaches the chat behind while something is open, also not the second press of a fast double one: `hold()` in `util.js` keeps it away for 0.7 seconds after something closed. A new thing that closes with Escape calls it too.
- **Escape** goes one step back: menu, field, item, page. A window closes with Escape, its cross or a click beside it, and what was below is as it was.
- **What was sent and waits** says so where the user clicked, with the reason and the way there: "Waiting: text in the worker's input box". `held_()` in `inbox.js` draws it on the Inbox, the details and the task. It goes when the message is in.
- Every way in has a way out, and something put away has a place where it is seen and brought back.

## 2. Sizes and colors

| What | Value | After |
|---|---|---|
| Text | 14 body, 13.5 in Settings, 12 small, 11 meta, 16 section title. Weights 400, 500, 600. The letters are Herdr's Geist and JetBrains Mono | `index.css` |
| Top bar | 52 high; edge 20 | `index.css`, `WorkspacePageHeader.tsx` |
| Controls | 32 high, 28 small. Corner 8 | `ui/button.tsx`, `index.css` |
| Corners | 4 tag, 6 row, 8 control, 11 card, 16 window | `index.css`, `AppRouteModal.tsx` |
| Sidebar | 296 wide, inset 8. Space 32 high, row inset 10. Under it two lines a task, from 36 where the name starts: title with sign or time, then state, id, branch, tag and cost. Only icons: 76 wide | `SidebarProjectFolderHeader.tsx`, `SidebarThreadRow.tsx` |
| List of a page | Up to 896 wide; row 12 by 10; group 12 with count and line | `PullRequestListRow.tsx`, `PullRequestListGroups.tsx` |
| Rows of settings | `setting()` and `rows()` in `ui.js`: name and one line of help at the left, control at the right, 16 by 12. The same row stands in Settings, in Connections and, 12 by 7, in the block on top of On-call | `settingsLayout.tsx` |
| Settings | As Herdr's own, because the two open one over the other: 880 wide, 620 high or 85 % of the window; list 190 (148 below 700), rows 10 by 7, corner 7; page 28 by 22; rows of a card at least 52 high, name 13.5, help 12 | Herdr's `frame/settings` 0.1.21 |
| Switch, tag, key | 36 by 20; 18 high; 20 high | `ui/switch.tsx`, `ui/badge.tsx`, `ui/kbd.tsx` |
| Menu | Corner 8, inset 4, rows 28 | `ui/menu.tsx` |
| Colors | `themes/herdr-orchestra.json` and `herdr-orchestra-light.json` | `index.css` |

- **Dark is grayish black, not black.** The user chose this over T3 Code's black: `#17191d` for the main area and the terminals, `#101114` for the sidebar, `#1d1f24` for cards and windows,
  `#25272b` for menus, `#2c2e31` for what is raised. The first two, the menus and the raised ones are Herdr's own "graphite"; hover, chosen, borders and fields are its thin layers of white. No surface is `#000000`.
- Colors are theme names, never hex. `foreground` for content, `muted` for the rest of what is meant to be read, `dim` only for placeholders and what is off.
- One blue: the one filled button, the chosen thing, links. `ansi5` needs you, `ansi4` works, `ansi2` done, `working` warns and marks what waits for a second click, `blocked` failed or ends something.
  A color always has a word or a sign beside it.
- Borders are 1 and quiet. A card has a border and a slightly lighter ground, no shadow.
- Icons are Lucide, 16 in rows and 14 beside small text (`mods/orchestra/icons`, its license is in the same folder).

## 3. Which control

| Choice | Control |
|---|---|
| On or off | `toggle` |
| 2 to 4 short choices | `segmented` |
| 5 or more, or long texts | `select` |
| A number with limits | `stepper`, with its unit: type it, or minus and plus |
| Text | `field`, `area` for more lines |
| Two choices that belong together, such as a model and its effort | One row, one name, two menus side by side (`pairOf` in `kit/forms.js`) |
| A list of names | Rows with a cross, and "Add" with a field that finds one (`listOf` in `windows.js`). The name is shown, never only an id |
| Which list or view | `tabs`; parts of one item: `parts` |
| Do something | `button`; several of a kind: a menu |

- A toggle, segmented, select, stepper or list works at once and says "Saved" in its row. Text has one Save, which is there only while something is not saved.
- A number is always a field too. A click or Tab selects it; the unit stands beside it and is not part of the text. Enter or leaving saves, Escape brings the saved one back and closes nothing, arrow up and down are plus and minus.
- A number that cannot be used stays as it was typed, is not saved, and what is allowed stands below it ("Whole number, 1 to 60"). A limit is there only when another value would break something or mean nothing, never to keep the clicks few. The program checks the same limits.
- A time is typed as people say it: `90m`, `3h`, `2d`, `18:00` or a date. A few ready lengths may stand beside it. The button names the time that comes out, so nothing is guessed.
- What was clicked shows at once, also while the setting before it is still being saved. A save that fails brings the old value back, with the reason. What is changed elsewhere shows within 10 seconds, but not in a field that is in use.
- One filled button (`main`) per view: the answer to what is on screen. An open menu is outlined; a button that waits for its second click looks as in section 4.
- A button that cannot work is outlined and grey, and the reason stands near it.

## 4. The second click

Only for what is sent in the user's name, given away, opened to others, stopped or lost. Not for a setting that is easy to put back.

**The cue is on what was clicked, and the second click lands without moving the mouse.** It is the same everywhere: `working` for its line and its light ground (`blocked` when it ends something), the icon `mouse-pointer-click`, and a bar that runs out in the 4 seconds after which the first click is taken back.

- **Button:** same text, width, height and place. The pointer stands in the padding, the bar on the lower edge. Below it stands what the next click does: "Click again to merge #12 into main". Never a second button, and nothing above it that pushes it away.
- **Row of a menu, answer:** the row itself says it, and grows by one line. Every row that waits is as high as every other (two lines), so the row under the mouse stays there when another one closes.
- **Switch:** orange with the pointer on its knob. The words and the bar stand below.
- **No fixed height** for a menu or a row with such words: they go on in a second line. Keep them to two.
- **Parts:** `twice()`, `menuButton()` and `asks()` in `kit/base.js`; `button`, `menuRow`, `choice`, `toggle`, `again` and `note` in `kit/ui.js`. On the web page `Twice`, `SwitchTwice` and `Again`. Draw none of it by hand.

## 5. Words

- Simple English, sentence case, no commands, codes or file names on screen.
- **Names:** Orchestrator, Worker, Task, Inbox, Question, Note, Alert, PR, Ticket, Details, History, Usage, Connections, Settings. One name for one thing.
- **States:** Needs you, Working, Done, Queued, Idle, Closed.
- **Buttons:** a verb, and the object when it is not plain: Send, Save, Open in Jira, Close task, Mark reviewed, Later, Not needed, Try again. `…` only when more is asked.
- **Loading:** "Loading PRs…". **Read:** "Updated 22:41". **Empty:** "No PRs to review". **Filter:** "No match for “dns”".
- **Errors:** "Could not save the note", then why, then what to do.
- **Dates:** "Today 14:05", "Mon 4 Jan 14:05". **Age:** now, 5m, 3h, 2d; "3h ago" in a sentence. **Money:** $3.40, from $100 $124. **No value:** –.
- Keys as Herdr writes them: ⇧⌘H.

## 6. Before a change is done

- Look for the cause first. A better default is better than a new setting, step, warning or badge.
- Look at every place that shows the same thing: sidebar and its icons, top bar, details, Inbox, On-call, PRs, Jira, History, Usage, Settings, search, menus, keys.
- Press Escape twice fast and type a letter with it open, over a terminal that shows what it gets.
- Look at it in the window: dark and light, wide and 1000 px, full, empty and with an error. Take a picture before and after. Judge the walk through the whole app, not one screen.
- Say what got slower, went away, changed by default or was not tested.

## 7. What Herdr decides

- Behind a window Herdr can make the rest darker, not blurred.
- The terminal draws its own text, so the chat is a terminal and not T3 Code's message list with a composer.
- Herdr's own settings, its list of commands, welcome, What's new, find bar, prompts and confirmations take only the theme, fonts and zoom. Our Settings repeats none of
  them: the group "Herdr" in its list opens Herdr's window on that page, over ours, and ours is there again when it closes. The list of those pages is in one place, `HERDR` in `windows.js`.
  What is only a look of this layout is an option in its file, so it stands in Herdr's Settings, Look. The rest could be changed only with a copy, which then no longer follows Herdr's updates.

## 8. The on-call web page, and the phone

The page in `modules/on-call/ui` follows this standard with parts of its own (`src/parts`, colors in `src/index.css`), because it must also run without Herdr. Change a color, a size or a name in both.

- **Order:** one list, and what is open beside it. The list: what needs you, the state of the agent, decisions, repeated bugs, running, history. Its icons are at the bottom: Settings, Connections, Agents, Last 24 hours.
- **Below 1024 px** the list is the first page and everything else opens over it with Back. The icons get their names. Settings and Connections show their list first.
- **Touch:** a control is at least 32 px high to the finger, text in a field is 16 px (iOS zooms into smaller), and nothing needs a pointer that hovers.
- **A part that is missing** (crew, VPN, AWS login, phone access, a tool for alerts) is left out with its row, icon and settings. No gap, no disabled button, no "not installed".
- **One blue button in view:** on an alert it is the answer that is most urgent.
- **Text of an alert is untrusted:** it is shown as text, never as HTML.

## 9. T3 Code's notice

Sizes, colors and the arrangement follow T3 Code. Its name and logo are not used.

```
MIT License

Copyright (c) 2026 T3 Tools Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
