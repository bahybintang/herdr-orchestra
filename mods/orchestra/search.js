// Search: one field that finds an open task, a tab, a closed task, a page, an action, or what a module lists, such as
// pull requests and tickets. The arrows and Enter work while you type.
import { div } from "gpui-kit";
import { ScrollHandle, h_flex, v_flex } from "gpui-base";
import { checking, nextCommand, panes, readTextFile, run, spaces } from "herdr";
import { path } from "./feeds.js";
import { INBOX, OPEN, openSheet } from "./open.js";
import { pages } from "./pages.js";
import { R, heading, icon, letters, searchField, text } from "./ui.js";
import { ago, follow, go, hold, hue, oneLine, show, tabName, toMain, two, WORK } from "./util.js";
import { Windows } from "./windows.js";

const MOST = 6; // rows of one kind, so that no kind hides the others

export class Search extends Windows {
  startSearch(cx) {
    this.page = "Search";
    this.chosen = 0;
    this.past = { tasks: [] };
    this.data = { tasks: [] };
    this.listed = [];
    this.scroll = ScrollHandle.new();
    this.field_(
      "search",
      `Search tasks, ${pages()
        .filter((p) => p.rows)
        .map((p) => p.seek ?? p.title)
        .concat("commands")
        .join(", ")
        .replace(/, ([^,]*)$/, " and $1")}`,
      () => {
        this.finds()[this.chosen]?.act();
        return false;
      },
    );
    this.search.input.on("change", (_e, cx) => {
      this.chosen = 0;
      cx.notify();
    });
    if (checking()) return;
    follow(cx, ["board", "history"], (n, d) => {
      if (n === "board") this.data = d;
      else this.past = d;
    });
    cx.spawn(async (cx) => {
      for (const p of pages().filter((p) => p.rows))
        try {
          this.listed.push(...JSON.parse(await readTextFile(path(p.rows.file))).find.map((x) => ({ ...x, of: p })));
        } catch (_e) {
          /* not read yet */
        }
      cx.notify();
    });
    OPEN.push(this);
    this.search.input.focus();
    cx.spawn(async () => {
      for (;;)
        if ((await nextCommand()) === "esc" && OPEN.at(-1) === this) {
          this.leave();
          hold();
        }
    });
  }
  // Every row: { id, group, pic, title, sub, end, act }. Without a text: what you do most, and the open tasks.
  finds(t = null) {
    const q = this.search.input.value().trim().toLowerCase().split(/\s+/).filter(Boolean),
      hit = (...s) => {
        const all = s.filter(Boolean).join(" ").toLowerCase();
        return q.every((w) => all.includes(w));
      },
      then = (act) => () => {
        this.leave();
        act();
      };
    const project = (name) => t && letters(t, two(name), hue(t, name)),
      pic = (n, tone) => t && icon(t, n, 16, tone),
      open = this.data.tasks ?? [],
      live = new Set(open.map((x) => x.terminal).filter(Boolean));
    const act = (id, name, what, does, words = "") => ({
      id,
      group: "Actions",
      pic: pic(what),
      title: name,
      words,
      act: then(does),
    });
    const tabs = (spaces() ?? [])
      .flatMap((w) => (w.tabs ?? []).map((tab) => ({ w, tab, ps: (panes() ?? []).filter((p) => p.tab === tab.id) })))
      .filter((x) => x.ps.length && !x.ps.some((p) => live.has(p.terminal)));
    const some = (list, of) =>
      list
        .map(of)
        .filter((r) => hit(r.title, r.sub, r.end, r.words))
        .slice(0, MOST);
    const actions = [
      act("main", "Go to the orchestrator", "diamond", () => toMain(this.data.main), "chat"),
      act(
        "tab",
        "New tab",
        "plus",
        () => {
          show(WORK);
          run("tab.new", {});
        },
        "terminal shell",
      ),
      act("note", "New note", "square-pen", () => openSheet(INBOX, { add: true }), "idea task orchestrator"),
      ...pages()
        .filter((p) => p.new)
        .map((p) => act(`new-${p.id}`, p.new, p.icon, () => openSheet(p.title, { add: true }), `${p.title} create`)),
      act("more", "All Herdr commands", "square-terminal", () => run("app.palette"), "split pane theme layout zoom"),
    ];
    const tasks = some(open, (x) => ({
      id: `x-${x.id}`,
      group: "Open tasks",
      pic: project(x.customer),
      title: x.title,
      sub: `${x.customer}, ${x.id}`,
      words: (x.tags ?? []).join(" "),
      end: { needs: "Needs you", review: "Done", working: "Working", queued: "Queued" }[x.group],
      act: then(() => (x.terminal ? go(x) : openSheet("History", { show: x.id }))),
    }));
    if (!q.length) return [...actions, ...tasks];
    return [
      ...tasks,
      ...some(tabs, ({ w, tab, ps }) => ({
        id: `t-${tab.id}`,
        group: "Tabs",
        pic: project(w.name),
        title: tabName(tab, ps, open),
        sub: w.name,
        act: then(() => {
          run("space.select", { id: w.id });
          run("tab.select", { id: tab.id });
          show(WORK);
        }),
      })),
      ...some(pages(), (p) => ({
        id: `p-${p.title}`,
        group: "Pages",
        pic: pic(p.icon),
        title: p.title,
        words: p.words,
        act: then(() => openSheet(p.title, { from: "search" })),
      })),
      ...[...new Set(this.listed.map((x) => x.group))].flatMap((g) =>
        some(
          this.listed.filter((x) => x.group === g),
          (x) => ({
            id: `${x.of.id}-${x.id}`,
            group: g,
            pic: pic(x.icon ?? x.of.icon, x.tone),
            title: x.title,
            sub: x.sub,
            words: x.words,
            act: then(() => openSheet(x.of.title, { show: x.id })),
          }),
        ),
      ),
      ...some(
        (this.past.tasks ?? []).filter((x) => x.ended),
        (x) => ({
          id: `h-${x.id}`,
          group: "Closed tasks",
          pic: project(x.customer),
          title: x.title,
          sub: `${x.customer}, ${x.id}`,
          words: oneLine(x.outcome),
          end: ago(x.ended),
          act: then(() => openSheet("History", { show: x.id })),
        }),
      ),
      ...actions.filter((a) => hit(a.title, a.words)),
    ];
  }
  stepTo(by, cx) {
    const n = this.finds().length;
    if (n) {
      this.chosen = (this.chosen + by + n) % n;
      const f = this.finds();
      this.scroll.scroll_to_item(this.chosen + new Set(f.slice(0, this.chosen + 1).map((r) => r.group)).size - 1);
    }
    cx.notify();
  }
  searchWindow(t) {
    const all = this.finds(t),
      kids = [];
    let group;
    if (this.chosen >= all.length) this.chosen = 0;
    all.forEach((r, n) => {
      const on = n === this.chosen,
        line = h_flex()
          .id(`f-${r.id}`)
          .w_full()
          .min_h(32)
          .px(8)
          .py(6)
          .gap(10)
          .items_center()
          .rounded(R.chip)
          .cursor_pointer()
          .when(on, (el) => el.bg(t.selected))
          .when(!on, (el) => el.hover((s) => s.bg(t.hover)))
          .on_click(() => r.act())
          .child(h_flex().w(18).flex_none().justify_center().child(r.pic))
          .child(text(t, r.title).min_w(0).truncate().font_medium())
          .child(
            text(t, r.sub ?? "", "small", "muted")
              .flex_1()
              .min_w(0)
              .truncate(),
          )
          .when(Boolean(r.end), (el) => el.child(text(t, r.end, "small", "muted").flex_none()));
      kids.push(
        r.group === group
          ? line
          : v_flex()
              .w_full()
              .flex_none()
              .child(
                heading(t, r.group)
                  .px(8)
                  .pt(n ? 12 : 6)
                  .pb(6),
              )
              .child(line),
      );
      group = r.group;
    });
    const key = (k, what) =>
      h_flex()
        .gap(6)
        .items_center()
        .child(
          h_flex()
            .h(20)
            .min_w(20)
            .px(5)
            .items_center()
            .justify_center()
            .rounded(R.chip)
            .bg(t.selected)
            .child(text(t, k, "small")),
        )
        .child(text(t, what, "small", "muted"));
    return v_flex()
      .id("search-window")
      .size_full()
      .bg(t.surface)
      .text_color(t.foreground)
      .overflow_hidden()
      .on_key_down((e, cx) => {
        const by = { down: 1, up: -1 }[e.key];
        if (!by) return;
        this.stepTo(by, cx);
        cx.stop_propagation();
      })
      .child(
        div()
          .w_full()
          .flex_none()
          .p(8)
          .border_b(1)
          .border_color(t.border)
          .child(searchField(t, this.search.input, { bare: true })),
      )
      .child(
        v_flex()
          .id("found")
          .flex_1()
          .min_h(0)
          .w_full()
          .p(8)
          .overflow_y_scrollbar()
          .track_scroll(this.scroll)
          .children(kids.length ? kids : [text(t, "Nothing found", "body", "muted").px(8).py(12)]),
      )
      .child(
        h_flex()
          .w_full()
          .h(40)
          .flex_none()
          .px(16)
          .gap(16)
          .items_center()
          .border_t(1)
          .border_color(t.border)
          .child(key("↑↓", "move"))
          .child(key("↵", "open"))
          .child(key("Esc", "close")),
      );
  }
}
