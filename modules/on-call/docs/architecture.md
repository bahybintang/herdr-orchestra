# Architecture

One Python process does the work. It holds no AI. It starts one `claude` process per alert, and that process can only use the tools of a small local server. All of them share one SQLite file. A second, separate process is the watchdog.

```mermaid
flowchart LR
  OG[Opsgenie API]
  PD[PagerDuty API]
  subgraph computer[Your computer or container]
    SVC[service.py<br/>duty, intake, paging]
    DB[(SQLite<br/>alerts, events, outbox, kv)]
    WEB[web.py<br/>dashboard]
    VPN[vpn.py<br/>VPN switching, Mac only]
    SL[slack.py<br/>queue]
    WD[watchdog<br/>once a minute]
    subgraph inv[One per alert]
      CL[claude CLI]
      TS[tools_server.py<br/>and policy.py]
    end
  end
  AWS[AWS and Kubernetes<br/>read only]
  MON[Instana<br/>read only]
  KB[Team knowledge<br/>git clone]
  SLACK[Slack]
  YOU((You))

  SVC <-->|poll, ack, assign, un-ack| OG
  SVC <-->|poll, ack, snooze| PD
  SVC -->|starts| CL
  CL <-->|MCP over stdio| TS
  TS --> AWS
  TS --> MON
  TS --> KB
  TS <--> DB
  SVC <--> DB
  WEB <--> DB
  VPN <--> DB
  SL <--> DB
  SL --> SLACK
  WD -->|reads the heartbeat| DB
  WD -->|hands back, restores rules| OG
  WD -->|hands back| PD
  YOU <-->|127.0.0.1| WEB
  OG -->|app alert| YOU
  PD -->|app alert| YOU
```

## The life of an alert

```mermaid
stateDiagram-v2
  [*] --> taken: a person acknowledged it first
  [*] --> closed: it closed before the agent saw it
  [*] --> queued: acknowledged by the agent
  queued --> closed: it closed by itself
  queued --> investigating: a slot is free
  investigating --> queued: the agent stopped without a verdict, first time
  investigating --> done: verdict, deadline or second failure
  queued --> releasing: shift ended, or the watchdog
  investigating --> releasing: shift ended, the watchdog, or a failed page
  releasing --> released: every tool confirmed the hand-back
  done --> [*]
  released --> [*]
```

