// History: when agents ran on a day, and every task by the day it ended. A task opens at the right, like everything
// else.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { exec, home } from "herdr";
import { proofRows } from "./proof.js";
import { Refresh } from "./refresh.js";
import { EDGE, R, WIDEST, button, icon, letters, tag, text as says } from "./ui.js";
import { clock, crew, money, plainText, day, go, hour2, hue, lasted, midnight, oneLine, two } from "./util.js";

export class History extends Refresh {
  get CHATS() {
    return "\u0000main";
  } // the filter for the orchestrator's own chats

  timeline(t) {
    const from = this.day,
      to = midnight(from, 1),
      now = Date.now() / 1000,
      lanes = {};
    for (const x of this.past.tasks)
      for (const [a, b] of x.spans ?? []) {
        const start = Math.max(a, from),
          end = Math.min(b ?? now, to);
        if (end > start && (!this.customer || x.customer === this.customer))
          (lanes[x.customer] ??= []).push({ x, start, end });
      }
    const all = Object.values(lanes).flat(),
      hour = (s) => (s - from) / 3600;
    let first = all.length ? Math.floor(Math.min(...all.map((s) => hour(s.start)))) : 9,
      last = all.length ? Math.ceil(Math.max(...all.map((s) => hour(s.end)))) : 17;
    while (last - first < 8) {
      if (last < 24) last++;
      else first--;
    }
    const track = Math.max(180, (this.width || 800) - 28 - 92),
      px = track / (last - first),
      step = last - first > 12 || track < 420 ? 3 : 2,
      ticks = [];
    for (let h = first; h < last; h += step) ticks.push(h);
    const move = (n) => (_cx) => {
      this.day = midnight(this.day, n);
    };
    return v_flex()
      .id("timeline")
      .w_full()
      .p(14)
      .gap(4)
      .rounded(R.card)
      .border(1)
      .border_color(t.border)
      .bg(t.surface)
      .on_size_change((size, cx) => {
        const w = Math.round(size.width / this.zoom());
        if (w !== this.width) {
          this.width = w;
          cx.notify();
        }
      })
      .child(
        h_flex()
          .w_full()
          .pb(4)
          .gap(4)
          .items_center()
          .child(says(t, day(from)).font_medium().mr(4))
          .child(
            button(t, "prev", "", move(-1), {
              icon: "chevron-left",
              kind: "quiet",
              small: true,
              tip: "The day before",
            }),
          )
          .child(
            button(t, "nextd", "", move(1), {
              icon: "chevron-right",
              kind: "quiet",
              small: true,
              tip: "The day after",
              off: from >= midnight(now),
            }),
          )
          .child(div().flex_1())
          .when(this.costs?.today !== undefined, (el) =>
            el.child(says(t, `Cost today ${money(this.costs.today)}`, "small", "muted")),
          ),
      )
      .when(!all.length, (el) => el.child(says(t, "No agent ran on this day", "small", "muted")))
      .when(all.length > 0, (el) =>
        el
          .child(
            h_flex()
              .w_full()
              .pl(92)
              .children(
                ticks.map((h) =>
                  div()
                    .w(px * Math.min(step, last - h))
                    .flex_none()
                    .text_size(11)
                    .text_color(t.dim)
                    .child(`${hour2(h)}:00`),
                ),
              ),
          )
          .children(
            Object.entries(lanes).map(([c, list]) =>
              h_flex()
                .w_full()
                .h(22)
                .items_center()
                .child(says(t, c, "small", "muted").w(92).flex_none().truncate())
                .child(
                  div()
                    .relative()
                    .w(track)
                    .flex_none()
                    .h(18)
                    .rounded(R.chip)
                    .bg(t.hover)
                    .children(
                      list.map(({ x, start, end }, i) =>
                        div()
                          .id(`s-${c}-${i}`)
                          .absolute()
                          .top(3)
                          .left((hour(start) - first) * px)
                          .w(Math.max(3, ((end - start) / 3600) * px))
                          .h(12)
                          .rounded(3)
                          .bg(hue(t, c))
                          .hover((s) => s.opacity(0.8))
                          .cursor_pointer()
                          .tooltip(`${x.title} (${x.id}), ${clock(start)} to ${clock(end)}`)
                          .on_click((_e, cx) => {
                            this.pick(x.id);
                            this.jump = x.id;
                            cx.notify();
                          }),
                      ),
                    ),
                ),
            ),
          )
          .child(says(t, "When agents were running, per project", "small", "muted").pt(4)),
      );
  }

  historyRows(t) {
    if (this.customer === this.CHATS)
      return [...(this.past.mains ?? [])]
        .reverse()
        .map((m) => ({
          id: m.session,
          m,
          group: day(m.started),
          title: `Chat from ${clock(m.started)}${m.ended ? ` to ${clock(m.ended)}` : ", open now"}`,
          sub: m.ended ? `Lasted ${lasted(m.ended - m.started)}` : "The one that runs now",
          tag: m.ended ? null : "Open",
          tone: "ansi2",
          ts: m.started,
          when: clock(m.started),
        }))
        .filter((r) => this.hit(r.title, r.group));
    const cost = this.costs?.tasks ?? {},
      rows = this.past.tasks
        .filter(
          (x) =>
            (!this.customer || x.customer === this.customer) &&
            this.hit(x.id, x.customer, x.title, oneLine(x.ask), oneLine(x.outcome)),
        )
        .map((x) => ({
          id: x.id,
          x,
          group: day(x.ended ?? x.created),
          name: x.customer,
          title: x.title,
          num: x.id,
          sub: [x.customer, cost[x.id] !== undefined && money(cost[x.id]), oneLine(plainText(x.outcome || x.ask))]
            .filter(Boolean)
            .join(", "),
          tag: x.state !== "closed" ? "Open" : null,
          tone: "ansi2",
          ts: x.ended ?? x.created,
          when: clock(x.ended ?? x.created),
        }));
    if (this.jump) {
      let n = 0,
        last = null;
      for (const r of rows) {
        if (r.group !== last) {
          n++;
          last = r.group;
        }
        if (r.id === this.jump) {
          this.scroll.scroll_to_item(n);
          break;
        }
        n++;
      }
      this.jump = null;
    }
    return rows;
  }

