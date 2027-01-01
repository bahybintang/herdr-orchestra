// The tree of the sidebar, after T3 Code's sidebar "grouped by project": the orchestrator, then every space with its
// tasks and tabs under it, and at the bottom what waits for its turn.
import { div } from "gpui-kit";
import { ScrollHandle, h_flex, v_flex } from "gpui-base";
import { appHome, checking, focused, openOverlay, panes, readTextFile, run, shared, spaces } from "herdr";
import { SpaceList, markFill } from "./spaces.js";
import { R, button, icon, letters, spinner, text } from "./ui.js";
import {
  HOME,
  LOOK,
  WORK,
  ago,
  fold,
  go,
  money,
  narrow,
  oneLine,
  place,
  quiet,
  show,
  tabName,
  toMain,
  two,
  view,
} from "./util.js";

const plain = (b) => (b && !["main", "master", "HEAD", "(detached)"].includes(b) ? b : null);

export class Tree extends SpaceList {
  constructor(cx, persist) {
    super(cx, persist);
    this.data = { tasks: [], main: null, max: 10 };
    this.costs = null;
    this.scroll = ScrollHandle.new();
    try {
      this.shut = new Set(JSON.parse(localStorage.getItem("groups.shut") ?? "[]"));
    } catch {
      this.shut = new Set();
    }
    if (persist && !checking() && localStorage.getItem("groups.shut") == null)
      cx.spawn(async (cx) => {
        // folded under the mod's old name: an update left it here
        let was;
        try {
          was = JSON.parse(await readTextFile(`${appHome()}/data/orchestra-side/moved.json`))?.["groups.shut"];
          for (const x of JSON.parse(was)) this.shut.add(x);
        } catch {
          return;
        }
        localStorage.setItem("groups.shut", was);
        cx.notify();
      });
  }

  // Going to another tab, or putting the cursor back in one, leaves the orchestrator's chat. A page stays until the tab
  // changes.
  watchView() {
    const at = focused(),
      tab = at?.tab ?? null,
      main = this.data.main?.terminal;
    if (
      (tab && this.tab && tab !== this.tab) ||
      (view() === HOME && main && this.was === main && at?.pane && at.terminal !== main)
    )
      show(WORK);
    if (tab) this.tab = tab;
    this.was = at?.terminal ?? null;
  }

  // The orchestrator: one card, three lines.
  card(t, id, on, { pic, name, state, title, bold, act }) {
    return v_flex()
      .id(id)
      .w_full()
      .flex_none()
      .px(10)
      .py(8)
      .gap(2)
      .rounded(R.control)
      .cursor_pointer()
      .when(on, (el) => el.bg(t.selected))
      .when(!on, (el) => el.hover((s) => s.bg(t.hover)))
      .on_click(act)
      .child(
        h_flex()
          .w_full()
          .h(20)
          .gap(10)
          .items_center()
          .child(pic)
          .child(text(t, name).flex_1().min_w(0).truncate().font_medium())
          .child(state),
      )
      .child(
        text(t, title, "small", bold ? "foreground" : "muted")
          .w_full()
          .pl(26)
          .truncate(),
      );
  }
  // One thing in a space, in two lines that start below the space's name: what and in what state, then where.
  line(t, id, on, { title, bold, state, said, where, wherePic, end, act, menu, tip }) {
    return v_flex()
      .id(id)
      .w_full()
      .flex_none()
      .pl(36)
      .pr(10)
      .py(5)
      .rounded(R.control)
      .cursor_pointer()
      .when(on, (el) => el.bg(t.selected))
      .when(!on, (el) => el.hover((s) => s.bg(t.hover)))
      .on_click(act)
      .when(Boolean(tip), (el) => el.tooltip(tip))
      .on_mouse_down("right", (_e, cx) => {
        cx.stop_propagation();
        menu?.();
      })
      .child(
        h_flex()
          .w_full()
          .h(22)
          .gap(8)
          .items_center()
          .child(
            text(t, title, "body", bold || on ? "foreground" : "muted")
              .flex_1()
              .min_w(0)
              .truncate()
              .font_medium(),
          )
          .child(state),
      )
      .child(
        h_flex()
          .w_full()
          .h(17)
          .gap(6)
          .items_center()
          .children(wherePic ? [icon(t, wherePic, 12, "dim")] : [])
          .children(said ? [text(t, said[0], "small", said[1]).flex_none().font_medium()] : [])
          .child(
            text(t, where ?? "", "small", "dim")
              .flex_1()
              .min_w(0)
              .truncate(),
          )
          .when(Boolean(end), (el) => el.child(text(t, end, "small", "dim").flex_none())),
      );
  }
  // The state: a sign or the time at the right of the title, and its word in the line below, so that the title has the
  // room.
  state(t, x) {
    const [, tone, pic] = LOOK[x.group] ?? LOOK.idle;
    if (x.group === "working")
      return quiet(x)
        ? icon(t, "clock", 14, "working")
        : h_flex()
            .flex_none()
            .gap(4)
            .items_center()
            .child(spinner(t, 13))
            .child(text(t, ago(x.since), "small", tone).font_medium());
    if (x.group === "needs" || x.group === "review") return icon(t, pic, 14, tone);
    return text(t, x.group === "queued" ? "" : ago(x.since), "small", "dim").flex_none();
  }

