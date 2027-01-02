// A page of things that live in another system, such as pull requests or tickets: the list, one of them in full with
// its conversation, and what the user can do to it.
// A module's main.js extends it, names itself in `me`, and runs its own program next to it (outside.py). Every write
// takes two clicks; the program refuses agents.
// Alone it opens as a window or in a tab, and reads by itself while it is on screen. With crew it stands in crew's main
// area, crew reads, and it can also write to the orchestrator.
import { div } from "gpui-kit";
import { h_flex, v_flex, InputState, TextareaState, Textarea } from "gpui-base";
import {
  appHome,
  checking,
  exec,
  home,
  layout,
  nextCommand,
  notify,
  openOverlay,
  props,
  readTextFile,
  run,
  setShared,
  shared,
  theme,
  watchFolder,
  window,
} from "herdr";
import { Forms } from "./forms.js";
import {
  EDGE,
  WIDEST,
  button,
  composer,
  empty,
  group,
  icon,
  loading,
  note,
  parts,
  sendButton,
  spinner,
  tabs,
  tag,
  text,
  under,
} from "./ui.js";
import { clock, cut, day, find, isWeb, oneLine } from "./common.js";

const EVERY = 300,
  // seconds: how old the list gets before the page reads by itself, and after how long a read without an end is dead
  // (the program stops itself after 100)
  LIMIT = 110;
const OPEN = []; // its settings windows that are open: Escape is for them

export class Outside extends Forms {
  // me: { id, title, mod, program, system: "GitHub", thing: "the pull request", icon, none: "No PRs wait for you",
  // placeholder, settings }
  init(p, cx) {
    super.init(p, cx);
    const me = this.me;
    this.role = props()?.role ?? "page";
    this.page = me.title;
    this.block = `page-${me.id}`;
    this.keep = `${home()}/.local/share/herdr-modules/${me.store}`;
    this.program = ["/usr/bin/python3", "-I", `${appHome()}/mods/${me.mod}/${me.program}`];
    this.d = {};
    this.crew = false;
    this.tab = "all";
    this.full = {};
    this.view_ = {};
    this.making = null;
    this.startPage(cx);
    this.startQueues(cx);
    this.field_("search", "Search", () => false);
    this.search.input.on("change", (_e, cx) => cx.notify());
    if (this.role === "settings") return this.startSettings(cx);
    this.startReading(cx);
    this.field_("msg", "Ask the orchestrator about this", (text, cx) => this.send(text, cx));
    this.box = TextareaState.new({ placeholder: "Write here, over several lines if you like", rows: 4 });
    this.who = InputState.new({ placeholder: me.placeholder ?? "" });
    for (const [n, s] of [
      ["box", this.box],
      ["who", this.who],
    ]) {
      s.on("change", (_e, cx) => {
        this.armed = null;
        cx.notify();
      });
      this.watch(n, s);
    }
    if (checking()) return;
    if (props()?.overlay && this.inCrew()) {
      this.leave();
      run(`orchestra.${me.id}`);
      return;
    } // it has a place of its own there
    this.follow_(cx);
    cx.spawn((cx) => this.findCrew(cx));
    cx.timer.every(60000, (cx) => cx.spawn((cx) => this.findCrew(cx)));
    cx.spawn(async (cx) => {
      for (;;) if ((await nextCommand()) === "esc" && !OPEN.length && this.onScreen() && !this.esc(cx)) this.out();
    });
    if (props()?.add) this.add();
    if (props()?.show) this.pick(props().show);
    if (this.onScreen()) this.keys?.focus();
  }

  // ---- where it stands
  inCrew() {
    const body = find(layout(), "crew-body");
    return body && find(body, this.block) ? body : null;
  }
  async findCrew(cx) {
    let on = false;
    try {
      on = (await exec("test", ["-f", `${appHome()}/mods/orchestra/mod.json`], { timeout: 5000 })).code === 0;
    } catch (_e) {
      /* no */
    }
    if (on !== this.crew) {
      this.crew = on;
      cx.notify();
    }
  }
  onScreen() {
    if (this.role === "settings") return OPEN.includes(this);
    const body = this.inCrew();
    return !this.left && (!body || Boolean(props()?.overlay) || body.active === this.block);
  }
  out() {
    if (props()?.overlay) this.leave();
    else if (this.inCrew()) run("orchestra.back");
  } // in a tab of its own the page stays
  // crew asks for one of them to be shown, or for a new one, and gives the keyboard back when one of its windows
  // closes.
  asked() {
    const w = shared("crew.page"),
      k = `${shared("crew.keys")}|${shared(`${this.me.mod}.keys`)}|${this.onScreen()}`;
    if (k !== this.keyAt) {
      this.keyAt = k;
      this.wanted.push((cx) =>
        cx.timer.after(150, () => {
          if (this.onScreen() && !OPEN.length && !this.typing) this.keys?.focus();
        }),
      );
    }
    if (w?.page !== this.page || w.at === this.askedAt) return;
    this.askedAt = w.at;
    const more = Date.now() - w.at < 10000 ? (w.more ?? {}) : {};
    this.menuAt = null;
    this.reset();
    this.finding = this.typing = false;
    if (more.show) {
      this.pick(more.show);
      this.tab = "all";
      this.wanted.push(async () => this.search.input.set_value(""));
    }
    if (more.add) this.add();
  }

