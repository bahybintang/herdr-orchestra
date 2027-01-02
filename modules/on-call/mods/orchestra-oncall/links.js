// Connections, on the On-call page: what the user switches by hand now, VPN, AWS login, phone, screen, restart. What is
// set once stands in the Settings window.
// All of it works while on-call is off too. What cannot work stays visible and says why.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { exec, notify, shared } from "herdr";
import { Oncall, mood } from "./oncall.js";
import { EDGE, WIDEST, fuse, icon, leads, note, rows, setting, tabs, text, toggle, under } from "./ui.js";
import { ago, clock, day, midnight } from "./common.js";

const SWITCHES = [
  ["vpn", "VPN"],
  ["aws", "AWS login"],
  ["phone", "Phone access"],
  ["mac", "Screen"],
  ["run", "Restart and web page"],
]; // vpn and aws also have a group of settings, shown below the switch
const VPN = {
  Connected: "Connected",
  Disconnected: "Not connected",
  WaitingForIdentity: "Logging in",
  Connecting: "Connecting",
  Disconnecting: "Disconnecting",
};
const AGENT = {
  asks: ["It asks you something", "blocked"],
  works: ["Working", "working"],
  waits: ["Waiting for you", "idle"],
  unknown: ["State unknown", "dim"],
};
const at = (ts) => (midnight(ts) === midnight(Date.now() / 1000) ? clock(ts) : `${day(ts)}, ${clock(ts)}`);

export class Links extends Oncall {
  startLinks() {
    this.ocTab = "alerts";
    this.linkAt = "vpn";
    this.remote = null;
    this.access = null;
  }

  openLink(id) {
    this.ocTab = "set";
    const all = this.links().map(([k]) => k);
    this.linkAt = [id, this.linkAt].find((k) => all.includes(k)) ?? all[0];
    this.armed = null;
    this.access = null;
    this.loadRemote();
  }
  // What this Mac has (the agent's own list). The last answer stays while on-call is off; before the first one
  // everything shows.
  has(id) {
    return (this.oc?.s?.parts ?? shared("oncall.parts") ?? {})[id] !== false;
  }
  links() {
    return SWITCHES.filter(([id]) => id === "run" || this.has(id === "mac" ? "screen" : id));
  }
  loadRemote() {
    if (["phone", "mac"].includes(this.linkAt))
      this.wanted.push(async (cx) => {
        this.remote = await this.askOncall("/api/remote", cx);
      });
  }
  refreshLinks() {
    if (this.ocTab === "set") this.loadRemote();
  }

  // For the block on top of On-call: each leads to its part of Connections, where its switches are. What is wrong
  // stands in full below the name.
  accessRows(t, m, row) {
    const s = this.oc?.s,
      x = this.sso,
      v = this.vpn,
      none = m.old || !s,
      sick = (k) => !none && !m.off && s?.health?.[k],
      up = v?.profiles?.filter((p) => p.status === "Connected").map((p) => p.name) ?? [],
      phone = s?.phone_access;
    const item = (id, name, state, bad, why) =>
      row(
        `${id}-more`,
        name,
        none ? null : why,
        leads(t, none ? "Not known now" : state, bad && !none ? "working" : "muted"),
        { act: () => this.openLink(id), tone: "working" },
      );
    const out = x?.available && !x.window && !x.busy && (x.signed_out || !x.until);
    return [
      item(
        "aws",
        "AWS login",
        !x
          ? "Loading"
          : !x.available
            ? "Not set up"
            : x.window
              ? "Finish the sign-in"
              : x.busy
                ? "Signing in"
                : x.signed_out
                  ? "Signed out"
                  : x.until
                    ? `Until ${clock(x.until)}`
                    : "Not signed in",
        x?.available && (x.window || x.busy || out),
        out && "Investigations cannot read AWS until you sign in.",
      ),
      item(
        "vpn",
        "VPN",
        !v
          ? "Loading"
          : v.error
            ? "Not known"
            : !v.available
              ? "Not installed"
              : `${this.vpnJob ? "Switching" : up.join(", ") || "None connected"}${s?.hold_vpn ? ", on hold" : ""}`,
        v?.error || sick("VPN"),
        sick("VPN"),
      ),
      item(
        "phone",
        "Phone access",
        !phone ? "Off" : m.off ? "On with on-call" : s.exposed || sick("Phone access") ? "On" : "Not reachable",
        phone && !m.off && !s.exposed,
        sick("Phone access"),
      ),
    ].filter((_r, n) => this.has(["aws", "vpn", "phone"][n]));
  }

