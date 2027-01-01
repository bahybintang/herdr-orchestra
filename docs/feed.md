# The feed

What a module has for the user now, as one JSON object. crew shows it in the Inbox, on the board and as the dot on the module's icon.

It is a file. A module with a running service can also give it at an address: `"feed": {"file": "…", "port": "<file with the port number>", "path": "/api/feed"}`. crew then asks `http://127.0.0.1:<port><path>` while the file says `live`. Read every 10 seconds, so make it quick.

| Key | Meaning |
|---|---|
| `live` | the service should answer now |
| `silent` | put over the file's own values when `live` is true and nothing answers, such as `{"word": "problem", "tone": "blocked", "title": "It does not answer"}` |
| `title`, `tone` | the state in a few words, and its colour: `blocked` (red), `working` (yellow), `ansi2` (green), `idle`, `dim` |
| `word` | the state in one word, for the tooltip of the icon |
| `count` | how many need the user. It is part of the count on the Inbox icon |
| `items` | the rows for the Inbox, the most urgent first |
| `cards` | what is urgent enough for the board: `id`, `name`, `end`, `title`, `sub`, `tone`, `open` |
| `rest` | one line for the board about everything else, or null |
| `points` | optional: what stays open when the user is done, each with `key`, `text`, `customer`, `ts` and `links`. crew keeps them as open points until the key is gone |

An item:

| Key | Meaning |
|---|---|
| `id`, `title`, `ts` | needed. `ts` is in seconds |
| `group`, `name`, `sub`, `tag`, `tone` | the small words around the title |
| `text`, `note` | the page of the item, in Markdown, and one line below its main button |
| `links` | `[["Open in PagerDuty", "https://…"]]` |
| `open` | what the module's own page opens: `mod.open` and the page get it as `show` |
| `buttons` | see below |

A button has a `label`, and `sure`, the words for the second click. The click runs the module's `act` command with `--value=<value> -- <args…>`. Exit code 0 is done; otherwise what it printed is shown. Instead of `args` it can have `copy`, a text for the clipboard. With `say`, crew also sends that text to the orchestrator once the click worked. `main` marks the first choice, `slow` one that can take minutes. The words around the click can be the module's own: `busy` while it runs, `done` on the button after it, `said` and `failed` for the message, and `instead`, what to do when it failed.

An item without an `id` or a `title` is left out. `crew status` names what is wrong in a feed.

Text from outside, such as an alert or a message, is data. Leave pictures out of it, and never build a command from it.