  task(t, x, at) {
    const { w, tab, pane, n } = at ?? {},
      cost = this.costs?.tasks?.[x.id],
      branch = plain(pane?.branch),
      on = this.here?.terminal !== undefined && this.here?.terminal === x.terminal;
    return this.line(t, `x-${x.id}`, on, {
      state: this.state(t, x),
      said: quiet(x)
        ? [`Quiet ${ago(x.wrote)}`, "working"]
        : ["needs", "review"].includes(x.group)
          ? LOOK[x.group]
          : null,
      title: x.title,
      bold: x.group === "needs" || x.group === "review",
      wherePic: quiet(x) || ["needs", "review"].includes(x.group) ? null : branch ? "git-branch" : "ticket",
      where: [!w && x.customer, x.id, branch, ...(x.tags ?? []), n > 1 && `${n} panes`].filter(Boolean).join(" · "),
      end: cost >= 0.01 ? money(cost) : null,
      tip: x.now ? oneLine(x.now).slice(0, 240) : undefined,
      act: () => (x.terminal ? go(x) : null),
      menu: tab && (() => this.tabMenu(w, tab)),
    });
  }
  own(t, { w, tab, ps }) {
    const p = ps[0],
      g = this.git[JSON.stringify([w.machine ?? null, p.cwd ?? w.folder])],
      branch = plain(p.branch),
      move = [g?.ahead > 0 && `↑${g.ahead}`, g?.behind > 0 && `↓${g.behind}`].filter(Boolean).join(" "),
      st = p.status;
    const state =
      st === "working"
        ? spinner(t, 13)
        : st === "blocked"
          ? icon(t, LOOK.needs[2], 13, LOOK.needs[1])
          : st === "done"
            ? icon(t, "circle-check", 13, "done")
            : icon(t, p.program?.agent ? "sparkles" : "terminal", 13, "dim");
    return this.line(t, `p-${tab.id}`, this.here?.tab === tab.id, {
      state,
      title: tabName(tab, ps, this.data.tasks),
      bold: st === "blocked",
      wherePic: branch ? "git-branch" : "folder",
      where: [branch ?? place(p.cwd ?? w.folder), ps.length > 1 && `${ps.length} panes`].filter(Boolean).join(" · "),
      end: move || null,
      act: () => {
        run("space.select", { id: w.id });
        run("tab.select", { id: tab.id });
        show(WORK);
      },
      menu: () => this.tabMenu(w, tab),
    });
  }
  tabMenu(w, tab) {
    openOverlay({ mod: "orchestra-side", kind: "popup", width: 220, props: { menu: "tab", tab: tab.id, space: w.id } });
  }
  spaceMenu(w) {
    openOverlay({ mod: "orchestra-side", kind: "popup", width: 220, props: { menu: "space", space: w.id } });
  }