  // A state and what can be done about it: the row of a setting. `color` says whether it is wrong.
  row(t, id, color, name, sub, ...acts) {
    const kids = acts.filter(Boolean);
    return setting(t, id, name, sub, kids.length ? h_flex().gap(8).items_center().children(kids) : null, {
      tone: ["working", "blocked"].includes(color) ? color : "muted",
    });
  }
  para(t, s, color = "muted") {
    return text(t, s, "small", color).w_full().px(16);
  }

  vpnView(t) {
    const v = this.vpn,
      hold = Boolean(this.oc?.s?.hold_vpn),
      names = (l) => l.join(" and ");
    if (!v) return this.para(t, "Reading the VPN client…");
    if (v.error && this.vpnRows)
      return v_flex()
        .w_full()
        .children(
          this.vpnRows.map((p) =>
            this.row(
              t,
              `v-${p.name}`,
              "dim",
              p.name,
              `Not known now. Last seen: ${(VPN[p.status] ?? p.status).toLowerCase()}`,
              toggle(t, `vp-${p.name}`, p.status === "Connected", () => {}, { off: true, name: p.name }),
            ),
          ),
        );
    if (v.error || !v.available)
      return this.para(
        t,
        v.error ?? "The AWS VPN Client is not installed on this Mac, so no VPN can be switched.",
        v.error ? "blocked" : "muted",
      );
    const job = this.vpnJob?.name ?? v.busy;
    this.vpnRows = v.profiles;
    return v_flex()
      .w_full()
      .flex_none()
      .gap(8)
      .child(this.para(t, "Connect or disconnect one yourself."))
      .when(Boolean(v.note), (el) => el.child(this.para(t, v.note, "working")))
      .child(
        rows(
          t,
          v.profiles.map((p) => {
            const up = p.status === "Connected",
              drops = p.drops.length ? `#${p.drops.join(" and #")}` : "",
              does = [p.takes.length && `it disconnects ${names(p.takes)}`, drops && `${drops} loses its VPN`]
                .filter(Boolean)
                .join(", and "),
              sure = this.asks(`vp-${p.name}`);
            return this.row(
              t,
              `v-${p.name}`,
              up ? "ansi2" : p.name === job ? "working" : "dim",
              p.name,
              `${p.name === job ? (up ? "Disconnecting" : "Connecting, a login can take a minute") : (VPN[p.status] ?? p.status)}${does ? `. ${sure ? "Now" : `If you ${up ? "disconnect" : "connect"} it`}: ${does}` : ""}`,
              this.flip(
                t,
                `vp-${p.name}`,
                up,
                p.name,
                `Click again to ${up ? "disconnect" : "connect"} it${does ? `: ${does}` : ""}`,
                (v) => this.switchVpn(p, v === "on"),
                { both: true, off: Boolean(job) },
              ),
            );
          }),
        ).when(!v.profiles.length, (el) =>
          el.child(this.para(t, "No customer has a VPN profile in its settings yet.")),
        ),
      )
      .child(
        rows(t, [
          setting(
            t,
            "v-hold",
            "Let the agent switch VPNs",
            hold
              ? "Off. Investigations go on without a VPN that is not connected."
              : "It connects the one it needs and puts yours back afterwards.",
            toggle(t, "v-hold-b", !hold, () => this.tell(hold ? "release" : "hold", "-", "", "VPN"), {
              off: this.busy || this.frozen,
              name: "Let the agent switch VPNs",
            }),
          ),
        ]),
      )
      .child(
        this.para(
          t,
          "A VPN that you connect here is watched for 10 minutes, also while on-call is off. If it takes the network of this Mac away, it is disconnected.",
        ),
      );
  }
  switchVpn(p, on) {
    this.tell(
      "vpn",
      "-",
      `${on ? "up" : "down"}${p.drops.length ? "-force" : ""}`,
      `${on ? "Connect" : "Disconnect"} ${p.name}`,
      p.name,
      {
        ok: (r, cx) => {
          const job = { name: p.name, id: r.id },
            end = Date.now() + 290000;
          this.vpnJob = job;
          cx.spawn(async (cx) => {
            let got;
            while (!got && Date.now() < end) {
              await cx.sleep(2000);
              const v = await this.askOncall("/api/vpn", cx);
              if (v.profiles) this.vpn = v;
              if (v.result?.id === job.id) got = v.result;
              cx.notify();
            }
            this.vpnJob = null;
            const well = got?.status === (on ? "connected" : "disconnected");
            notify({
              title: well ? `${p.name} is ${got.status}` : `${p.name} is not ${on ? "connected" : "disconnected"}`,
              ...(well
                ? {}
                : {
                    body: got?.detail || got?.status || "The VPN client gave no answer in 5 minutes.",
                    level: "error",
                  }),
            });
            cx.notify();
          });
          return null;
        },
      },
    );
  }

