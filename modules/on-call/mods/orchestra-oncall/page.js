// The frame of a page: a search field with its buttons, the list in groups, and what is chosen at the right. In a
// narrow window that covers the list.
// A page gives this.list (its rows), current(), pick(id) and send(text, cx), which gets the text of an option after its
// second click.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { settings } from "herdr";
import { ago, cut } from "./common.js";
import { Reading } from "./reading.js";
import { EDGE, HEAD, PAGE, R, WIDEST, button, icon, key, row, steps, tag, text } from "./ui.js";

export const SLIM = 880; // below it what is chosen covers the list

export class Page extends Reading {
  startPage(cx) {
    this.at = {};
    this.closed = {};
    this.wide = 1200;
    this.typing = this.finding = false;
    this.compose = { id: null, mode: "main", line: null };
    this.keys = cx.focus_handle?.();
  }
  current() {
    return (this.list ?? []).find((r) => r.id === this.at[this.page]) ?? null;
  }
  shutItem() {
    this.at[this.page] = null;
    this.closed[this.page] = true;
    this.reset();
    this.typing = false;
    this.keys?.focus();
  }
  reset() {
    this.armed = null;
  }

  // A choice of mode or text belongs to one item: another item starts clean.
  mode(r) {
    return this.compose.id === r?.id ? this.compose.mode : "main";
  }
  setMode(r, mode, line = null) {
    if (this.compose.id !== r.id) this.box?.set_value("");
    this.compose = { id: r.id, mode, line };
    this.armed = null;
    if (mode !== "main") {
      this.making = null;
      this.box?.focus();
    }
  }

  // ---- the keys. The letters typed in a field are no keys of the list.
  fields() {
    return ["msg"];
  }
  typed(name, on) {
    if (name === "search") {
      this.finding = on;
      if (on) this.typing = false;
    } else if (this.fields().includes(name)) {
      this.typing = on;
      if (on) this.finding = false;
    }
  }
  toList() {
    this.search.input.blur();
    this.finding = this.typing = false;
    this.keys?.focus();
  }
  noFilter(cx) {
    this.search.input.set_value("");
    cx.notify();
  }
  move(by, cx) {
    const l = this.list ?? [],
      n = l.indexOf(this.current());
    if (l.length) {
      this.pick(l[n < 0 ? 0 : (n + by + l.length) % l.length].id);
      cx.notify();
    }
  }
  // Escape takes back one step at a time. False: nothing to take back.
  esc(cx) {
    if (this.menuAt) {
      this.menuAt = null;
      this.armed = null;
    } else if (this.typing) {
      for (const n of this.fields()) this[n]?.input.blur();
      this.typing = false;
      this.keys?.focus();
    } else if (!this.finding && this.armed) this.reset();
    else if (this.search.input.value()) this.noFilter(cx);
    else if (this.finding) this.toList();
    else if (this.current()) this.shutItem();
    else return false;
    cx.notify();
    return true;
  }
  key(e, cx) {
    const k = e.key,
      m = e.modifiers ?? {},
      by = { down: 1, up: -1, ...(this.finding ? {} : { j: 1, k: -1 }) }[k];
    if (k === "escape") {
      if (this.esc(cx)) cx.stop_propagation();
      return;
    }
    if (m.platform || m.cmd || m.control || m.ctrl || m.alt || this.typing) return;
    if (by) this.move(by, cx);
    else if (this.finding && k === "enter") this.toList();
    else if (!this.finding && k === "/") {
      this.search.input.focus();
      this.finding = true;
    } else return;
    cx.stop_propagation();
    cx.notify();
  }

