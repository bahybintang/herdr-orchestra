// crew's own pages: Inbox and History. Like the pages of the other modules they share the frame of page.js and stand in
// the main area, with the sidebar still there.
// Escape closes what is open first, then the page.
import { div } from "gpui-kit";
import { h_flex, v_flex, ScrollHandle } from "gpui-base";
import { checking, nextCommand, shared } from "herdr";
import { followFeeds } from "./feeds.js";
import { INBOX, OPEN } from "./open.js";
import { pages } from "./pages.js";
import { Search } from "./search.js";
import { ORDER, SOURCES, mark, typeName } from "./source.js";
import { SLIM } from "./page.js";
import { EDGE, R, button, empty, group, icon, letters, loading, text } from "./ui.js";
import { crew, cut, follow, hold, hue, tid, toMain, two, view, PAGE_ } from "./util.js";

const OWN = [INBOX, "History"];

export class Sheet extends Search {
  startSheet(cx) {
    this.startPage(cx);
    this.startQueues(cx);
    this.startRefresh(cx);
    this.reloadFeeds = followFeeds(cx, (d) => {
      this.feeds = d;
    });
    this.page = INBOX;
    this.listAt = null;
    this.listScroll = ScrollHandle.new();
    this.tab = {};
    this.adding = false;
    this.turnedAt = 0;
    this.data = { tasks: [], inbox: [] };
    this.src = { errors: {}, at: {} };
    this.reload = follow(cx, ["fetch", "board", "sources", "history", "costs"], (n, d) => {
      if (n === "fetch") this.readState(d, cx);
      else if (n === "costs") this.costs = d;
      else if (n === "board") this.data = d;
      else if (n === "sources") this.src = { ...this.src, ...d };
      else this.past = d;
    });
    this.field_("msg", "Ask the orchestrator about this", (text, cx) => this.send(text, cx));
    this.field_("note", "An idea or a task. The orchestrator adds context and choices", (text, cx) => {
      this.adding = false;
      this.toList();
      crew(["note", "--", text], cx, "Your note", "Added. The orchestrator is filling it in");
    });
    this.field_("search", "Search", () => false);
    this.startFollow(cx);
    this.startFilter();
    this.turned();
    if (!checking())
      cx.spawn(async (cx) => {
        for (;;)
          if ((await nextCommand()) === "esc" && !OPEN.length && view() === PAGE_ && !this.esc(cx)) {
            this.leave();
            hold();
          }
      });
  }

  addTo() {
    if (this.page === INBOX) {
      this.adding = true;
      this.typing = true;
      this.wanted.push(async () => this.note.input.focus());
    }
  }
  // The page that was asked for last. Where the user was on it stays, also when they come back to it.
  turned() {
    const w = shared("crew.page");
    if (!OWN.includes(w?.page) || w.at <= this.turnedAt) return;
    const more = Date.now() - w.at < 10000 ? (w.more ?? {}) : {};
    this.turnedAt = w.at;
    const other = this.page !== w.page;
    this.wanted.push(async () => {
      if (other) {
        this.msg.input.set_value("");
        if (this.search.input.value()) this.search.input.set_value("");
      }
      if (!more.add) this.keys?.focus();
    }); // not while the page draws
    this.page = w.page;
    this.menuAt = null;
    this.reset();
    this.finding = this.typing = false;
    this.listAt = null;
    if (more.show && w.page === INBOX) {
      this.at[INBOX] = more.show;
      this.closed[INBOX] = false;
      this.rest = Boolean(more.rest);
    } else if (more.show) {
      this.at[w.page] = this.jump = more.show;
      this.closed[w.page] = false;
      this.tab[w.page] = "all";
      this.customer = null;
      if (!other) this.wanted.push(async () => this.search.input.set_value(""));
    }
    if (more.chats) {
      this.customer = this.CHATS;
      this.at.History = null;
    }
    if (more.add) this.addTo();
  }

