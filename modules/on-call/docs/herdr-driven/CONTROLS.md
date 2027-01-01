# Every control: web page, Herdr, and while on-call is off

Rule: a control is always visible. If it can work while on-call is off, it works. If it cannot, it stays with one line that says why.

How it works while off: `oncall desk get|post <path>` takes the same requests as the web page. While the service runs it passes them on. While it is off, the same functions run in that command, on the same files and database. While the service starts or stops, `desk` refuses, because the service could miss or undo the change.

**I have it** is the exception: it also works while on-call turns on or off, while the service hangs, and next to every other action. `oncall desk` asks the service first, and Opsgenie directly when the service does not answer. The page, the answer and the hand-back of one alert take turns (`answer.py`), so a hand-back that has begun cannot take an answer away. It counts only when Opsgenie confirmed it. If not, the button says *Answer in the Opsgenie app*, with *Try again* next to it. A page that nobody answered stays on the On-call page after the hand-back.

## Actions

| Action | Web request | In Herdr | While off |
|---|---|---|---|
| On, off, follow the schedule, until a time | `start`, `stop`, `duty` | On-call card | Yes, with `oncall power` |
| I have it | `answer` | Alert | Yes, and at every moment in between (see below) |
| It is over | `settle` | Alert | Yes |
| Right, wrong, should have paged | `feedback` | Alert | Yes |
| Post or send a draft | `slack` | Draft | Yes. It waits for the result, because nobody would try again later. |
| Close, mute | `close`, `mute` | Draft | Yes |
| Create the Jira ticket, add to knowledge | `jira`, `knowledge` | Draft | Yes |
| I ran it, not needed | `outbox` | Draft | Yes |
| The same bug again: start a worker, mute, leave it. End a mute | `repeat` | On-call page. The Inbox asks only while on-call is on | Yes |
| Handover text: I posted it | none | On-call page | Yes, with `oncall power done` |
| Stop an investigation or a question | `kill` | Alert | No: nothing runs then. The button is only there while something runs. |
| Ask the investigator | `continue` | Alert. While it runs it is under *Running now*, also when it was asked on the web page, and the answer is there in full | No: nobody would watch the investigator. The line says so and points to the orchestrator. |
| Connect or disconnect one VPN | `vpn` | Settings and switches, VPN | Yes, with the network guard (see below) |
| Hold the VPN | `hold` | VPN | Yes, used at the next start |
| AWS: renew, sign in, I am signed in | `sso` | On-call card, AWS login | Yes |
| AWS: renew automatically | `sso` (`auto`) | A setting under AWS login | Yes |
| Phone access on or off | `expose` | Phone access | Yes, as a wish: the page opens when on-call is on |
| New password for a phone | `expose` | Phone access | No: the page that checks it does not run |
| Which phone needs no password | `phone` | Phone access | Yes |
| Share the screen (TailRemote) | `screen` | Connections, Screen | Yes |
| Stop an agent | `agent/stop` | Close the task. An old session outside Herdr: Connections, Screen, for as long as it runs | Yes |
| Start an agent, also for an alert | `agent` | Write to the orchestrator, or *Hand it to a worker* on the alert. Both ways and the web page make the same: a task of crew in the task tree | Yes, with the orchestrator |
| Restart the agent | `restart` | Restart and web page | No: there is nothing to restart. New settings are used at the next start. |
| Open the web page | | Alert, Restart and web page | No: it is part of the service |
| Change a setting, add or remove a customer | `settings` | Settings and switches | Yes |

## Settings

Herdr draws the groups that `settings.py` describes, so a new setting shows up there without a change in Herdr. All are readable and editable while on-call is off. `USED` in `settings.py` says for each group when a change counts, and both pages show that text.

| Group | From a phone | A change that you make while off counts |
|---|---|---|
| Investigations | Docker only | When you turn on-call on |
| On-call and Opsgenie | Docker only | The schedule at once, for the shift reminder. The rest when you turn on-call on |
| Pages, repeats and handover | Docker only | Loose ends and closing as proposed at once. The rest when you turn on-call on |
| VPN | Docker only | At the next VPN login |
| AWS login, Slack | Never | At once |
| Rules and knowledge | Never | When you turn on-call on |
| Jira, folders and this computer | Never | At once. A new port when you turn on-call on |
| Customers | Never | VPN, Slack and Jira at once. The rest when you turn on-call on |

"Never" and "Docker only": these decide about access and who can read messages, or Herdr has them.

**The web page** shows no settings where Herdr turns on-call on and off (`~/.oncall-agent/launchd` exists): it says where they are. A phone is refused there too, not only shown nothing. To get them back, set *Settings on the web page* to *Also there*. In Docker the settings page stays.

## The VPN while off

A VPN can take the network of the Mac away, so one that is connected by hand gets a guard in a process of its own. It is the guard of the service: a check every 5 seconds, and after two misses the VPN goes down. It ends 10 minutes after the connection, as in the service, or when the VPN is down. If the guard process ends in another way, a second process disconnects that VPN and sends a notification. If both are killed, or the Mac loses power, nothing watches it.
