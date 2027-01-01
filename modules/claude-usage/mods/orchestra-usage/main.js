// The window of Claude usage: how much of the limits is used, how busy this Mac is, and what the work costs. usage.py
// beside it reads; this only shows.
// Alone the costs are those of all of Claude Code on this Mac. With crew, which hands over its tasks (items.json), they
// are the cost of each task.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import {
  appHome,
  checking,
  exec,
  home,
  nextCommand,
  openOverlay,
  props,
  readTextFile,
  setShared,
  shared,
  theme,
  watchFolder,
} from "herdr";
import { Page } from "./page.js";
import { EDGE, empty, icon, letters, rows, segmented, text } from "./ui.js";
import { ago, hue, money, oneLine, two } from "./common.js";

const EVERY = 300,
  LIMIT = 110,
  // seconds: how old the limits get before the window reads by itself, when a read without an end is dead, how long
  // crew's list counts after crew stopped
  LENT = 600;
const STATS = `n=$(sysctl -n hw.ncpu); m=$(sysctl -n hw.memsize)
ps -A -o %cpu= | awk -v n=$n '{s+=$1} END {printf "%d ", s/n}'
vm_stat | awk -v m=$m '/page size of/ {p=$8} /^Anonymous/ {a=$3} /purgeable/ {u=$3} /wired/ {w=$4} /occupied by compressor/ {c=$5} END {printf "%d ", (a-u+w+c)*p*100/m}'
df -k /System/Volumes/Data | awk 'NR==2 {printf "%d", ($2-$4)*100/$2}'`;
const NAMES = { "5h": "The last 5 hours", Week: "This week" },
  loud = (n) => (n >= 90 ? "blocked" : n >= 75 ? "working" : "accent"),
  since = (at) => Date.now() / 1000 - (at ?? 0);

export default class Usage extends Page {
  init(p, cx) {
    super.init(p, cx);
    this.page = "Usage";
    this.startPage(cx);
    this.startQueues(cx);
    this.startReading(cx);
    this.tab = props()?.tab ?? "limits";
    this.d = {};
    this.items = this.sums = this.mac = null;
    this.keep = `${home()}/.local/share/herdr-modules/claude-usage`;
    this.program = ["/usr/bin/python3", "-I", `${appHome()}/mods/orchestra-usage/usage.py`];
    if (checking()) return;
    cx.spawn(async (cx) => {
      await this.load_(cx);
      await this.byItself(cx);
    });
    cx.timer.every(30000, (cx) =>
      cx.spawn(async (cx) => {
        await this.load_(cx);
        await this.byItself(cx);
      }),
    );
    cx.spawn(async (cx) => {
      for (;;) {
        try {
          await watchFolder(this.keep);
        } catch (_e) {
          await cx.sleep(5000);
        }
        await this.load_(cx);
      }
    }); // the folder comes with the first read
    cx.spawn(async (cx) => {
      for (;;) {
        try {
          const o = await exec("sh", ["-c", STATS], { timeout: 8000 });
          if (o.code === 0) this.mac = o.stdout.trim().split(/\s+/).map(Number);
        } catch (_e) {
          /* shown as a dash */
        }
        cx.notify();
        await cx.sleep(5000);
      }
    });
    cx.spawn(async () => {
      for (;;)
        if ((await nextCommand()) === "esc") {
          this.leave();
          if (props()?.after) openOverlay(props().after);
        }
    });
    this.keys?.focus();
  }
  // Who opened it can ask for its own keys back (`held`: a name in Herdr's shared state), and for something to open
  // after Escape (`after`).
  async close() {
    const { held, overlay } = props() ?? {};
    if (held) {
      if (shared(held)?.id === overlay) setShared(held, null);
      setShared("crew.keys", Date.now());
    }
  }