  // Every page is a list of rows, in groups: { id, group, pic, title, num, sub, tag, ts, ... }
  rows(t) {
    if (this.page === INBOX) return this.inboxRows(t);
    if (this.page === "History") return this.historyRows(t);
    return [];
  }

  // What the filter button offers: [id, name, count].
  tabs() {
    if (this.page === INBOX)
      return [
        ["all", "All", ORDER.reduce((n, s) => n + this.kinds[s], 0)],
        ...ORDER.filter((s) => s !== "other" || this.kinds[s]).map((s) => [s, typeName(s), this.kinds[s]]),
      ]; // what needs the user, whatever is chosen or typed
    if (this.page === "History")
      return [
        ["all", "All customers"],
        ...[...new Set(this.past.tasks.map((x) => x.customer))].sort().map((n) => [n, n]),
        [this.CHATS, "Orchestrator chats"],
      ];
    return [];
  }

  // What is open at the right. In the Inbox the first thing that waits opens by itself, until the user closes it.
  current() {
    const rows = this.list ?? [],
      page = this.page,
      hit = rows.find((r) => r.id === this.at[page]);
    if (hit) return hit;
    if (["Side", "Task"].includes(page)) return this.waiting()[0] ?? null;
    if (this.closed?.[page] || this.wide < SLIM) return null; // it would cover the list
    return page === INBOX ? (this.waiting()[0] ?? this.found()) : null;
  }

  about(r) {
    return r.e
      ? `${r.of.title}: ${r.e.title}\n${[r.e.name, r.e.sub].filter(Boolean).join(", ")}\n${r.e.text ?? ""}`
      : r.l
        ? `Open point ${r.l.id} of ${r.l.task} (${r.l.customer}): ${r.l.text}`
        : r.c
          ? `Closed task ${r.c.id} (${r.c.customer}): ${r.c.title}\n${r.c.outcome ?? ""}`
          : r.x
            ? `Task ${r.x.id} (${r.x.customer}): ${r.x.title}`
            : r.title;
  }

  send(text, cx) {
    const r = this.current();
    if (!r) crew(["say", "--", text], cx, "Your message", "Sent to the orchestrator");
    else crew(["say", "--about", this.about(r), "--", text], cx, "Your message", "Sent to the orchestrator");
  }

  // Choices: [label, message].
  choices(r) {
    const same = (list) => list.map((o) => [o, o]);
    if (r.gone) return [];
    if (r.i?.options.length) return same(r.i.options);
    if (r.i && SOURCES[r.i.source]?.of?.choices) return SOURCES[r.i.source].of.choices;
    return [];
  }

  steps(t, r) {
    return this.page === INBOX ? this.arrows(t, r) : super.steps(t, r);
  }
  pick(id) {
    if (this.at[this.page] !== id) {
      this.at[this.page] = id;
      this.setMode({ id }, "main");
      this.msg.input.set_value("");
    }
    this.closed[this.page] = false;
  }

  item(t, x, on) {
    if (this.page === INBOX)
      return this.line(
        t,
        {
          ...x,
          sub: [x.name || null, x.l && x.word, x.sub].filter(Boolean).join(", "),
          after: x.f?.task && !(x.over || x.off) ? tid(t, x.f.task) : null,
        },
        on,
        mark(t, x.src, 18).when(Boolean(x.over || x.off), (el) => el.opacity(0.6)),
        (cx) => {
          this.pick(x.id);
          this.reset();
          this.typing = this.finding = false;
          this.keys?.focus();
        },
        x.over || x.off,
      );
    if (this.page === "History")
      return this.line(
        t,
        x,
        on,
        x.m ? icon(t, "diamond", 16, "accent") : letters(t, two(x.x.customer), hue(t, x.x.customer)),
        () => this.pick(x.id),
      );
    return null;
  }