  // ---- what is open at the right
  // Which item of how many, and the way to the next one. Always at the same place, with no button beside it that can
  // move under the pointer.
  steps(t, r) {
    const l = this.list,
      n = l.indexOf(r);
    if (n < 0 || l.length < 2) return [];
    return [
      steps(t, "item", `${n + 1} of ${l.length}`, (by) => (cx) => {
        this.pick(l[(n + by + l.length) % l.length].id);
        cx.notify();
      }),
    ];
  }
  // The first line: where it is from, which one of how many, and the way out.
  panelHead(t, r, left) {
    return h_flex()
      .w_full()
      .h(HEAD)
      .flex_none()
      .pl(EDGE)
      .pr(12)
      .gap(8)
      .items_center()
      .border_b(1)
      .border_color(t.border)
      .child(h_flex().flex_1().min_w(0).gap(8).items_center().overflow_hidden().children([left].flat().filter(Boolean)))
      .children(r ? this.steps(t, r) : [])
      .child(
        button(t, "item-close", "", () => this.shutItem(), {
          icon: "close",
          kind: "quiet",
          small: true,
          tip: "Close (Esc)",
          name: "Close",
        }),
      );
  }
  itemHead(t, r, title, sub, links, pic) {
    return v_flex()
      .w_full()
      .flex_none()
      .child(this.panelHead(t, r, [pic, text(t, sub, "small", "muted").min_w(0).truncate()]))
      .child(
        v_flex()
          .w_full()
          .max_w(WIDEST + 2 * EDGE)
          .px(EDGE)
          .pt(16)
          .pb(12)
          .gap(12)
          .child(text(t, title, "title").w_full().font_semibold())
          .when(links.length > 0, (el) => el.child(h_flex().w_full().flex_wrap().gap(8).children(links))),
      );
  }
  // Things to start with one message: the key, the words, and a second click.
  options(t, r, opts) {
    return v_flex()
      .w_full()
      .flex_none()
      .rounded(R.card)
      .border(1)
      .border_color(t.border)
      .bg(t.surface)
      .overflow_hidden()
      .children(
        opts.map(([label, message], n) => {
          const id = `o-${r.id}-${n}`,
            on = this.armed === id;
          return h_flex()
            .id(id)
            .w_full()
            .min_h(36)
            .px(12)
            .py(7)
            .gap(10)
            .items_center()
            .when(n > 0, (el) => el.border_t(1).border_color(t.border))
            .when(on, (el) => el.bg(t.selected))
            .cursor_pointer()
            .hover((s) => s.bg(on ? t.selected : t.hover))
            .on_click((_e, cx) => {
              this.arm(id, cx, (cx) => this.send(message, cx));
              cx.notify();
            })
            .child(key(t, String(n + 1), on))
            .child(text(t, label).flex_1().min_w(0))
            .when(on, (el) => el.child(text(t, "Click again to send", "small", "accent").flex_none()));
        }),
      );
  }
  // Where a message is written: always at the bottom of what is open.
  dock(t, ...kids) {
    return div()
      .w_full()
      .flex_none()
      .child(
        v_flex()
          .w_full()
          .max_w(WIDEST + 2 * EDGE)
          .px(EDGE)
          .pt(8)
          .pb(14)
          .gap(8)
          .children(kids.flat().filter(Boolean)),
      );
  }

  // One row of any list: what it is, its title and number, where it is from (and `after`), and at the right its state
  // and age.
  line(t, x, on, pic, act, quiet) {
    const tight = this.paired,
      tone = quiet ? "muted" : "foreground",
      title = text(t, cut(x.title, tight ? 96 : 220), "body", tone)
        .min_w(0)
        .font_medium();
    return row(t, `r-${x.id}`, on, act)
      .tooltip(x.title)
      .child(h_flex().h(20).flex_none().items_center().child(pic))
      .child(
        v_flex()
          .flex_1()
          .min_w(0)
          .gap(2)
          .child(
            tight
              ? title.w_full()
              : h_flex()
                  .w_full()
                  .gap(8)
                  .items_center()
                  .child(title.flex_initial().truncate())
                  .when(Boolean(x.num), (el) => el.child(text(t, x.num, "small", "dim").flex_none())),
          )
          .child(
            h_flex()
              .w_full()
              .gap(6)
              .items_center()
              .child(
                text(t, [tight && x.num, x.sub].filter(Boolean).join(", "), "small", "muted")
                  .flex_initial()
                  .min_w(0)
                  .truncate(),
              )
              .when(Boolean(x.after), (el) => el.child(x.after))
              .when(tight && Boolean(x.tag), (el) => el.child(div().flex_1()).child(tag(t, x.tag, x.tone))),
          ),
      )
      .child(
        h_flex()
          .h(20)
          .flex_none()
          .gap(8)
          .items_center()
          .when(!tight && Boolean(x.tag), (el) => el.child(tag(t, x.tag, x.tone)))
          .when(Boolean(x.ts), (el) => el.child(text(t, x.when ?? ago(x.ts), "small", "dim").flex_none())),
      );
  }