1. **Duty.** The agent works only when you switched it on and the schedule says you are the primary. On the way in it copies your notification rules to a file, then makes the normal ones wait for `delay_minutes`. On the way out it puts them back and compares.
2. **Intake.** Every `poll_seconds` it reads new P1 to P3 alerts of the team. It acknowledges each one and records it straight after, so the watchdog can hand it back.
3. **Customer.** Only the start of the title or the name of the integration decides which customer an alert belongs to. The text of a mail does not. An unknown customer means no access at all.
4. **Bursts.** An alert with the same customer and the same title shape joins an investigation that runs. It gets the same verdict. If that investigation is stopped or handed back first, each joined alert is investigated by itself, with its full time.
5. **Investigation.** The agent gets its rules, your own rules and notes, the access notes of the customer and the alert. It looks at history, the knowledge and the live state, and submits a verdict.
6. **Decision.** `service.py` pages, notifies or stays silent. The table is in the [README](../README.md#how-it-decides-to-page).
7. **After a page.** An acknowledgement by anyone on the team is the answer. The alert stays on the dashboard until it closes or you say it is over, however long that takes. A page that fails is marked (`page_failed`). The hand-back is then tried until it works, and the alert stays visible.
8. **Report.** A Markdown report goes to `data/reports/<customer>/`. An important finding may go to Slack.

## Parts that need care

**Two alert tools.** `sources.py` looks like one client to the rest of the code. An alert has one row in `refs` for each tool that holds it.
- *The same alert:* the same key (or its end, from 32 characters), the same known customer, begun within 10 minutes, still open, and not more urgent than what was judged. Anything else is two alerts. The copy is stored before it is acknowledged.
- *Reads:* closed means that every copy is. Before a page all copies must be acknowledged. After it only the copies that ring count, because the silent ones are the agent's own.
- *Writes:* each tool is tried by itself. What one did not confirm stays in `todo` and is tried every 10 seconds; the screens name it.
- *Acknowledging:* the alert is stored first (`join`), then acknowledged, then checked again: when it was paged or handed back meanwhile, the acknowledgement is taken back. While the tool did not confirm it, an acknowledgement by a person cannot be told from ours, so a real alert still pages.
- *A dead tool:* after a call without an answer it is left alone for 15 seconds, then asked with one short try, so it cannot delay the other. When it is switched off and silent for 15 minutes, it is given up and the log says so.
- *Duty* is separate for each tool (`duty` in `kv`). When only one leaves, only its copies are handed back.

**The outbox.** Every draft is a row in `outbox`. Only an internal thread reply and a shift summary can be sent without a click, and only to the places in the settings. Your click on the dashboard sends a customer message, closes or mutes an alert, or creates a ticket (`decide.py`). A send that may have worked is not repeated blindly: the thread is read first.

**The tab in Herdr.** With `investigator` set, `terminal.py` starts Claude in a terminal of Herdr. Duty, paging and deadlines do not depend on it. Each investigation has a run id, which is the Claude session, a label on the terminal and a column of the alert. The tools server refuses a verdict from any other run. When the terminal does not start, makes no first check within 20 seconds or ends early, the background investigator takes over the same attempt, and the next alerts skip Herdr for 10 minutes. A tab closes by itself after a quiet verdict. After `real` or `unsure` it stays until the alert is over, for 2 hours when nobody was paged, and at most until the shift ends.

**The VPN.** Many VPNs clash, so one thread owns them. An investigator asks through a table and waits. A connected profile is a lease until that investigation ends. A more urgent alert goes first. Your own VPN comes back afterwards. A second thread checks that Opsgenie can be reached while a VPN from the agent is up, and disconnects that VPN when it cannot. Where there is no VPN client, each request is refused at once and the investigator goes on.

**The AWS login.** `sso.py` looks at the end time of the SSO token. With less than 10 minutes left it runs `aws sso login --no-browser` and opens the address in a hidden Chrome, whose folder is signed in. It does not use the refresh token itself, because the AWS CLI may be using it at the same moment. A page that waits for a person stops the tries until the engineer signs in. Other failures are tried again after 1, 5 and then every 15 minutes.

**The watchdog.** The service writes a heartbeat to the database every two seconds or so. The watchdog compares its age with 150 seconds. It does not look at a process id, so it works from another container that shares the data. On a Mac, launchd starts it each minute. In a container `watchdog --loop` does.

**The tools server.** The `claude` CLI starts `tools_server.py` by its file path. The file then puts the folder above the package first on the module path. So it finds the package, and a file that lies beside it cannot replace a standard module.

**The page.** `ui/` is built into `oncall_agent/static` with fixed file names. `web.py` serves that fixed list and nothing else.

## Programs it looks for

`system.py` searches `/opt/homebrew/bin`, `/usr/local/bin`, `/usr/bin`, `/bin` and `~/.local/bin`, in that order. The `PATH` of the caller is not used.

| Program | Without it |
|---|---|
| `claude` | No investigation. P1 and P2 alerts page you after two failed starts. |
| `aws`, `kubectl`, `jq` | That check fails and the investigator sees why |
| `git` | The team knowledge is not refreshed and nothing can be added |
| `okf`, `acli` | No knowledge search, no Jira search |
| `slackcli` | No Slack posts |
| `terminal-notifier`, `caffeinate` | No Mac notifications, the computer may sleep |
| Google Chrome | No VPN login and no renewal of the AWS login |
| `aws-vpn-client`, `tailscale` | No VPN switching, no phone access |