  // The groups, then the row that opens the rest, then the rest. The chosen row is always in sight, also after the
  // arrows or a key.
  inboxList(t, groups, r) {
    const kids = [],
      put = (el, id) => {
        if (id && id === r?.id && id !== this.listAt) {
          const down = kids.length > (this.listRow ?? 0);
          this.listRow = kids.length;
          this.listAt = id;
          this.listScroll.scroll_to_item(down || !lead ? kids.length : kids.length - 1);
        }
        kids.push(el);
      };
    let lead = false;
    const add = (list, first) => {
        const head = !this.type() || list[0].own,
          name = list[0].head ?? list[0].group;
        if (head)
          put(
            div()
              .w_full()
              .flex_none()
              .px(12)
              .pt(first ? 4 : 16)
              .pb(4)
              .child(group(t, name, list.length)),
          );
        list.forEach((x, n) => {
          lead = head && n === 0;
          put(this.item(t, x, x === r), x.id);
        });
      },
      all = [...groups.values()],
      live = all.filter((l) => !l[0].rest);
    if (!this.waiting().length) put(v_flex().w_full().flex_none().h(240).child(this.none_(t, true)));
    live.forEach((l, n) => add(l, n === 0));
    if ((!this.query() && !this.type()) || this.aside || this.ended)
      put(
        h_flex()
          .id("rest")
          .w_full()
          .h(32)
          .flex_none()
          .mt(12)
          .px(12)
          .gap(8)
          .items_center()
          .rounded(R.row)
          .cursor_pointer()
          .hover((s) => s.bg(t.hover))
          .on_click((_e, cx) => {
            this.showRest(!this.restOpen());
            cx.notify();
          })
          .child(icon(t, this.restOpen() ? "chevron-down" : "chevron-right", 14))
          .child(
            text(
              t,
              this.aside || !this.ended ? "Not for you now" : "Finished, last 3 days",
              "small",
              "muted",
            ).font_medium(),
          )
          .child(text(t, String(this.aside || !this.ended ? (this.aside ?? 0) : this.ended), "small", "dim")),
      );
    all.filter((l) => l[0].rest).forEach((l, n) => add(l, n === 0));
    return kids;
  }

  // The row over every list: search, what to show, what to add, and reading again.
  toolbar(t) {
    const page = this.page,
      inbox = page === INBOX,
      history = page === "History",
      choices = this.tabs(),
      at = history ? (this.customer ?? "all") : (this.tab[page] ?? "all"),
      now = choices.find(([v]) => v === at) ?? choices[0],
      tight = this.paired || this.wide < 620;
    const pick = (id, cx) => {
      if (inbox) this.choose(id, cx);
      else if (history) {
        this.customer = id === "all" ? null : id;
        this.at.History = null;
      } else this.tab[page] = id;
    };
    const add = inbox
      ? [
          "new",
          "New note",
          this.adding,
          () => {
            this.adding = !this.adding;
            if (this.adding) {
              this.note.input.focus();
              this.typing = true;
              this.finding = false;
            } else this.toList();
          },
        ]
      : null;
    return this.toolbar_(
      t,
      [
        choices.length > 0 &&
          this.menuButton(
            t,
            "tab",
            at === "all" ? (tight ? "" : "Filter") : cut(now?.[1] ?? "Filter", tight ? 12 : 24),
            choices.map(([id, label, n]) => ({
              id,
              label,
              sub: n === undefined ? undefined : String(n),
              on: id === at,
              act: (cx) => pick(id, cx),
            })),
            { icon: "filter", width: 240, tip: "Choose what to show" },
          ),
        add &&
          button(t, add[0], tight ? "" : add[1], add[3], {
            icon: "plus",
            on: Boolean(add[2]),
            tip: add[1],
            name: add[1],
          }),
        !history && this.refreshButton(t),
      ],
      history ? null : this.readLine(),
      inbox &&
        this.adding &&
        this.box_(t, "note", [text(t, "New note for the orchestrator", "small", "muted").px(6)], "Save note"),
    );
  }