  // ---- its settings: in crew's window when crew is there, else in one of its own
  openSettings() {
    openOverlay({ mod: this.me.mod, kind: "dialog", width: 880, props: { role: "settings" } });
  }
  startSettings(cx) {
    this.typed = (_n, on) => {
      this.typing = on;
    };
    this.startForms(
      checking()
        ? []
        : [
            {
              id: this.me.id,
              title: this.me.title,
              icon: this.me.icon,
              read: [...this.program, "form"],
              save: [...this.program, "act", "-", "settings"],
            },
          ],
    );
    if (checking()) return;
    OPEN.push(this);
    this.keys?.focus();
    cx.spawn(async (cx) => {
      for (;;)
        if ((await nextCommand()) === "esc" && OPEN.at(-1) === this) {
          if (this.search.input.value()) this.search.input.set_value("");
          else this.leave();
          cx.notify();
        }
    });
  }
  async close() {
    const n = OPEN.indexOf(this);
    if (n >= 0) OPEN.splice(n, 1);
    if (this.role === "settings") {
      setShared(`${this.me.mod}.keys`, Date.now());
      await this.flush();
    }
  }

  // ---- reading
  async load_(cx) {
    try {
      const d = JSON.parse(await readTextFile(`${this.keep}/data.json`));
      if (d) {
        this.d = d;
        this.readState(d.run, cx);
      }
    } catch (_e) {
      /* not read yet, or being written */
    }
    cx.notify();
  }
  follow_(cx) {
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
  }
  // Crew reads for it, except the very first time.
  async byItself(cx) {
    await this.findCrew(cx);
    const last = Math.max(this.d.at ?? 0, this.d.run?.end ?? 0, this.tried ?? 0),
      now = Date.now() / 1000;
    if (
      this.reading() ||
      !this.onScreen() ||
      window()?.visible === false ||
      (this.crew && this.inCrew() ? last > 0 : now - last < EVERY)
    )
      return;
    this.tried = now;
    try {
      await exec(this.program[0], [...this.program.slice(1), "read"], { timeout: LIMIT * 1000 });
    } catch (_e) {
      /* data.json says why */
    }
    await this.load_(cx);
  }
  running() {
    const f = this.fetching;
    return f?.start && !f.end && Date.now() / 1000 - f.start < LIMIT ? f : null;
  }
  readAt() {
    return this.d.at ?? 0;
  }
  nameOf() {
    return this.me.system;
  }
  stale() {
    if (this.d.error) return [`Could not load ${this.me.system}: ${this.d.error}`, this.d.at];
    const f = this.fetching;
    return f?.start && (f.dead || (!f.end && Date.now() / 1000 - f.start >= LIMIT))
      ? ["The last read stopped half-way", this.d.at || null]
      : null;
  }
  // The list, and what is open. Returns what went wrong that data.json does not say.
  async readNow(_page, cx) {
    const began = Date.now() / 1000,
      r = this.current(),
      item = r ? this.reload_(r) : null;
    let o;
    try {
      o = await exec(this.program[0], [...this.program.slice(1), "read"], { timeout: 2 * LIMIT * 1000 });
    } catch (e) {
      o = { code: 1, stdout: "", stderr: String(e) };
    }
    await this.load_(cx);
    const bad = await item;
    cx.notify();
    if (o.code !== 0 && !(this.d.error && this.d.run?.end >= began))
      return `The read did not finish: ${oneLine(o.stderr || o.stdout) || "no reason given"}`;
    return bad ? `Could not read ${r.num} again: ${bad}` : null;
  }
  async json(args) {
    try {
      const o = await exec(this.program[0], [...this.program.slice(1), ...args], { timeout: 100000 });
      return o.code === 0 ? JSON.parse(o.stdout) : { error: oneLine(o.stderr || o.stdout) || "no reason given" };
    } catch (e) {
      return { error: String(e) };
    }
  }
  forItem() {
    return [];
  } // more arguments to read this one
  load(r) {
    this.full[r.id] = { ...(this.full[r.id] ?? {}), loading: true };
    this.loads.push(() => this.reload_(r));
  }
  // Reads it again now. What was read before stays when this fails. Returns the reason.
  async reload_(r) {
    const old = this.full[r.id];
    this.full[r.id] = { ...(old ?? {}), loading: true };
    this.again?.(r);
    const got = await this.json(["show", "--json", ...this.forItem(r), "--", r.id]);
    this.full[r.id] = got.error && old?.md !== undefined ? { ...old, loading: false, error: got.error } : got;
    return got.error ?? null;
  }
  more(r) {
    if (!this.full[r.id]) this.load(r);
    return this.full[r.id];
  }