  // ---- a space
  // What is in it: how many need the user, work and are done.
  counts(list) {
    const of = (g, st) => list.filter((r) => (r.k ? r.k.group === g : r.own.ps.some((p) => p.status === st))).length;
    return [
      ["needs", of("needs", "blocked")],
      ["working", of("working", "working")],
      ["review", of("review", "done")],
    ].filter(([, n]) => n);
  }
  said(list) {
    const word = {
      needs: (n) => `${n} need${n === 1 ? "s" : ""} you`,
      working: (n) => `${n} working`,
      review: (n) => `${n} done`,
    };
    return this.counts(list)
      .map(([g, n]) => word[g](n))
      .join(", ");
  }
  // Its name opens and closes it. Closed it says what is inside, and first what needs the user.
  folder(t, { w, list, tree }) {
    const id = `s-${w.id}`,
      shut = this.shut.has(id),
      n = shut ? this.counts(list) : [],
      here = shut && this.here && list.some((r) => (r.own ?? r.at)?.tab?.id === this.here.tab);
    return h_flex()
      .id(id)
      .w_full()
      .flex_none()
      .h(32)
      .pl(tree ? 24 : 10)
      .pr(10)
      .gap(10)
      .items_center()
      .rounded(R.control)
      .cursor_pointer()
      .role("button")
      .when(here, (el) => el.bg(t.selected))
      .when(!here, (el) => el.hover((s) => s.bg(t.hover)))
      .when(this.drag?.id === w.id && this.drag.over && this.drag.over !== w.id, (el) => el.opacity(0.5))
      .on_mouse_down("left", () => {
        this.drag = { id: w.id, over: null };
      })
      .on_mouse_down("right", (_e, cx) => {
        cx.stop_propagation();
        this.spaceMenu(w);
      })
      .on_click((_e, cx) => {
        this.flip(id);
        cx.notify();
      })
      .when(shut && n.length > 0, (el) => el.tooltip(this.said(list)))
      .child(tree ? icon(t, "git-branch", 16) : letters(t, two(w.name), markFill(t, this.fills[w.id])))
      .child(text(t, w.name).flex_1().min_w(0).truncate().font_medium())
      .children(
        n.map(([g, c]) =>
          h_flex()
            .flex_none()
            .gap(3)
            .items_center()
            .child(icon(t, LOOK[g][2], 13, LOOK[g][1]))
            .child(text(t, String(c), "small", LOOK[g][1]).font_medium()),
        ),
      )
      .children(shut && !n.length && list.length ? [text(t, String(list.length), "small", "dim").flex_none()] : [])
      .child(icon(t, shut ? "chevron-right" : "chevron-down", 14, "dim"));
  }
  flip(id) {
    if (this.shut.has(id)) this.shut.delete(id);
    else this.shut.add(id);
    this.save("groups.shut", [...this.shut]);
  }

  // Dragging a space's name moves it among those of its machine. The line shows where it will land: above the space, or
  // below its last row.
  place_(t, el, w, first, last) {
    const d = this.drag,
      sp = this.sp,
      from = d ? sp.findIndex((s) => s.id === d.id) : -1,
      at = sp.findIndex((s) => s.id === w.id),
      over = d?.over === w.id && from !== at,
      up = from > at;
    return div()
      .w_full()
      .flex_none()
      .relative()
      .when(over && (up ? first : last), (b) =>
        b.child(
          div()
            .absolute()
            .left(0)
            .right(0)
            .h(2)
            .rounded(1)
            .bg(t.accent)
            .when(up, (l) => l.top(0))
            .when(!up, (l) => l.bottom(0)),
        ),
      )
      .on_mouse_move((e, cx) => {
        if (!this.drag) return;
        const same = (sp[from]?.machine ?? null) === (w.machine ?? null),
          to = same ? w.id : null;
        if (this.drag.over !== to) {
          this.drag.over = to;
          cx.notify();
        }
      })
      .on_mouse_up("left", (_e, cx) => {
        const g = this.drag;
        this.drag = null;
        if (g?.over && g.over === w.id && g.id !== w.id) {
          const index = spaces().findIndex((s) => s.id === w.id);
          if (index >= 0) run("space.move", { id: g.id, index: index + 1 });
        }
        cx.notify();
      })
      .child(el);
  }
  // Worktrees stand below the space of their repo.
  inOrder(sp) {
    const all = panes(),
      git = (w) => {
        const tabs = new Set((w.tabs ?? []).map((x) => x.id));
        return this.git[
          JSON.stringify([w.machine ?? null, all.find((p) => tabs.has(p.tab) && p.cwd)?.cwd ?? w.folder])
        ];
      },
      list = sp.map((w) => ({ w, g: git(w) })),
      main = (r) =>
        r.g?.linked &&
        list.find(
          (m) => m.g && !m.g.linked && m.g.repo === r.g.repo && (m.w.machine ?? null) === (r.w.machine ?? null),
        );
    return list
      .filter((r) => !main(r))
      .flatMap((r) => [r, ...list.filter((k) => main(k) === r).map((k) => ({ ...k, tree: true }))]);
  }

