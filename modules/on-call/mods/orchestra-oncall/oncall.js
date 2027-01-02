// The agent's state, alerts and drafts, read from its own page on this Mac (GET only, nothing is stored here).
// Every write takes two clicks and runs `oncall act`, which refuses agents.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { exec, home, notify, readTextFile, run, setShared, shared, window } from "herdr";
import { Forms } from "./forms.js";
import {
  again,
  EDGE,
  WIDEST,
  leads,
  letters,
  loading,
  numberIn,
  rows,
  segmented,
  setting,
  tabs,
  tag,
  text as says,
  toggle,
} from "./ui.js";
import { alsoOpen, byYou, handoverCard, handoverRows, joined, joinedRows, moreCards, moreRows } from "./oncall-more.js";
import { ago, clock, cut, day, hue, lasted, midnight, oneLine, plainText, two as pair } from "./common.js";

export const ONCALL = `${home()}/.local/bin/oncall`;
const readView = async () => {
  try {
    return JSON.parse(await readTextFile(`${home()}/.oncall-agent/data/view.json`));
  } catch (_e) {
    return null;
  }
}; // from the agent's minute job
let API = "http://127.0.0.1:8787"; // config.json of the agent can name another port
const port = async () => {
  try {
    const p = Number(await readTextFile(`${home()}/.oncall-agent/data/port`));
    if (p) {
      API = `http://127.0.0.1:${p}`;
      return;
    }
  } catch (_e) {
    /* written at the first start */
  }
  try {
    const p = Number(JSON.parse(await readTextFile(`${home()}/.oncall-agent/config.json`)).port);
    if (p) API = `http://127.0.0.1:${p}`;
  } catch (_e) {
    /* the default */
  }
};
const LATE = 70000; // ms
const DEAD = 150; // seconds without a heartbeat: the watchdog's own limit
const VERDICT = {
  real: ["Real", "blocked"],
  unsure: ["Unsure", "working"],
  known: ["Known", "ansi2"],
  noise: ["Noise", "ansi2"],
  recovered: ["Recovered", "ansi2"],
  "taken over": ["Taken over", "muted"],
};
const STATE = {
  queued: "Waiting for a slot",
  investigating: "Investigating",
  releasing: "Handing back",
  released: "Handed back",
  taken: "Taken by a person",
  closed: "Closed",
  done: "Finished",
};
const FEEDBACK = [
  ["right", "Right"],
  ["wrong", "Wrong"],
  ["should_have_called", "Should have paged me"],
  ["should_not_have_called", "Should not have paged me"],
];
const WEEK = 7 * 86400;
// What is typed as an end: 90m, 3h, 2d, 18:00 (the next one) or 2027-01-06 09:00. In seconds; null when it is none of
// these.
export function endOf(text, now = Date.now() / 1000) {
  const s = text.trim(),
    [, n, by] = /^(\d{1,5}) ?([mhd])$/.exec(s) ?? [];
  if (n) return now + n * { m: 60, h: 3600, d: 86400 }[by];
  const [, h, m] = /^(\d{1,2}):(\d\d)$/.exec(s) ?? [];
  if (h && h < 24 && m < 60) {
    const d = new Date(now * 1000);
    d.setHours(h, m, 0, 0);
    if (d / 1000 <= now) d.setDate(d.getDate() + 1);
    return d / 1000;
  }
  const x = /^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)$/.exec(s)?.slice(1).map(Number);
  if (!x) return null;
  const d = new Date(x[0], x[1] - 1, x[2], x[3], x[4]);
  return d.getMonth() === x[1] - 1 && d.getDate() === x[2] && d.getHours() === x[3] && d.getMinutes() === x[4]
    ? d / 1000
    : null;
}
// kind: question, what yes does, yes, second click, no, can the agent do it
const ASK = {
  customer_message: (d) =>
    d.goes
      ? [
          "Send this to the customer?",
          `They read it in ${d.goes}, in your name.`,
          `Send to ${d.goes}`,
          "Click again to send it. The customer reads it",
          "Do not send",
          true,
        ]
      : [
          "Send this to the customer?",
          "This customer has no Slack channel in the settings. Copy it and send it yourself.",
          "I sent it",
          "Click again to mark it as sent",
          "Do not send",
          false,
        ],
  internal_thread: () => [
    "Post this in the alert thread?",
    "It goes to the internal Slack thread, in your name.",
    "Post to Slack",
    "Click again to post it",
    "Do not post",
    true,
  ],
  shift_summary: () => [
    "Send yourself this shift summary?",
    "It goes to your own Slack DM.",
    "Send to my DM",
    "Click again to send it",
    "Do not send",
    true,
  ],
  close_alert: () => [
    "Close this alert?",
    "It is closed at once, in every tool that has it.",
    "Close alert",
    "Click again to close it",
    "Keep it open",
    true,
  ],
  mute: (d) => [
    "Mute this alert?",
    "Your phone stays silent for this alert until the mute ends. It stays open.",
    `Mute for ${d.goes ?? "24 h"}`,
    "Click again to mute it",
    "Do not mute",
    true,
  ],
  jira: (d) =>
    d.goes
      ? [
          "Create this Jira ticket?",
          "The first line is the title.",
          `Create ${d.goes} ticket`,
          `Click again to create it in ${d.goes}`,
          "No ticket",
          true,
        ]
      : [
          "Create this Jira ticket?",
          "The agent cannot create tickets on this computer. Copy it into Jira.",
          "I created it",
          "Click again to mark it as created",
          "No ticket",
          false,
        ],
  knowledge: () => [
    "Add this to the team knowledge?",
    "It is saved to that page and shared with the team.",
    "Add to knowledge",
    "Click again to share it with the team",
    "Do not add",
    true,
  ],
  handover: () => [
    "Hand over your shift?",
    "Copy it, change what you like and post it where your team hands over. The agent does not send it.",
    "I posted it",
    "Click again to mark it as posted",
    "Not needed",
    false,
  ],
  command: (d) => [
    d.changes ? "A change for you to run" : "A check for you to run",
    "The agent never runs this. Copy it, run it in your terminal, then say so here.",
    "I ran it",
    "Click again to mark it as run",
    "Not needed",
    false,
  ],
};
const ask = (d) =>
  (
    ASK[d.kind] ??
    (() => [d.kind.replace(/_/g, " "), "", "Done", "Click again to mark it as done", "Not needed", false])
  )(d);
