# Operations

## Deploy on a Mac

```bash
oncall status      # it refuses while an alert is in work
./install.sh
oncall status
```

`./install.sh` runs `make deploy` without the tests (`make deploy` by itself runs them first). It keeps the installed version in `~/.oncall-agent/previous`, copies the new one to `~/.oncall-agent/app/oncall_agent` and restarts the service if it runs. An investigation that runs is started again. The agent stays on duty: the restart takes a few seconds and the watchdog waits 150.

Use `make install` instead when a launchd template changed, and the first time.

**Go back:** `make rollback` puts the version of before the last deploy back and restarts. It goes back one version only. To a version without PagerDuty: turn on-call off first (`oncall power off`), because that version cannot hand PagerDuty incidents back.

## Run it only while it is on

`make install` makes two login items that always run. `make on-demand` changes that: the jobs of the service and its watchdog lie in `~/.oncall-agent/launchd` and are loaded only while on-call is on. Nothing shows under Login Items, and no password is needed. Herdr has the switch on its On-call page. In a terminal:

| Command | What it does |
|---|---|
| `oncall power on` | On until your shift ends. If no shift runs, until the next one ends. |
| `oncall power on --stay` | On until you turn it off |
| `oncall power on --until 22:30` | On now, whoever is on call, so it also takes the alerts of other people's shifts. Within 7 days; a length or a date works too: `90m`, `3h`, `2d`, `2027-01-06 09:00`. Then it goes back to what was set before: off, or your schedule. |
| `oncall power off --until 08:00` | Off, and from then on your schedule decides again |
| `oncall power off` | Hands open alerts back, restores your notification rules, then removes both jobs. When a tool cannot be reached, the jobs stay and go on trying, and the answer names that tool. |
| `oncall power status` | The state as JSON |
| `oncall power tick` | One round of housekeeping. The job `me.oncall-agent.minute` runs it every minute. |
| `oncall desk get\|post <path>` | A control of the web page, also while on-call is off. A post reads its JSON from stdin. |

The tick turns it off after the shift, loads the jobs again after a restart of the Mac, cleans up after a crash, reminds you ten minutes before a shift and at its start, and renews the AWS login while it is off (`sso_when_off`).

**Logout, shutdown or restart of the Mac.** The service hands everything back first. When you log in again it goes on, if the shift still runs. After a crash or a power loss that is not possible: new alerts still ring, 3 minutes later than usual, but an alert that was acknowledged stays silent until you log in.

**The web page and the phone** work only while it is on. *Off* on that page only pauses the agent, so that you can turn it on again from the phone. A choice made there is newer and wins over the one made in Herdr.

**Go back to login items:** `oncall power off`, then `make install`.

## Pages, repeats and handover

Each part has its own setting in [configuration](configuration.md) and can be turned off alone.

- **One page for one outage** (`group_pages`): an alert that is not *real* joins the page of the same customer from the last 10 minutes. It still pages by itself when that page did not reach the phone within 1 minute, was not answered within 3 minutes, when the first alert ends, or after 30 minutes. A P1 never joins a lower priority, and a *real* always pages. Herdr shows each joined alert with the time by which it pages. Taking the first alert does not take the others.
- **A second look** (`look_again`): before an *unsure* pages, the agent reads the alert once more. Only an alert that is already closed does not page. No answer means a page.
- **Cost limit** (`budget_usd`): an investigation that reaches it ends as *unsure* and pages, a P3 too. The limit is for each run, not for the sum of the runs.
- **The same known bug, three times in 7 days** (`ask_repeats`): Herdr asks once: fix it, mute it for 24 hours or as long as you type (1 to 168 hours), or leave it. Only a click mutes. A muted alert is acknowledged, not investigated, and does not page. A P1 or a higher priority than before still comes through, also when an alert that is already muted is raised in Opsgenie.
- **End of the shift** (`loose_ends`): alerts that are still open and drafts without an answer become loose ends in Herdr, with the number, the customer and a link. They leave the list when they are settled. The handover text waits on the On-call page, and the agent does not post it.

## From the old flat layout

Before version 1.0.0 the files lay directly in `~/.oncall-agent/app`, and launchd ran `app/service.py`. Settings and Keychain items do not change. The database gets a few new columns at the first start, and the old version can still use it.

1. Check that nothing is being investigated: `oncall status`.
2. Run `oncall stop` and wait for `Stopped`. Your notification rules are now your own again, whatever happens next.
3. From this folder in a checkout that is **not** `~/.oncall-agent/app`, run `make install`. It saves the two old launchd files as `~/.oncall-agent/me.oncall-agent.plist.before` and `~/.oncall-agent/me.oncall-agent.watchdog.plist.before`.
4. Look at `~/.oncall-agent/data/service.log` and `watchdog.log`. Then run `oncall start` and `oncall status`.
5. Keep the old files in `app/` until you are content. They are not used any more.