  main(t) {
    const m = this.data.main,
      here = view() === HOME,
      busy = m?.status === "working",
      asks = m?.status === "blocked";
    if (m?.wrote && (here || this.seen === undefined)) this.seen = m.wrote;
    const news = !here && !busy && (m?.wrote ?? 0) > this.seen; // it said something the user has not opened
    const state = !m
      ? text(t, shared("crew.pages")?.length ? "Not running" : "Not set up yet", "small", "dim")
      : busy
        ? h_flex()
            .gap(5)
            .items_center()
            .child(spinner(t, 13))
            .child(text(t, "Working", "small", "ansi4").font_medium())
        : asks
          ? h_flex()
              .gap(5)
              .items_center()
              .child(icon(t, LOOK.needs[2], 13, LOOK.needs[1]))
              .child(text(t, "Needs you", "small", LOOK.needs[1]).font_medium())
          : news
            ? text(t, "New reply", "small", "ansi2").font_medium()
            : text(t, m.wrote ? ago(m.wrote) : "", "small", "dim");
    if (narrow())
      return this.cell(
        t,
        "main-agent",
        here,
        icon(t, "diamond", 18, "accent"),
        asks ? "needs" : busy ? "working" : news ? "review" : null,
        "Orchestrator",
        () => toMain(m),
      );
    return this.card(t, "main-agent", here, {
      pic: icon(t, "diamond", 16, "accent"),
      name: "Orchestrator",
      state,
      title: m?.said ? oneLine(m.said) : "Ask it anything",
      bold: news || asks || here,
      act: () => toMain(m),
    });
  }

  group(t, id, name, list) {
    if (!list.length) return [];
    const shut = this.shut.has(id);
    return [
      h_flex()
        .id(`g-${id}`)
        .w_full()
        .flex_none()
        .h(32)
        .px(10)
        .gap(8)
        .items_center()
        .rounded(R.control)
        .cursor_pointer()
        .hover((s) => s.bg(t.hover))
        .on_click((_e, cx) => {
          this.flip(id);
          cx.notify();
        })
        .child(text(t, name, "small", "muted").flex_1().font_medium())
        .child(text(t, String(list.length), "small", "dim"))
        .child(icon(t, shut ? "chevron-right" : "chevron-down", 14, "dim")),
      ...(shut ? [] : list),
    ];
  }

  // Only icons: the letters of a space with a sign for what is most urgent in it.
  cell(t, id, on, pic, state, tip, act, menu) {
    return h_flex()
      .id(id)
      .size(36)
      .flex_none()
      .relative()
      .items_center()
      .justify_center()
      .rounded(R.control)
      .cursor_pointer()
      .role("button")
      .accessibility_label(tip)
      .tooltip(tip)
      .when(on, (el) => el.bg(t.selected))
      .when(!on, (el) => el.hover((s) => s.bg(t.hover)))
      .on_click(act)
      .on_mouse_down("right", (_e, cx) => {
        cx.stop_propagation();
        menu?.();
      })
      .child(pic)
      .when(Boolean(state), (el) =>
        el.child(
          div()
            .absolute()
            .top(3)
            .right(3)
            .size(8)
            .rounded_full()
            .border(1)
            .border_color(t.chrome)
            .bg(t[LOOK[state]?.[1]] ?? t.dim),
        ),
      );
  }
  rail(t, folders) {
    const act = (id, pic, tip, does) => button(t, id, "", does, { icon: pic, kind: "quiet", tip });
    return v_flex()
      .size_full()
      .min_h(0)
      .gap(2)
      .items_center()
      .bg(t.chrome)
      .child(act("side-open", "sidebar", "Show the names", () => fold()))
      .child(act("search", "search", "Search", () => this.find()))
      .child(act("new", "compose", "New tab, agent or space", () => this.fresh()))
      .child(
        v_flex()
          .id("list")
          .flex_1()
          .min_h(0)
          .w_full()
          .gap(2)
          .pt(6)
          .items_center()
          .overflow_y_scroll()
          .child(this.main(t))
          .children(
            folders.map(({ w, list }) => {
              const said = this.said(list);
              return this.cell(
                t,
                `c-${w.id}`,
                Boolean(this.here && w.active),
                letters(t, two(w.name), markFill(t, this.fills[w.id]), 22),
                this.counts(list)[0]?.[0],
                said ? `${w.name}: ${said}` : w.name,
                () => {
                  run("space.select", { id: w.id });
                  show(WORK);
                },
                () => this.spaceMenu(w),
              );
            }),
          ),
      );
  }
  find() {
    openOverlay({ mod: "orchestra", kind: "dialog", width: 620, height: 480, props: { role: "search" } });
  }
  fresh() {
    openOverlay({ mod: "new-menu", kind: "popup", width: 260, height: 500 });
  }