// Alert text comes from outside: no pictures, so nothing is loaded from an address in it.
const safe = (s) => String(s ?? "").replace(/!\[/g, "[");
const open = (a) => ["queued", "investigating", "releasing"].includes(a.state);
const held = (a) => !a.released || a.page_failed;
const paged = (a) => a.paged && !a.answered && !a.settled && held(a);
const mine = (a) => a.paged && a.answered && !a.settled && held(a);
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const soon = (ts) =>
  midnight(ts) === midnight(Date.now() / 1000, 1)
    ? `tomorrow ${clock(ts)}`
    : midnight(ts) === midnight(Date.now() / 1000)
      ? `today ${clock(ts)}`
      : `${day(ts)}, ${clock(ts)}`;
const many = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;

// The alert tools that are switched on, as the agent names them. An agent from before PagerDuty names none, and has
// only Opsgenie.
const OG = { who: "Opsgenie", usual: "Opsgenie notifies you as usual" };
const tools = (o) => {
  const x = [o?.off ? o.pw : o?.s, o?.pw, o?.s].find((x) => x?.who) ?? OG;
  return { who: x.who, usual: x.usual ?? OG.usual, list: x.sources ?? [], s: x.who.includes(" and ") ? "" : "s" };
};
const NAME = { opsgenie: "Opsgenie", pagerduty: "PagerDuty" };
// The tools that have this alert: one line on the page, also when both have it.
const inTools = (a) =>
  a.refs?.length
    ? a.refs.map((r) => r.name)
    : [...new Set((a.sources ?? "").split(",").filter(Boolean))].sort().map((k) => NAME[k] ?? k);
// "Opsgenie on duty, PagerDuty not your shift". The two can differ, because a swapped shift reaches PagerDuty later.
const perTool = (o) => {
  const l = tools(o).list;
  return l.length < 2 || o?.off
    ? null
    : l
        .map(
          (x) =>
            `${x.name} ${x.problem ? "has a problem" : x.duty ? "on duty" : x.primary === false ? "not your shift" : "standing by"}${x.waits ? ` (${x.waits} not confirmed yet)` : ""}`,
        )
        .join(", ");
};

// Past alerts: /api/history gives at most 200 rows, newest first. The list shows whole days until there are FIRST of
// them, and "Show more" adds as many.
const PAGE = 200,
  FIRST = 30;
const mergeRows = (a, b) =>
  [...new Map([...a, ...b].map((x) => [x.id, x])).values()].sort((x, y) => y.created - x.created);

const NONE = { active: [], outbox: [], timeline: [], health: {}, enabled: { on: false }, activity: {} };
// Off by the user's switch: nothing of the agent runs, and the file of its minute job shows what was.
const isOff = (pw) => Boolean(pw?.managed && !pw.power.on);

// Reads the state every 10 seconds while the window is visible, and draws only when something changed.
export function followOncall(cx, got) {
  let last = "";
  const load = async (cx) => {
    let d;
    const pw = await readView();
    try {
      const r = await fetch(`${API}/api/state`);
      d = r.ok ? { s: await r.json(), at: Date.now() / 1000 } : { error: `it answered ${r.status}` };
    } catch (_e) {
      d = isOff(pw) ? { s: pw.state ?? NONE, at: pw.at, off: true } : { error: "no answer" };
    }
    d.pw = pw;
    const key = JSON.stringify([
      d.error,
      d.off,
      pw && [pw.power, pw.enabled, pw.shift, pw.left, pw.due, pw.error, pw.sso],
      d.s && { ...d.s, now: 0, heartbeat: d.s.now - d.s.heartbeat > DEAD },
    ]);
    got(d);
    if (key !== last) {
      last = key;
      cx.notify();
    }
  };
  cx.spawn(async (cx) => {
    await port();
    for (;;) {
      if (!last || window()?.visible !== false) await load(cx);
      await cx.sleep(10000);
    }
  });
  return Object.assign((cx) => cx.spawn(load), { now: load });
}

// What happens when "On now" ends. The same rules as tick() in the agent's power.py.
function after(p, end, shift) {
  if (p?.period && p.again?.at > end) return `Then it is off until ${soon(p.again.at)}.`;
  // "for this shift", and that shift is over by then
  const over = p && !p.stay && p.until && p.until <= end && !(shift && shift.from <= end && shift.to > end);
  return (p?.period && !p.again) || (!p?.period && over)
    ? "Then it turns off."
    : "Then it follows your schedule again.";
}

// One sentence on whether the user is needed, and how the agent is.
export function mood(o) {
  const s = o?.s,
    pw = o?.pw,
    tl = tools(o);
  if (o?.off) {
    const sh = pw.shift,
      now = Date.now() / 1000,
      runs = sh && sh.from <= now,
      stuck = pw.error || now - pw.at > 600;
    return {
      off: true,
      tone: pw.due && runs ? "blocked" : pw.due || stuck ? "working" : "dim",
      h: "On-call is off",
      b: runs ? `your shift runs until ${clock(sh.to)}` : sh ? `next shift ${soon(sh.from)}` : tl.usual,
      w: stuck ? "The shift reminder does not work: its minute job cannot read the switch." : null,
      p: `${runs ? `Your shift runs until ${clock(sh.to)}. ` : ""}${tl.usual} about every alert.${pw.power.again ? ` Your schedule decides again ${soon(pw.power.again.at)}.` : ""}${sh && !runs ? ` Your next shift: ${soon(sh.from)}.` : ""}${stuck ? " The reminder does not work now: its minute job cannot read the switch." : ""}`,
    };
  }
  if (pw?.managed && pw.power.stopping)
    return {
      tone: "working",
      old: Boolean(o?.error),
      h: "Turning off",
      p: pw.left?.length
        ? `Still to hand back: ${pw.left.join(" and ")}. It is tried again until ${tl.who} confirm${tl.s} it.`
        : "It hands open alerts back and restores your settings.",
    };
  if (!s)
    return o?.error
      ? {
          tone: "blocked",
          h: "The agent is not running",
          p: `Nobody works your alerts now. ${tl.usual}, at the latest 3 minutes after it stopped.`,
        }
      : { tone: "dim", h: "Loading", p: "" };
  if (o.error)
    return {
      tone: "blocked",
      old: true,
      h: "The agent does not answer",
      p: `What you see is from ${clock(o.at)}. If it stopped, ${tl.usual} within 3 minutes.`,
    };
  if ((s.enabled.on || s.on_duty) && s.heartbeat && s.now - s.heartbeat > DEAD)
    return {
      tone: "blocked",
      old: true,
      h: "The agent has stopped working",
      p: `Last sign of life at ${clock(s.heartbeat)}. The watchdog hands its alerts back to ${tl.who}.`,
    };
  const calls = s.active.filter(paged),
    yours = s.active.filter(mine),
    runs = s.active.filter((a) => open(a) && !a.lead).length,
    sick = Object.keys(s.health).length;
  const forced = s.enabled.force && s.enabled.until,
    until = forced
      ? ` On until ${soon(s.enabled.until)} for every alert of the team, also in other people's shifts. ${after(pw?.power, s.enabled.until, pw?.shift ?? s.shift)}`
      : s.shift && s.shift.from <= s.now
        ? ` Your shift ends at ${clock(s.shift.to)}.`
        : "";
  const n = forced ? `Takes every alert of the team. ${after(pw?.power, s.enabled.until, pw?.shift ?? s.shift)}` : null;
  const next = s.shift && s.shift.from > s.now ? ` Your next shift: ${soon(s.shift.from)}.` : "";
  if (calls.length)
    return {
      tone: "blocked",
      page: true,
      n,
      h: "You are needed",
      b: calls.length === 1 ? "sent to your phone, no answer yet" : `${calls.length} alerts without an answer`,
      p: `${calls.length === 1 ? "An alert was" : `${calls.length} alerts were`} sent to your phone and nobody has answered yet.`,
    };
  if (yours.length)
    return {
      tone: "working",
      h: yours.length === 1 ? `You have #${yours[0].tiny}` : `You have ${yours.length} alerts`,
      n,
      b: "until it closes or you say it is over",
      p: "It stays yours until it closes or you say it is over.",
    };
  if (s.on_duty && !s.enabled.on)
    return { tone: "working", h: "The agent is stopping", p: "It hands open alerts back and restores your settings." };
  if (s.ready)
    return {
      tone: sick ? "working" : "ansi2",
      h: sick ? "On duty, with a problem" : "On duty, you are not needed",
      n,
      b: runs ? `${runs} running` : "",
      p: `${runs ? `${many(runs, "investigation")} running.` : "Nothing is being investigated."}${until}`,
    };
  if (s.enabled.on)
    return {
      tone: "idle",
      h: "Standing by",
      n,
      b: next ? `on duty ${soon(s.shift.from)}` : "no shift in the next 7 days",
      p: `You are not primary on call. It goes on duty by itself when your shift begins.${next}`,
    };
  return {
    tone: "dim",
    h: pw?.managed ? "Paused" : "The agent is off",
    b: pw?.managed ? "stopped on the web page" : tl.usual,
    p: `${tl.usual} about every alert.${pw?.managed ? " It was stopped on the web page." : ""}`,
  };
}

// What waits for the user: [pages, drafts, a shift without on-call, joined alerts, repeated bugs and pages without an
// opinion]. While it is off, pages are with the alert tools and drafts wait for the next time. feed.py says the same to
// other programs.
const waits = (o) =>
  o?.off
    ? [[], [], o.pw.due ? [o.pw.shift] : []]
    : o?.s
      ? [
          o.s.active.filter(paged),
          o.s.outbox.filter((d) => ["waiting", "failed"].includes(d.status)),
          [],
          [...joined(o), ...(o.s.repeats ?? []), ...(o.s.opinions ?? [])],
        ]
      : [[], [], []];

// Alerts with a question of the user under way, asked here or on the web page. Those that are listed for another reason
// are left out.
const questions = (s) => (s.follows ?? []).filter((a) => !s.active.some((x) => x.id === a.id));

export class Oncall extends Forms {
  startOncall(cx) {
    this.oc = null;
    this.pastAlerts = null;
    this.pastLeft = false;
    this.fullAlert = {};
    this.logs = {};
    this.sso = null;
    this.vpn = null;
    this.reloadOncall = followOncall(cx, (d) => {
      const has = d.s?.parts;
      if (has && JSON.stringify(has) !== JSON.stringify(shared("oncall.parts"))) setShared("oncall.parts", has);
      this.oc = d.s ? d : { ...(this.oc ?? {}), off: false, error: d.error, pw: d.pw };
    });
    this.field_("follow", "Ask the investigator to check more. It only reads", (text, cx) => {
      const a = this.alertOf(this.current());
      if (!a) return false;
      return this.tell("follow", a.id, "", "Follow-up", text);
    });
    this.silent = {};
    this.choice = null;
    for (const f of ["nowAt", "offAt"]) {
      this.field_(f, "3h, 18:00 or 2027-01-06 09:00", () => false);
      this[f].input.on("change", (_e, cx) => cx.notify());
    }
    this.refreshOncall(cx);
    cx.timer.every(30000, (cx) => {
      if (this.onScreen() && window()?.visible) this.refreshOncall(cx);
    });
  }
  refreshOncall(cx) {
    this.reloadOncall(cx);
    this.refreshLinks();
    cx.spawn((cx) => this.loadPast(cx));
    this.wanted.push((cx) => this.readAccess(cx));
  }
  // The same, to wait for: the user pressed Refresh.
  async readOncall(cx) {
    const set = this.ocTab === "set" && !this.busy;
    if (set) this.refreshLinks();
    await this.reloadOncall.now(cx);
    if (this.oc?.error) {
      this.loadPast(cx);
      return;
    } // it does not run: no need to wait for the rest
    await Promise.all([
      this.loadPast(cx),
      this.readAccess(cx),
      set ? new Promise((done) => this.wanted.push(async () => done())) : null,
    ]);
  }
  async readAccess(cx) {
    await port();
    const [sso, vpn] = await Promise.all([this.askOncall("/api/sso", cx), this.askOncall("/api/vpn", cx)]);
    this.sso = sso.error ? null : sso;
    this.vpn = vpn;
  }
  // Reads the past alerts, or the page before the oldest one. What was read stays when a later read fails.
  async loadPast(cx, older = false) {
    const h = this.pastAlerts ?? { rows: [], more: false, n: FIRST },
      last = h.rows.at(-1);
    try {
      await port();
      const r = await fetch(`${API}/api/history${older && last ? `?before=${last.created}` : ""}`);
      if (!r.ok) throw new Error(`it answered ${r.status}`);
      const got = await r.json(),
        full = got.length === PAGE,
        now = this.pastAlerts ?? h;
      if (older)
        this.pastAlerts = { ...now, rows: mergeRows(now.rows, got), more: full, at: Date.now() / 1000, error: null };
      else {
        const gap = full && !now.rows.some((x) => got.some((y) => y.id === x.id)),
          // more than a page of news: what is older is read again
          kept = gap || !full ? [] : now.rows.filter((x) => x.created < got.at(-1).created);
        this.pastAlerts = {
          ...now,
          rows: mergeRows(kept, got),
          more: kept.length ? now.more : full,
          at: Date.now() / 1000,
          error: null,
        };
      }
    } catch (_e) {
      this.pastAlerts = { ...(this.pastAlerts ?? h), error: true };
    }
    cx.notify();
  }
  // Past alerts that are not in the list above, in whole days. An alert that joined another one is counted there.
  pastRows(row, have) {
    const h = this.pastAlerts;
    if (!h) return [];
    const ids = new Set(h.rows.map((a) => a.id)),
      rows = h.rows.filter((a) => !have.has(a.id) && !(a.lead && (ids.has(a.lead) || have.has(a.lead)))),
      end = rows[h.n - 1] ? midnight(rows[h.n - 1].created) : 0,
      shown = rows.filter((a) => a.created >= end);
    this.pastLeft = shown.length < rows.length || h.more;
    return shown.map((a) =>
      row(
        { ...a, sources: a.sources ?? (a.id.startsWith("pd-") ? "pagerduty" : "opsgenie") },
        midnight(a.created) === midnight(Date.now() / 1000) ? "Earlier today" : day(a.created),
        { past: true },
      ),
    );
  }
  morePast(cx) {
    const h = this.pastAlerts;
    if (!h) return;
    const n = h.n + FIRST;
    this.pastAlerts = { ...h, n };
    if (h.more && h.rows.length < n + FIRST) cx.spawn((cx) => this.loadPast(cx, true));
  }
  // Under the list: more past alerts, or why they are missing.
  pastFoot(t) {
    const h = this.pastAlerts,
      off = this.oc?.off,
      why = !h?.error
        ? null
        : h.rows.length
          ? `Older alerts are from ${clock(h.at)}: ${off ? "on-call is off" : "the agent does not answer"}.`
          : off
            ? "Older alerts can be read only while on-call is on."
            : "Older alerts could not be read: the agent does not answer.";
    return v_flex()
      .w_full()
      .flex_none()
      .px(12)
      .py(8)
      .gap(6)
      .when(Boolean(why), (el) =>
        el.child(div().w_full().text_size(12).line_height("17px").text_color(t.muted).child(why)),
      )
      .when(Boolean(h && this.pastLeft && this.list.length && !(h.error && h.more)), (el) =>
        el.child(
          h_flex()
            .w_full()
            .child(this.button(t, "past-more", "Show more", (cx) => this.morePast(cx))),
        ),
      );
  }
  nothing() {
    const h = this.pastAlerts;
    return (!this.oc?.s && this.oc?.error) || h?.error
      ? "No alert to show now."
      : h
        ? "No alerts yet."
        : "Loading alerts…";
  }

  // A read from the agent's page. While on-call is off nothing listens there, and `oncall desk` reads the same.
  async askOncall(path, cx) {
    try {
      const r = await fetch(`${API}${path}`);
      return r.ok ? await r.json() : { error: `The agent answered ${r.status}.` };
    } catch (_e) {
      /* off */
    }
    let why = "The agent did not answer.";
    try {
      const o = await exec(`${home()}/.local/bin/oncall`, ["desk", "get", path], { timeout: 60000 });
      if (o.code === 0) return JSON.parse(o.stdout);
      why = oneLine(o.stderr) || why;
    } catch (_e) {
      /* why */
    }
    // so that its buttons turn grey now, not at the next look
    if (this.oc && !this.oc.off && !this.oc.error) this.reloadOncall(cx);
    return { error: why };
  }
  // The agent on this Mac answers at once, or not at all. Returns why not.
  async readAgent(cx) {
    let late = false;
    await Promise.race([
      this.readOncall(cx),
      cx.sleep(LATE).then(() => {
        late = true;
      }),
    ]);
    return late
      ? `No answer within ${LATE / 1000} seconds`
      : this.oc?.error
        ? this.oc.error === "no answer"
          ? "The agent does not answer"
          : `The agent does not answer as it should: ${this.oc.error}`
        : null;
  }
  apiPort() {
    return API.split(":").pop();
  }
  openWeb(id) {
    exec("open", [id ? `${API}/#/alert/${encodeURIComponent(id)}` : API]);
  }

  // The user's second click: see runs() in base.js for `then`.
  tell(action, ref, value, label, text = "", then = {}) {
    if (this.busy) return this.wait();
    const off = this.oc?.off,
      doing = { on: off ? "Turning on" : "Switching", off: "Turning off" }[action] ?? null;
    this.doing = doing;
    return this.runs([ONCALL, "act", `--text=${text}`, `--value=${value}`, "--", String(ref), action], label, {
      timeout: doing ? 240000 : off ? 290000 : 100000,
      ...(then.ok || then.said
        ? {}
        : {
            said: (out) =>
              action === "yes" && !off
                ? `${label}: given to the agent`
                : ["on", "off"].includes(action)
                  ? out
                  : `${label}: done`,
          }),
      ...then,
      first: () => {
        this.doing = null;
        this.fullAlert = {};
      },
      always: (cx) => this.refreshOncall(cx),
    });
  }
  // "I have it" waits for nothing: not for another action, and not for on-call to turn on or off. It says "yours" only
  // after a tool confirmed it, and names the other one when that did not.
  haveIt(id, tiny, cx) {
    const old = this.answers?.[id];
    if (old?.busy || old?.ok) return;
    this.answers = { ...this.answers, [id]: { busy: true } };
    cx.notify();
    cx.spawn(async (cx) => {
      let o;
      try {
        o = await exec(ONCALL, ["act", "--", String(id), "answer"], { timeout: 280000 });
      } catch (e) {
        o = { code: 1, stderr: String(e), stdout: "" };
      }
      const who = tools(this.oc).who,
        warn = o.code === 0 && !/^Done\.?$/.test(oneLine(o.stdout)) ? oneLine(o.stdout) : null;
      const why = o.code === 0 ? null : oneLine(o.stderr || o.stdout) || "no reason given";
      this.answers = { ...this.answers, [id]: why ? { why } : { ok: true, warn } };
      notify(
        why
          ? {
              title: `#${tiny} is not yours yet`,
              body: `${cut(why, 200)} Answer in the ${who} app${who.includes(" and ") ? "s" : ""}.`,
              level: "error",
            }
          : { title: `#${tiny} is yours`, ...(warn ? { body: warn } : {}) },
      );
      cx.notify();
      this.reloadOncall?.(cx);
    });
  }
  haveButton(t, key, a, label, strong = true) {
    const x = this.answers?.[a.id],
      id = `${key}-${a.id}`,
      go = (text, sure, s) =>
        this.twice(t, id, text, sure, (cx) => this.haveIt(a.id, a.tiny, cx), {
          kind: s ? "main" : "normal",
          always: true,
        });
    if (x?.busy) return this.dead(t, `Telling ${tools(this.oc).who}…`);
    if (x?.ok) return this.dead(t, x.warn ? "Yours, one tool has not confirmed it" : "Yours, confirmed");
    return x?.why
      ? h_flex()
          .flex_none()
          .gap(6)
          .child(this.dead(t, `Answer in the ${tools(this.oc).who} app`))
          .child(go("Try again", "Click again to take it", false))
      : go(label, "Click again to take it", strong);
  }
  haveNote(t, a) {
    const { why, warn } = this.answers?.[a.id] ?? {};
    if (warn) return div().w_full().text_size(12).line_height("17px").text_color(t.working).child(cut(warn, 220));
    return why
      ? div()
          .w_full()
          .text_size(12)
          .line_height("17px")
          .text_color(t.blocked)
          .child(`Not confirmed, so it is not yours yet: ${cut(why, 220)}`)
      : null;
  }

  // The investigator's own tab. It can only read; the user may type in it.
  toTab(terminal) {
    if (this.crew) run("orchestra.work");
    else this.leave();
    run("agent.focus", { terminal });
  }
  // With crew the page can also write to the orchestrator.
  toOrchestrator(a, text, cx) {
    cx.spawn(async (cx) => {
      let o;
      try {
        o = await exec(
          `${home()}/.crew/bin/crew`,
          ["say", "--about", a ? this.brief(a) : "The on-call agent", "--", text],
          { timeout: 120000 },
        );
      } catch (e) {
        o = { code: 1, stderr: String(e), stdout: "" };
      }
      notify(
        o.code
          ? { title: "Could not do it: Your message", body: oneLine(o.stderr || o.stdout), level: "error" }
          : { title: "Sent to the orchestrator" },
      );
      cx.notify();
    });
  }

  oncallRows() {
    const s = this.oc?.s;
    if (!s) return [];
    const [asks, , due] = waits(this.oc),
      calls = this.oc.off ? s.active.filter(paged) : asks,
      drafts = s.outbox.filter(
        (d) => ["waiting", "failed"].includes(d.status) && !(this.oc.off && d.kind === "handover"),
      ),
      yours = s.active.filter(mine),
      runs = s.active.filter((a) => open(a) && !a.lead && !paged(a) && !mine(a)),
      asked = questions(s);
    const same = (id) => mergeRows(s.timeline, this.pastAlerts?.rows ?? []).filter((a) => a.lead === id).length,
      more = (id) => joined(this.oc).filter((a) => a.held_by === id).length,
      plus = (a) =>
        `${same(a.id) ? `, ${same(a.id)} of the same` : ""}${more(a.id) ? `, ${more(a.id)} more open` : ""}`,
      old = mood(this.oc).old,
      two = tools(this.oc).list.length > 1;
    const row = (a, group, more = {}) => ({
      id: `a-${a.id}`,
      a,
      group,
      name: cap(a.customer) || "Unknown customer",
      title: a.title,
      sub: `#${a.tiny}, ${a.priority}${two && inTools(a).length ? `, ${inTools(a).join(" and ")}` : ""}${plus(a)}`,
      ts: a.created,
      tag: VERDICT[a.verdict]?.[0] ?? STATE[a.state],
      tone: VERDICT[a.verdict]?.[1] ?? "accent",
      ...more,
    });
    const wait = [
      ...calls.map((a) =>
        row(a, "You are needed", {
          title: plainText(a.page_reason || a.summary || a.title),
          tag: a.page_failed ? "Page failed" : "Paged you",
          tone: "blocked",
        }),
      ),
      ...due.map((x) => ({
        id: "due",
        due: x,
        group: "Your shift",
        name: "Your shift",
        title: "Turn on-call on?",
        sub: x.from <= Date.now() / 1000 ? `It began at ${clock(x.from)}` : `It begins at ${clock(x.from)}`,
        ts: Math.min(x.from, Date.now() / 1000),
        tag: "Off",
        tone: x.from <= Date.now() / 1000 ? "blocked" : "working",
      })),
      ...yours.map((a) => row(a, "Yours", { tag: "Yours", tone: "working" })),
      ...handoverRows(this.oc),
      ...joinedRows(this.oc, row, old),
      ...drafts.map((d) => ({
        id: `d-${d.n}`,
        d,
        group: "Your decision",
        name: d.customer ? cap(d.customer) : "Your shift",
        title: `${ask(d)[0].replace(/([^?])$/, "$1:")} ${plainText(d.text.replace(/^# Why: /, ""))}`,
        sub: d.tiny ? `#${d.tiny}` : "",
        ts: d.ts,
        tag: d.status === "failed" ? "Did not work" : d.changes ? "Changes production" : null,
        tone: "blocked",
      })),
      ...moreRows(this.oc, row),
    ];
    const shown = new Set(
      (this.oc.off ? [...calls, ...yours] : [...s.active, ...joined(this.oc), ...asked]).map((a) => a.id),
    );
    const all = this.oc.off
      ? [
          ...wait,
          ...s.timeline.filter((a) => !a.lead && !shown.has(a.id)).map((a) => row(a, "Last 24 hours", { past: true })),
        ]
      : [
          ...wait,
          ...runs.map((a) => row(a, "Running now")),
          ...asked.map((a) => row(a, "Running now", { tag: "Your question" })),
          ...s.timeline.filter((a) => !a.lead && !shown.has(a.id)).map((a) => row(a, "Last 24 hours", { past: true })),
        ];
    all.push(...this.pastRows(row, new Set([...shown, ...s.active.map((a) => a.id), ...s.timeline.map((a) => a.id)])));
    return [...this.extraRow(all, row), ...all];
  }

  alertOf(r) {
    const id = r?.a?.id ?? r?.d?.alert;
    if (!id) return null;
    return {
      ...(this.oc?.s?.timeline.find((a) => a.id === id) ?? {}),
      ...(r.a ?? {}),
      ...(this.oc?.s?.active.find((a) => a.id === id) ?? {}),
      ...(this.fullAlert[id]?.a ?? {}),
      id,
    };
  }
  // Opens the row of an alert or a draft: "alert:<id>" or "draft:<n>". An alert that is in no list any more gets a row
  // of its own.
  show(key, end) {
    this.page = "On-call";
    this.ocTab = "alerts";
    this.wanted_ = { key, end };
    if (this.closed) this.closed["On-call"] = false;
  }
  extraRow(rows, row) {
    const w = this.wanted_;
    if (!w || !this.oc?.s) return [];
    const [kind, id] = w.key.split(/:(.*)/s),
      hit =
        kind === "alert"
          ? (rows.find((r) => r.a?.id === id) ?? rows.find((r) => r.d?.alert === id))
          : rows.find((r) => r.d && String(r.d.n) === id);
    if (hit) {
      this.at["On-call"] = this.picked = hit.id;
      this.wanted_ = null;
      return [];
    }
    if (kind !== "alert" || !w.end) {
      this.wanted_ = null;
      return [];
    }
    const r = {
      ...row(
        { id, tiny: w.end.tiny ?? "?", customer: w.end.customer, title: w.end.text, created: w.end.ts },
        "From your shift",
      ),
      sub: "",
      tag: null,
    };
    if (!w.shown) {
      w.shown = true;
      this.at["On-call"] = this.picked = r.id;
    }
    return [r];
  }
  loadAlert(id) {
    const key = JSON.stringify([
      this.oc?.s?.active.find((a) => a.id === id),
      this.oc?.s?.outbox.filter((d) => d.alert === id),
      this.oc?.s?.activity?.[id]?.ts,
      (this.oc?.s?.follows ?? []).some((a) => a.id === id),
    ]); // the answer to a question comes in with its end
    if (this.fullAlert[id]?.key === key) return;
    this.fullAlert[id] = { ...(this.fullAlert[id] ?? {}), key };
    if (this.oc?.off) {
      this.loads.push(async () => {
        try {
          const o = await exec(`${home()}/.local/bin/oncall`, ["power", "alert", id], { timeout: 20000 }),
            d = JSON.parse(o.stdout);
          this.logs[id] = d.events;
          this.fullAlert[id] = { key, a: d.a };
        } catch (_e) {
          this.fullAlert[id] = { key, why: "the saved alert could not be read" };
        }
      });
      return;
    }
    this.loads.push(async () => {
      try {
        const r = await fetch(`${API}/api/alert/${encodeURIComponent(id)}`);
        const e = await fetch(`${API}/api/events/${encodeURIComponent(id)}`);
        this.logs[id] = e.ok ? await e.json() : [];
        this.fullAlert[id] = r.ok ? { key, a: await r.json() } : { key, why: `the agent answered ${r.status}` };
      } catch (e) {
        this.fullAlert[id] = { key, why: String(e) };
      }
    });
  }

  // One action at a time: the other buttons wait for it, so the page says what runs.
  progress(t) {
    return div()
      .w_full()
      .text_size(14)
      .line_height("20px")
      .text_color(t.working)
      .child(this.doing ? `${this.doing}… This can take up to 4 minutes.` : `${this.busy}…`);
  }
  // Shows a row, as a click on it does.
  pick(id) {
    if (this.at[this.page] !== id) {
      this.at[this.page] = id;
      this.setMode({ id }, "main");
      this.msg.input.set_value("");
    }
    this.picked = id;
    if (this.closed) this.closed[this.page] = false;
    this.ocTab = "alerts";
  }

  // The answer to the shift reminder. For this shift it turns itself off again.
  turnOn(t) {
    const sh = this.oc?.pw?.shift;
    return h_flex()
      .w_full()
      .flex_wrap()
      .gap(6)
      .children(
        [
          sh &&
            this.twice(
              t,
              "due-on",
              `Turn on until ${midnight(sh.to) === midnight(Date.now() / 1000) ? clock(sh.to) : soon(sh.to)}`,
              "Click again to turn it on",
              () => this.tell("on", "-", "shift", "Turn on"),
              true,
            ),
          this.twice(t, "due-stay", "Turn on until I turn it off", "Click again to turn it on. It stays on", () =>
            this.tell("on", "-", "stay", "Turn on"),
          ),
          this.twice(
            t,
            "due-skip",
            "Not this shift",
            "Click again to stay off for this shift, without a reminder",
            () => this.tell("skip", "-", "", "Not this shift"),
          ),
        ].filter(Boolean),
      );
  }

  // Who decides when it works: by the shifts, on for some time, or off. For the row "When it works" and for the switch.
  plan() {
    const pw = this.oc.pw,
      p = pw.power,
      e = this.oc.off ? (pw.enabled ?? {}) : (this.oc.s?.enabled ?? pw.enabled ?? {}),
      sh = pw.shift,
      forced = p.on && e.on && e.force,
      cur = !p.on || p.stopping || !e.on ? "off" : forced ? "now" : "plan";
    const now = {
      plan: p.stay ? "My shifts, until I turn it off" : p.until ? `My shifts, until ${soon(p.until)}` : "This shift",
      now: `On until ${soon(e.until ?? p.period ?? 0)}`,
      off: p.again
        ? `Off until ${soon(p.again.at)}`
        : p.on && !p.stopping
          ? e.until
            ? `Off until ${soon(e.until)}, set on the web page`
            : "Off, set on the web page"
          : p.stopping
            ? "Handing back"
            : "Off until I turn it on",
    };
    return { pw, p, sh, cur, now: now[cur] };
  }
  // How long a mute lasts: the number and its field. The field is made a moment after the first look, because nothing
  // is made while the page draws.
  muteFor(t, id, usual) {
    const f = this.silent[id];
    if (!f) {
      this.silent[id] = { usual };
      this.wanted.push(() => {
        const g = {
          id: `mute-${id}`,
          x: { key: "h", value: String(usual), range: [1, 168, 1, "h"] },
          inputs: {},
          own() {},
        };
        g.inputs.h = this.numberBox(g, g.x);
        this.silent[id] = g;
      });
    }
    if (!f?.inputs) return { hours: usual, field: null };
    const s = f.inputs.h,
      v = s.typed ? numberIn(s.box.value(), f.x.range) : s.pick;
    return {
      hours: v === null ? null : Number(v),
      field: h_flex()
        .w_full()
        .gap(8)
        .items_center()
        .child(says(t, "Mute for", "small", "muted"))
        .child(this.number(t, f, f.x)),
    };
  }
  // The three ways, opened below that row.
  planBox(t, { pw, p, sh, cur }, back2) {
    const open = this.choice,
      verb = (text) => (p.on && !p.stopping ? cap(text) : `Turn on ${text}`),
      does = (action, value, label) => () => {
        this.choice = null;
        this.tell(action, "-", value, label);
      },
      note = (text) => says(t, text, "small", "muted").w_full(),
      few = (kids) => h_flex().w_full().flex_wrap().gap(6).children(kids);
    const time = (f, id, label, sure, action) => {
      const typed = this[f].input.value().trim(),
        now = Date.now() / 1000,
        at = typed ? endOf(typed, now) : null,
        good = at > now && at <= now + WEEK,
        bad =
          typed &&
          !good &&
          (at === null ? "Write 90m, 3h, 2d, 18:00 or 2027-01-06 09:00" : "A time within the next 7 days");
      return v_flex()
        .w_full()
        .gap(4)
        .child(
          h_flex()
            .w_full()
            .gap(6)
            .items_center()
            .child(this.input(t, f, this[f].input, { bad }).flex_1())
            .child(
              good
                ? this.twice(t, id, `${label} ${soon(at)}`, `Click again to turn it ${sure} ${soon(at)}`, () => {
                    const end = endOf(typed);
                    this[f].input.set_value("");
                    does(action, `until ${Math.round(end)}`, label)();
                  })
                : this.dead(t, label),
            ),
        )
        .when(Boolean(bad), (el) => el.child(says(t, bad, "small", "blocked").id(`${id}-bad`)));
    };
    const more = {
      plan: () => [
        note(
          sh
            ? `It works only while you are primary in ${tools(this.oc).who}.`
            : pw.shift_problem
              ? `${tools(this.oc).who} could not be read, so your next shift is not known.`
              : `No shift of yours found in ${tools(this.oc).who} for the next 7 days.`,
        ),
        few([
          sh
            ? this.twice(
                t,
                "plan-shift",
                verb(`${sh.from > Date.now() / 1000 ? "for my next shift" : "for this shift"}, until ${soon(sh.to)}`),
                "Click again to turn it on until the shift ends",
                does("on", "shift", "My shifts"),
                cur !== "plan",
              )
            : this.dead(t, verb("for this shift")),
          this.twice(
            t,
            "plan-stay",
            verb("until I turn it off"),
            "Click again to turn it on. It stays on",
            does("on", "stay", "My shifts"),
          ),
        ]),
      ],
      now: () => [
        note(
          "It takes every alert of the team, also in other people's shifts. So it needs an end, within 7 days. Then it goes back to what was set before.",
        ),
        few(
          [2, 4, 8].map((h) =>
            this.twice(t, `now-${h}`, `${h} hours`, `Click again to turn it on for ${h} hours`, () =>
              does("on", `until ${Math.round(Date.now() / 1000 + h * 3600)}`, "On now")(),
            ),
          ),
        ),
        time("nowAt", "now-at", "On until", "on until", "on"),
      ],
      off: () => [
        note(`${tools(this.oc).usual} about every alert. After a time that you set, your shifts decide again.`),
        few([
          this.twice(
            t,
            "off-now",
            "Off until I turn it on",
            `Click again to turn it off${back2}`,
            does("off", "", "Turn off"),
          ),
        ]),
        time("offAt", "off-at", "Off until", `off${back2} until`, "off"),
      ],
    };
    return v_flex()
      .w_full()
      .gap(8)
      .pb(4)
      .child(
        h_flex().child(
          segmented(
            t,
            "sw",
            [
              ["plan", "My shifts"],
              ["now", "On now"],
              ["off", "Off"],
            ],
            open,
            (k) => {
              this.choice = k;
              this.armed = null;
            },
          ),
        ),
      )
      .children(more[open]());
  }

  // Top of the list, in the rows that Settings has, small so that the alerts have the room: is it on, when does it
  // work, and what it needs to work. A problem stands in the row it belongs to.
  stateCard(t) {
    const m = mood(this.oc),
      s = this.oc?.s,
      pw = this.oc?.pw,
      sw = pw?.managed,
      live = s && !m.old,
      back = s?.active.filter((a) => open(a) && !a.lead).length ?? 0,
      back2 = back ? `, ${many(back, "alert")} go${back === 1 ? "es" : ""} back to ${tools(this.oc).who}` : "",
      at = this.current()?.id,
      plan = sw && this.plan();
    const calls = m.page
        ? s.active
            .filter(paged)
            .filter((a) => `a-${a.id}` !== at)
            .slice(0, 4)
        : [],
      calm = Boolean(live && s.ready && m.h.startsWith("On duty")),
      runs = s ? s.active.filter((a) => open(a) && !a.lead).length + questions(s).length : 0,
      tool = tools(this.oc),
      uneven = tool.list.some((x) => x.problem || x.waits || !x.duty);
    const since = s?.duty_since ? `Since ${clock(s.duty_since)}` : "",
      differ = !m.old && uneven && perTool(this.oc) ? `${perTool(this.oc)}.` : "";
    const help = calm
      ? [
          differ ? since && `${since}.` : `${since || "On"} in ${tool.who}.`,
          differ,
          runs ? `${cap(many(runs, "investigation"))} running.` : "Nothing is being investigated.",
          s.enabled.force && s.enabled.until && m.n,
        ]
          .filter(Boolean)
          .join(" ")
      : [m.p || m.b, differ].filter(Boolean).join(" ");
    const on = sw ? plan.cur !== "off" : Boolean(s?.enabled.on),
      asks = this.asks("duty"),
      row = (id, label, help, control, more) => setting(t, id, label, help, control, { tight: true, ...more });
    const flip = (v, cx) => {
      if (sw && v) {
        this.choice = this.choice ? null : "plan";
        return;
      }
      this.arm("duty", cx, () => {
        this.choice = null;
        if (sw) this.tell("off", "-", "", "Turn off");
        else this.tell(v ? "start" : "stop", "-", "", v ? "Turn on" : "Turn off");
      });
    };
    const has = sw ? !this.doing : live,
      sure =
        asks &&
        again(
          t,
          "duty",
          on ? `Click again to turn it off${sw ? back2 : ""}` : "Click again to turn it on by your schedule",
          asks,
        );
    const below = [
        this.busy && this.progress(t),
        sure,
        calls.length > 0 &&
          h_flex()
            .w_full()
            .flex_wrap()
            .gap(6)
            .children(
              calls.map((a) => this.button(t, `show-${a.id}`, `Show #${a.tiny}`, () => this.pick(`a-${a.id}`), true)),
            ),
      ].filter(Boolean),
      also = joined(this.oc);
    const known = ["AWS login", "VPN", "Phone access"],
      other = Object.entries(live && !m.off ? s.health : {}).filter(([k]) => !known.includes(k));
    return rows(t, [
      row(
        "duty-row",
        calm ? "On duty" : m.h,
        help,
        has && toggle(t, "duty", on, flip, { off: Boolean(this.busy || plan?.p?.stopping), name: "On-call", asks }),
        {
          tone: m.page || m.old || (!s && this.oc?.error) ? "blocked" : "muted",
          below: below.length ? v_flex().w_full().gap(8).children(below) : null,
        },
      ),
      Boolean(sw && !this.doing) &&
        row(
          "sw-row",
          "When it works",
          null,
          h_flex()
            .id("sw-fold")
            .cursor_pointer()
            .on_click((_e, cx) => {
              this.choice = this.choice ? null : plan.cur;
              this.armed = null;
              cx.notify();
            })
            .child(leads(t, plan.now, "muted", Boolean(this.choice))),
          { below: this.choice ? this.planBox(t, plan, back2) : null },
        ),
      also.length > 0 &&
        row("also-row", "More alerts are open", `${alsoOpen(also, m.old)}.`, leads(t, `Show #${also[0].tiny}`), {
          act: () => this.show(`alert:${also[0].id}`),
        }),
      m.w &&
        row("w-row", "Shift reminder", `${m.w} You get no reminder before a shift until then.`, null, {
          tone: "working",
        }),
      Boolean(live && s.gap && !m.off) &&
        row(
          "gap-row",
          `Not watched from ${clock(s.gap?.from ?? 0)} to ${clock(s.gap?.to ?? 0)}`,
          `The Mac slept or the agent was down. Look in ${tool.who} for alerts of that time.`,
          null,
        ),
      ...other.map(([k, v]) => row(`h-${k}`, k, v, null, { tone: "working" })),
      ...this.accessRows(t, m, row),
    ]).when(Boolean(m.page), (el) => el.border_color(t.blocked));
  }

  draftCard(t, d) {
    const [q, hint, yes, sure, no, can] = ask(d),
      seen = `${d.kind}|${d.goes ?? ""}`,
      bad = d.status === "failed",
      busy = ["posting", "saving"].includes(d.status),
      code = d.kind === "command",
      lines = d.text.split("\n");
    const why = code
        ? lines
            .find((l) => l.startsWith("# Why:"))
            ?.slice(6)
            .trim()
        : null,
      then = code
        ? lines
            .find((l) => l.startsWith("# Then:"))
            ?.slice(7)
            .trim()
        : null,
      body = code ? lines.filter((l) => !/^# (Why|Then):/.test(l)).join("\n") : d.text;
    const say = (n, v) => div().w_full().text_size(14).line_height("20px").text_color(t.foreground).child(`${n}: ${v}`);
    const quiet = d.kind === "mute" && !busy ? this.muteFor(t, `d${d.n}`, parseInt(d.goes, 10) || 24) : null,
      go = quiet?.hours ? `Mute for ${quiet.hours} h` : yes;
    return v_flex()
      .w_full()
      .flex_none()
      .p(12)
      .gap(10)
      .rounded(12)
      .bg(t.surface)
      .border(1)
      .border_color(bad ? t.blocked : t.accent)
      .child(
        h_flex()
          .w_full()
          .gap(8)
          .items_center()
          .child(div().flex_1().min_w(0).text_size(16).font_semibold().text_color(t.foreground).child(q))
          .when(Boolean(d.changes), (el) => el.child(tag(t, "Changes production", "blocked"))),
      )
      .when(Boolean(why), (el) => el.child(say("Why", why)))
      .child(
        code
          ? div()
              .w_full()
              .p(10)
              .rounded(8)
              .bg(t.background)
              .border(1)
              .border_color(t.border)
              .child(this.md(t, `dc-${d.n}`, `\`\`\`\n${body}\n\`\`\``, 13))
          : this.md(t, `dt-${d.n}`, safe(body.replace(/\n(?!\n)/g, "  \n")), 14),
      )
      .when(Boolean(then), (el) => el.child(say("Then", then)))
      .when(bad, (el) =>
        el.child(
          div()
            .w_full()
            .text_size(14)
            .text_color(t.blocked)
            .child(`Could not do it: ${d.detail || "no reason given"}`),
        ),
      )
      .child(div().w_full().text_size(12).text_color(t.muted).child(hint))
      .when(Boolean(quiet?.field), (el) => el.child(quiet.field))
      .child(
        busy
          ? div().text_size(14).text_color(t.working).child("Working on it…")
          : h_flex()
              .w_full()
              .flex_wrap()
              .gap(6)
              .when(code || !can, (el) =>
                el.child(
                  this.button(
                    t,
                    `copy-${d.n}`,
                    "Copy",
                    () => {
                      exec("sh", ["-c", 'printf %s "$1" | pbcopy', "_", body]);
                      notify({ title: "Copied" });
                    },
                    true,
                  ),
                ),
              )
              .child(
                quiet && !quiet.hours
                  ? this.dead(t, "Mute")
                  : this.twice(
                      t,
                      `yes-${d.n}`,
                      bad ? "Try again" : go,
                      sure,
                      () => this.tell(can ? "yes" : "ran", d.n, seen, go, quiet?.field ? String(quiet.hours) : ""),
                      Boolean(can),
                    ),
              )
              .child(
                this.twice(t, `no-${d.n}`, no, `Click again: ${no.toLowerCase()}`, () =>
                  this.tell("no", d.n, seen, no),
                ),
              ),
      );
  }

  // The alert goes to the orchestrator as data; it picks the folder, checks for a running task and starts the worker.
  brief(a) {
    return `On-call alert #${a.tiny} (${a.priority}, ${a.customer}): ${a.title}\nVerdict: ${a.verdict ?? "none yet"} (${a.confidence ?? "?"})\nSummary: ${a.summary ?? "-"}\nCause: ${a.cause ?? "-"}\nEvidence:\n${a.evidence ?? "-"}\nReport: ${API}/#/alert/${a.id}`;
  }

  oncallDetail(t, r) {
    if (r.due)
      return v_flex()
        .flex_1()
        .min_h(0)
        .w_full()
        .child(
          this.itemHead(
            t,
            r,
            "Turn on-call on?",
            `Your shift ${r.due.from <= Date.now() / 1000 ? "runs since" : "begins at"} ${clock(r.due.from)} and ends ${soon(r.due.to)}`,
            [],
          ),
        )
        .child(
          v_flex()
            .w_full()
            .max_w(WIDEST + 2 * EDGE)
            .px(EDGE)
            .pt(4)
            .gap(16)
            .child(
              says(t, `While on-call is off, nobody investigates: ${tools(this.oc).usual} about every alert.`).w_full(),
            )
            .child(this.busy ? this.progress(t) : this.turnOn(t)),
        );
    const a = this.alertOf(r);
    if (a) this.loadAlert(a.id);
    const m = mood(this.oc),
      can = !m.old && this.oc?.s,
      drafts = (a?.outbox ?? [])
        .map((d) => this.oc?.s?.outbox.find((o) => o.n === d.n) ?? d)
        .filter((d) => ["waiting", "failed", "posting", "saving"].includes(d.status)),
      first = r.d,
      rest = drafts.filter((d) => d.n !== first?.n);
    const last = a && this.oc?.s?.activity?.[a.id],
      [v, vc] = VERDICT[a?.verdict] ?? [STATE[a?.state] ?? "–", "accent"],
      card = (el) =>
        v_flex()
          .w_full()
          .flex_none()
          .p(12)
          .gap(12)
          .rounded(12)
          .bg(t.surface)
          .border(1)
          .border_color(t.border)
          .child(el);
    const part = (name, text) => (text ? this.section(t, name, this.md(t, `${name}-${a.id}`, safe(text))) : null);
    const facts = !a
      ? []
      : [
          ["Verdict", v, vc],
          a.confidence && ["Confidence", cap(a.confidence)],
          a.severity && ["Severity", a.severity],
          a.priority && ["Priority", a.priority],
          ["Arrived", `${day(a.created)} ${clock(a.created)}`],
          a.finished && a.started && ["Took", lasted(a.finished - a.started)],
          a.cost && ["Cost", `$${a.cost.toFixed(2)}`],
        ].filter(Boolean);
    const others = a ? joined(this.oc).filter((x) => x.held_by === a.id) : [];
    const also = () =>
      h_flex()
        .w_full()
        .gap(8)
        .items_center()
        .child(
          div()
            .flex_1()
            .min_w(0)
            .text_size(14)
            .line_height("20px")
            .text_color(t.working)
            .child(`${alsoOpen(others)}. Taking #${a.tiny} does not take ${others.length === 1 ? "it" : "them"}.`),
        )
        .child(this.button(t, "also", `Show #${others[0].tiny}`, () => this.show(`alert:${others[0].id}`)));
    const rate = () =>
      this.section(
        t,
        byYou(a)
          ? "Counted as right, because you closed it as proposed. You can change it"
          : a.feedback
            ? `Your feedback: ${FEEDBACK.find(([k]) => k === a.feedback)?.[1] ?? a.feedback}`
            : a.paged
              ? "Was this page right? Later investigations read this"
              : "Tell the agent if it was wrong",
        h_flex()
          .w_full()
          .flex_wrap()
          .gap(6)
          .children(
            FEEDBACK.map(([k, label]) =>
              this.twice(t, `fb-${k}-${a.id}`, label, `Click again to say: ${label.toLowerCase()}`, () =>
                this.tell("feedback", a.id, k, "Feedback"),
              ),
            ),
          ),
      );
    const talk = (this.logs[a?.id] ?? []).filter((e) => ["ask", "answer"].includes(e.kind)).slice(-6);
    let tab = null;
    try {
      tab = JSON.parse(a?.tab ?? "null")?.address;
    } catch (_e) {
      /* none */
    }
    const live = a && this.oc?.s?.active.find((x) => x.id === a.id),
      call = live && paged(live),
      own = live && mine(live),
      why = a && this.fullAlert[a.id]?.why;
    const links = !a
      ? []
      : [
          tab && this.button(t, "oc-tab", "Open investigator", () => this.toTab(tab)),
          m.off || m.old
            ? this.dead(t, "Open web page")
            : this.button(t, "oc-open", "Open web page", () => this.openWeb(a.id)),
          ...(a.refs ?? [])
            .filter((x) => /^https:\/\//.test(x.link ?? ""))
            .map((x) => this.button(t, `oc-in-${x.id}`, `Open in ${x.name}`, () => exec("open", [x.link]))),
        ].filter(Boolean);
    return v_flex()
      .flex_1()
      .min_h(0)
      .w_full()
      .child(
        this.itemHead(
          t,
          r,
          a ? a.title : ask(first)[0],
          a ? `${cap(a.customer)}, #${a.tiny}, ${ago(a.created)} ago` : "Your shift",
          links,
          a && letters(t, pair(cap(a.customer)), hue(t, cap(a.customer))),
        ),
      )
      .child(
        v_flex()
          .id(`oc-${r.id}`)
          .flex_1()
          .min_h(0)
          .w_full()
          .overflow_y_scrollbar()
          .child(
            v_flex()
              .w_full()
              .max_w(WIDEST + 2 * EDGE)
              .px(EDGE)
              .pt(4)
              .pb(20)
              .gap(16)
              .children(
                (a?.refs ?? [])
                  .filter((x) => x.waits)
                  .map((x) =>
                    div()
                      .w_full()
                      .text_size(14)
                      .text_color(t.working)
                      .child(
                        x.waits === "back"
                          ? `${x.name} did not confirm the hand-back yet. It is tried again.`
                          : x.waits === "join"
                            ? `${x.name} did not confirm that the agent has it, so it may still ring. It is tried again.`
                            : `${x.name} did not confirm the answer yet and may still ring. It is tried again.`,
                      ),
                  ),
              )
              .when(Boolean(a && m.off), (el) =>
                el.child(
                  div()
                    .w_full()
                    .text_size(12)
                    .text_color(t.muted)
                    .child(
                      "On-call is off, so the web page does not run. Everything on it is here too, except questions to the investigator.",
                    ),
                ),
              )
              .when(Boolean(m.old), (el) =>
                el.child(
                  div()
                    .w_full()
                    .text_size(14)
                    .text_color(t.blocked)
                    .child(`Old data: the ${call ? "other " : ""}buttons come back when the agent answers again.`),
                ),
              )
              .when(Boolean(m.off && first?.kind === "handover"), (el) => el.child(handoverCard(this, t, first)))
              .when(Boolean(call), (el) =>
                el.child(
                  v_flex()
                    .w_full()
                    .flex_none()
                    .p(12)
                    .gap(10)
                    .rounded(12)
                    .border(2)
                    .border_color(t.blocked)
                    .bg(t.surface)
                    .child(
                      div()
                        .text_size(16)
                        .font_semibold()
                        .text_color(t.blocked)
                        .child(
                          a.page_failed
                            ? "The page may not have reached your phone"
                            : `Sent to your phone ${ago(a.paged)} ago, nobody has answered`,
                        ),
                    )
                    .child(
                      div()
                        .w_full()
                        .text_size(14)
                        .line_height("20px")
                        .text_color(t.foreground)
                        .child(a.page_reason || a.summary || ""),
                    )
                    .child(
                      h_flex()
                        .gap(10)
                        .items_center()
                        .child(this.haveButton(t, "have", a, "I have it"))
                        .when(!this.answers?.[a.id], (e1) =>
                          e1.child(
                            div()
                              .flex_1()
                              .min_w(0)
                              .text_size(12)
                              .text_color(t.muted)
                              .child(
                                `Acknowledges it in ${inTools(a).join(" and ") || tools(this.oc).who} and stops the escalation.`,
                              ),
                          ),
                        ),
                    )
                    .when(Boolean(this.haveNote(t, a)), (e2) => e2.child(this.haveNote(t, a)))
                    .when(others.length > 0, (e2) => e2.child(also())),
                ),
              )
              .when(Boolean(own && can), (el) =>
                el.child(
                  v_flex()
                    .w_full()
                    .flex_none()
                    .p(12)
                    .gap(10)
                    .rounded(12)
                    .border(1)
                    .border_color(t.working)
                    .bg(t.surface)
                    .child(
                      h_flex()
                        .w_full()
                        .gap(10)
                        .items_center()
                        .child(
                          div()
                            .flex_1()
                            .min_w(0)
                            .text_size(14)
                            .text_color(t.foreground)
                            .child(
                              `Yours since ${clock(a.answered)}. It stays yours until it closes or you say it is over.`,
                            ),
                        )
                        .child(
                          this.twice(t, `over-${a.id}`, "It is over", "Click again to say that it is over", () =>
                            this.tell("settle", a.id, "", "It is over"),
                          ),
                        ),
                    )
                    .when(others.length > 0, (e2) => e2.child(also())),
                ),
              )
              .when(Boolean(first && can && !(m.off && first.kind === "handover")), (el) =>
                el.child(this.draftCard(t, first)),
              )
              .children(moreCards(this, t, r, a, can))
              .when(Boolean(r.opinion && can), (el) => el.child(rate()))
              .when(facts.length > 0, (el) =>
                el.child(
                  h_flex()
                    .w_full()
                    .flex_none()
                    .flex_wrap()
                    .gap(20)
                    .children(
                      facts.map(([k, x, c]) =>
                        v_flex()
                          .flex_none()
                          .gap(1)
                          .child(div().text_size(12).text_color(t.muted).child(k))
                          .child(
                            div()
                              .text_size(14)
                              .text_color(c ? t[c] : t.foreground)
                              .child(x),
                          ),
                      ),
                    ),
                ),
              )
              .when(Boolean(a && open(a) && last), (el) =>
                el.child(
                  this.section(
                    t,
                    ago(last.ts) === "now" ? "Now" : `Latest step, ${ago(last.ts)} ago`,
                    div()
                      .w_full()
                      .text_size(14)
                      .line_height("20px")
                      .text_color(t.muted)
                      .child(cut(oneLine(last.text), 220)),
                  ),
                ),
              )
              .when(Boolean(a && can && !m.off && (["queued", "investigating"].includes(a.state) || a.follow)), (el) =>
                el.child(
                  h_flex()
                    .w_full()
                    .flex_none()
                    .gap(10)
                    .items_center()
                    .child(
                      this.twice(
                        t,
                        `kill-${a.id}`,
                        a.follow ? "Stop the question" : "Stop, I take it over",
                        a.follow ? "Click again to stop it" : "Click again to stop it. The alert is yours then",
                        () => this.tell("kill", a.id, "", a.follow ? "Stop the question" : "Stop the investigation"),
                      ),
                    )
                    .child(
                      div()
                        .flex_1()
                        .min_w(0)
                        .text_size(12)
                        .text_color(t.muted)
                        .child(
                          a.follow
                            ? "The investigator works on your question. The alert itself is finished."
                            : "The investigator stops. Nobody else works on this alert then.",
                        ),
                    ),
                ),
              )
              .when(Boolean(a && !why && !this.fullAlert[a.id]?.a), (el) =>
                el.child(loading(t, "what the investigation found")),
              )
              .when(Boolean(why), (el) =>
                el.child(
                  div()
                    .w_full()
                    .text_size(14)
                    .text_color(t.blocked)
                    .child(`Could not load the details: ${cut(oneLine(why), 160)}`),
                ),
              )
              .when(Boolean(a?.summary), (el) =>
                el.child(
                  card(
                    v_flex()
                      .w_full()
                      .gap(12)
                      .children(
                        [
                          part("What it found", a.summary),
                          a.cause !== a.summary && part("Cause", a.cause),
                          part("Impact", a.impact),
                          part("Do next", a.recommendation),
                          part("Evidence", a.evidence),
                        ].filter(Boolean),
                      ),
                  ),
                ),
              )
              .children(can ? rest.map((d) => this.draftCard(t, d)) : [])
              .when(Boolean(a?.verdict && !open(a) && can && !r.opinion), (el) => el.child(rate()))
              .when(talk.length > 0, (el) =>
                el.child(
                  this.section(
                    t,
                    "Your questions to the investigator",
                    ...talk.map((e) =>
                      v_flex()
                        .w_full()
                        .gap(2)
                        .child(
                          says(t, `${e.kind === "ask" ? "You asked" : "Answer"}, ${clock(e.ts)}`, "small", "muted"),
                        )
                        .child(this.md(t, `talk-${e.n}`, safe(e.text), 14)),
                    ),
                  ),
                ),
              )
              .when(this.logs[a?.id]?.length > 0, (el) =>
                el.child(
                  this.section(
                    t,
                    "Investigation, newest first",
                    ...this.logs[a.id]
                      .slice(-12)
                      .reverse()
                      .map((e) =>
                        h_flex()
                          .w_full()
                          .gap(8)
                          .items_start()
                          .text_size(12)
                          .line_height("17px")
                          .child(div().w(36).flex_none().text_color(t.muted).child(clock(e.ts)))
                          .child(div().w(58).flex_none().text_color(t.muted).child(e.kind))
                          .child(
                            div()
                              .flex_1()
                              .min_w(0)
                              .text_color(t.muted)
                              .child(cut(oneLine(e.text), 200)),
                          ),
                      ),
                  ),
                ),
              )
              .when(Boolean(a && this.crew), (el) =>
                el.child(
                  this.section(
                    t,
                    "Hand it to a worker",
                    this.options(t, r, [
                      [
                        "Start a worker: investigate only",
                        "Start a worker on this on-call alert: investigate only, change nothing. Do not touch the alert or the on-call agent.",
                      ],
                      [
                        "Start a worker: up to a pull request",
                        "Start a worker on this on-call alert: fix the cause, up to an open pull request. Do not merge or deploy, and do not touch the alert or the on-call agent.",
                      ],
                    ]),
                  ),
                ),
              ),
          ),
      );
  }

  oncallComposer(t, r) {
    const a = this.alertOf(r),
      m = mood(this.oc),
      mode = !this.crew ? "follow" : a ? this.mode(r) : "main";
    if (!a && !this.crew) return null;
    const why = m.off
      ? `On-call is off, so no investigator can run. Turn it on${this.crew ? ", or write to the orchestrator" : " first"}.`
      : m.old
        ? `The agent does not answer now.${this.crew ? " Write to the orchestrator instead." : ""}`
        : a && open(a)
          ? "It is still working on this alert. You can ask when it is finished, or stop it above."
          : a?.follow
            ? "It is still working on your last question."
            : null;
    const left = [
      this.crew
        ? tabs(t, "om", [["main", "Orchestrator"], ...(a ? [["follow", "Investigator"]] : [])], mode, (k) =>
            this.setMode(r, k),
          )
        : says(t, "To the investigator", "small", "muted").px(6),
      this.busy && says(t, `${this.busy}…`, "small", "working").min_w(0).truncate(),
    ];
    return this.dock(
      t,
      mode === "follow" && why && says(t, why, "small", "muted").w_full().px(4),
      mode === "follow" && why
        ? h_flex().w_full().children(left.filter(Boolean))
        : this.box_(t, mode === "follow" ? "follow" : "msg", left),
    );
  }
}