  // view/history.json has older tasks in short. The rest is read when one is opened.
  whole(x) {
    this.full ??= {};
    if (!x.light || this.full[x.id]) return { ...x, ...this.full[x.id] };
    this.full[x.id] = { note: "Loading" };
    this.loads.push(async () => {
      let d;
      try {
        const r = await exec(`${home()}/.crew/bin/crew`, ["show", "--json", x.id], { timeout: 30000 });
        d = r.code ? null : JSON.parse(r.stdout);
      } catch (_e) {
        d = null;
      }
      this.full[x.id] = d ?? { note: "The rest could not be read. It is in crew's own files: crew show " + x.id };
    });
    return { ...x, ...this.full[x.id] };
  }

  historyDetail(t, r) {
    const m = r.m,
      x = r.x && this.whole(r.x),
      page = (head, title, acts, ...body) =>
        v_flex()
          .size_full()
          .child(head)
          .child(
            v_flex()
              .id(`h-${r.id}`)
              .flex_1()
              .min_h(0)
              .w_full()
              .overflow_y_scrollbar()
              .child(
                v_flex()
                  .w_full()
                  .max_w(WIDEST + 2 * EDGE)
                  .px(EDGE)
                  .py(18)
                  .gap(18)
                  .child(says(t, title, "title").w_full().font_semibold())
                  .child(h_flex().gap(8).children(acts))
                  .children(body.flat().filter(Boolean)),
              ),
          );
    if (m)
      return page(
        this.panelHead(t, r, [icon(t, "diamond", 16, "accent"), says(t, "Orchestrator", "small", "muted")]),
        `${day(m.started)}, ${r.title}`,
        m.ended
          ? [
              this.button(
                t,
                `m-${m.session}`,
                "Reopen",
                (cx) => {
                  crew(["resume", m.session], cx, "Reopen");
                  this.leave("crew-home");
                },
                true,
              ),
            ]
          : [],
        m.ended && this.say(t, "It opens again with its whole text, next to the chat that runs now.", "muted"),
      );
    const live = x.state !== "closed",
      cost = this.costs?.tasks?.[x.id],
      proof = proofRows(t, x.proof),
      fact = (k, v) =>
        v_flex()
          .flex_none()
          .gap(1)
          .child(says(t, k, "small", "muted"))
          .child(says(t, v)),
      text = (name, s) => this.section(t, name, this.md(t, `fld-${name}-${x.id}`, s));
    return page(
      this.panelHead(t, r, [
        letters(t, two(x.customer), hue(t, x.customer)),
        says(t, x.customer, "small", "muted").min_w(0).truncate(),
        live && tag(t, "Open", "ansi2"),
      ]),
      x.title,
      [
        this.button(
          t,
          `r-${x.id}`,
          live ? "Open its tab" : "Reopen",
          (cx) => {
            if (live) {
              this.leave("crew-worker");
              go(x);
              return;
            }
            crew(["resume", x.id, "--focus"], cx, "Reopen");
            this.leave("crew-worker");
          },
          true,
        ),
      ],
      h_flex()
        .w_full()
        .flex_wrap()
        .gap(24)
        .children(
          [
            fact("Task", x.id),
            fact("Started", `${day(x.created)} ${clock(x.created)}`),
            x.ended && fact("Closed", `${day(x.ended)} ${clock(x.ended)}`),
            cost !== undefined && fact("Cost", money(cost)),
          ].filter(Boolean),
        ),
      x.note && this.say(t, x.note, "muted"),
      text("You asked", x.ask || "Not recorded"),
      x.outcome && text("Result", x.outcome),
      proof.length > 0 && this.section(t, "Proof", ...proof),
      (x.decisions ?? []).map((d, n) =>
        this.section(
          t,
          d.by === "you" ? "You decided" : "Orchestrator decided",
          this.md(t, `dec-${x.id}-${n}`, `${d.q ? `${d.q}\n\n` : ""}${d.a}${d.why ? `\n\nWhy: ${d.why}` : ""}`),
        ),
      ),
      x.links?.length > 0 && this.section(t, "Links", ...x.links.map((l, i) => this.link(t, `l-${x.id}-${i}`, l))),
      x.events?.length > 0 &&
        this.section(
          t,
          "What happened",
          ...x.events.slice(-12).map((e) =>
            h_flex()
              .w_full()
              .gap(10)
              .items_start()
              .child(says(t, clock(e.ts), "small", "dim").w(40).flex_none())
              .child(
                says(
                  t,
                  `${e.kind}${e.by ? ` (${e.by})` : ""}${e.text ? `: ${oneLine(e.text).slice(0, 180)}` : ""}`,
                  "small",
                  "muted",
                )
                  .flex_1()
                  .min_w(0),
              ),
          ),
        ),
    );
  }
}
