// The details at the right: the next question and what waits, or the page of the task that is open.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { layout, layoutOptions, run, shared } from "herdr";
import { pages } from "./pages.js";
import { openSheet as sheet } from "./open.js";
import { SOURCES, mark, moduleSources } from "./source.js";
import { proofRows } from "./proof.js";
import { R, SIDE, button, card, heading, icon, letters, tabs, tag, text } from "./ui.js";
import {
  HOME,
  ago,
  badge,
  branchOf,
  clock,
  crew,
  cut,
  day,
  find,
  go,
  hue,
  lasted,
  model,
  money,
  oneLine,
  place,
  plainText,
  two,
  view,
} from "./util.js";
import { Sheet } from "./sheet.js";

// chosen in Herdr's Look: the details are always there, and Herdr refuses to hide them
export const pinned = () => layoutOptions()?.keep_details === true;
export const DETAILS = ["crew-board", "crew-task"]; // the same panel beside the chat and beside a tab: open or closed together

export class Details extends Sheet {
  // ---- the details at the right
  detailsOpen() {
    return pinned() || !find(layout(), view() === HOME ? DETAILS[0] : DETAILS[1])?.hidden;
  }

  // The panel's own part of that: from a task's page back to the questions, or one further.
  called() {
    const s = shared("crew.side"),
      fresh = s?.at && s.at !== this.callAt && Date.now() - s.at < 5000;
    this.callAt = s?.at;
    if (!fresh) return;
    const x = this.shown();
    if (x) {
      this.all = x.id;
      return;
    }
    if (s.step && this.page === "Side") {
      const n = this.next(this.current());
      if (n) {
        this.at.Side = n.id;
        this.reset();
      }
    }
  }

  // ---- the details
  // A thing to open: who, what, since when.
  sideCard(t, id, pic, name, tone, title, when, sub, act, line) {
    return v_flex()
      .id(id)
      .w_full()
      .flex_none()
      .p(SIDE)
      .gap(3)
      .rounded(R.card)
      .bg(t.surface)
      .border(1)
      .border_color(line ?? t.border)
      .cursor_pointer()
      .hover((s) => s.bg(t.hover))
      .on_click(act)
      .child(
        h_flex()
          .w_full()
          .gap(8)
          .items_center()
          .child(pic)
          .child(text(t, name, "small", tone).flex_1().min_w(0).truncate().font_medium())
          .child(when),
      )
      .child(text(t, title).w_full().font_medium())
      .when(Boolean(sub), (el) => el.child(text(t, sub, "small", "muted").w_full()));
  }

