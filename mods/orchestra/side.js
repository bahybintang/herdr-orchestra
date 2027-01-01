// "Needs you" at the top of the details: the next question of the chat or of one task.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { exec, settings } from "herdr";
import { INBOX, openSheet } from "./open.js";
import { R, SIDE, bare, composer, icon, sendButton, steps, text as says } from "./ui.js";
import { ORDER, about, besides, mark, originOf, sourceOf, titleOf, word } from "./source.js";
import { clock, cut, day, plainText, toMain } from "./util.js";
import { openIn, need } from "./item.js";
import { ASKS, Inbox } from "./inbox.js";

const points_ = (f) => f?.kind === "point" && (f.ask ?? "").startsWith("- ");

// The count for the header and the board, and what is up next.
export const nextUp = (data) => {
  const l = need(data);
  return {
    n: l.length,
    by: Object.fromEntries(ORDER.map((s) => [s, l.filter((i) => originOf(i) === s).length])),
    first: l[0],
    stop: l.some((i) => i.kind === "prompt"),
    text: l[0] ? cut(plainText(titleOf(l[0])), 200) : "",
  };
};

// ---- "Needs you" at the top of the side panel: one question at a time, with everything to answer it. It asks for no
// space when nothing needs the user.
export class Side extends Inbox {
  startSide(cx) {
    this.page = "Side";
    this.at = {};
    this.tab = {};
    this.startFollow(cx);
  }

  // What was sent and did not go in yet, where the user clicked, with the reason. It goes when the message does. Their
  // answers show at once;
  // what waits for the orchestrator only after half a minute, or it would come and go while they type there.
  held_(t, task) {
    const why = (h, whose) =>
        (h.why ?? "it goes out in a moment")
          .replace("the user is", "you are")
          .replace("its input box", `${whose} input box`),
      m = this.data.main;
    const line = (id, said, label, act) =>
      h_flex()
        .id(id)
        .w_full()
        .flex_none()
        .p(SIDE)
        .gap(10)
        .items_center()
        .rounded(R.card)
        .border(1)
        .border_color(t.working)
        .bg(t.surface)
        .child(icon(t, "clock", 16, "working"))
        .child(says(t, said, "small").flex_1().min_w(0))
        .child(this.button(t, `${id}-go`, label, act, { small: true }));
    return [
      ...(this.data.tasks ?? [])
        .filter((x) => x.held && (task ? x.id === task : x.held.mine))
        .map((x) =>
          line(
            `held-${x.id}`,
            `Waiting: ${why(x.held, "the worker's")}. ${x.held.mine ? "Your answer" : "A message"} for “${cut(x.title, 60)}” goes in by itself after that.`,
            "Open its tab",
            () => this.openTab({ f: x }),
          ),
        ),
      ...(!task && m?.held && Date.now() / 1000 - m.held.since > 30
        ? [
            line(
              "held-main",
              `Waiting: ${why(m.held, "the orchestrator's")}. The orchestrator gets its messages after that.`,
              "Open the chat",
              () => toMain(m),
            ),
          ]
        : []),
    ];
  }

  // Its rows. With a task: only what that task asks.
  sideRows(t, task) {
    return need(this.data)
      .filter((i) => !this.gone[i.id] && (!task || (i.kind && i.task === task)))
      .map((i) => (i.kind ? this.askRow(t, i, "") : this.itemRow(i, "")));
  }

