// The parts every surface is made of. The rules and where each value comes from: crew/DESIGN.md. A page sets only
// layout and never restyles a part.
// Each mod has its own copy, because a mod cannot import another mod's files. place.js is the one file that differs:
// where its icons are.
import { div, svg } from "gpui-kit";
import { h_flex, v_flex, Input, Popup, Textarea } from "gpui-base";
import { ICONS } from "./place.js";

export const SIZE = { meta: 11, small: 12, row: 13.5, body: 14, title: 16, number: 20 };
export const LINE = { meta: "16px", small: "17px", row: "20px", body: "20px", title: "22px", number: "26px" };
export const R = { chip: 4, row: 6, control: 8, card: 11, box: 16 };
export const EDGE = 24,
  SIDE = 12,
  TOP = 52,
  HEAD = 48,
  WIDEST = 800,
  // page edge of a detail, of a side panel, height of the top bar, of a panel's header, widest text, widest list
  PAGE = 1024;

// Our own names for a few Lucide icons, so that a surface says what it means.
const PICS = {
  more: "ellipsis",
  close: "x",
  refresh: "refresh-cw",
  filter: "list-filter",
  compose: "square-pen",
  details: "list",
  spinner: "loader-circle",
  sidebar: "panel-left",
  open: "external-link",
};
export const icon = (t, name, size = 16, tone = "muted") =>
  svg(name.includes("/") ? name : `${ICONS}/${PICS[name] ?? name}.svg`)
    .size(size)
    .flex_none()
    .text_color(t[tone] ?? tone);
export const text = (t, s, size = "body", tone = "foreground") =>
  div()
    .text_size(SIZE[size])
    .line_height(LINE[size])
    .text_color(t[tone] ?? tone)
    .child(s);
export const spinner = (t, size = 14, tone = "ansi4") => icon(t, "spinner", size, tone).spin(900);
export const dot = (t, tone) =>
  div()
    .size(7)
    .flex_none()
    .rounded_full()
    .bg(t[tone] ?? t.dim);
// A small filled square with two letters: a project in the sidebar, the top bar and every list.
export const letters = (t, name, color, size = 16) =>
  h_flex()
    .size(size)
    .flex_none()
    .rounded(Math.max(3, Math.round(size / 4)))
    .bg(`${/^#[0-9a-f]{6}$/i.test(color ?? "") ? color : t.muted}2e`)
    .items_center()
    .justify_center()
    .text_size(Math.round(size * 0.52))
    .font_bold()
    .text_color(color ?? t.muted)
    .child(name);