  // Another machine that cannot be used as it is: what to do, only while it is so.
  troubles(t) {
    const names = [...new Set([...this.machines.map((m) => m.name), ...Object.keys(this.reconnecting)])].sort();
    return names.flatMap((name) => {
      const repair = this.reconnecting[name],
        m = this.machines.find((k) => k.name === name) ?? repair?.machine,
        login = m?.state === "needs_login" ? `hc machine login ${name}` : null,
        rebuilt = this.rebuilt(m) || Boolean(repair),
        stops = m?.keeps_running_after_logout === false,
        away = m && m.state !== "connected" && !login && !rebuilt;
      if (!login && !rebuilt && !stops && !away) return [];
      const [said, act] = login
        ? [
            `needs a login. Run ${login}`,
            button(
              t,
              `login-${name}`,
              this.copied === login ? "Copied" : "Copy",
              (cx) => {
                cx.write_to_clipboard(login);
                this.copied = login;
              },
              { small: true },
            ),
          ]
        : rebuilt
          ? [
              repair?.error || "was rebuilt or replaced",
              button(t, `connect-${name}`, repair?.busy ? "Connecting…" : "Connect", (cx) => this.reconnect(m, cx), {
                small: true,
                off: repair?.busy,
              }),
            ]
          : stops
            ? [
                "stops its agents when you disconnect",
                button(
                  t,
                  `stops-${name}`,
                  "Fix",
                  () => openOverlay({ mod: "orchestra-machine-add", kind: "dialog", width: 560 }),
                  { small: true },
                ),
              ]
            : [`is ${(m.state ?? "asleep").replace(/_/g, " ")}`, null];
      return [
        h_flex()
          .id(`machine-${name}`)
          .w_full()
          .flex_none()
          .px(10)
          .py(6)
          .gap(8)
          .items_center()
          .child(icon(t, "server", 14, away ? "dim" : "working"))
          .child(text(t, `${name} ${said}`, "small", "muted").flex_1().min_w(0))
          .children(act ? [act] : []),
      ];
    });
  }

