// The top bar with its menus, and the line with the icons at the sidebar's bottom.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { focused, layout, openOverlay, panes, run, spaces, window } from "herdr";
import { SETTINGS, pages } from "./pages.js";
import { nextUp } from "./side.js";
import { INBOX, openSheet as sheet } from "./open.js";
import { waiting } from "./feeds.js";
import { R, button, icon, letters, menu, spinner, text } from "./ui.js";
import {
  HOME,
  LOOK,
  WORK,
  back,
  clock,
  crew,
  day,
  find,
  fitFoot,
  hue,
  narrow,
  pageAt,
  tabName,
  two,
  view,
} from "./util.js";
import { pinned, Details } from "./details.js";

export class Bar extends Details {
  // The task whose terminal has the screen, unless the user went back to the list.
  shown() {
    if (view() !== WORK) return null;
    const x = this.data.tasks.find((x) => x.terminal && x.terminal === focused()?.terminal);
    if (this.all && this.all !== x?.id) this.all = null;
    return x && this.all !== x.id ? x : null;
  }

  // ---- the bar over everything: where you are at the left, the panels at the right
  top(t) {
    const at = view(),
      page = pageAt(),
      hid = find(layout(), "sidebar")?.hidden,
      w = window(),
      lights = w?.platform === "macos" && !w.fullscreen;
    const crumb = (pic, name, ...kids) => [
      pic,
      text(t, name, "body", "muted").flex_none().font_medium(),
      text(t, "/", "body", "dim").flex_none(),
      ...kids,
    ];
    const act = (id, pic, tip, does, on) => button(t, id, "", does, { icon: pic, kind: "quiet", small: true, tip, on });
    const home = () => {
      const m = this.data.main;
      return crumb(
        icon(t, "diamond", 16, "accent"),
        "Orchestrator",
        button(
          t,
          "home-menu",
          h_flex()
            .gap(4)
            .items_center()
            .child(
              text(
                t,
                m
                  ? `Chat since ${day(m.started).toLowerCase()} ${clock(m.started)}`
                  : pages().length
                    ? "Not running"
                    : "Not set up yet",
              ).font_medium(),
            )
            .child(icon(t, "chevron-down", 14)),
          () => this.pop("home", 290),
          { kind: "quiet", small: true, tip: "Chat menu", name: "Chat menu" },
        ).px(6),
      );
    };
    const details = pinned()
        ? []
        : [
            act(
              "details",
              "details",
              this.detailsOpen() ? "Hide details" : "Show details",
              () => this.flipDetails(),
              this.detailsOpen(),
            ),
          ],
      files = !find(layout(), "panel")?.hidden;
    return h_flex()
      .size_full()
      .overflow_hidden()
      .pl(hid && lights ? 84 : hid ? 12 : 24)
      .pr(12)
      .gap(8)
      .items_center()
      .bg(t.background)
      .when(Boolean(hid), (el) =>
        el.child(act("side-show", "sidebar", "Show the sidebar", () => run("layout.show", { id: "sidebar" }))),
      )
      .child(
        h_flex()
          .flex_1()
          .min_w(0)
          .gap(8)
          .items_center()
          .overflow_hidden()
          .children(page ? [text(t, page).flex_none().font_medium()] : at === HOME ? home() : this.where(t, crumb)),
      )
      .when(!page, (el) =>
        el.child(
          h_flex()
            .flex_none()
            .gap(4)
            .children(
              at === HOME
                ? details
                : [
                    ...details,
                    act("split", "panel-bottom", "New terminal below", () => run("pane.split", { direction: "down" })),
                    act(
                      "files",
                      "panel-right",
                      files ? "Hide files and changes" : "Show files and changes",
                      () => this.flipFiles(),
                      files,
                    ),
                  ],
            ),
        ),
      );
  }

