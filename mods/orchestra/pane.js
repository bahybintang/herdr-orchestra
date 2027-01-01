// The line under each terminal, right below the box where the user types: who reads what they type there. The
// orchestrator has its tag
// on blue, a worker its tag, id and title, a plain terminal its folder. Words say it, never the color alone.
import { div, image, svg } from "gpui-kit";
import { h_flex } from "gpui-base";
import { home, panes, props, run, shared, spaces } from "herdr";
import { button, icon, spinner, tag, text } from "./ui.js";
import { crew, cut, flipMain, oneLine, tid, toMain } from "./util.js";

export const PAST = "Orchestrator (past)",
  TYPED = 600; // so many seconds "Meant for the orchestrator?" is offered after a message
const folder = (p) => (p ?? "").replace(home(), "~");

// "main", "past", "worker", "chat" (an agent without a task) or "plain".
export const kindOf = (p, data, space) =>
  p.terminal && p.terminal === data.main?.terminal
    ? "main"
    : data.tasks.some((x) => x.terminal && x.terminal === p.terminal)
      ? "worker"
      : !p.program?.agent
        ? "plain"
        : space === PAST
          ? "past"
          : "chat";
export const misplaced = (x, now = Date.now() / 1000) =>
  Boolean(x?.typed && !x.typed.moved && now - x.typed.at < TYPED);

// One strip for every terminal. The orchestrator's differs only in its colors.
const strip = (self, t, id, blue) =>
  self
    .measured(h_flex())
    .id(id)
    .size_full()
    .overflow_hidden()
    .pl(14)
    .pr(8)
    .gap(8)
    .items_center()
    .bg(blue ? `${t.accent}1f` : t.background)
    .border_t(1)
    .border_color(blue ? `${t.accent}80` : t.border);
const press = (t, id, label, tip, act, on) =>
  button(t, id, label, act, { small: true, tip, name: tip, on }).h(24).px(8).text_size(12);
const said = (t, label, ink) => text(t, label, "body", ink).min_w(0).truncate().font_medium();
const state = (self, t, st) =>
  st === "working"
    ? self.still
      ? icon(t, "spinner", 14, "ansi4")
      : spinner(t)
    : st === "blocked"
      ? tag(t, "Needs you", "ansi5")
      : st === "done"
        ? icon(t, "circle-check", 14, "done")
        : null;

export function orchestratorLine(self, t) {
  const m = self.data.main,
    wide = (self.room ?? 900) > 420;
  return strip(self, t, "chat-line", Boolean(m))
    .role("status")
    .accessibility_label(m ? "You are typing to the orchestrator" : "The orchestrator is not running")
    .on_click(() => {
      if (m?.terminal) run("pane.focus", { terminal: m.terminal });
    })
    .child(icon(t, "diamond", 14, m ? "accent" : "muted"))
    .child(tag(t, "Orchestrator", m ? "accent" : "muted").text_color(t[m ? "foreground" : "muted"]))
    .child(
      said(
        t,
        m ? "Reads what you type here" : shared("crew.pages")?.length ? "Not running" : "Not set up yet",
        m ? "foreground" : "muted",
      ),
    )
    .child(div().flex_1())
    .children([state(self, t, m?.status)].filter(Boolean))
    .child(press(t, "to-tab", wide ? "Back to your tab ⇧⌘H" : "⇧⌘H", "Go back to your tab (⇧⌘H)", () => flipMain(m)));
}