  render(t) {
    this.watchView();
    const sp = (this.sp = spaces()),
      all = panes(),
      scope = sp.find((s) => s.id === shared("crew.scope")) ?? null,
      tasks = this.data.tasks,
      seen = new Set();
    this.fills = this.colors(sp);
    this.here = view() === WORK ? focused() : null;
    // The rows of a space, in the order of its tabs.
    const folders = this.inOrder(sp)
      .filter((r) => !scope || narrow() || r.w.id === scope.id)
      .map((r) => ({
        ...r,
        list: (r.w.tabs ?? []).flatMap((tab) => {
          const x = { w: r.w, tab, ps: all.filter((p) => p.tab === tab.id) },
            mine = tasks.filter((k) => k.terminal && x.ps.some((p) => p.terminal === k.terminal));
          mine.forEach((k) => seen.add(k.id));
          return mine.length
            ? mine.map((k) => ({ k, at: { ...x, n: x.ps.length, pane: x.ps.find((p) => p.terminal === k.terminal) } }))
            : x.ps.length
              ? [{ own: x }]
              : [];
        }),
      }));
    // A task without a tab: it waits for its turn at the bottom, or its tab is gone and it stands in its customer's
    // space.
    const left = tasks.filter(
        (k) =>
          !seen.has(k.id) &&
          !sp.some((w) => all.some((p) => p.terminal === k.terminal && (w.tabs ?? []).some((b) => b.id === p.tab))),
      ),
      off = (k) => k.group === "queued" || !["needs", "review", "working"].includes(k.group),
      mine = (w, k) => w.name.toLowerCase() === (k.customer ?? "").toLowerCase();
    for (const f of folders) f.list.push(...left.filter((k) => !off(k) && mine(f.w, k)).map((k) => ({ k })));
    if (narrow()) return this.rail(t, folders);
    const lost = scope ? [] : left.filter((k) => !off(k) && !sp.some((w) => mine(w, k))),
      waits = left.filter((k) => off(k) && (!scope || mine(scope, k))),
      far = sp.some((w) => w.machine),
      kids = [this.main(t)];
    let machine;
    for (const f of folders) {
      if (far && (f.w.machine ?? null) !== machine) {
        machine = f.w.machine ?? null;
        kids.push(
          h_flex()
            .w_full()
            .h(28)
            .mt(8)
            .px(10)
            .gap(8)
            .items_center()
            .flex_none()
            .child(icon(t, machine ? "server" : "laptop", 14, "dim"))
            .child(text(t, machine ?? "This computer", "small", "dim").font_medium()),
        );
      }
      const shut = this.shut.has(`s-${f.w.id}`),
        rows = shut ? [] : f.list;
      if (this.here?.tab && this.here.tab !== this.shownTab) {
        const n = f.list.findIndex((r) => (r.own ?? r.at)?.tab?.id === this.here.tab);
        if (n >= 0) {
          this.shownTab = this.here.tab;
          this.scroll.scroll_to_item(kids.length + (shut ? 0 : n + 1));
        }
      }
      kids.push(
        this.place_(t, div().w_full().pt(6).child(this.folder(t, f)), f.w, true, !rows.length),
        ...rows.map((r, n) =>
          this.place_(t, r.own ? this.own(t, r.own) : this.task(t, r.k, r.at), f.w, false, n === rows.length - 1),
        ),
      );
    }
    if (!this.here) this.shownTab = null;
    const low = [
      ...this.group(
        t,
        "lost",
        "Without a space",
        lost.map((k) => this.task(t, k)),
      ),
      ...this.group(
        t,
        "queued",
        LOOK.queued[0],
        waits.map((k) => this.task(t, k)),
      ),
    ];
    return v_flex()
      .id("side")
      .size_full()
      .min_h(0)
      .px(8)
      .bg(t.chrome)
      .on_window_mouse_move((e, cx) => {
        if (this.drag && e.pressed_button !== "left") {
          this.drag = null;
          cx.notify();
        }
      })
      .child(
        h_flex()
          .w_full()
          .h(36)
          .flex_none()
          .mb(4)
          .gap(2)
          .items_center()
          .child(
            h_flex()
              .id("search")
              .flex_1()
              .min_w(0)
              .h(32)
              .px(10)
              .gap(10)
              .items_center()
              .rounded(R.control)
              .cursor_pointer()
              .hover((s) => s.bg(t.hover))
              .on_click(() => this.find())
              .tooltip("Search tasks, PRs, tickets and commands")
              .role("button")
              .child(icon(t, "search", 16))
              .child(
                text(t, scope ? scope.name : "Search", "body", "muted")
                  .min_w(0)
                  .truncate()
                  .font_medium(),
              ),
          )
          .child(
            button(
              t,
              "scope",
              "",
              () => openOverlay({ mod: "orchestra-side", kind: "popup", width: 250, props: { menu: "scope" } }),
              { icon: "filter", kind: "quiet", small: true, on: Boolean(scope), tip: "Projects and machines" },
            ),
          )
          .child(
            button(t, "new", "", () => this.fresh(), {
              icon: "compose",
              kind: "quiet",
              small: true,
              tip: "New tab, agent or space",
            }),
          ),
      )
      .child(
        v_flex()
          .id("list")
          .flex_1()
          .min_h(0)
          .w_full()
          .gap(1)
          .overflow_y_scrollbar()
          .mode("hover")
          .track_scroll(this.scroll)
          .children(kids)
          .child(div().flex_1().min_h(8))
          .children([...this.troubles(t), ...low]),
      );
  }
}