  async file(name) {
    try {
      return JSON.parse(await readTextFile(`${this.keep}/${name}.json`));
    } catch (_e) {
      return null;
    }
  }
  async load_(cx) {
    const [d, items, sums] = [await this.file("data"), await this.file("items"), await this.file("days")];
    if (d) {
      this.d = d;
      this.readState(d.run, cx);
    }
    this.items = items;
    this.sums = sums;
    cx.notify();
  }
  lent() {
    return this.items && since(this.items.at) < LENT ? this.items : null;
  }
  async byItself(cx) {
    if (!this.reading() && since(Math.max(this.d.at ?? 0, this.d.run?.end ?? 0)) > EVERY)
      this.loads.push(() => this.program_("read", cx));
    if (this.tab === "cost") this.sum(cx);
  }
  // The costs of 30 days: when they are on screen and older than a minute. The very first time takes some seconds.
  sum(cx) {
    if (this.lent() || this.summing || since(this.sums?.at) < 60) return;
    this.summing = true;
    this.loads.push(async () => {
      this.sumBad = await this.program_("days", cx);
      this.summing = false;
    });
  }
  async program_(what, cx) {
    let o;
    try {
      o = await exec(this.program[0], [...this.program.slice(1), what], { timeout: 300000 });
    } catch (e) {
      o = { code: 1, stdout: "", stderr: String(e) };
    }
    await this.load_(cx);
    return o.code === 0 ? null : oneLine(o.stderr || o.stdout) || "no reason given";
  }
  running() {
    const f = this.fetching;
    return f?.start && !f.end && since(f.start) < LIMIT ? f : null;
  }
  readAt() {
    return this.d.at ?? 0;
  }
  nameOf() {
    return "Claude's limits";
  }
  stale() {
    return this.d.error ? [this.d.error, this.d.at] : null;
  }
  async readNow(_page, cx) {
    if (this.tab === "cost") this.sum(cx);
    return this.program_("read", cx);
  }
  key(e, cx) {
    if (e.key === "escape") {
      this.leave();
      cx.stop_propagation();
    }
  }