export function paneLine(self, t) {
  const pane = props()?.pane,
    all = panes(),
    p = all.find((x) => x.pane === pane);
  if (!p) return div();
  const x = self.data.tasks.find((k) => k.terminal && k.terminal === p.terminal),
    space = spaces().find((s) => (s.tabs ?? []).some((b) => b.id === p.tab))?.name,
    kind = kindOf(p, self.data, space),
    st = p.status;
  const name =
      p.name ||
      ((p.program?.agent || p.program?.shell) && p.program.name) ||
      (p.title && !/^t\d+$/.test(p.title) ? p.title : null) ||
      p.program?.name ||
      "Terminal",
    ink = p.focused ? "foreground" : "muted";
  const small = (id, pic, tip, command, args) =>
    button(t, `${id}-${pane}`, "", () => run(command, args), {
      icon: pic,
      kind: "quiet",
      small: true,
      tip,
      name: tip,
    }).size(24);
  const row = strip(self, t, `line-${pane}`)
    .on_hover((on, cx) => {
      self.over = on;
      cx.notify();
    })
    .on_click(() => run("pane.focus", { pane }));
  const own = p.title && !/^t\d+$/.test(p.title) ? p.title : name;
  const pic =
    kind === "plain"
      ? icon(t, "terminal", 14, ink)
      : p.program?.icon
        ? p.program.tint
          ? svg(p.program.icon).size(14).flex_none().text_color(t[ink])
          : image(p.program.icon).w(14).h(14).flex_none()
        : icon(t, "sparkles", 14, ink);
  const wide = (self.room ?? 900) > 620,
    slim = (self.room ?? 900) < 420; // the name stays, the buttons get shorter or go
  const away = kind !== "plain" && kind !== "main",
    wrong = kind === "worker" && misplaced(x),
    where = kind === "plain" ? folder(p.cwd) + (p.branch ? `, ${p.branch}` : "") : (p.branch ?? "");
  return row
    .child(pic)
    .when(kind === "worker", (el) =>
      el
        .role("status")
        .accessibility_label(`You are typing to a worker: ${x?.title}`)
        .child(tag(t, "Worker"))
        .child(tid(t, x?.id))
        .child(said(t, oneLine(x?.title), ink)),
    )
    .when(kind === "past", (el) =>
      el.child(tag(t, "Old orchestrator chat")).child(said(t, "Not the one that runs now", ink)),
    )
    .when(kind === "chat", (el) => el.child(tag(t, "Own chat")).child(said(t, own, ink)))
    .when(kind === "main", (el) => el.child(said(t, "Orchestrator", ink)))
    .when(kind === "plain", (el) => el.child(said(t, name, ink).flex_none().max_w(260)))
    .when(p.zoomed, (el) =>
      el.child(
        press(
          t,
          `zoomed-${pane}`,
          `Zoomed, ${all.filter((o) => o.tab === p.tab).length} panes`,
          "Show all panes",
          () => run("pane.zoom", { pane }),
          true,
        ),
      ),
    )
    .child(
      h_flex()
        .flex_1()
        .min_w(0)
        .gap(6)
        .items_center()
        .when(Boolean(where) && !slim, (el) =>
          el
            .child(icon(t, kind === "plain" ? "folder" : "git-branch", 13, "dim"))
            .child(text(t, where, "small", "dim").min_w(0).truncate()),
        ),
    )
    .children([state(self, t, st)].filter(Boolean))
    .when(Boolean(self.over), (el) =>
      el
        .child(small("ph-r", "columns-2", "Split right", "pane.split", { direction: "right", pane }))
        .child(small("ph-d", "rows-2", "Split down", "pane.split", { direction: "down", pane }))
        .child(
          small("ph-z", p.zoomed ? "minimize-2" : "maximize-2", p.zoomed ? "Show all panes" : "Zoom", "pane.zoom", {
            pane,
          }),
        )
        .child(small("ph-x", "close", "Close", "pane.close", { pane })),
    )
    .when(wrong, (el) =>
      el.child(
        press(
          t,
          `wrong-${pane}`,
          wide ? "Meant for the orchestrator?" : "Not for it?",
          `Sends your last message there, and tells this worker to go on without it: “${cut(oneLine(x?.typed?.text), 120)}”`,
          (cx) => {
            x.typed = { ...x.typed, moved: true };
            crew(["wrong-tab", x.id], cx, "Your message", "Sent to the orchestrator");
          },
          true,
        ),
      ),
    )
    .when(away && !(slim && wrong), (el) =>
      el.child(
        press(t, `to-main-${pane}`, wide ? "To orchestrator ⇧⌘H" : "⇧⌘H", "Go to the orchestrator (⇧⌘H)", () =>
          toMain(self.data.main),
        ),
      ),
    );
}