// ---- the second click looks the same everywhere: this color on the button or row, the clicking pointer in place of
// its icon, the words, and a bar that runs out when the first click is taken back. What was clicked stays under the
// pointer: a button keeps its size and place, and a row grows by one line, whichever row it is, so that no other row's
// growing or shrinking moves it away. `asks` comes from asks() in base.js:
// false, "set" (the first drawing, the bar is full) or "runs" (the bar shrinks). Red only for what ends something.
export const WAIT = 4000;
export const warnTone = (t, danger) => (danger ? t.blocked : t.working);
const tint = (c, alpha = "24") => (/^#[0-9a-f]{6}$/i.test(c ?? "") ? `${c}${alpha}` : c);
// Its width is in pixels, because Herdr does not animate a share of the width.
export const fuse = (t, id, asks, danger, h = 4) =>
  div()
    .w(36)
    .h(h)
    .flex_none()
    .rounded_full()
    .overflow_hidden()
    .bg(tint(warnTone(t, danger), "40"))
    .child(
      div()
        .id(`${id}-fuse`)
        .h(h)
        .rounded_full()
        .bg(warnTone(t, danger))
        .w(asks === "runs" ? 0 : 36)
        .transition("width", { duration: WAIT - 100, easing: "linear" }),
    );
// What the second click does, below a switch or a choice in the settings, which have no words of their own.
export const again = (t, id, s, asks, danger) =>
  h_flex()
    .id(`${id}-again`)
    .px(10)
    .py(7)
    .gap(8)
    .items_center()
    .rounded(R.control)
    .border(1)
    .border_color(warnTone(t, danger))
    .bg(tint(warnTone(t, danger)))
    .child(icon(t, "mouse-pointer-click", 16, warnTone(t, danger)))
    .child(text(t, s, "small").min_w(0).font_medium())
    .child(fuse(t, id, asks, danger));

const KIND = {
  // background, line, text
  normal: (t) => [t.raised, t.input, t.foreground],
  main: (t) => [t.solid, t.solid, t.solid_foreground],
  danger: (t) => [t.raised, t.input, t.blocked],
  quiet: (t) => [undefined, undefined, t.muted],
};
// kind: normal, main (one per view), danger, quiet (icons). small: 28 high, for bars, cards and the side panel. The
// reason of a button that is off stands near it.
export function button(t, id, label, act, { kind = "normal", small, off, on, asks, tip, name, icon: pic, lead } = {}) {
  const warn = asks && warnTone(t, kind === "danger"),
    [bg, line, color] = off
      ? [undefined, t.border, t.dim]
      : asks
        ? [tint(warn), warn, t.foreground]
        : on
          ? [t.selected, kind === "quiet" ? undefined : t.input, t.foreground]
          : KIND[kind](t),
    quiet = kind === "quiet",
    inside = asks && label && !pic, // the pointer takes the place of the padding: 3 + 14 + 4 + 3 is 12 + 12
    h = small ? 28 : 32;
  return h_flex()
    .id(id)
    .flex_none()
    .h(h)
    .px(!label ? 0 : inside ? (quiet ? 2 : 3) : small ? 10 : 12)
    .gap(inside ? (small ? 2 : 4) : 6)
    .items_center()
    .justify_center()
    .rounded(R.control)
    .text_size(small ? 13 : SIZE.body)
    .font_medium()
    .text_color(color)
    .role("button")
    .accessibility_label(name ?? (typeof label === "string" && label ? label : (tip ?? id)))
    .when(!label, (el) => el.w(h))
    .when(!quiet || Boolean(asks), (el) => el.border(1).border_color(line))
    .when(Boolean(bg), (el) => el.bg(bg))
    .when(Boolean(tip), (el) => el.tooltip(tip))
    .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
    .when(!off, (el) =>
      el
        .cursor_pointer()
        .hover((s) =>
          asks
            ? s.bg(tint(warn, "38"))
            : kind === "main" && !on
              ? s.opacity(0.9)
              : quiet
                ? s.bg(t.hover).text_color(t.foreground)
                : s.bg(t.hover),
        )
        .on_click((_e, cx) => {
          cx.stop_propagation();
          act(cx);
          cx.notify();
        }),
    )
    .when(Boolean(lead), (el) => el.child(lead))
    .when(Boolean(pic || asks), (el) =>
      el.child(
        icon(
          t,
          asks ? "mouse-pointer-click" : pic,
          inside ? (small ? 12 : 14) : label && small ? 14 : 16,
          off ? "dim" : asks ? warn : kind === "main" && !on ? "solid_foreground" : on ? "foreground" : "muted",
        ),
      ),
    )
    .when(Boolean(label), (el) => el.child(label))
    .when(Boolean(asks), (el) =>
      el.relative().child(
        h_flex()
          .absolute()
          .left(0)
          .right(0)
          .bottom(1)
          .justify_center()
          .child(fuse(t, id, asks, kind === "danger", 2)),
      ),
    );
}
// The round button of a message box.
export const sendButton = (t, id, act, off, tip = "Send", asks) =>
  h_flex()
    .id(id)
    .size(32)
    .flex_none()
    .rounded_full()
    .items_center()
    .justify_center()
    .bg(off ? t.selected : asks ? t.popover : t.solid)
    .when(Boolean(asks), (el) => el.border(1).border_color(warnTone(t)))
    .role("button")
    .accessibility_label(tip)
    .tooltip(tip)
    .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
    .when(!off, (el) =>
      el
        .cursor_pointer()
        .hover((s) => s.opacity(0.9))
        .on_click((_e, cx) => {
          cx.stop_propagation();
          act(cx);
          cx.notify();
        }),
    )
    .child(
      icon(t, asks ? "mouse-pointer-click" : "arrow-up", 16, off ? "dim" : asks ? warnTone(t) : "solid_foreground"),
    );

// Content below a trigger, over the page. What opened it closes it: `shut` runs on a press outside.
export function under(id, trigger, content, shut, anchor) {
  return Popup.new(`${id}-pop`, trigger)
    .when(Boolean(anchor), (el) => el.anchor(anchor))
    .when(Boolean(content), (el) => el.content(shut ? content.on_mouse_down_out((_e, cx) => shut(cx)) : content));
}
// Says what a second click does, below the button, so that the button keeps its text and width. `bar`: a fuse, for a
// switch, which has no room for its own.
export const note = (t, s, danger, bar) =>
  h_flex()
    .gap(10)
    .items_center()
    .mt(4)
    .max_w(320)
    .px(10)
    .py(7)
    .rounded(R.control)
    .border(1)
    .border_color(warnTone(t, danger))
    .bg(t.popover)
    .shadow_lg()
    .child(text(t, s, "small").min_w(0))
    .when(Boolean(bar), (el) => el.child(bar));
// Rows of a menu: { id, label, icon, act, sub, sure, danger, off, on }. `null` is a line between groups, { head } a
// group's name. asks(arm) says whether that row waits for its second click. A long text goes on in a second line, so a
// menu has no fixed height.
export function menu(t, id, rows, asks, width = 240) {
  return v_flex()
    .id(id)
    .w(width)
    .mt(4)
    .p(4)
    .rounded(R.control)
    .border(1)
    .border_color(t.input)
    .bg(t.popover)
    .shadow_lg()
    .children(
      rows.map((r, n) =>
        !r
          ? div().id(`${id}-line-${n}`).w_full().h(1).my(4).bg(t.border)
          : r.head
            ? text(t, r.head, "small", "muted").px(8).pt(6).pb(4)
            : (r.el ?? menuRow(t, `${id}-${r.id}`, r, Boolean(r.sure) && asks?.(r.arm))),
      ),
    );
}
export function menuRow(t, id, r, asks) {
  const warn = asks && warnTone(t, r.danger);
  return h_flex()
    .id(id)
    .w_full()
    .min_h(28)
    .px(8)
    .py(4)
    .gap(8)
    .items_center()
    .rounded(R.chip)
    .role("menu_item")
    .text_size(SIZE.body)
    .line_height(LINE.body)
    .text_color(r.off ? t.dim : r.danger && !asks ? t.blocked : t.foreground)
    .when(Boolean(asks), (el) => el.min_h(48).px(7).py(3).border(1).border_color(warn).bg(tint(warn)))
    .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
    .when(!r.off, (el) =>
      el
        .cursor_pointer()
        .hover((s) => s.bg(asks ? tint(warn, "38") : t.selected))
        .on_click((_e, cx) => {
          cx.stop_propagation();
          r.act(cx);
          cx.notify();
        }),
    )
    .when(Boolean(r.lead), (el) => el.child(r.lead))
    .when(Boolean(r.icon || asks), (el) =>
      el.child(icon(t, asks ? "mouse-pointer-click" : r.icon, 16, asks ? warn : r.danger ? "blocked" : "muted")),
    )
    .child(
      div()
        .flex_1()
        .min_w(0)
        .when(Boolean(asks), (el) => el.font_medium())
        .child(asks ? r.sure : r.label),
    )
    .when(Boolean(asks), (el) => el.child(fuse(t, id, asks, r.danger)))
    .when(Boolean(r.sub) && !asks, (el) =>
      el.child(div().flex_none().text_size(SIZE.small).text_color(t.muted).child(r.sub)),
    )
    .when(Boolean(r.on), (el) => el.child(icon(t, "check", 14, "foreground")));
}

// Modes of one box or panel: one of several views, in a row. Options: [id, label, count].
export const tabs = (t, id, options, at, pick, small = true) =>
  h_flex()
    .flex_wrap()
    .gap(2)
    .items_center()
    .role("tab_list")
    .children(
      options.map(([v, label, n]) => {
        const on = v === at;
        return h_flex()
          .id(`${id}-${v}`)
          .h(small ? 28 : 32)
          .px(10)
          .gap(6)
          .flex_none()
          .items_center()
          .rounded(R.control)
          .role("tab")
          .aria_selected(on)
          .accessibility_label(n ? `${label}, ${n}` : label)
          .text_size(13)
          .font_medium()
          .cursor_pointer()
          .text_color(on ? t.foreground : t.muted)
          .when(on, (el) => el.bg(t.selected))
          .when(!on, (el) => el.hover((s) => s.bg(t.hover).text_color(t.foreground)))
          .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
          .on_click((_e, cx) => {
            pick(v, cx);
            cx.notify();
          })
          .child(label)
          .when(n !== undefined && n !== null, (el) =>
            el.child(div().text_color(t.muted).font_normal().child(String(n))),
          );
      }),
    );
// Parts of one item, such as Description and Changes.
export const parts = (t, id, options, at, pick) =>
  h_flex()
    .w_full()
    .flex_none()
    .gap(20)
    .border_b(1)
    .border_color(t.border)
    .role("tab_list")
    .children(
      options.map(([v, label, n]) => {
        const on = v === at;
        return h_flex()
          .id(`${id}-${v}`)
          .pb(8)
          .gap(6)
          .role("tab")
          .aria_selected(on)
          .text_size(SIZE.body)
          .font_medium()
          .cursor_pointer()
          .border_b(2)
          .border_color(on ? t.foreground : t.background)
          .text_color(on ? t.foreground : t.muted)
          .hover((s) => s.text_color(t.foreground))
          .on_click((_e, cx) => {
            pick(v, cx);
            cx.notify();
          })
          .child(label)
          .when(Boolean(n), (el) => el.child(div().text_color(t.muted).font_normal().child(String(n))));
      }),
    );

// ---- inputs. On or off: toggle. Two to four short choices: segmented. Five or more: select. A number: stepper. Text:
// field.
export const toggle = (t, id, on, act, { off, name, asks } = {}) =>
  div()
    .id(id)
    .w(32)
    .h(18)
    .p(2)
    .flex()
    .flex_none()
    .rounded(9)
    .role("switch")
    .aria_selected(Boolean(on))
    .accessibility_label(`${name ?? id}, ${on ? "on" : "off"}`)
    .bg(asks ? warnTone(t) : on ? t.accent : t.input)
    .when(Boolean(on), (el) => el.justify_end())
    .when(Boolean(off), (el) => el.opacity(0.5))
    .when(!off, (el) =>
      el.cursor_pointer().on_click((_e, cx) => {
        act(!on, cx);
        cx.notify();
      }),
    )
    .child(
      h_flex()
        .size(14)
        .rounded_full()
        .items_center()
        .justify_center()
        .bg("#ffffff")
        .when(Boolean(asks), (el) => el.child(icon(t, "mouse-pointer-click", 10, "#18181b"))),
    );
export const segmented = (t, id, options, at, pick, off) =>
  h_flex()
    .flex_none()
    .p(2)
    .gap(2)
    .rounded(R.control)
    .bg(t.hover)
    .role("radio_group")
    .when(Boolean(off), (el) => el.opacity(0.5))
    .children(
      options.map(([v, label]) => {
        const on = v === at;
        return h_flex()
          .id(`${id}-${v}`)
          .h(28)
          .px(10)
          .items_center()
          .rounded(R.row)
          .border(1)
          .border_color(on ? t.input : t.hover)
          .text_size(13)
          .font_medium()
          .role("radio_button")
          .aria_selected(on)
          .text_color(on ? t.foreground : t.muted)
          .when(on, (el) => el.bg(t.raised))
          .when(!off && !on, (el) =>
            el
              .cursor_pointer()
              .hover((s) => s.text_color(t.foreground))
              .on_click((_e, cx) => {
                pick(v, cx);
                cx.notify();
              }),
          )
          .child(label);
      }),
    );
export function select(t, id, options, at, open, { flip, pick, off, width = 200 }) {
  const now = options.find(([v]) => v === at)?.[1] ?? "Choose";
  const box = h_flex()
    .id(id)
    .h(32)
    .w(width)
    .px(12)
    .gap(8)
    .items_center()
    .rounded(R.control)
    .border(1)
    .border_color(open ? t.accent : t.input)
    .bg(t.raised)
    .role("combo_box")
    .accessibility_label(now)
    .text_size(SIZE.body)
    .text_color(off ? t.dim : t.foreground)
    .when(!off, (el) =>
      el
        .cursor_pointer()
        .hover((s) => s.bg(t.hover))
        .on_click((_e, cx) => {
          flip(!open, cx);
          cx.notify();
        }),
    )
    .child(div().flex_1().min_w(0).truncate().child(now))
    .child(icon(t, "chevron-down", 14));
  return under(
    id,
    box,
    open &&
      menu(
        t,
        `${id}-list`,
        options.map(([v, label]) => ({
          id: v,
          label,
          on: v === at,
          act: (cx) => {
            flip(false, cx);
            pick(v, cx);
          },
        })),
        null,
        Math.max(width, 160),
      ),
    (cx) => {
      flip(false, cx);
      cx.notify();
    },
  );
}
// What was typed as a number, as text, or null when it cannot be used. range: lowest, highest, step, unit, what stands
// before it, decimals.
export function numberIn(typed, [low, high, , , , decimals = 0]) {
  const s = decimals ? typed.trim().replace(",", ".") : typed.trim(),
    n = Number(s);
  return (decimals ? new RegExp(`^\\d{1,6}(\\.\\d{1,${decimals}})?$`) : /^\d{1,6}$/).test(s) && n >= low && n <= high
    ? String(n)
    : null;
}
// The number is a field: a click or Tab goes into it, minus and plus are beside it. `box`: its InputState. `bad`: what
// is allowed, shown below it when the text cannot be used.
export function stepper(t, id, box, step, { off, unit, before, focus, bad, enter, hold } = {}) {
  const b = (k, name, by) =>
    h_flex()
      .id(`${id}-${k}`)
      .size(30)
      .flex_none()
      .items_center()
      .justify_center()
      .role("button")
      .accessibility_label(k === "minus" ? "Less" : "More")
      .when(!off, (el) =>
        el
          .cursor_pointer()
          .hover((s) => s.bg(t.hover))
          .on_click((_e, cx) => {
            step(by, cx);
            cx.notify();
          }),
      )
      .child(icon(t, name, 14, off ? "dim" : "muted"));
  const side = (s) =>
    div()
      .flex_none()
      .text_color(off ? t.dim : t.muted)
      .child(s);
  const middle = h_flex()
    .id(`${id}-box`)
    .h(30)
    .min_w(72)
    .px(6)
    .gap(1)
    .items_center()
    .justify_center()
    .text_size(SIZE.body)
    .when(!off, (el) =>
      el.cursor_text().on_mouse_down("left", (_e, cx) => {
        enter(cx);
        cx.notify();
      }),
    )
    .on_key_down((e, cx) => {
      const by = { up: 1, down: -1 }[e.key];
      if (!by || off) return;
      cx.stop_propagation();
      step(by, cx);
      cx.notify();
    })
    .when(Boolean(before), (el) => el.child(side(before)))
    .child(
      off
        ? text(t, box.value(), "body", "dim")
        : Input.new(box)
            .w(Math.max(1, box.value().length) * 9 + 10)
            .h(28)
            .px(0)
            .border(0)
            .bg(t.raised)
            .text_size(SIZE.body)
            .text_color(t.foreground),
    )
    .when(Boolean(unit), (el) => el.child(side(unit)));
  return v_flex()
    .flex_none()
    .items_end()
    .gap(4)
    .child(
      h_flex()
        .id(`${id}-all`)
        .on_mouse_down("left", () => hold?.())
        .h(32)
        .items_center()
        .rounded(R.control)
        .border(1)
        .border_color(bad ? t.blocked : focus ? t.accent : t.input)
        .bg(t.raised)
        .overflow_hidden()
        .child(b("minus", "minus", -1))
        .child(middle)
        .child(b("plus", "plus", 1)),
    )
    .when(Boolean(bad), (el) => el.child(text(t, bad, "small", "blocked").id(`${id}-bad`)));
}
// focus: this field has the keyboard. bad: its text cannot be used.
export const field = (t, input, { focus, bad } = {}) =>
  Input.new(input)
    .h(32)
    .px(10)
    .rounded(R.control)
    .border(1)
    .border_color(bad ? t.blocked : focus ? t.accent : t.input)
    .bg(t.raised)
    .text_size(SIZE.body)
    .text_color(t.foreground);
export const area = (t, input, h, { focus, bad } = {}) =>
  Textarea.new(input)
    .w_full()
    .h(h)
    .px(10)
    .py(7)
    .rounded(R.control)
    .border(1)
    .border_color(bad ? t.blocked : focus ? t.accent : t.input)
    .bg(t.raised)
    .text_size(SIZE.body)
    .text_color(t.foreground);
// A search field with its icon. `end` stands at its right, such as the key that opens it.
export const searchField = (t, input, { focus, end, bare } = {}) =>
  h_flex()
    .w_full()
    .h(32)
    .px(10)
    .gap(8)
    .items_center()
    .when(!bare, (el) =>
      el
        .rounded(R.control)
        .border(1)
        .border_color(focus ? t.accent : t.input)
        .bg(t.raised),
    )
    .child(icon(t, "search", 16))
    .child(
      Input.new(input)
        .flex_1()
        .h(30)
        .px(0)
        .border(0)
        .bg(bare ? t.surface : t.raised)
        .text_size(SIZE.body)
        .text_color(t.foreground),
    )
    .when(Boolean(end), (el) => el.child(end));
// The box to write a message in: the text on top, what it is for at the left below, the round button at the right.
export const composer = (t, focus, input, left, right) =>
  v_flex()
    .w_full()
    .flex_none()
    .p(8)
    .gap(6)
    .rounded(R.box)
    .border(1)
    .border_color(focus ? t.accent : t.input)
    .bg(t.raised)
    .child(input)
    .child(
      h_flex()
        .w_full()
        .gap(6)
        .items_center()
        .child(h_flex().flex_1().min_w(0).gap(6).items_center().children([left].flat().filter(Boolean)))
        .children([right].flat().filter(Boolean)),
    );
export const bare = (t, input) =>
  Input.new(input).w_full().h(30).px(6).border(0).bg(t.raised).text_size(SIZE.body).text_color(t.foreground);

// ---- surfaces
export const card = (t, ...kids) =>
  v_flex()
    .w_full()
    .flex_none()
    .p(14)
    .gap(10)
    .rounded(R.card)
    .border(1)
    .border_color(t.border)
    .bg(t.surface)
    .children(kids.flat().filter(Boolean));
// Rows in one frame with a line between them.
export const rows = (t, kids) =>
  v_flex()
    .w_full()
    .flex_none()
    .rounded(R.card)
    .border(1)
    .border_color(t.border)
    .bg(t.surface)
    .overflow_hidden()
    .children(
      kids
        .flat()
        .filter(Boolean)
        .map((el, n) => (n ? el.border_t(1).border_color(t.border) : el)),
    );
// A setting: what it is at the left, its control at the right. `below` is for what needs the whole width. `tone` colors
// the help when it says that something is wrong.
// `tight` is the same row in a list beside other things. `act` makes the whole row a way to somewhere: its control is
// then a word with an arrow (`leads`).
export const setting = (t, id, label, help, control, { below, said, bad, tone = "muted", tight, act } = {}) =>
  v_flex()
    .id(id)
    .w_full()
    .flex_none()
    .px(tight ? 12 : 16)
    .py(tight ? 7 : 12)
    .gap(8)
    .when(Boolean(act), (el) =>
      el
        .cursor_pointer()
        .hover((s) => s.bg(t.hover))
        .on_click((_e, cx) => {
          act(cx);
          cx.notify();
        }),
    )
    .child(
      h_flex()
        .w_full()
        .min_h(tight ? 20 : 28)
        .gap(12)
        .items_center()
        .child(
          v_flex()
            .flex_1()
            .min_w(0)
            .gap(3)
            .child(text(t, label, "row").w_full())
            .when(Boolean(help), (el) => el.child(text(t, help, "small", tone).w_full()))
            .when(Boolean(bad || said), (el) =>
              el.child(text(t, bad || said, "small", bad ? "blocked" : "ansi2").w_full()),
            ),
        )
        .when(Boolean(control), (el) => el.child(div().flex_none().child(control))),
    )
    .when(Boolean(below), (el) => el.child(below));
export const leads = (t, state, tone = "muted", open) =>
  h_flex()
    .gap(6)
    .items_center()
    .child(text(t, state, "small", tone).max_w(220).truncate().font_medium())
    .child(icon(t, open ? "chevron-down" : "chevron-right", 14, "dim"));
// A group's name in a list: icon, name, count and a line to the end.
export const group = (t, name, n, pic) =>
  h_flex()
    .w_full()
    .flex_none()
    .gap(8)
    .items_center()
    .when(Boolean(pic), (el) => el.child(typeof pic === "string" ? icon(t, pic, 14) : pic))
    .child(text(t, name, "small", "muted").flex_none().font_medium())
    .when(n !== undefined && n !== null, (el) => el.child(text(t, String(n), "small", "dim").flex_none()))
    .child(div().flex_1().h(1).bg(t.border));
export const heading = (t, name, n) =>
  h_flex()
    .w_full()
    .flex_none()
    .gap(6)
    .child(text(t, name, "small", "muted").font_medium())
    .when(n !== undefined && n !== null, (el) => el.child(text(t, String(n), "small", "dim")));
// An answer or a start in a list of them: its number and its words, and on the right what a click does.
export function choice(t, id, n, label, asks, act, { tight, hint = "", last } = {}) {
  return h_flex()
    .id(id)
    .when(!n, (el) => el.rounded_t(R.card - 1)) // its ground ends at the corners of the card around it
    .when(Boolean(last), (el) => el.rounded_b(R.card - 1))
    .w_full()
    .flex_none()
    .min_h(tight ? 30 : 38)
    .px(tight ? 10 : 12)
    .py(tight ? 5 : 8)
    .gap(10)
    .items_center()
    .border_color(t.border)
    .when(n > 0, (el) => el.border_t(1))
    .bg(asks ? tint(t.working) : t.surface)
    .cursor_pointer()
    .hover((s) => s.bg(asks ? tint(t.working, "38") : t.hover))
    .on_click((_e, cx) => {
      act(cx);
      cx.notify();
    })
    .child(
      asks
        ? h_flex()
            .w(20)
            .justify_center()
            .flex_none()
            .child(icon(t, "mouse-pointer-click", 16, "working"))
        : key(t, String(n + 1)),
    )
    .child(
      v_flex()
        .flex_1()
        .min_w(0)
        .child(text(t, label, tight ? "small" : "body"))
        .when(Boolean(asks), (el) =>
          el.child(
            h_flex()
              .gap(8)
              .items_center()
              .child(text(t, "Click again to send", "small", "working").font_medium())
              .child(fuse(t, id, asks)),
          ),
        ),
    )
    .when(Boolean(hint), (el) => el.child(text(t, hint, "small", "muted").flex_none()));
}
export const key = (t, label, on) =>
  h_flex()
    .h(20)
    .min_w(20)
    .px(5)
    .flex_none()
    .items_center()
    .justify_center()
    .rounded(R.chip)
    .bg(on ? t.accent : t.selected)
    .text_size(SIZE.small)
    .font_medium()
    .text_color(on ? t.accent_foreground : t.muted)
    .child(label);
export const tag = (t, label, tone = "muted") => {
  const c = t[tone] ?? tone;
  return div()
    .flex_none()
    .h(18)
    .px(6)
    .rounded(R.chip)
    .bg(tone === "muted" || !/^#[0-9a-f]{6}$/i.test(c) ? t.selected : `${c}24`)
    .text_size(SIZE.meta)
    .font_medium()
    .line_height("18px")
    .text_color(c)
    .child(label);
};
export const row = (t, id, on, act) =>
  h_flex()
    .id(id)
    .w_full()
    .flex_none()
    .px(12)
    .py(10)
    .gap(12)
    .items_start()
    .rounded(R.row)
    .cursor_pointer()
    .when(on, (el) => el.bg(t.selected))
    .when(!on, (el) => el.hover((s) => s.bg(t.hover)))
    .on_click((_e, cx) => {
      act(cx);
      cx.notify();
    });
// Which one of how many, and the way to the next. go(by) gives the click.
export const steps = (t, id, said, go) =>
  h_flex()
    .flex_none()
    .gap(2)
    .items_center()
    .child(text(t, said, "small", "muted").mr(4))
    .child(button(t, `${id}-prev`, "", go(-1), { icon: "chevron-left", kind: "quiet", small: true, tip: "Previous" }))
    .child(button(t, `${id}-next`, "", go(1), { icon: "chevron-right", kind: "quiet", small: true, tip: "Next" }));
export const empty = (t, title, sub, act, pic) =>
  v_flex()
    .flex_1()
    .w_full()
    .p(EDGE)
    .gap(6)
    .items_center()
    .justify_center()
    .when(Boolean(pic), (el) =>
      el.child(
        h_flex()
          .size(40)
          .mb(10)
          .items_center()
          .justify_center()
          .rounded(R.control)
          .border(1)
          .border_color(t.input)
          .bg(t.raised)
          .child(icon(t, pic, 18)),
      ),
    )
    .child(text(t, title, "title").font_semibold().text_center())
    .when(Boolean(sub), (el) => el.child(text(t, sub, "body", "muted").max_w(420).text_center()))
    .when(Boolean(act), (el) => el.child(div().pt(10).child(act)));
export const loading = (t, what) =>
  h_flex()
    .gap(8)
    .items_center()
    .child(spinner(t))
    .child(text(t, `Loading ${what}…`, "body", "muted"));