Do not update `~/.oncall-agent/app` with git before step 3 is done. That removes `app/service.py`, which the old launchd jobs still run.

To go back to the old layout:

```bash
oncall stop
for l in me.oncall-agent me.oncall-agent.watchdog; do
  cp ~/.oncall-agent/$l.plist.before ~/Library/LaunchAgents/$l.plist
  launchctl bootout gui/$(id -u)/$l
  sleep 2
  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/$l.plist
done
install -m 755 ~/.oncall-agent/app/oncall ~/.local/bin/oncall
oncall start
```

## Deploy in Docker

```bash
docker compose --profile agent up -d --build
```

The old container gets the stop signal first. It hands open alerts back, restores your notification rules and ends. This can take up to three minutes. The new one goes on duty again by itself, and does not take back the alerts that were handed over.

To go back, check out the earlier version and run the same command.

`docker compose --profile agent down` stops both containers in the right order: the agent, then the watchdog. Do not add `-v`: that deletes the history and the claude login. Do not use `docker kill` on both. Nobody would then restore your notification rules.

**Raising versions.** Base images are pinned by digest: `docker buildx imagetools inspect <image>` shows the current one. The versions and checksums of `aws`, `kubectl` and `claude` are in `deploy/docker/Dockerfile`. `kubectl` and `claude` publish their checksums. For `aws`, check the signature of the zip file, then compute its SHA-256. CI pins its actions by commit.

## When the AWS login needs you

- **The sign-in page asks for you.** Open *AWS login* in the dashboard on the laptop, press *Sign in*, sign in, then press *I am signed in*. Closing only the window is not enough, because Chrome goes on and keeps the folder. After 15 minutes the agent closes that Chrome itself and tries the login.
- **A page on an AWS address waits for a click.** Run `aws sso login --sso-session <name>` once in a terminal and answer it there.
- **Your own login in a terminal always works.** The agent sees the new end time and the problem goes away.

## Backup

Everything worth keeping is in `~/.oncall-agent`: the settings, `customers/` and `data/`. Copy the database with SQLite, not with `cp`, because it may be in use:

```bash
sqlite3 ~/.oncall-agent/data/oncall.db ".backup '$HOME/oncall-backup.db'"
```

The backup holds alert texts and findings of customers. Protect it as you protect the original. The database has no secrets in it by design, but a text that nobody recognised as a secret could be there.

In Docker:

```bash
docker compose --profile agent exec -T agent python3 -c \
  "import sqlite3; sqlite3.connect('/var/lib/oncall-agent/data/oncall.db').backup(sqlite3.connect('/tmp/b.db'))"
docker compose --profile agent exec -T agent cat /tmp/b.db > oncall-backup.db
```

## The watchdog

It acts only when the agent is on duty and its last heartbeat is older than 150 seconds. Then it hands unfinished alerts back to their tools, restores your notification rules and tells you with a Mac notification.

- Its log is `~/.oncall-agent/data/watchdog.log`. On a Mac an empty log is normal.
- In Docker, `docker compose --profile agent ps` shows both containers as healthy. The watchdog's check fails when its loop has been silent for 150 seconds.
- It does not run while the laptop sleeps or the Docker host is off. Nobody else watches then. The agent keeps a Mac awake while it is on duty, but a closed lid or an empty battery wins.

## When the agent is down

Do this first: **take over the alerts.** Open the Opsgenie app, and the PagerDuty app when you use it, and look at the open alerts of your team. The agent acknowledged some of them, so they do not notify anyone. In PagerDuty that ends by itself, at the latest 30 minutes after the acknowledgement.

1. Un-acknowledge, or work, each open alert that carries the agent's acknowledgement and that you cannot see as finished.
2. Let the watchdog clean up now instead of waiting:

   ```bash
   cd ~/.oncall-agent/app && python3 -m oncall_agent watchdog
   ```

   It does nothing while the last heartbeat is younger than 150 seconds.
3. Check your notification rules in Opsgenie. If `~/.oncall-agent/data/notification-rules-backup.json` still exists, they are not restored. That file shows how they were. Set them by hand if step 2 does not do it.
4. Read the end of `~/.oncall-agent/data/service.log`.
5. Restart: `launchctl kickstart -k gui/$(id -u)/me.oncall-agent`. In Docker: `docker compose --profile agent restart agent`.
6. If it stays down, run `make rollback`, or work your shift without it.

## Remove it from a Mac

```bash
oncall stop                                    # wait for "Stopped"
launchctl bootout gui/$(id -u)/me.oncall-agent
launchctl bootout gui/$(id -u)/me.oncall-agent.watchdog
```

Then delete the two `me.oncall-agent*.plist` files in `~/Library/LaunchAgents`. Settings and history stay in `~/.oncall-agent` until you delete that folder. The keys stay in the Keychain.