  // The project, then its tabs: the one on screen is the title, the others stand beside it.
  where(t, crumb) {
    const w = spaces().find((s) => s.active);
    if (!w) return [text(t, "No space open", "body", "muted")];
    const all = panes(),
      list = w.tabs ?? [],
      one = list.length < 2,
      at = focused()?.tab ?? list[0]?.id;
    const tab = (b) => {
      const ps = all.filter((p) => p.tab === b.id),
        on = b.id === at,
        x = this.data.tasks.find((x) => x.terminal && ps.some((p) => p.terminal === x.terminal)),
        name = tabName(b, ps, this.data.tasks),
        state = x && ["needs", "working"].includes(x.group) ? x.group : null;
      const menu = () =>
        openOverlay({
          mod: "orchestra-side",
          kind: "popup",
          width: 220,
          props: { menu: "tab", tab: b.id, space: w.id },
        });
      return h_flex()
        .id(`t-${b.id}`)
        .h(28)
        .px(8)
        .gap(6)
        .items_center()
        .min_w(on ? 90 : 40)
        .max_w(one ? 640 : 260)
        .rounded(R.control)
        .cursor_pointer()
        .tooltip(name)
        .when(on && !one, (el) => el.bg(t.selected))
        .when(!on, (el) => el.flex_initial())
        .hover((s) => s.bg(on && !one ? t.selected : t.hover))
        .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
        .on_mouse_down("right", (_e, cx) => {
          cx.stop_propagation();
          menu();
        })
        .on_mouse_down("middle", (_e, cx) => {
          cx.stop_propagation();
          run("tab.close", { id: b.id });
        })
        .on_click((e, cx) => {
          cx.stop_propagation();
          if ((e.click_count ?? 1) > 1) run("tab.rename", { id: b.id });
          else if (on) menu();
          else run("tab.select", { id: b.id });
        })
        .when(Boolean(state) && !on, (el) =>
          el.child(state === "working" ? spinner(t, 12) : icon(t, LOOK.needs[2], 13, LOOK.needs[1])),
        )
        .child(
          text(t, name, "body", on ? "foreground" : "muted")
            .min_w(0)
            .truncate()
            .font_medium(),
        )
        .when(on, (el) => el.child(icon(t, "chevron-down", 14)));
    };
    return [
      ...crumb(letters(t, two(w.name), hue(t, w.name)), w.name),
      ...list.map(tab),
      button(t, "tab-new", "", () => openOverlay({ mod: "new-menu", kind: "popup", width: 260, height: 500 }), {
        icon: "plus",
        kind: "quiet",
        small: true,
        tip: "New tab, agent or space",
      }),
    ];
  }

  // As high as its rows: one that waits for its second click can take two lines.
  pop(kind, width) {
    openOverlay({ mod: "orchestra", kind: "popup", width, props: { role: "menu", kind } });
  }

  popMenu(t) {
    const shut = () => this.leave(),
      does = (id, label, pic, act, more) => ({
        id,
        label,
        icon: pic,
        act: (cx) => {
          shut();
          act(cx);
        },
        ...more,
      });
    const rows = [
      does("board", "Show or hide details", "details", () => this.flipDetails()),
      does("chats", "Earlier chats", "history", () => sheet("History", { chats: true })),
      does("note", "New note", "notebook-pen", () => sheet(INBOX, { add: true })),
      null,
      {
        id: "fresh",
        label: "New orchestrator chat",
        icon: "compose",
        sub: "⇧⌘N",
        arm: "fresh",
        sure: "Click again. This chat moves to History",
        act: (cx) =>
          this.arm("fresh", cx, (cx) => {
            this.fresh(cx);
            shut();
          }),
      },
    ];
    return menu(t, "pop", rows, (arm) => this.asks(arm), 288)
      .mt(0)
      .border(0)
      .rounded(0)
      .shadow_none();
  }

  // ---- the sidebar's bottom: the limits in one line, and the fixed place of every page. On a page the line is the way
  // back.
  // In the place of the limits when crew's recorder stopped or a file of it is broken: without this, all would look
  // quiet.
  illLine(t, slim) {
    const { at, why } = this.ill,
      title = at ? `crew has not followed your work since ${clock(at)}` : why,
      tip = at && why ? `${title}. ${why}` : title,
      again = (cx) => crew(["restart"], cx, "Start crew again", "crew starts again");
    if (slim)
      return button(t, "ill", "", again, {
        icon: "circle-alert",
        kind: "quiet",
        tip: `${tip}. Click to start it again.`,
      });
    return h_flex()
      .id("ill")
      .h(32)
      .px(10)
      .gap(8)
      .items_center()
      .rounded(R.row)
      .bg(`${t.blocked}1f`)
      .tooltip(tip)
      .child(icon(t, "circle-alert", 14, "blocked"))
      .child(
        text(t, at ? `Not followed since ${clock(at)}` : why, "small")
          .flex_1()
          .min_w(0)
          .truncate(),
      )
      .when(Boolean(at), (el) => el.child(button(t, "ill-go", "Start again", again, { small: true })));
  }

