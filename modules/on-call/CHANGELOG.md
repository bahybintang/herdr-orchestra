# Changelog

## Unreleased

### Never quiet
- A settings file that names a deadline, model or effort for one priority no longer takes the others away.
- A broken `config.json` or `customers.json`: the agent and the watchdog go on with the last good version, and the page says which file is broken.
- An error in one alert pages that alert and leaves the others alone. When the whole loop keeps failing, the heartbeat stops, so the watchdog hands the alerts back.
- A full disk no longer keeps a page from going out: the alert rings again in its own tool.
- No text of an alert can close the block that marks it as data.

### Changed
- A button, answer or switch that waits for a second click shows it itself: orange or red, a pointer, and a bar that runs out in the 4 seconds you have. It stays under your mouse. What the click does stands below it, no longer above it.
- The web page is one design with Herdr, after [T3 Code](https://github.com/pingdotgg/t3code): one list with everything, what you open beside it, one Settings window, one page for the connections, light and dark. On a phone the list is the first page. New on it: repeated bugs, mutes, your opinion on a page, joined alerts, the handover, and the agents of an alert.
- A function whose program is missing (crew, VPN, AWS login, Tailscale, TailRemote, Slack) is left out of the web page and its settings.

- The page in Herdr is part of this module and needs no crew. A job of its own, `me.oncall-agent.minute`, does the housekeeping that crew's recorder did.
- The page in Herdr leaves out the connections that this Mac does not have.
- Every number in the settings can be typed: whole minutes and seconds, and money with a point or a comma. An end of an investigation goes up to 1,440 minutes, 99 investigations run at the same time, and one may cost 0.1 to 1,000 dollars. The limits that protect your pages stay.
- A mute lasts as long as you type: 1 to 168 hours, for a repeated bug and for one alert. 24 hours, or what the investigator proposed, stands there first. A P1 is still never muted as a repeated bug.
- *On until* and *Off until* take `90m`, `3h`, `2d`, `18:00` or `2027-01-06 09:00`, and show the time before you click. The web page has a date and a time. The end stays within 7 days.
- `./install.sh` no longer runs the tests, because they need tools such as Chrome. `make install`, `make on-demand` and `make deploy` still do.
- Two settings changed right after each other are both saved, and a setting that was changed elsewhere no longer blocks the window.

### Added
- Opsgenie accounts in the US region (`opsgenie_region`). The default stays the EU.
- `oncall act`, `oncall form` and a feed (`data/feed.json`, `/api/feed`): what another program needs to show the agent and its buttons. See `docs/feed.md` at the top of the repository.
- The code lives in the Herdr Orchestra repository, in `modules/on-call`. `./install.sh` installs and updates it.
- Effort of an investigation for each priority (`effort`), next to its model. The default passes nothing, so the model takes its own level as before. The models are chosen by name and version, or as always the newest.
- PagerDuty, next to Opsgenie or alone (`pagerduty_on`, off by default). An alert that both tools have is one line, one investigation and one page. Your answer, a close and a mute go to both. Each tool has its own duty, health line and switch, and a dead one does not stop the other. See [PagerDuty](docs/configuration.md#pagerduty).
- Slack messages have real lists instead of typed bullets.
- On and off (`oncall power`, `make on-demand`): the two launchd jobs are loaded only while on-call is on, and are no login items. "On" lasts until the shift ends, also through a restart of the Mac. Off removes the jobs only after Opsgenie has confirmed that everything is handed back.
- `oncall power on --until` and `off --until`: on now for some hours, also without a shift, and off until a time.
- Investigations in a Herdr tab that you can open and type in (`investigator`: `headless`, `p3` or `herdr`; off by default). The background investigator takes over when a tab fails.
- `oncall desk get|post <path>`: every control of the web page also works while on-call is off, or says why it cannot. Herdr uses it. `docs/herdr-driven/CONTROLS.md` has the full list.
- A VPN that you connect by hand while on-call is off gets the network guard for 10 minutes.
- `web_settings`: where Herdr turns on-call on and off, the settings are in Herdr and not on the web page. `true` shows them in both. In Docker nothing changes.
- At a logout or shutdown of the Mac the service hands its alerts back first.
- A network guard. While a VPN that the agent connected is up, it checks every 5 seconds that Opsgenie can be reached. After two misses it disconnects that VPN, so pages can go out again. The VPN then stays off for investigations for 30 minutes.

- One page for one outage: a P1 or P2 that could not be settled joins a page of the same customer from the last 10 minutes. It pages by itself when that page is not confirmed by the phone in 1 minute, not answered in 3, when the first alert ends, or after 30 minutes. A *real* always pages.
- Before an *unsure* pages, the alert is read once more. Closed in Opsgenie means no page.
- At the third time of the same known bug you are asked once: a worker fixes it, mute it for 24 hours, or leave it. A P1 is never muted.
- At the end of a shift: a handover text to copy, and Loose ends in Herdr for open alerts and unanswered drafts.
- Closing an alert as proposed counts as the feedback *right*.
- Every one of these has its own setting under *Pages, repeats and handover*.

### Changed
- An agent that you start on the web page is a task of crew in Herdr, not a background session that Herdr does not see. The page shows its id, state and Claude link, and says when it is queued or cannot start. Sessions from before stay listed until they end.
- `/api/state` names the alerts with a question to the investigator under way (`follows`), so that Herdr can list them.
- One investigation may cost 3 US dollars (`budget_usd`), not 8. At the limit without a verdict it is not started again: it ends as *unsure* and pages.

### Fixed
- A verdict from an investigation that was replaced is refused.
- The watchdog also hands back an alert whose first hand-back failed after the notification rules were restored already.

## 1.10.0 (2026-12-29)

### Added
- `/api/state` tells when your shift ends or the next one begins (`shift`), and when nobody watched the alerts in the last day because the computer slept or the service was down (`gap`).
- `/api/events/<alert>` gives the log of an investigation as plain JSON. A panel outside the browser can read it.

## 1.9.0 (2026-12-29)

### Added
- The agent renews the AWS SSO login by itself, in a hidden Chrome that you sign in to once (`sso_session`). *AWS login* in the dashboard shows it, and `oncall sso-status` and `oncall sso-login` do the same in a terminal.

## 1.8.1 (2026-12-28)

### Added
- Phone access can be opened without a password for the home network behind your own Tailscale subnet router.

## 1.8.0 (2026-12-28)

### Added
- The agent checks that your phone confirmed a page, sends it again until it did, and warns on the dashboard.

## 1.7.0 (2026-12-28)

### Added
- *Settings* in the dashboard, for every setting and every customer. Changes are used at once.
- *On call*: follow the schedule, on until a time (also when not primary), or off. It replaces *Start* and *Stop*.

## 1.6.0 (2026-12-28)

### Changed
- Phone access has its own button, and stays on until you turn it off: after the shift, and after a restart. `--keep` is gone.

## 1.5.0 (2026-12-28)

### Added
- *VPN* in the dashboard: connect or disconnect a profile by hand, and hold your choice. Automatic switching stays.

### Fixed
- A switch no longer waits 15 seconds after the other VPN is already down.

## 1.4.0 (2026-12-28)

### Changed
- VPN login runs in a hidden Chrome with the login from the Keychain (`oncall vpn-store <customer>`). It needs no Bitwarden, no Accessibility permission, and works while the screen is locked or you use the Mac.

## 1.3.1 (2026-12-28)

### Fixed
- VPN login: it picks the Bitwarden login by name (`vpn_login_items`), so another account is never filled in. It names a second Chrome that is in the way.
- VPN login: a clashing VPN is disconnected before the browser login (`vpn_clashes`), because the client reports the clash only after it.

## 1.3.0 (2026-12-27)

### Added
- A phone that you approve on the laptop opens the dashboard without a password. Tailscale confirms the device.

## 1.2.0 (2026-12-27)

### Added
- Continue a finished investigation with a question. It only reads and never pages.
- *Remote*: start a local Claude session and steer it from the Claude app, start or stop TailRemote, and keep phone access open after the shift.

## 1.1.0 (2026-12-27)

### Added
- One click carries out a decision: close or mute an alert in Opsgenie, create a Jira ticket, or send a message to the customer's Slack channel. The agent still does none of these by itself.
- `slack` per customer and `jira_type` in the settings.

### Fixed
- A click in the first 0.4 seconds after the page opened was ignored.

## 1.0.0 (2026-12-27)

First version as an application repository.

### Added
- The code is a package: `python3 -m oncall_agent`, with `watchdog`, `health`, `set-user`, `demo` and `version`.
- It runs on Linux. What needs a Mac is switched off, and one log line says what.
- Container images for the agent and the demo, for amd64 and arm64, and a `compose.yaml`.
- Secrets from files where there is no Keychain. A file that every user can read is refused.
- `ONCALL_HOME`, `ONCALL_BIND`, `ONCALL_SECRETS_DIR` and `ONCALL_LEAVE_ON_STOP`.
- A lock: a second service on the same data folder does not start. A log line warns when your notification rules look as if another agent had changed them.
- `make install`, `make rollback`, launchd templates, CI and documentation.

- A new dashboard. A page stays "yours" until the alert closes or you say it is over. Commands that change something are marked. An answer can be undone for 6 seconds.

### Changed
- Programs are looked up in a fixed list of folders instead of one fixed path.
- The alert history for investigators uses the `team` of the settings.
- `make deploy` copies only the package and keeps the version before it.

### Fixed
- A failed page is shown, and the hand-back to Opsgenie is repeated until it works.
- An alert that joined another one is no longer left silent when that investigation ends early.
- An acknowledgement that Opsgenie does not confirm is an error, not a success.
- A customer with AWS access no longer breaks an investigation when `~/.aws/config` is missing.
- A locked Keychain is reported as a problem instead of a loop error.

### Removed
- The setting `team_id`. Nothing used it.