  // The part at the right, for what is open.
  open_(t, r) {
    if (r.e) return this.feedPane(t, r);
    if (r.f || r.i) return this.followPane(t, r);
    if (r.x || r.m) return this.historyDetail(t, r);
    return r.l || r.c
      ? v_flex()
          .size_full()
          .child(this.keptDetail(t, r))
          .child(this.dock(t, this.box_(t, "msg", [text(t, "To the orchestrator", "small", "muted").px(6)])))
      : null;
  }

  sheet(t, cx) {
    this.turned();
    const k = shared("crew.keys");
    if (k !== this.keyAt) {
      this.keyAt = k;
      this.wanted.push((cx) =>
        cx.timer.after(150, () => {
          if (view() === PAGE_ && !OPEN.length && !this.typing) this.keys?.focus();
        }),
      );
    } // a window over the page closed: the keyboard is the page's again
    const page = this.page,
      inbox = page === INBOX,
      history = page === "History",
      groups = new Map();
    for (const x of this.rows(t)) groups.set(x.group, [...(groups.get(x.group) ?? []), x]);
    this.list = [...groups.values()].flat();
    const r = this.current();
    this.pairs(r);
    // It stays on this item when the list changes.
    if (r && inbox) this.mine(r);
    if (r) this.at[page] = r.id;
    const none = !this.list.length && !inbox,
      q = this.query(),
      said = q ? `No match for “${cut(this.search.input.value().trim(), 40)}”` : "No tasks yet";
    const list = this.listPane(
      this.toolbar(t),
      history && this.customer !== this.CHATS && div().w_full().flex_none().px(EDGE).pb(8).child(this.timeline(t)),
      v_flex()
        .id(`list-${page}`)
        .flex_1()
        .min_h(0)
        .w_full()
        .px(12)
        .pb(20)
        .gap(1)
        .overflow_y_scrollbar()
        .when(inbox, (el) => el.track_scroll(this.listScroll))
        .when(history, (el) => el.track_scroll(this.scroll))
        .when(none, (el) =>
          el.child(
            v_flex()
              .w_full()
              .flex_1()
              .min_h(240)
              .child(
                this.reading()
                  ? h_flex().size_full().justify_center().child(loading(t, "the page"))
                  : empty(
                      t,
                      said,
                      q ? "" : "Closed tasks and chats show up here.",
                      q && button(t, "no-filter", "Clear the search", (cx) => this.noFilter(cx)),
                      pages().find((p) => p.title === page)?.icon,
                    ),
              ),
          ),
        )
        .children(
          inbox
            ? this.inboxList(t, groups, r)
            : [...groups].flatMap(([name, l], n) => [
                div()
                  .w_full()
                  .flex_none()
                  .px(12)
                  .pt(n ? 16 : 4)
                  .pb(4)
                  .child(group(t, name, l.length)),
                ...l.map((x) => this.item(t, x, x === r)),
              ]),
        ),
    );
    const stuck = inbox && this.data.main?.status === "blocked",
      held = inbox ? this.held_(t) : [];
    return this.frame_(t, list, r && this.open_(t, r), [
      stuck &&
        h_flex()
          .w_full()
          .flex_none()
          .px(EDGE)
          .pb(10)
          .gap(10)
          .items_center()
          .child(icon(t, "circle-alert", 16, "blocked"))
          .child(
            text(
              t,
              "The orchestrator waits for you in its own chat. It gets your answers after that.",
              "body",
              "blocked",
            )
              .flex_1()
              .min_w(0),
          )
          .child(this.button(t, "f-main", "Open the chat", () => toMain(this.data.main), { small: true })),
      held.length > 0 && v_flex().w_full().flex_none().px(EDGE).pb(10).gap(8).children(held),
    ]);
  }
}
