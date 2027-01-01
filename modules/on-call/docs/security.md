# Security

## What is protected

- **Customer systems**: nothing in here may change them.
- **Your alerts**: an alert must not get lost because the agent acknowledged it.
- **Secrets and customer data**: they stay on this computer, apart from what the investigator sends to the model and what you or the settings let out.

The main threat is text. Alerts, logs and mails are written by others and may try to steer an investigator. The limits below do not depend on the model behaving well.

## The investigator

- It is a `claude` process without shell, file or web tools (`--tools ""`). It has only the tools of `tools_server.py`, and no settings or other servers of yours are loaded.
- `aws` and `kubectl` run as a list of arguments, never through a shell. `policy.py` allows named services and read verbs. It refuses calls that return credentials, user data or secrets, and options that change the endpoint, the identity or the files that are read.
- The customer is fixed when the process starts. Another customer's AWS profile, kubeconfig or VPN is refused.
- Monitoring calls go to fixed read paths. Redirects are not followed.
- Its environment holds a few names such as `HOME` and `PATH`, and the locations of files. No secret is in it.
- **In a Herdr tab** (`investigator`) it has the same tools, policy and customer, and anything else is refused without a question. Three things differ:
  - You can type in the tab. **A line that starts with `!` runs in a shell as you**, outside every limit here. So the service types one fixed sentence only, and the investigator fetches the alert with a tool. Never paste alert text there.
  - Claude saves the session in `~/.claude/projects`. The service deletes it when it closes the tab. Do not resume one by hand: it would have your normal rights.
  - Remote Control stays off in these tabs.
- What it writes is a draft. The kinds that can be sent go to fixed places: a customer message only after your click, and only to the channel of that customer. A check on every message refuses mentions, internal remarks and the names of other customers.

The policy limits what is read, not what the model sees. The alert and the results of its checks go to the model provider. The credentials of your AWS profiles and kubeconfigs still decide what can be done at all, so give them read-only roles.

## The dashboard

- It listens on `127.0.0.1`. The page there has no login: whoever can use your computer can use it.
- **Host check**: a request with another host name is refused. This stops a website that points its own name at your computer.
- **`X-Oncall` header**: every change needs it. A foreign website cannot send it.
- **Content security policy**: scripts, styles and fonts only from the page itself. Nothing is loaded from the internet.
- Files are served from a fixed list. Nothing from the address reaches the file system.
- `oncall expose on` adds a listener on the Tailscale address. It needs a new random password each time, stops accepting passwords after 20 wrong ones. It stays open until you turn it off, also after the shift, and opens again by itself after a restart.
- **A new agent has the engineer's own Claude permissions.** So whoever has the dashboard session can give work to Claude on this laptop. It starts only on a click, only in a folder that Claude trusts, and never with permission checks switched off. It is a task of crew in a tab of Herdr (`remote.py`, `crew()`); there is no background session that nobody sees. The dashboard can see and close only the tasks it started. An alert is given to it as the path of its report, not as pasted text. Its name has the first words of the alert's title, without special characters and at most 41 of them, and the agent and the orchestrator are told that these are data.
- **Settings that widen access are for the laptop only:** customers, Slack, folders, Keychain names and the port. A phone can change the rest. No secret is shown or stored there.
- **An approved phone needs no password.** For each connection the agent asks Tailscale (`tailscale whois`) which device it is, and compares the fixed device ID and the user with the approval. Only phones and tablets of the laptop's own Tailscale user can be approved, and only on the laptop. Servers cannot, because they are open to other people too. The one exception is your own Tailscale subnet router: approving *Home network* lets **every device in that network** open the dashboard without a password, with everything it can do. Without a clear answer from Tailscale the password is needed. So an unlocked phone with Tailscale on opens the dashboard: if you lose it, remove it from Tailscale or press *Ask for the password*.

**`ONCALL_BIND`** exists for containers, where the server must listen on all addresses of the container. The other checks stay. Publish the port on `127.0.0.1` only, as `compose.yaml` does. The Host check is not a login: another container on the same network could send the right host name. Keep other containers off this network. On a Mac an address other than loopback is refused.

## Secrets

- They are read from the Keychain or from a file at the moment of use. They are never written, logged, or passed as an argument or in an environment.
- The agent refuses a secret file that every user can read or write.
- `redact()` removes known forms (keys, tokens, passwords in addresses and settings) from everything that is stored, shown or posted. It cannot know every form.
- Files the agent creates are private to you (umask 077).
- The VPN login types the user name, the password and the 6-digit code from the Keychain into a hidden Chrome, over a private pipe. It types only when the address of the page is on the list for that profile, and never sends a refused password twice. Each customer has its own login and its own browser folder in `data/vpn-browser`. **The set-up key of the code is stored beside the password**, so the second factor no longer protects against somebody who can read your Keychain.
- **The AWS login uses a browser folder that stays signed in**, `data/sso-browser`. It holds a live session of your identity provider, for example your Google work account. The agent types nothing there, stores no password, and reads only the end time of the AWS token. Whoever can use your Mac account can use that session. To end it, sign out of that browser in the account's own device list, then delete the folder. The sign-in window opens only from the laptop; a phone can start a login and switch the automatic one.
- **With the renewal on, AWS access no longer ends by itself.** The session works for every profile that uses it, day and night, not only for the read-only ones. A new agent has your own permissions, so whoever can open the dashboard from a phone or the approved home network can use that access through it. Turn the renewal off when you do not want that.

## The container

- It runs as a normal user, with a read-only root file system, no capabilities and no new privileges. Only the two volumes and `/tmp` can be written.
- Settings, AWS profiles and kubeconfigs are mounted read-only.
- `.dockerignore` lets only named folders into the build, so a local file cannot end up in an image.
- Base images are pinned by digest and the large tools by checksum. Debian packages come from the current package list and are not pinned.
- The `home` volume holds the claude login and AWS login tokens. Treat it as a secret.

## One agent per account

Two agents of one engineer work the same alerts, and the second one may save the changed notification rules as if they were yours. Two things help:

- A lock in the data folder. A second service on the same data does not start.
- A line in the log when your rules already wait exactly `delay_minutes` at the start of duty and there is no saved copy.

Neither can stop an agent on another computer with its own data. That stays your job.

## If a secret leaks

Revoke it at its source first: Opsgenie, PagerDuty, AWS, the model provider or Slack. Then store the new one, and restart the service.