  // What needs the user now, and what is done. What works or waits stands in the sidebar.
  board(t) {
    const all = this.data.tasks,
      of = (g) => all.filter((x) => x.group === g).sort((a, b) => b.since - a.since),
      ask = this.side(t),
      mods = pages()
        .map((p) => [p, this.feeds?.[p.id]])
        .filter(([, f]) => f),
      cards = mods.flatMap(([p, f]) => (f.cards ?? []).map((c) => [p, c])),
      rests = mods.filter(([, f]) => f.rest),
      busy = of("working").length;
    const asks = new Set((this.data.follow ?? []).filter((i) => i.kind !== "decision").map((i) => i.task)),
      age = (s) => text(t, ago(s), "small", "muted").flex_none();
    moduleSources();
    const task = (x) =>
      this.sideCard(
        t,
        `k-${x.id}`,
        letters(t, two(x.customer), hue(t, x.customer)),
        x.customer,
        "muted",
        x.title,
        age(x.since),
        cut(plainText(x.now ?? ""), x.group === "needs" ? 260 : 110),
        () => {
          this.all = null;
          go(x);
        },
      );
    const list = (name, g) => {
        const rows = of(g).filter((x) => !asks.has(x.id));
        return rows.length ? [heading(t, name, rows.length).px(4).pt(8), ...rows.map(task)] : [];
      },
      calm = !ask && !cards.length && !rests.length && !of("needs").length && !of("review").length;
    return v_flex()
      .id("board")
      .size_full()
      .px(SIDE)
      .pb(SIDE)
      .gap(8)
      .overflow_y_scrollbar()
      .children(
        cards.map(([p, c]) =>
          this.sideCard(
            t,
            `pg-${c.id}`,
            icon(t, p.icon, 16, "blocked"),
            c.name,
            c.tone === "blocked" ? "blocked" : "muted",
            c.title,
            text(t, c.end ?? "", "small", "muted").flex_none(),
            c.sub && cut(c.sub, 200),
            () => sheet(p.title, { show: c.open }),
            t[c.tone],
          ),
        ),
      )
      .children(this.held_(t))
      .when(Boolean(ask), (el) => el.child(ask))
      .children(
        rests.map(([p, f]) =>
          h_flex()
            .id(`rest-${p.id}`)
            .w_full()
            .flex_none()
            .p(SIDE)
            .gap(8)
            .items_center()
            .rounded(R.card)
            .border(1)
            .border_color(t.border)
            .bg(t.surface)
            .cursor_pointer()
            .hover((s) => s.bg(t.hover))
            .on_click(() => sheet(p.title))
            .child(SOURCES[p.id] ? mark(t, p.id, 18) : icon(t, p.icon))
            .child(text(t, f.rest).flex_1().min_w(0))
            .child(icon(t, "chevron-right", 14)),
        ),
      )
      .children([...list("Needs you", "needs"), ...list("Done", "review")])
      .when(calm, (el) =>
        el.child(
          card(
            t,
            text(t, "Nothing needs you").font_medium(),
            text(
              t,
              busy
                ? `${busy} of ${this.data.max} tasks work now. They are in the sidebar.`
                : "New questions show up here.",
              "small",
              "muted",
            ),
          ),
        ),
      );
  }