  awsView(t) {
    const x = this.sso;
    if (!x) return this.para(t, "Reading the login…");
    if (!x.available) return this.para(t, `No login now: ${x.why ?? "Loading"}.`, "working");
    const [head, text] = x.busy
      ? ["Logging in", "This usually takes about 10 seconds."]
      : x.window
        ? [
            "The sign-in window is open",
            "Sign in there, then press “I am signed in”. It closes that Chrome and tries the login.",
          ]
        : x.problem
          ? [
              x.until ? `Signed in until ${at(x.until)}, but not renewed` : "Not signed in",
              `${x.problem.replace("Do that under AWS login, on the laptop", "Press Sign in below")}.${x.signed_out ? " It is not tried again until you sign in." : x.auto ? " It is tried again by itself." : ""}`,
            ]
          : x.until
            ? [
                `Signed in to ${x.session}`,
                `Until ${at(x.until)}.${x.renewed ? ` Last renewed ${at(x.renewed)}.` : ""}`,
              ]
            : ["Not signed in", x.auto ? "The agent logs in shortly." : "Investigators cannot read AWS."];
    const go = (id, what, label, sure, strong) =>
      x.busy
        ? this.dead(t, label)
        : this.twice(t, id, label, sure, () => this.tell("sso", "-", what, "AWS login"), strong);
    return v_flex()
      .w_full()
      .flex_none()
      .gap(8)
      .child(this.para(t, "Investigators read AWS with this login. It is renewed in a hidden Chrome."))
      .child(
        rows(t, [
          this.row(
            t,
            "x-now",
            x.until ? "ansi2" : "working",
            head,
            text,
            x.window
              ? go("x-done", "done", "I am signed in", "Click again when you are signed in", true)
              : x.signed_out
                ? this.dead(t, "Renew now")
                : go("x-login", "login", "Renew now", "Click again to renew it"),
          ),
          this.row(
            t,
            "x-in",
            null,
            "Sign in to that Chrome",
            "Needed once, and again when the sign-in page asks for you. Do not let it save your password.",
            go(
              "x-window",
              "window",
              x.window ? "Open it again" : "Sign in",
              "Click again to sign in with Chrome",
              Boolean(x.signed_out) && !x.window,
            ),
          ),
        ]),
      );
  }