  foot(t) {
    const page = pageAt(),
      up = nextUp(this.data).n + waiting(this.feeds),
      meter = pages().find((p) => p.rows?.limits),
      plan = (meter && this.plan) ?? [],
      get = (n) => plan.find((u) => u.name === n),
      all = [
        ["5h", get("5h")],
        ["Week", get("Week")],
      ].filter(([, u]) => u),
      tone = (n) => (n >= 90 ? "blocked" : n >= 75 ? "working" : "muted");
    const pic = ({ title: name, icon: pic_ }, tip, sign) =>
      button(t, `go-${name}`, "", () => sheet(name), {
        icon: pic_,
        kind: "quiet",
        tip: tip ?? name,
        name: tip ?? name,
        on: page === name,
      })
        .relative()
        .when(Boolean(sign), (el) => el.child(sign));
    const count =
      up > 0 &&
      h_flex()
        .absolute()
        .top(1)
        .right(0)
        .h(14)
        .min_w(14)
        .px(3)
        .items_center()
        .justify_center()
        .rounded_full()
        .bg(t.accent)
        .text_size(9)
        .font_bold()
        .text_color(t.accent_foreground)
        .child(up > 99 ? "99" : String(up));
    const signs = {
      // what a page's icon says besides its name
      inbox: [up ? `Inbox: ${up} need${up === 1 ? "s" : ""} you` : "Inbox", count],
    };
    for (const p of pages()) {
      const f = this.feeds?.[p.id];
      if (p.feed)
        signs[p.id] = [
          f ? `${p.title}: ${f.word}. ${f.title}` : p.title,
          f &&
            div()
              .absolute()
              .top(5)
              .right(5)
              .size(7)
              .rounded_full()
              .bg(t[f.tone] ?? t.dim)
              .border(1)
              .border_color(t.chrome),
        ];
    }
    const line = page
      ? h_flex()
          .id("back")
          .h(32)
          .px(10)
          .gap(8)
          .items_center()
          .rounded(R.row)
          .cursor_pointer()
          .text_color(t.muted)
          .hover((s) => s.bg(t.hover))
          .on_click(() => back())
          .role("button")
          .child(icon(t, "arrow-left", 16))
          .child(text(t, "Back", "body", "muted").font_medium())
          .child(div().flex_1())
          .child(text(t, "Esc", "small", "dim"))
      : !meter
        ? div().h(32)
        : h_flex()
            .id("limits")
            .h(32)
            .px(10)
            .gap(10)
            .items_center()
            .rounded(R.row)
            .cursor_pointer()
            .hover((s) => s.bg(t.hover))
            .on_click(() => sheet(meter.title))
            .tooltip("Claude's limits. Click for usage and cost")
            .role("button")
            .child(text(t, "Claude", "small", "muted").flex_1())
            .children(
              all.length
                ? all.map(([n, u]) =>
                    h_flex()
                      .flex_none()
                      .gap(4)
                      .child(text(t, n, "small", "dim"))
                      .child(text(t, `${u.used}%`, "small", tone(u.used)).font_medium()),
                  )
                : [text(t, this.src.errors?.[meter.id] ? "Not known" : "Loading", "small", "dim")],
            );
    fitFoot();
    const slim = narrow(),
      most = Math.max(0, ...all.map(([, u]) => u.used)),
      short = page
        ? button(t, "back", "", () => back(), { icon: "arrow-left", kind: "quiet", tip: "Back (Esc)" })
        : !meter
          ? div().h(28)
          : h_flex()
              .id("limits")
              .h(28)
              .items_center()
              .cursor_pointer()
              .tooltip("Claude's limits. Click for usage and cost")
              .on_click(() => sheet(meter.title))
              .child(text(t, all.length ? `${most}%` : "–", "small", tone(most)).font_medium());
    return v_flex()
      .size_full()
      .px(8)
      .pb(8)
      .justify_end()
      .gap(2)
      .bg(t.chrome)
      .when(slim, (el) => el.items_center())
      .child(this.ill && !page ? this.illLine(t, slim) : slim ? short : line)
      .child(
        (slim ? v_flex().items_center().gap(2) : h_flex().w_full().justify_between()).children(
          [...pages().filter((p) => p.title === SETTINGS), ...pages().filter((p) => p.title !== SETTINGS)].map((p) =>
            pic(p, ...(signs[p.id] ?? [])),
          ),
        ),
      );
  }
}