  task(t, x) {
    const ask = this.side(t, x.id),
      past = this.past.tasks.find((p) => p.id === x.id),
      branch = branchOf(x.terminal),
      needs = x.group === "needs",
      proof = x.outcome ? proofRows(t, x.proof) : [];
    const ran = (past?.spans ?? []).reduce((n, [a, b]) => n + (b ?? Date.now() / 1000) - a, 0),
      fact = ([pic, n, v]) =>
        h_flex()
          .w_full()
          .min_h(30)
          .py(4)
          .px(4)
          .gap(10)
          .items_center()
          .child(icon(t, pic, 16))
          .child(text(t, n, "body", "muted").flex_none())
          .child(text(t, v).flex_1().min_w(0).text_right());
    const events = (past?.events ?? [])
        .filter((e) => !["working", "stopped", "continued"].includes(e.kind))
        .slice(-14)
        .reverse(),
      part = (name, ...body) =>
        v_flex()
          .w_full()
          .px(14)
          .py(12)
          .gap(6)
          .border_t(1)
          .border_color(t.border)
          .child(heading(t, name))
          .children(body);
    const all = v_flex()
      .w_full()
      .flex_none()
      .rounded(R.card)
      .border(1)
      .border_color(t.border)
      .bg(t.surface)
      .overflow_hidden()
      .child(
        v_flex()
          .w_full()
          .px(14)
          .py(12)
          .gap(6)
          .child(
            h_flex()
              .w_full()
              .gap(8)
              .items_center()
              .child(letters(t, two(x.customer), hue(t, x.customer)))
              .child(text(t, x.customer, "small", "muted").flex_1().min_w(0).truncate().font_medium())
              .child(badge(t, x.group))
              .child(
                button(
                  t,
                  "back",
                  "",
                  () => {
                    this.all = x.id;
                  },
                  { small: true, kind: "quiet", icon: "inbox", tip: "Show what needs you" },
                ),
              ),
          )
          .child(text(t, x.title).w_full().font_semibold())
          .when(x.tags?.length > 0, (el) =>
            el.child(
              h_flex()
                .flex_wrap()
                .gap(4)
                .children(x.tags.map((g) => tag(t, g))),
            ),
          ),
      )
      .child(
        v_flex()
          .w_full()
          .px(10)
          .py(6)
          .border_t(1)
          .border_color(t.border)
          .children(
            [
              ["ticket", "Task", x.id],
              ...(pages().some((p) => p.cost) ? [["wallet", "Cost", money(this.costs.tasks?.[x.id])]] : []),
              ["timer", "Ran for", ran ? lasted(ran) : "–"],
              ["sparkles", "Model", model(x.model) ?? "–"],
              ["folder", "Folder", place(x.folder)],
              ["git-branch", "Branch", branch ?? "–"],
            ].map(fact),
          ),
      )
      .when(!ask, (el) =>
        el.child(
          part(
            needs ? "Question" : "Latest message",
            this.md(t, `now-${x.id}`, (needs ? x.now : x.said_md || x.now) || "Nothing yet", 13),
          ),
        ),
      )
      .when(Boolean(x.outcome), (el) => el.child(part("Result", this.md(t, `out-${x.id}`, x.outcome, 13))))
      .when(Boolean(proof.length), (el) => el.child(part("Proof", ...proof)))
      .child(part("You asked", text(t, cut(oneLine(x.ask) || "–", 260), "small").w_full()))
      .when(x.links?.length > 0, (el) => el.child(part("Links", ...x.links.map((l, i) => this.link(t, `l-${i}`, l)))))
      .when(events.length > 0, (el) =>
        el.child(
          part(
            "What happened",
            ...events.map((e) =>
              h_flex()
                .id(`e-${e.ts}-${e.kind}`)
                .w_full()
                .gap(8)
                .items_start()
                .tooltip(day(e.ts))
                .child(text(t, clock(e.ts), "small", "dim").w(36).flex_none())
                .child(
                  text(
                    t,
                    `${e.kind[0].toUpperCase()}${e.kind.slice(1)}${e.text ? `: ${cut(oneLine(e.text), 160)}` : ""}`,
                    "small",
                    "muted",
                  )
                    .flex_1()
                    .min_w(0),
                ),
            ),
          ),
        ),
      )
      .child(
        h_flex()
          .w_full()
          .px(10)
          .py(10)
          .gap(6)
          .items_center()
          .border_t(1)
          .border_color(t.border)
          .when(x.group === "review", (el) =>
            el.child(
              button(t, "ok", "Mark reviewed", (cx) => crew(["review", x.id], cx, "Mark reviewed"), {
                kind: "main",
                small: true,
              }),
            ),
          )
          .child(
            this.twice(
              t,
              `c-${x.id}`,
              "Close task",
              x.group === "working"
                ? "Click again to stop the worker and close it"
                : "Click again to close it. History keeps it",
              (cx) =>
                crew(
                  ["close", "--force", "--", x.id, oneLine(x.outcome || x.now) || "Closed from the panel."],
                  cx,
                  "Close task",
                ),
              { small: true },
            ),
          ),
      );
    return v_flex()
      .size_full()
      .child(
        v_flex()
          .id(`task-${x.id}`)
          .flex_1()
          .min_h(0)
          .w_full()
          .px(SIDE)
          .pb(SIDE)
          .gap(8)
          .overflow_y_scrollbar()
          .children([...this.held_(t, x.id), ask, all].filter(Boolean)),
      )
      .child(
        div()
          .w_full()
          .flex_none()
          .px(SIDE)
          .pb(SIDE)
          .child(this.box_(t, "msg", [text(t, "To the orchestrator", "small", "muted").px(6)])),
      );
  }

  panel(t) {
    const at = find(layout(), "panel-body")?.active ?? "files";
    return h_flex()
      .size_full()
      .px(10)
      .gap(6)
      .items_center()
      .bg(t.background)
      .border_b(1)
      .border_color(t.border)
      .child(
        tabs(
          t,
          "panel",
          [
            ["files", "Files"],
            ["changes", "Changes"],
          ],
          at,
          (id) => run("layout.select", { stack: "panel-body", child: id }),
        ),
      )
      .child(div().flex_1())
      .child(
        button(t, "panel-x", "", () => run("layout.hide", { id: "panel" }), {
          icon: "close",
          kind: "quiet",
          small: true,
          tip: "Close",
        }),
      );
  }
}