  // A switch that lets others in asks once more; turning it off never does.
  flip(t, id, on, name, sure, act, { both, off } = {}) {
    return under(
      id,
      toggle(
        t,
        id,
        on,
        (v, cx) => {
          if (v || both) this.arm(id, cx, () => act(v ? "on" : "off"));
          else act("off");
        },
        { off: off || this.busy || this.frozen, name, asks: this.asks(id) },
      ),
      this.asks(id) && note(t, sure, false, fuse(t, id, this.asks(id))),
      null,
    );
  }
  phoneView(t) {
    const s = this.oc?.s,
      on = Boolean(s?.phone_access),
      off = Boolean(this.oc?.off),
      a = this.access,
      r = this.remote;
    const copy = (id, label, text) =>
      this.button(t, id, label, () => {
        exec("sh", ["-c", 'printf %s "$1" | pbcopy', "_", text]);
        notify({ title: "Copied" });
      });
    const flip = (v, label) => () =>
      this.tell("phone", "-", v, label, "", {
        ok: (d) => {
          this.access = d.password ? d : null;
          return `Phone access is ${v}`;
        },
      });
    return v_flex()
      .w_full()
      .flex_none()
      .gap(8)
      .child(
        this.para(
          t,
          "Open the agent's web page on your phone, over Tailscale. It stays on until you turn it off, also after a restart.",
        ),
      )
      .child(
        rows(t, [
          this.row(
            t,
            "ph",
            on ? (s.exposed ? "ansi2" : "working") : "dim",
            on ? (off ? "On, but closed while on-call is off" : s.exposed ? "On" : "On, but not reachable now") : "Off",
            on
              ? off
                ? "The web page runs only while on-call is on. It opens by itself then."
                : s.exposed
                  ? `http://${s.exposed}:${this.apiPort()}`
                  : "Turn on Tailscale on this Mac. It opens again by itself."
              : "Nobody can open it from another device.",
            this.flip(
              t,
              "ph-flip",
              on,
              "Phone access",
              "Click again to open it. Your devices on Tailscale can then reach the web page",
              (v) => flip(v, "Phone access")(),
            ),
          ),
          this.row(
            t,
            "ph-pw",
            null,
            "Password for devices that are not listed below",
            off
              ? "You can make one while on-call is on."
              : on
                ? "It is shown once. A new one replaces the old one."
                : "Turn on phone access first.",
            on && !off
              ? this.twice(
                  t,
                  "ph-new",
                  "New password",
                  "Click again to replace the old one",
                  flip("on", "New password"),
                )
              : this.dead(t, "New password"),
          ),
        ]),
      )
      .when(Boolean(a), (el) =>
        el.child(
          rows(t, [
            this.row(t, "ph-u", null, "Address", a.url, copy("ph-cu", "Copy", a.url)),
            this.row(
              t,
              "ph-p",
              null,
              "Password, shown only once",
              a.password,
              copy("ph-cp", "Copy", a.password),
              this.button(t, "ph-ok", "Done", () => {
                this.access = null;
              }),
            ),
          ]),
        ),
      )
      .child(
        this.section(
          t,
          "Your phones and home network",
          !r
            ? this.para(t, "Asking Tailscale…")
            : r.error
              ? this.para(t, r.error, "blocked")
              : !r.phones?.length
                ? this.para(t, "Tailscale lists no phone of yours.")
                : rows(
                    t,
                    r.phones.map((p) =>
                      this.row(
                        t,
                        `p-${p.id}`,
                        p.on ? "ansi2" : "dim",
                        p.name,
                        p.on
                          ? `Opens it without a password${on ? "" : " when phone access is on"}`
                          : "Needs the password",
                        this.flip(
                          t,
                          `pb-${p.id}`,
                          p.on,
                          `${p.name} without a password`,
                          `Click again to let ${p.name} in without a password`,
                          (v) =>
                            this.tell("phone", p.id, v, p.name, "", {
                              ok: () => {
                                this.loadRemote();
                                return `${p.name}: ${v === "off" ? "needs the password again" : "needs no password now"}`;
                              },
                            }),
                        ),
                      ),
                    ),
                  ),
        ),
      )
      .child(this.para(t, "While it is open, the Mac stays awake. Keep the lid open and the power connected."));
  }

  macView(t) {
    const r = this.remote;
    if (!r || r.error) return this.para(t, r?.error ?? "Reading…", r ? "blocked" : "dim");
    const old = (r.agents ?? []).filter((a) => !a.task && a.state !== "ended"),
      x = r.screen,
      flip = (v) => () =>
        this.tell("screen", "-", v, "Screen", "", {
          said: () => {
            this.loadRemote();
            return `The screen is ${v === "on" ? "shared" : "not shared any more"}`;
          },
        });
    return v_flex()
      .w_full()
      .flex_none()
      .gap(14)
      .child(
        this.section(
          t,
          "This Mac's screen, with TailRemote",
          rows(t, [
            this.row(
              t,
              "scr",
              x.on ? "ansi2" : "dim",
              !x.installed
                ? "TailRemote is not installed"
                : x.on === null
                  ? "TailRemote does not answer"
                  : x.on
                    ? "On"
                    : "Off",
              !x.installed
                ? "Install it on this Mac to see its screen on another device."
                : x.on === null
                  ? "Open it once on this Mac, then try again."
                  : x.on
                    ? (x.url ?? "")
                    : "Shows this screen in a browser, only to your own Tailscale devices.",
              x.on && x.url && this.button(t, "scr-open", "Open", () => exec("open", [x.url])),
              !x.installed
                ? this.dead(t, "Turn on")
                : this.flip(
                    t,
                    "scr-flip",
                    x.on,
                    "Share this Mac's screen",
                    "Click again to share it. Your devices on Tailscale can then see this screen",
                    (v) => flip(v)(),
                  ),
            ),
          ]),
        ),
      )
      .when(old.length > 0, (el) =>
        el.child(
          this.section(
            t,
            "Claude sessions outside Herdr",
            rows(
              t,
              old.map((a) => {
                const [st, c] = AGENT[a.state] ?? AGENT.unknown;
                return this.row(
                  t,
                  `ag-${a.id}`,
                  c,
                  a.name,
                  `${st}, started ${ago(a.ts)} ago${a.last ? `. ${a.last}` : ""}`,
                  a.link && this.button(t, `al-${a.id}`, "Open in Claude", () => exec("open", [a.link])),
                  this.twice(t, `as-${a.id}`, "Stop", "Click again to stop it", () =>
                    this.tell("agent-stop", a.id, "", "Stop the agent", "", {
                      said: () => {
                        this.loadRemote();
                        return "The agent is stopped";
                      },
                    }),
                  ),
                );
              }),
            ),
            this.para(
              t,
              "The web page started these before its agents became tasks. They leave this list when they end. What you start there now is in the task tree.",
            ),
          ),
        ),
      );
  }

