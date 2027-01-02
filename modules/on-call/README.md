# On-call agent

Your AI first responder. An always-on agent for one engineer on call: it watches Opsgenie, PagerDuty or both while you are the primary, acknowledges alerts within seconds, and starts a read-only investigator for each one. It pages you only when an alert is real, or when a serious alert cannot be settled.

It runs without Herdr. In Herdr it also has a page with the on/off switch, and its investigations can run in tabs you can open. With [crew](../../README.md) what needs you is in the Inbox too, and you can hand an alert to a worker.

It is Python with no packages to install, a SQLite file and a local web page. The investigators are `claude` CLI processes.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../../docs/images/on-call-web-light.png">
  <img alt="The web page with an alert that needs you" src="../../docs/images/on-call-web-dark.png">
</picture>

## Set it up

Paste this to an agent in Herdr:

```text
Add the on-call agent to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module on-call only.
```

It asks for your team and schedule, leaves the keys to you, and does not go on duty: you turn it on yourself. By hand: [Install on a Mac](#install-on-a-mac).

## What it does

1. **Acknowledges** P1 to P3 alerts, normally within about 20 seconds, so your phone stays quiet.
2. **Investigates** with one read-only agent per alert. A burst of the same alert gets one investigation. If that one ends early, each of the others gets its own.
3. **Pages you** when it must: it assigns the alert to you and un-acknowledges it. Opsgenie then notifies and escalates as usual. In PagerDuty the incident is triggered again after a minute, and your own rules ring.
4. **Prepares decisions**: a command, a message to a customer, a note for the team knowledge. You accept or refuse each one.
5. **Reports** important findings in the internal Slack thread of the alert, if you switch that on.
6. **Cleans up**: a separate watchdog hands unfinished alerts back when the service stops responding.

## What it never does

- It never changes a customer system. Investigators can only read, and a fixed policy checks each command. Only an agent that you start yourself, under *Remote* or on an alert, can do more.
- It never runs a command draft. You run it yourself.
- It never writes to a customer, mutes an alert or creates a ticket by itself. It prepares them, and your click does it.
- It never calls your phone by voice and never adds a voice step to your rules. The page is the app alert of Opsgenie or PagerDuty.
- It never closes an alert by itself. That also needs your click.
- It never works while you are not the primary on call.

## Try it in one command

You need Python 3.12 or newer. The alerts are invented and no click reaches a real system.

```bash
python3 -m oncall_agent demo busy 8801
```

Open http://127.0.0.1:8801. Other modes are `calm`, `alarm`, `mine` and `off`. With Docker instead: `make docker-demo`.

## Install on a Mac

This is the full version, with VPN switching and Mac notifications.

1. Install the tools: `brew install python awscli kubectl jq terminal-notifier`, and the [claude CLI](https://code.claude.com/docs). Sign in once with `claude`.
2. Create the local files. They stay outside the repository.

   ```bash
   mkdir -p -m 700 ~/.oncall-agent
   install -m 600 config/config.example.json ~/.oncall-agent/config.json
   install -m 600 config/customers.example.json ~/.oncall-agent/customers.json
   ```

3. Edit both files. See [docs/configuration.md](docs/configuration.md).
4. Store the two Opsgenie keys. Each command asks for the value, so it does not land in your shell history.

   ```bash
   security add-generic-password -U -s opsgenie -a api_key -T /usr/bin/security -w
   security add-generic-password -U -s opsgenie -a sre_automation_api_key -T /usr/bin/security -w
   ```

5. Tell it who you are: `python3 -m oncall_agent set-user <your Opsgenie user name>`.
6. Run `./install.sh`. It copies the code to `~/.oncall-agent/app`, writes three launchd jobs and starts them. Take `./install.sh on-demand` instead if you want an on/off switch: then it runs only while on-call is on. The same command without a word updates it later.
7. Run `oncall start`. The command is in `~/.local/bin`, so that folder must be on your `PATH`.

**In Herdr:** run `./module install on-call` from the top of this repository instead of step 6. It does the same and adds the page: "Open On-call" in the command palette, or the On-call icon when crew is there.

| | |
|---|---|
| Off | `./module off on-call`. It hands open alerts back, stops the jobs and takes the page out of Herdr. Refused while an alert is in work |
| On | `./module on on-call` |
| Remove | `./module remove on-call`. Settings, customers and history in `~/.oncall-agent` stay |

In Opsgenie, your "Assigned Alert" notification rule must send the mobile app alert at once. The agent refuses to go on duty without it.

For PagerDuty, alone or next to Opsgenie, see [PagerDuty](docs/configuration.md#pagerduty).

## Run it in Docker

**Only one agent may run per engineer.** Two agents would both work the same alerts and overwrite each other's copy of your notification rules. Stop the one on your laptop first.

```bash
mkdir -p -m 700 local/kube secrets            # both folders are ignored by git
cp config/config.example.json local/config.json
cp config/customers.example.json local/customers.json
cp ~/.aws/config local/aws-config             # profiles only, no keys
# put the two keys in secrets/opsgenie.api_key and secrets/opsgenie.sre_automation_api_key, then:
chmod 600 secrets/*
export ONCALL_UID=$(id -u)                    # on Linux, so the container can read these files
docker compose --profile agent up -d --build
docker compose --profile agent exec agent claude auth login
docker compose --profile agent exec agent python3 -m oncall_agent set-user <your Opsgenie user name>
docker compose --profile agent exec agent oncall start
```

The dashboard is on http://127.0.0.1:8787.

A container cannot do everything:

| Feature | In a container |
|---|---|
| Alerts, investigations, paging, dashboard, watchdog | Yes |
| Renewing the AWS login | No. Sign in as described in [docs/configuration.md](docs/configuration.md). |
| VPN switching and the browser login | No. The investigator is told so and goes on without it. Private clusters need a route from the host. |
| Keychain | No. Secrets are files. |
| Mac notifications, keeping the computer awake | No |
| Phone access over Tailscale (`oncall expose`) | No |
| Slack posting | No. The image has no `slackcli`, whose login comes from a desktop. Keep `slack_post` on `off`. |
| Knowledge search and Jira search | No. The image has no `okf` and no `acli`. |

## Settings

The most used keys of `config.json`. All of them are in [docs/configuration.md](docs/configuration.md).

| Key | Default | Meaning |
|---|---|---|
| `team` | `SRE Team` | Opsgenie team whose alerts are worked |
| `schedule` | `SRE Schedule` | Schedule that decides whether you are the primary |
| `opsgenie_keychain` | `opsgenie` | Name under which the two Opsgenie keys are stored |
| `delay_minutes` | `3` | How long normal notifications wait while the agent is on duty |
| `deadline_minutes` | P1 5, P2 15, P3 20 | Time to reach a verdict |
| `max_parallel` | `4` | Investigations at the same time. A P1 may use two more. |
| `slack_post` | `off` | `off`, `dm_only` or `on` |
| `vpn_auto_login` | `false` | Lets it finish a browser login for a VPN |
| `sso_session` | empty | SSO session in `~/.aws/config` that the agent keeps logged in |

## Secrets

- On a Mac they are read from the Keychain at the moment they are used.
- Elsewhere there is one file per secret in `/run/secrets`, or in `ONCALL_SECRETS_DIR`. The name is `<service>.<account>`, for example `opsgenie.api_key`. A file that every user can read is refused.
- No secret is put in `config.json`, in a log or in the environment of an investigator.

## Daily use

| Command | What it does |
|---|---|
| `oncall start [--until HH:MM]` | Work alerts whenever you are primary, until that time if given |
| `oncall stop` | Hand unfinished alerts back and restore your notification rules |
| `oncall status` | Duty, problems, running alerts and the last 24 hours. This is the default. |
| `oncall open` | Open the dashboard |
| `oncall answer <n>` | Take alert `<n>`. This acknowledges it in every tool that has it. PagerDuty numbers begin with `PD`. |
| `oncall feedback <n> <value> [note]` | `right`, `wrong`, `should_have_called` or `should_not_have_called`. Later investigations read it. |
| `oncall drafts` | List the decisions that wait for you |
| `oncall post <draft>` | Post one internal thread reply, shift summary or customer message to Slack |
| `oncall hold-vpn`, `oncall release-vpn` | Stop or allow VPN switching |
| `oncall vpn-status` | VPN profiles and their state |
| `oncall vpn-store <customer>` | Store the VPN login of a customer in the Keychain |
| `oncall vpn-login "<profile>" [--check]` | Log in to a VPN now, or only check the set-up |
| `oncall sso-status`, `oncall sso-login` | State of the AWS login, or log in now |
| `oncall expose on`, `oncall expose off` | Open the dashboard to your phone over Tailscale, with a password. It stays on until you turn it off |

**The dashboard** has one list. It starts with what needs you, then the state of the agent, the decisions that wait, repeated bugs, what runs now and the history, with a search over all of it. What you open stands beside the list, or over it on a phone. *Settings*, *Connections*, *Agents* and *Last 24 hours* are the icons below the list. A function whose program is not on this computer is left out. Press `?` for the keyboard shortcuts.

| In Herdr | On a phone |
|---|---|
| <picture><source media="(prefers-color-scheme: light)" srcset="../../docs/images/on-call-alone-light.png"><img alt="The On-call page in Herdr" src="preview.png"></picture> | <picture><source media="(prefers-color-scheme: light)" srcset="../../docs/images/on-call-phone-light.png"><img alt="The same alert on a phone, with the button I have it" src="../../docs/images/on-call-phone-dark.png" width="260"></picture> |

**Continue an investigation.** Open a finished alert and ask what must be checked next. The same read-only investigator goes on, with the earlier result, and answers on the page. It never pages you, never acknowledges anything and posts nothing by itself. *Start an agent* starts a full session for the alert instead.

**VPN.** *Connections*, *VPN* shows every VPN profile, with *Connect* and *Disconnect*. It tells you first when a switch disconnects another VPN or takes one from an investigation. The agent keeps switching by itself; *Hold my choice* stops that until you go *Back to automatic*. When a VPN that the agent connected takes the network away, the agent disconnects it within about 30 seconds, because no page can go out while it is up. A VPN that you connected in the AWS VPN client itself is never disconnected for this.

**AWS login.** Investigators read AWS with an SSO session that ends after some hours. Set its name in *Settings*, then open *Connections*, *AWS login* and press *Sign in*: a Chrome window opens on the laptop. Sign in there and press *I am signed in*. From then on the agent renews the login by itself, in the background, on and off duty. When the sign-in page asks for you again, the dashboard says so and you get one Mac notification.

**On and off.** The switch at the top of the list turns the agent off, or back to your shifts. *When it works* below it says who decides: *My shifts*, or you, until a time: *On*, also when you are not primary, or *Off*. After that time it follows your shifts again.

**Settings.** Every setting of `config.json` and `customers.json`, with a check before it is saved. Changes are used at once, only a new port needs a restart. The old file is kept in `~/.oncall-agent/backup/settings`. Slack, folders, Keychain names and customers can be changed on the laptop only.

**Phone access.** *Connections*, *Phone access* turns access over Tailscale on or off. It stays as you set it, also after your shift and after a restart, until you change it on the laptop. The Mac stays awake while it is on; keep the lid open. *Open without password*, for a phone in your own Tailscale account: that phone opens the dashboard directly. Every other device needs the password. *Home network* does the same for everybody in a network behind your own Tailscale subnet router, for a phone without Tailscale. You approve a phone on the laptop only, once.

**Remote.** For when you are away from the laptop:

- *New agent*, and *Start an agent* on an alert, make a task in Herdr on the laptop, in a folder that Claude already trusts. It has a tab, a place in the task tree and the history, and the orchestrator follows it. You go on with it there, in the Claude app or on claude.ai. When all workers are busy it waits in the queue. This needs [crew](../../README.md) and an open Herdr; without them the page says so and starts nothing. **It has your own Claude permissions**, so unlike an investigator it can change things.
- *Start TailRemote* starts the [TailRemote](https://tailremote.com) screen sharing, and gives its link in your Tailscale network.

**A page counts only when your phone confirms it.** Opsgenie says *sent* also when the phone never gets it, for example because of a VPN on the phone. The agent looks for the confirmation, sends the app alert again every 30 seconds (every 2 minutes after 5 minutes), and shows *Page not delivered* until it arrives or somebody answers.

**When you are paged**, press *I have it*, or acknowledge the alert in the Opsgenie app. If Opsgenie does not confirm the acknowledgement, the dashboard says so and the alert still notifies you. From then on the alert is *yours*. It stays at the top until it closes in Opsgenie or you press *It is over*. That button changes only the dashboard, not Opsgenie.

**Decisions.** Each one says what your answer does.

- *A check for you to run* and *A change for you to run* are commands. Copy the command and run it yourself, then press *I ran it*. The agent runs nothing. A command marked **Changes production** changes something. One without the mark only reads, as far as the investigator knows, so read it before you run it.
- *Close alert* closes the alert in every tool that has it.
- *Mute for 24 h* snoozes this one alert in every tool that has it, for 1 hour to 7 days. It ends by itself. A new alert of the same kind still notifies you.
- *Create OPS ticket* creates the Jira ticket. The first line of the draft is the title.
- *Send to #channel* posts the message in the Slack channel of that customer, in your name. Without a channel in `customers.json` you copy the text and send it yourself.
- *Add to knowledge* writes one line into a page of the team knowledge and shares it.
- *Post to Slack* sends the reply to the alert's own internal thread, in your name.

After an answer you have 6 seconds to press *Undo*. Nothing is sent before that, unless you leave the page: then it is sent at once, so it cannot get lost. One answer has no undo: *Do not post* for a Slack reply counts at once, because the agent may post that reply by itself.

## How it decides to page

| Result | P1 | P2 | P3 |
|---|---|---|---|
| `real` | page | page | page |
| `unsure`, or two failed investigations | page | page | Mac notification |
| No verdict at the deadline | page, and it goes on | page, and it goes on | ends as `unsure` |
| `known`, `noise`, `recovered` | silent | silent | silent |

A page means: the alert is assigned to you and un-acknowledged. If you do not answer, Opsgenie escalates as usual. An alert that both tools have pages once: through Opsgenie, and through PagerDuty too when Opsgenie fails or no phone confirmed it in 1 minute. If a page fails, the alert goes back to Opsgenie, which notifies you as usual. The agent repeats this until Opsgenie accepts it, and the dashboard shows that the page failed. After 30 minutes an investigation is ended.

An alert that a person already acknowledged is left alone. P4 and P5 are ignored.

## Safety

- Investigators have no shell and no file access. Their only tools are in one local server, which allows read operations of `aws` and `kubectl`, and only for the customer of that alert.
- Text in alerts and logs is treated as data, never as an instruction.
- Known secret formats are removed from everything that is stored or shown.
- The dashboard listens on this computer only and refuses other host names.
- If the service is silent for 150 seconds, or keeps failing, the watchdog restores your notification rules and hands alerts back.
- The watchdog runs on the same computer. **After a power loss or a crash of the Mac, or with the lid closed,** new alerts still ring, 3 minutes later than usual. An alert that was already acknowledged in Opsgenie stays silent until the Mac is back. PagerDuty takes an acknowledgement back by itself after a while.
- The commands that answer, post or switch on-call (`oncall stop`, `answer`, `post` and the like) work for whoever can run programs as you, an agent included. Only the buttons in Herdr (`oncall act`) refuse an agent.

More in [docs/security.md](docs/security.md).

## Troubleshooting

| You see | Do this |
|---|---|
| `The service is not running` | Look at `~/.oncall-agent/data/service.log`, or `docker compose --profile agent logs agent`. |
| `idle, you are not primary` | Normal outside your shift. Otherwise check `schedule` and run `set-user` again. |
| `Opsgenie user: not set` | Run `python3 -m oncall_agent set-user <user name>`. |
| `Keychain item ... not readable (exit 44)` | The item does not exist. Store it again. |
| `secret file ... is open to every user` | `chmod 600` that file. |
| `your Assigned Alert rule does not send the app alert at once` | Fix that rule in Opsgenie. |
| `PagerDuty set-up: ...` | The agent does nothing in PagerDuty and you are notified there as usual. The line says what to change. |
| `notification rules: NOT restored, retrying` | Opsgenie does not answer. See [docs/operations.md](docs/operations.md). |
| `Another on-call agent already uses ...` | A service already runs on this data. Keep that one. |
| `wrong host` in the browser | Open it as `127.0.0.1` or `localhost`, on the port of `config.json`. |
| `the claude CLI is not installed` | Install it in `/opt/homebrew/bin`, `/usr/local/bin` or `~/.local/bin`. |

## Development

```bash
make test         # Python tests, about 10 seconds, with a simulated Opsgenie and PagerDuty
make test-ui      # types of the dashboard
make ui           # build the dashboard into oncall_agent/static
make demo MODE=alarm
make docker-test  # the same Python tests on Linux
make help         # everything else
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/architecture.md](docs/architecture.md).

## Layout

| Path | Contents |
|---|---|
| `oncall_agent/service.py` | Main loop: duty, intake, investigations, paging, watchdog. No AI. |
| `oncall_agent/triage.py` | Which customer an alert belongs to, and the investigator's instructions |
| `oncall_agent/terminal.py` | Investigations in a Herdr tab, for a Mac |
| `oncall_agent/tools_server.py`, `policy.py` | The investigator's only tools, and the read-only policy |
| `oncall_agent/sources.py`, `ops.py`, `pagerduty.py` | Both alert tools behind one interface, and the client of each |
| `oncall_agent/slack.py`, `knowledge.py`, `guidance.py` | Slack, the team knowledge, your own rules and notes |
| `oncall_agent/vpn.py`, `vpn_login.py` | VPN switching and the browser login, for a Mac |
| `oncall_agent/sso.py` | Renewing the AWS login, for a Mac |
| `oncall_agent/web.py`, `static/` | The dashboard server and the built page |
| `oncall_agent/store.py`, `customers.py`, `secret.py`, `system.py` | Database and settings, customers, secrets, this computer |
| `oncall_agent/demo.py` | The dashboard with invented alerts |
| `ui/` | Source of the page: React, Tailwind and shadcn |
| `bin/oncall` | The command line |
| `config/` | Example settings |
| `deploy/` | launchd templates and the Dockerfile |
| `install.sh` | Install and update on a Mac |
| `tests/` | One file per area |

## License

None. This repository is private and nobody is granted a licence to use, copy or share it. The two bundled fonts have a licence of their own: `oncall_agent/static/FONT-LICENSE.txt`.
