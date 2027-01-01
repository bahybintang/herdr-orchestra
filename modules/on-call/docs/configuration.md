# Configuration

Nothing about an employer or a customer belongs in the repository. It all lives in `~/.oncall-agent`, which only you can read.

| Path | Contents |
|---|---|
| `config.json` | Settings. Start from `config/config.example.json`. |
| `customers.json` | Customers and their access. Start from `config/customers.example.json`. |
| `customers/<name>.md` | Optional notes for investigators about one customer, beside `customers.json` |
| `kb/` | Optional clone of the team knowledge |
| `data/` | Database, reports, logs, and the copy of your notification rules |
| `guidance/` | Copies of your rules and notes, made by the agent |

The easy way is *Settings* in the dashboard, or *On-call, Settings and switches* in Herdr where Herdr turns on-call on and off: it checks a value, keeps the old file and uses the change at once. After a change by hand in a file, restart the service.

## config.json

| Key | Default | Meaning |
|---|---|---|
| `opsgenie_on` | `true` | Work Opsgenie alerts. At least one of the two tools must be on. |
| `pagerduty_on` | `false` | Work PagerDuty incidents. See [PagerDuty](#pagerduty). |
| `team` | `SRE Team` | Opsgenie team whose alerts are worked |
| `schedule` | `SRE Schedule` | Name of the schedule that says who is on call |
| `pagerduty_schedule` | empty | Name of the schedule in PagerDuty. Empty: the same name as `schedule`. |
| `opsgenie_keychain` | `opsgenie` | Service name of the two Opsgenie keys |
| `opsgenie_region` | `eu` | `eu` or `us`: where your Opsgenie account is |
| `pagerduty_keychain` | `pagerduty` | Service name of your PagerDuty user token (account `api_key`) |
| `pagerduty_region` | `eu` | `eu` or `us` |
| `port` | `8787` | Port of the dashboard |
| `web_settings` | `false` | `true` shows the settings on the web page too, where Herdr turns on-call on and off. In Docker they are always there. |
| `poll_seconds` | `20` | Time between two looks at each tool |
| `delay_minutes` | `3` | How long your normal notifications wait while the agent is on duty |
| `max_parallel` | `4` | Investigations at the same time. A P1 may use two more. |
| `deadline_minutes` | `{"P1": 5, "P2": 15, "P3": 20}` | Minutes from the acknowledgement to a verdict. Give all three. |
| `hard_limit_minutes` | `30` | An investigation is ended after this |
| `budget_usd` | `3` | US dollars that one investigation may cost |
| `group_pages` | `true` | P1 and P2 alerts of one customer within 10 minutes page once, see [operations](operations.md#pages-repeats-and-handover). A *real* always pages. |
| `look_again` | `true` | Before an *unsure* pages, the alert is read once more. Closed: no page. |
| `ask_repeats` | `true` | Asks you at the third time of the same known bug in 7 days. `false` also ends the mutes you set there. |
| `learn_from_close` | `true` | Closing an alert as the agent proposed counts as the feedback *right* |
| `loose_ends` | `true` | A handover text at the end of a shift, and open alerts and unanswered drafts as Loose ends in Herdr |
| `model` | `{"P1": "opus", "P2": "opus", "P3": "sonnet"}` | Model for each priority. Give all three. A short name (`opus`) always starts the newest version, a full name (`claude-opus-5-6`) stays on that one. |
| `effort` | `{"P1": "auto", "P2": "auto", "P3": "auto"}` | How long the model thinks, for each priority: `low`, `medium`, `high`, `xhigh` or `max`. `auto` is the model's own level, which is medium for the models in the list. More effort costs more and can reach the time and cost limit sooner. |
| `investigator` | `headless` | Where alerts are investigated. `headless`: in the background. `p3`: P3 alerts in a tab in Herdr. `herdr`: all alerts there. Without Herdr it is always the background. |
| `jira_project` | `OPS` | Jira project that is searched for known problems |
| `agent_folder` | first trusted folder | Folder that is chosen first for a new agent. An agent for an alert always starts there |
| `jira_type` | `Task` | Type of the tickets that you create from the dashboard |
| `slack_post` | `off` | `off`; `dm_only`: the shift summary to yourself; `on`: also replies in the internal alert threads, and customer messages that you accept |
| `slack` | empty | `team` (`T...`), `user` (your `U...`), `channels` (at most two internal channels, `C...`). Nothing else can receive a message. |
| `vpn_auto_login` | `false` | `true` lets it finish a browser login for a VPN |
| `sso_session` | empty | Name of the `[sso-session ...]` in `~/.aws/config` that the agent keeps logged in. Needs Google Chrome and a Mac. |
| `sso_auto_login` | `true` | `false`: it logs in only when you press *Log in now*. Without `sso_session` it does nothing. |
| `sso_when_off` | `true` | `false`: no renewal while on-call is off. It matters only with the switch, see [operations](operations.md). |
| `guidance` | empty | Your own rules for investigators, see below |

`guidance` has four keys. `notes`: files or folders with `*.md` files. `skills`: folders that hold skills, `*` is allowed. `inline`: names of skills that every investigator gets in full. `skip`: file names to leave out.

At `budget_usd` an investigation, in the background or in a tab, without a verdict ends as *unsure* and pages you, also for a P3. It is not started again.

## customers.json

One entry per customer. The key is a short name in lower case.

| Key | Meaning |
|---|---|
| `title` | Patterns that the start of the alert title must match |
| `integration` | Patterns that the start of the Opsgenie integration name must match |
| `pagerduty` | Optional. Patterns that the start of the PagerDuty service name must match. Without it a service belongs to the customer whose key and a hyphen it begins with: `acme-prod` is `acme`. |
| `aws` | Prefixes of the AWS profiles this customer may use. Investigators are told about profiles that begin with the first prefix and end in `-devops`. |
| `kube` | Folder below `~/.kube/configs` with the kubeconfig files (`*.yaml`). Contexts named `<profile>/<cluster>@<region>` are listed for the investigator. |
| `instana` | `url` and `keychain`: the service name of the token, whose account is `api_token`. `null` when there is none. |
| `bundle` | Folder below `kb/customers` |
| `jira` | Name to search for in Jira. It also starts the title of a new ticket. |
| `slack` | Optional. `{"channel": "C...", "name": "shared-acme"}`: where a customer message goes after your click. You must be a member of it. |
| `vpn` | VPN profiles that belong to this customer. The agent touches no other profile. |
| `vpn_clashes` | Optional. For each VPN profile, the profiles that cannot be up at the same time. The agent also learns them. |
| `vpn_keychain` | Optional. Keychain service that holds this customer's VPN login. Store it with `oncall vpn-store <customer>` (accounts `username`, `password`, `totp`). |
| `vpn_login_hosts` | Optional. For each VPN profile, the login addresses that are allowed: `host` or `host/path`. |
| `vpn_probe` | Optional. For each VPN profile, a test address `host:port` that answers when the tunnel works. |

A missing file means that no customer is known, so investigators get no customer access.

## Opsgenie

`opsgenie_region` is `eu` (`api.eu.opsgenie.com`) or `us` (`api.opsgenie.com`).

| Account | Used for |
|---|---|
| `api_key` | Reading alerts, users and schedules, and changing your notification rules |
| `sre_automation_api_key` | Acknowledging, assigning and un-acknowledging alerts. Use an API integration with create and update access. |

Your user id is stored once by `python3 -m oncall_agent set-user <user name>`. The name itself is not kept and not sent.

## PagerDuty

It can run next to Opsgenie or alone. The agent never changes your PagerDuty rules, so nothing there has to be restored.

1. Create a user token: *My Profile, User Settings, Create API User Token*. Store it as `api_key` under the name in `pagerduty_keychain`. It says who you are, so no `set-user` is needed.
2. In *My Profile, Notification Rules*, for high urgency, set the app alert to **1 minute**. The agent acknowledges an incident within about 20 seconds, so your phone stays quiet, and if the agent is dead every incident rings after that minute. With 0 minutes each new incident rings once. Without this rule the agent does not go on duty in PagerDuty.
3. Set `pagerduty_on`, and `pagerduty_schedule` when the name differs. The settings page tests the key, the schedule and the rule before it saves.

It works high urgency incidents whose escalation policy has your schedule on level 1, and only while you are on call **in PagerDuty**. Your shift can differ between the two tools, for example after a swap; `oncall status` has a line for each.

| Priority | When |
|---|---|
| The `priority` of the alert's details | When there is one, but never lower than P3 |
| P3 | The service name ends in `-p3`, or every alert has the severity error, warning or info |
| P1 | The alarm name ends in `-critical` |
| P2 | Everything else |

What differs from Opsgenie:

- **A page takes about 2 minutes.** The API cannot un-acknowledge an incident, so the agent snoozes it for the shortest time, 1 minute. Then it is triggered again and your rule adds its own minute.
- **PagerDuty cannot say that the phone got it.** The dashboard says *sent*. The agent does not repeat such a page, because that would start the escalation again. Add more rules, for example at 5 and 8 minutes, if you want it to ring more often.
- **An acknowledgement of the agent ends by itself,** 10 minutes after the deadline of the alert, and is renewed while the agent works. A dead computer therefore cannot keep an incident silent.
- While you use *On now* in another person's shift, a page assigns the incident to you, and that stops its escalation. Without an answer it goes back to its policy after 10 minutes.

## Secrets

**On a Mac**: the Keychain. The service is the name from the settings, the account is the key.

```bash
security add-generic-password -U -s opsgenie -a api_key -T /usr/bin/security -w
```

**Elsewhere**: one file per secret, named `<service>.<account>`, in `/run/secrets` or in `ONCALL_SECRETS_DIR`. The service name may hold letters, digits, `.`, `_` and `-`. A file that every user can read or write is refused. When `ONCALL_SECRETS_DIR` is set on a Mac, files are used there too.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `ONCALL_HOME` | `~/.oncall-agent` | Folder for everything above |
| `ONCALL_CONFIG` | `$ONCALL_HOME/config.json` | Settings file |
| `ONCALL_CUSTOMERS` | `$ONCALL_HOME/customers.json` | Customers file. Its folder also holds `customers/`. |
| `ONCALL_DB` | `$ONCALL_HOME/data/oncall.db` | Database file |
| `ONCALL_SECRETS_DIR` | not set on a Mac, else `/run/secrets` | Folder with secret files |
| `ONCALL_BIND` | `127.0.0.1` | Address of the dashboard. Only for containers. A Mac refuses anything but loopback. |
| `ONCALL_LEAVE_ON_STOP` | not set | `1`: hand everything back when the process is asked to stop. The agent image sets it. |

launchd does not see the variables of your shell. The Mac installation uses the defaults.

## In Docker

`compose.yaml` reads these variables, from your shell or from a file named `.env` beside it. They hold paths, not secrets.

| Variable | Default | Meaning |
|---|---|---|
| `ONCALL_LOCAL` | `./local` | Folder with `config.json`, `customers.json` and `customers/` |
| `ONCALL_SECRETS` | `./secrets` | Folder with the secret files |
| `ONCALL_AWS_CONFIG` | `./local/aws-config` | An AWS config file. It must exist, an empty file is fine. |
| `ONCALL_KUBE_CONFIGS` | `./local/kube` | Folder with one folder of kubeconfigs per customer. It must exist. |
| `ONCALL_UID` | `1000` | User id inside the image. On Linux use your own, then build again. |

- **AWS.** Sign in to a profile with `docker compose --profile agent exec agent aws sso login --profile <profile> --use-device-code --no-browser`. The login is kept in the `home` volume.
- **More secrets.** Add an entry under `secrets:` and to the `agent` service, for example `acme-instana.api_token`.
- **Rules and notes.** Put them in the `local` folder and name them in `guidance` by their path in the container, for example `/etc/oncall-agent/rules`.
- **Port.** The Host check compares the port in the browser with `port` in the settings. Keep both numbers in `ports:` the same as that.
- **Knowledge.** Clone it to `/var/lib/oncall-agent/kb`. Investigators can open its pages but not search them, because the image has no `okf`. Without a clone the dashboard says after an hour that the team knowledge is not refreshed.