  // ---- the frame itself. Ask pairs() first: the rows are drawn tighter beside an open item.
  pairs(open) {
    return (this.paired = Boolean(open) && this.wide >= SLIM);
  }
  listPane(...kids) {
    const pair = this.paired;
    return v_flex()
      .h_full()
      .min_w(0)
      .when(pair, (el) => el.w(Math.round(Math.min(520, Math.max(360, this.wide * 0.4)))).flex_none())
      .when(!pair, (el) => el.w_full().max_w(PAGE))
      .children(kids.flat().filter(Boolean));
  }
  toolbar_(t, buttons, line, ...below) {
    return v_flex()
      .w_full()
      .flex_none()
      .px(EDGE)
      .pt(4)
      .pb(12)
      .gap(8)
      .child(
        h_flex()
          .w_full()
          .gap(8)
          .items_center()
          .child(this.filterBox(t).flex_1().min_w(0))
          .children(buttons.filter(Boolean)),
      )
      .when(Boolean(line?.[0]) && !(line?.[1] !== "blocked" && this.paired), (el) =>
        el.child(
          text(t, line[0], "small", line[1] === "blocked" ? "blocked" : "dim")
            .id("read-line")
            .w_full()
            .role("status")
            .accessibility_label(line[0]),
        ),
      )
      .children(below.filter(Boolean));
  }
  frame_(t, list, open, above = []) {
    const pair = this.paired;
    return v_flex()
      .id("sheet")
      .size_full()
      .bg(t.background)
      .text_color(t.foreground)
      .overflow_hidden()
      .when(Boolean(this.keys), (el) => el.track_focus(this.keys).on_key_down((e, cx) => this.key(e, cx)))
      .on_size_change((size, cx) => {
        const w = size.width / (settings()?.zoom ?? 1);
        if (w !== this.wide) {
          this.wide = w;
          cx.notify();
        }
      })
      .children(above.filter(Boolean))
      .child(
        h_flex()
          .flex_1()
          .min_h(0)
          .w_full()
          .items_stretch()
          .when(!open || pair, (el) =>
            el.child(pair ? list : h_flex().size_full().items_stretch().justify_center().child(list)),
          )
          .when(Boolean(open), (el) =>
            el.child(
              v_flex()
                .flex_1()
                .min_w(0)
                .h_full()
                .border_t(1)
                .border_color(t.border)
                .when(pair, (e2) => e2.border_l(1).rounded_tl(R.card))
                .child(open),
            ),
          ),
      );
  }

  // The head of a window: where you are, what can be done here, and the cross.
  windowHead(t, crumbs, acts) {
    return h_flex()
      .w_full()
      .h(HEAD)
      .flex_none()
      .pl(EDGE + 4)
      .pr(12)
      .gap(8)
      .items_center()
      .border_b(1)
      .border_color(t.border)
      .child(
        h_flex()
          .flex_1()
          .min_w(0)
          .gap(8)
          .items_center()
          .children(
            crumbs
              .filter(Boolean)
              .flatMap((c, n) => [
                n ? icon(t, "chevron-right", 14, "dim") : null,
                text(t, c, "body", n === crumbs.length - 1 ? "foreground" : "muted")
                  .flex_none()
                  .font_medium(),
              ])
              .filter(Boolean),
          ),
      )
      .children([acts].flat().filter(Boolean))
      .child(
        button(t, "close", "", () => this.leave(), {
          icon: "close",
          kind: "quiet",
          small: true,
          tip: "Close (Esc)",
          name: "Close",
        }),
      );
  }
}