  // ---- writing
  act(r, action, more = {}) {
    if (this.busy) return this.wait();
    const ref = more.create ?? r.id,
      text = more.text ?? "";
    this.busy = more.label ?? "Working";
    this.wanted.push(async (cx) => {
      let o;
      try {
        o = await exec(
          this.program[0],
          [
            ...this.program.slice(1),
            "act",
            `--text=${text}`,
            `--value=${more.value ?? ""}`,
            ...(r ? this.forAct(r) : []),
            "--",
            ref,
            action,
          ],
          { timeout: 100000 },
        );
      } catch (e) {
        o = { code: 1, stderr: String(e), stdout: "" };
      }
      this.busy = null;
      if (o.code !== 0) {
        notify({
          title: `${more.label ?? action}: it did not work`,
          body: oneLine(o.stderr || o.stdout),
          level: "error",
        });
        if (r) this.load(r);
        return;
      }
      notify({ title: more.create ? `Created ${o.stdout.trim()}` : `${more.label ?? action}: done` });
      if (text) this.box.set_value("");
      if (more.create) this.making = null;
      else {
        this.compose = { id: null, mode: "main", line: null };
        if (["comment", "changes", "approve", "line"].includes(action)) this.view_[r.id] = "talk";
        this.load(r);
      }
      this.wanted.push(async (cx) => {
        await exec(this.program[0], [...this.program.slice(1), "read", "--fresh"], { timeout: 2 * LIMIT * 1000 }).catch(
          () => null,
        );
        await this.load_(cx);
      });
    });
  }
  forAct() {
    return [];
  }
  send(text, cx) {
    const r = this.current();
    cx.spawn(async (cx) => {
      let o;
      try {
        o = await exec(`${home()}/.crew/bin/crew`, ["say", ...(r ? ["--about", this.about(r)] : []), "--", text], {
          timeout: 120000,
        });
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

  // ---- the keys
  fields() {
    return ["msg", "box", "who"];
  }
  esc(cx) {
    if (!this.menuAt && this.typing) {
      this.msg.input.blur();
      this.box.blur?.();
      this.who.blur?.();
      this.typing = false;
      this.keys?.focus();
      cx.notify();
      return true;
    }
    if (!this.menuAt && this.making) {
      this.making = null;
      cx.notify();
      return true;
    }
    return super.esc(cx);
  }
  pick(id) {
    if (this.at[this.page] !== id) {
      this.at[this.page] = id;
      this.setMode({ id }, "main");
      this.msg.input.set_value("");
    }
    this.closed[this.page] = false;
  }
  add() {}

  // ---- what is open
  viewOf(r) {
    return this.view_[r.id] ?? "text";
  }
  tabsFor(_r, f) {
    return [
      ["text", "Description"],
      ["talk", "Conversation", f?.talk?.length],
    ];
  }
  talk(t, r, f) {
    if (!f.talk?.length) return this.say(t, "Nobody has written anything yet.");
    return v_flex()
      .w_full()
      .flex_none()
      .gap(14)
      .children(
        f.talk.map((c, n) =>
          h_flex()
            .w_full()
            .gap(10)
            .items_start()
            .child(this.avatar(c.name, 24))
            .child(
              v_flex()
                .flex_1()
                .min_w(0)
                .gap(4)
                .child(
                  h_flex()
                    .w_full()
                    .gap(6)
                    .items_center()
                    .child(text(t, c.name).flex_none().font_semibold())
                    .child(text(t, `${day(c.ts)} ${clock(c.ts)}`, "meta", "muted").flex_none())
                    .when(Boolean(c.tag), (el) =>
                      el.child(
                        tag(
                          t,
                          c.tag,
                          c.tag === "Approved" ? "ansi2" : /changes|Customer/.test(c.tag) ? "working" : "muted",
                        ),
                      ),
                    ),
                )
                .when(Boolean(c.md), (el) => el.child(this.md(t, `t-${r.id}-${n}`, c.md))),
            ),
        ),
      );
  }
  body(t, r, f, tab) {
    return tab === "talk" && f.talk ? this.talk(t, r, f) : this.md(t, `f-${r.id}`, f.md || "*No description*");
  }
  detail(t, r) {
    const opts = this.crew ? this.choices(r) : [],
      f = this.more(r),
      me = this.me,
      tab = this.viewOf(r),
      facts = [...(r.facts ?? []), ...(f?.facts ?? [])];
    const body =
      f.md === undefined && f.loading
        ? loading(t, me.thing)
        : f.md === undefined && f.error
          ? text(t, `Could not load the text. ${cut(f.error, 160)}`, "body", "blocked")
          : this.body(t, r, f, tab);
    return v_flex()
      .flex_1()
      .min_h(0)
      .w_full()
      .child(
        this.itemHead(
          t,
          r,
          r.title,
          r.from,
          isWeb(r.url)
            ? [
                button(t, "open-url", `Open in ${me.system}`, () => exec("open", [r.url]), {
                  icon: "external-link",
                  small: true,
                }),
              ]
            : [],
          this.picOf(t, r),
        ),
      )
      .child(
        v_flex()
          .id(`detail-${r.id}`)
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
              .when(facts.length > 0, (el) =>
                el.child(
                  h_flex()
                    .w_full()
                    .flex_none()
                    .flex_wrap()
                    .gap(24)
                    .children(
                      facts.map(([k, v]) =>
                        v_flex()
                          .flex_none()
                          .gap(1)
                          .child(text(t, k, "small", "muted"))
                          .child(
                            text(
                              t,
                              v,
                              "body",
                              /failed|requested/i.test(v)
                                ? "blocked"
                                : /passed|Approved/.test(v)
                                  ? "ansi2"
                                  : "foreground",
                            ),
                          ),
                      ),
                    ),
                ),
              )
              .child(
                parts(t, "v", this.tabsFor(r, f), tab, (id) => {
                  this.view_[r.id] = id;
                }),
              )
              .when(Boolean(f.error && f.md !== undefined), (el) =>
                el.child(
                  text(t, `Could not refresh this. ${cut(f.error, 160)}. The text below is older.`, "small", "blocked"),
                ),
              )
              .child(body)
              .when(opts.length > 0 && this.mode(r) === "main", (el) =>
                el.child(this.section(t, "Hand it to a worker", this.options(t, r, opts))),
              ),
          ),
      )
      .children([this.actions(t, r, f), this.composer(t, r, f)].filter(Boolean));
  }
  // The actions, pinned below the text: the main one first, the rare ones in the menu, what cannot be taken back last
  // and apart.
  bar(t, ...kids) {
    return h_flex()
      .w_full()
      .flex_none()
      .px(EDGE)
      .py(8)
      .gap(8)
      .flex_wrap()
      .items_center()
      .border_t(1)
      .border_color(t.border)
      .children(kids.filter(Boolean));
  }
  doing(t) {
    return (
      this.busy &&
      h_flex()
        .flex_1()
        .min_w(0)
        .justify_end()
        .gap(8)
        .items_center()
        .child(spinner(t))
        .child(text(t, `${this.busy}…`, "small", "muted"))
    );
  }
  go_(t, r, k, label, sure, action, more = {}, look) {
    return this.twice(t, `${k}-${r.id}`, label, sure, () => this.act(r, action, { label, ...more }), look);
  }
  row_(r, k, label, sure, action, more = {}) {
    return { id: k, label, sure, danger: more.danger, act: () => this.act(r, action, { label, ...more }) };
  }

  // The box at the bottom: to the orchestrator when there is one, or straight to the other system.
  // writes(r, f, text, mode): what the chosen mode sends: { name, label, sure, action, more, hint, warn, short };
  // `name` is the word on its tab.
  composer(t, r, f) {
    const ok = this.ready(f);
    if (!ok && !this.crew) return null;
    const chosen = this.mode(r),
      mode = chosen === "main" && !this.crew ? "comment" : chosen,
      said = this.box.value().trim(),
      w = mode === "main" ? null : this.writes(r, f, said, mode);
    const modes = [
      ...(this.crew ? [["main", "Orchestrator"]] : []),
      ...(ok ? [["comment", this.writes(r, f, said, "comment").name]] : []),
      ...(w && mode !== "comment" ? [[mode, w.name]] : []),
    ];
    const to =
      modes.length > 1 &&
      tabs(t, "mode", modes, mode, (m) => this.setMode(r, m, m === "line" ? this.compose.line : null));
    if (!w) return this.dock(t, this.box_(t, "msg", [to || text(t, "To the orchestrator", "small", "muted").px(6)]));
    const id = `send-${mode}-${r.id}`,
      asks = this.asks(id),
      send = under(
        id,
        sendButton(
          t,
          id,
          (cx) =>
            this.arm(id, cx, () =>
              this.act(r, w.action, { text: w.more?.value === said ? "" : said, label: w.label, ...w.more }),
            ),
          !(said || w.empty) || this.busy,
          w.label,
          asks,
        ),
        asks && note(t, w.sure),
        null,
      );
    return this.dock(
      t,
      w.hint &&
        text(t, w.hint, "small", w.warn ? "working" : "muted")
          .w_full()
          .px(4),
      composer(
        t,
        this.focus_ === "box",
        Textarea.new(this.box)
          .w_full()
          .h(w.short ? 32 : 84)
          .px(6)
          .py(4)
          .border(0)
          .bg(t.raised)
          .text_size(14)
          .text_color(t.foreground),
        [
          to || text(t, w.name, "small", "muted").px(6),
          mode !== "comment" &&
            this.button(
              t,
              "cancel-mode",
              "Cancel",
              () => {
                this.box.set_value("");
                this.setMode(r, "main");
              },
              { small: true, kind: "quiet" },
            ),
        ].filter(Boolean),
        [text(t, asks ? "" : w.label, "small", "muted").flex_none(), send],
      ),
    );
  }

  // ---- the page
  toolbar(t) {
    const choices = this.tabs(),
      now = choices.find(([v]) => v === this.tab) ?? choices[0],
      tight = this.paired || this.wide < 620,
      all = now[0] === "all";
    const list = [
      this.menuButton(
        t,
        "tab",
        all ? (tight ? "" : "Filter") : cut(now[1], tight ? 12 : 24),
        choices.map(([id, label, n]) => ({
          id,
          label,
          sub: String(n),
          on: id === now[0],
          act: () => {
            this.tab = id;
          },
        })),
        { icon: "filter", width: 240, tip: "Choose what to show" },
      ),
      this.addButton?.(t, tight),
      this.me.settings &&
        !(this.crew && this.inCrew()) &&
        button(t, "settings-open", "", () => this.openSettings(), {
          icon: "settings",
          tip: "Settings",
          name: "Settings",
        }),
      this.refreshButton(t),
    ];
    return this.toolbar_(t, list, this.readLine(), Boolean(this.making) && this.maker(t));
  }
  page_(t) {
    this.asked();
    const groups = new Map();
    for (const x of this.rows().filter((x) => (this.tab === "all" || x.tab === this.tab) && this.hit(x.title, x.words)))
      groups.set(x.group, [...(groups.get(x.group) ?? []), x]);
    this.list = [...groups.values()].flat();
    const r = this.current(),
      q = this.query();
    this.pairs(r);
    const list = this.listPane(
      this.toolbar(t),
      v_flex()
        .id(`list-${this.page}`)
        .flex_1()
        .min_h(0)
        .w_full()
        .px(12)
        .pb(20)
        .gap(1)
        .overflow_y_scrollbar()
        .when(!this.list.length, (el) =>
          el.child(
            v_flex()
              .w_full()
              .flex_1()
              .min_h(240)
              .child(
                this.reading()
                  ? h_flex().size_full().justify_center().child(loading(t, this.me.many))
                  : empty(
                      t,
                      q ? `No match for “${cut(this.search.input.value().trim(), 40)}”` : this.me.none,
                      q ? "" : "New ones show up here by themselves.",
                      q && button(t, "no-filter", "Clear the search", (cx) => this.noFilter(cx)),
                      this.me.icon,
                    ),
              ),
          ),
        )
        .children(
          [...groups].flatMap(([name, l], n) => [
            div()
              .w_full()
              .flex_none()
              .px(12)
              .pt(n ? 16 : 4)
              .pb(4)
              .child(group(t, name, l.length)),
            ...l.map((x) => this.line(t, x, x === r, this.picOf(t, x), () => this.pick(x.id))),
          ]),
        ),
    );
    return this.frame_(t, list, r && this.detail(t, r), [
      props()?.overlay &&
        div()
          .w_full()
          .flex_none()
          .pb(12)
          .child(this.windowHead(t, [this.page])),
    ]);
  }
  picOf(t) {
    return icon(t, this.me.icon, 16);
  }
  render(_cx) {
    const t = theme();
    return this.left ? div() : this.role === "settings" ? this.settingsWindow(t) : this.page_(t);
  }
}