  runView(t) {
    const off = Boolean(this.oc?.off),
      dead = !this.oc?.s || Boolean(this.oc?.error),
      n = this.oc?.s?.active.filter((a) => ["queued", "investigating"].includes(a.state)).length ?? 0;
    return rows(t, [
      this.row(
        t,
        "re",
        null,
        "Restart the agent",
        off
          ? "On-call is off, so there is nothing to restart. New settings are used when you turn it on."
          : dead
            ? "The agent does not answer, so it cannot restart itself. Turn on-call off and on again."
            : "Takes a few seconds. Open investigations start again.",
        off || dead
          ? this.dead(t, "Restart")
          : this.twice(
              t,
              "re-b",
              "Restart",
              n ? `Click again: ${n} investigation${n === 1 ? " starts" : "s start"} again` : "Click again to restart",
              () => this.tell("restart", "-", "", "Restart"),
            ),
      ),
      this.row(
        t,
        "web",
        null,
        "Web page",
        off
          ? "It runs only while on-call is on. Everything on it is here too."
          : dead
            ? "The agent does not answer now."
            : "For your phone, or in the browser of this Mac.",
        off || dead ? this.dead(t, "Open") : this.button(t, "web-b", "Open", () => this.openWeb()),
      ),
    ]);
  }

  // Why no switch works now, for every part: one action at a time, and none without an answer.
  stuck() {
    if (this.busy && !this.quick)
      return [
        `${this.doing ? `${this.doing.replace(/^Turning/, "Turning on-call").replace(/^Switching/, "Switching on-call")}. This can take up to 4 minutes.` : `${this.busy}…`} The switches work again after that.`,
        "working",
      ];
    if (this.oc?.pw?.managed && this.oc.pw.power.stopping)
      return ["On-call is turning off. The switches work again when everything is handed back.", "working"];
    if (this.oc && !this.oc.off && (this.oc.error || mood(this.oc).old))
      return [
        "The agent does not answer, so nothing can be switched or saved. Turn on-call off and on again.",
        "blocked",
      ];
    return null;
  }
  frame(draw) {
    const stuck = this.stuck();
    this.frozen = Boolean(stuck);
    try {
      return draw(stuck);
    } finally {
      this.frozen = false;
    }
  }

  // Connections: opens at the right of the On-call page, like an alert.
  linksPane(t) {
    return this.frame((stuck) => {
      const here = this.linkAt,
        view = {
          vpn: () => this.vpnView(t),
          aws: () => this.awsView(t),
          phone: () => this.phoneView(t),
          mac: () => this.macView(t),
          run: () => this.runView(t),
        }[here];
      return v_flex()
        .size_full()
        .child(this.panelHead(t, null, [icon(t, "cable", 16), text(t, "Connections").font_medium()]))
        .child(
          div()
            .w_full()
            .flex_none()
            .px(EDGE - 8)
            .pt(10)
            .child(tabs(t, "set", this.links(), here, (id) => this.openLink(id))),
        )
        .when(Boolean(stuck), (el) =>
          el.child(text(t, stuck?.[0], "body", stuck?.[1]).w_full().flex_none().px(EDGE).pt(12)),
        )
        .child(
          v_flex()
            .id(`set-body-${here}`)
            .flex_1()
            .min_h(0)
            .w_full()
            .overflow_y_scrollbar()
            .child(
              v_flex()
                .w_full()
                .max_w(WIDEST + 2 * EDGE)
                .px(EDGE)
                .py(16)
                .gap(16)
                .child(view())
                .when(["vpn", "aws"].includes(here), (el) =>
                  el.child(
                    h_flex().child(
                      this.button(
                        t,
                        "to-set",
                        here === "vpn" ? "VPN settings" : "AWS login settings",
                        () => this.openSettings(here),
                        { icon: "settings", small: true },
                      ),
                    ),
                  ),
                ),
            ),
        );
    });
  }
}