  side(t, task) {
    this.back_();
    this.page = task ? "Task" : "Side";
    this.list = this.sideRows(t, task);
    const r = this.current(),
      w = this.waiting(),
      pos = w.findIndex((x) => x.id === r?.id);
    if (!r) return null;
    this.at[this.page] = r.id;
    this.mine(r);
    const { f, i } = r,
      said =
        f && !points_(f) && f.kind !== "prompt"
          ? cut(plainText(besides(f.ask, f.title) || (f.kind === "close" ? "" : f.context)), 200)
          : "",
      stop = f?.kind === "prompt",
      src = sourceOf(r),
      color = stop ? t.blocked : t.ansi5,
      open = () => openSheet(INBOX, { show: r.id }),
      wrap = (s, size, tone) =>
        div()
          .w_full()
          .text_size(size)
          .line_height(`${Math.round(size * 1.42)}px`)
          .text_color(tone)
          .child(s);
    const { pick, quietly } = this.parts(t, r, true),
      row = () => h_flex().w_full().flex_wrap().gap(6),
      points = points_(f) ? f.ask.split("\n") : [],
      link = i?.links?.[0];
    const when = this.button(
        t,
        "k-later",
        this.putOff === r.id ? "Later: when?" : "Later",
        () => {
          this.putOff = this.putOff === r.id ? null : r.id;
        },
        { on: this.putOff === r.id, small: true },
      ),
      more = this.button(t, "k-more", "Details", open, { small: true });
    return v_flex()
      .id("needs-you")
      .w_full()
      .flex_none()
      .p(SIDE)
      .gap(8)
      .rounded(R.card)
      .bg(t.surface)
      .border(1)
      .border_color(`${color}80`)
      .when(!task, (el) =>
        el.child(
          h_flex()
            .w_full()
            .gap(6)
            .items_center()
            .child(icon(t, "circle-question-mark", 14, color))
            .child(says(t, "Needs you", "small", color).flex_none().font_medium())
            .child(div().flex_1())
            .when(w.length > 1, (e2) =>
              e2.child(steps(t, "k", `${pos + 1} of ${w.length}`, (by) => (cx) => this.move(by, cx))),
            ),
        ),
      )
      .child(
        h_flex()
          .w_full()
          .gap(8)
          .items_start()
          .child(mark(t, src, 18))
          .child(
            v_flex()
              .flex_1()
              .min_w(0)
              .child(
                h_flex()
                  .w_full()
                  .gap(6)
                  .child(word(t, src, 12))
                  .when(Boolean(f?.customer), (e2) =>
                    e2.child(
                      div()
                        .flex_1()
                        .min_w(0)
                        .truncate()
                        .text_size(12)
                        .font_semibold()
                        .text_color(t.foreground)
                        .child(f.customer),
                    ),
                  ),
              )
              .child(
                wrap(
                  f
                    ? ((task ? null : f.about) ?? ASKS[f.kind])
                    : i.source === "slack"
                      ? `${i.place}, from ${r.name}`
                      : i.source === "jira"
                        ? i.key
                        : `${day(r.ts)} ${clock(r.ts)}`,
                  12,
                  t.muted,
                ),
              ),
          ),
      )
      .child(wrap(cut(r.title, 900), 13, t.foreground).font_semibold())
      .when(Boolean(said), (el) => el.child(wrap(said, 12, t.muted)))
      .children(points.map((l) => wrap(plainText(l.replace(/^- /, "• ")), 12, t.muted)))
      .when(Boolean(i && about(i)), (el) => el.child(wrap(about(i ?? {}), 12, t.muted)))
      .when(Boolean(i), (el) =>
        el.child(
          row()
            .when(Boolean(link), (e2) =>
              e2.child(this.button(t, "k-link", openIn(i), () => exec("open", [link]), { kind: "main", small: true })),
            )
            .child(when)
            .child(this.noButton(t, r, quietly[0], { small: true }))
            .child(more),
        ),
      )
      .when(stop, (el) =>
        el
          .when(Boolean(f.prompt?.command), (e2) =>
            e2.child(
              div()
                .w_full()
                .p(8)
                .rounded(8)
                .bg(t.background)
                .font_family(settings().font_family ?? "JetBrains Mono")
                .text_size(11)
                .line_height("16px")
                .text_color(t.foreground)
                .child(cut(f.prompt.command, 900)),
            ),
          )
          .child(
            row()
              .child(
                this.button(t, "k-tab", "Open its tab to answer", () => this.openTab(r), { kind: "main", small: true }),
              )
              .child(when)
              .child(more),
          ),
      )
      .when(Boolean(f) && !stop, (el) =>
        el
          .when(this.putOff !== r.id, (el) =>
            el.child(
              v_flex()
                .w_full()
                .gap(8)
                .child(
                  v_flex()
                    .w_full()
                    .rounded(8)
                    .when(f.options.length > 0, (e2) => e2.border(1).border_color(t.border))
                    .overflow_hidden()
                    .children(this.optionsOf(r).map((o, x) => pick(x, o))),
                )
                .child(
                  composer(
                    t,
                    this.focus_ === "own",
                    bare(t, this.own.input),
                    [says(t, "Your own answer", "small", "muted").px(6)],
                    sendButton(
                      t,
                      "own-send",
                      (cx) => this.own.fire(cx),
                      !this.own.input.value().trim(),
                      "Send your own answer",
                    ),
                  ),
                ),
            ),
          )
          .child(
            row()
              .child(when)
              .child(this.noButton(t, r, quietly[0], { small: true }))
              .when(Boolean(f.terminal) && !task, (e2) =>
                e2.child(this.button(t, "k-tab", "Open its tab", () => this.openTab(r), { small: true })),
              )
              .child(more),
          ),
      )
      .when(this.putOff === r.id, (el) => el.child(this.whenBox(t, (s, cx) => this.off(r, s, cx), true)));
  }
}