  title(t, s) {
    return text(t, s, "title").px(16).pt(8).font_semibold();
  }
  bar(t, id, name, n, help) {
    const known = n !== undefined && !Number.isNaN(n);
    return v_flex()
      .id(id)
      .w_full()
      .px(16)
      .py(14)
      .gap(8)
      .child(
        h_flex()
          .w_full()
          .gap(12)
          .items_center()
          .child(text(t, name).flex_1().min_w(0).font_medium())
          .child(text(t, known ? `${n}% used` : "–", "body", n >= 75 ? loud(n) : "muted")),
      )
      .child(
        div()
          .w_full()
          .h(6)
          .rounded(3)
          .bg(t.selected)
          .child(
            div()
              .h_full()
              .rounded(3)
              .bg(t[loud(n ?? 0)])
              .w(`${Math.max(1, Math.min(100, n || 0))}%`),
          ),
      )
      .when(Boolean(help), (el) => el.child(text(t, help, "small", "muted")));
  }
  sumRow(t, id, pic, name, sub, v) {
    return h_flex()
      .id(id)
      .w_full()
      .px(16)
      .py(12)
      .gap(12)
      .items_center()
      .children(pic ? [pic] : [])
      .child(
        v_flex()
          .flex_1()
          .min_w(0)
          .gap(2)
          .child(text(t, name).w_full().truncate().font_medium())
          .when(Boolean(sub), (el) => el.child(text(t, sub, "small", "muted"))),
      )
      .child(text(t, money(v)).flex_none());
  }
  limits(t) {
    const l = this.d.limits ?? [],
      [cpu, mem, disk] = this.mac ?? [],
      bad = this.unread()?.[0];
    return [
      this.title(t, "Claude"),
      l.length
        ? rows(
            t,
            l.map((u) =>
              this.bar(
                t,
                `u-${u.name}`,
                NAMES[u.name] ?? `${u.name}, this week`,
                u.used,
                u.resets && `Starts again ${u.resets}`,
              ),
            ),
          )
        : empty(t, bad ? "Could not read Claude's limits" : "Reading Claude's limits", bad, null, "chart-column"),
      l.length > 0 && text(t, ...this.line()).px(16),
      this.title(t, "This Mac"),
      rows(t, [
        this.bar(t, "m-cpu", "Processor", cpu, "All cores together"),
        this.bar(t, "m-ram", "Memory", mem),
        this.bar(t, "m-disk", "Disk", disk),
      ]),
    ];
  }
  line() {
    const [s, tone] = this.readLine();
    return tone === "blocked"
      ? [s, "small", tone]
      : [`Read ${ago(this.d.at) === "now" ? "just now" : `${ago(this.d.at)} ago`}`, "small", "dim"];
  }
  // Crew's tasks in crew's groups; the first group stands below the day.
  lentCosts(t, l) {
    const groups = new Map();
    for (const x of l.items) groups.set(x.group, [...(groups.get(x.group) ?? []), x]);
    const row = (x) =>
        this.sumRow(
          t,
          `c-${x.id}`,
          x.space ? letters(t, two(x.space), hue(t, x.space)) : x.icon && icon(t, x.icon, 16, "accent"),
          x.name,
          x.sub,
          x.usd,
        ),
      day = this.sumRow(t, "c-day", null, "Everything today", "An estimate at list prices", l.today),
      today = groups.get("Today") ?? [];
    groups.delete("Today");
    const rest = [...groups].flatMap(([name, all]) => [
      this.title(t, name),
      rows(t, all.sort((a, b) => b.usd - a.usd).map(row)),
    ]);
    return [
      this.title(t, "Today"),
      rows(t, [day, ...today.map(row)]),
      ...(rest.length
        ? rest
        : [this.title(t, "Open tasks"), text(t, "No open task has a cost yet", "body", "muted").px(16)]),
    ];
  }
  ownCosts(t) {
    const s = this.sums;
    if (!s)
      return [
        empty(
          t,
          this.sumBad ? "Could not work out the costs" : "Working out the costs",
          this.sumBad ?? "The first time takes some seconds.",
          null,
          "wallet",
        ),
      ];
    return [
      this.title(t, "Claude Code on this Mac"),
      rows(
        t,
        [
          ["today", "Today"],
          ["week", "The last 7 days"],
          ["month", "The last 30 days"],
        ].map(([k, name]) => this.sumRow(t, `s-${k}`, null, name, null, s[k])),
      ),
      text(t, "An estimate at list prices. With a subscription you do not pay this.", "small", "dim").px(16),
      ...(s.models.length
        ? [
            this.title(t, "By model, the last 30 days"),
            rows(
              t,
              s.models.map(([m, v]) => this.sumRow(t, `m-${m}`, null, m, null, v)),
            ),
          ]
        : []),
    ];
  }
  render(_cx) {
    const t = theme(),
      l = this.lent();
    if (this.left) return div();
    const body = this.tab === "limits" ? this.limits(t) : l ? this.lentCosts(t, l) : this.ownCosts(t);
    return v_flex()
      .id("usage")
      .size_full()
      .bg(t.background)
      .text_color(t.foreground)
      .overflow_hidden()
      .when(Boolean(this.keys), (el) => el.track_focus(this.keys))
      .on_key_down((e, cx) => this.key(e, cx))
      .child(
        this.windowHead(
          t,
          ["Usage"],
          [
            segmented(
              t,
              "usage",
              [
                ["limits", "Limits"],
                ["cost", "Cost"],
              ],
              this.tab,
              (v, cx) => {
                this.tab = v;
                if (v === "cost") this.sum(cx);
              },
            ),
            this.refreshButton(t),
          ],
        ),
      )
      .child(
        v_flex()
          .id(`usage-${this.tab}`)
          .flex_1()
          .min_h(0)
          .w_full()
          .overflow_y_scrollbar()
          .items_center()
          .child(
            v_flex()
              .w_full()
              .max_w(896)
              .px(EDGE + 4)
              .pt(16)
              .pb(40)
              .gap(12)
              .children(body.filter(Boolean)),
          ),
      );
  }
}
