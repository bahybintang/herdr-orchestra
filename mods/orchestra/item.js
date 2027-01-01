// One item of the Inbox in full: what it asks, its facts and its answers.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { exec, settings } from "herdr";
import { History } from "./history.js";
import { press } from "./feeds.js";
import { openSheet } from "./open.js";
import { EDGE, R, SIZE, WIDEST, bare, button, composer, empty, key, sendButton, steps, text as says } from "./ui.js";
import {
  SOURCES,
  about,
  besides,
  bySource,
  isMessage,
  emoji,
  mark,
  originOf,
  pageFor,
  sourceOf,
  titleOf,
  typeName,
  unseen,
  word,
} from "./source.js";
import { ago, clock, crew, cut, day, isWeb, midnight, oneLine, plainText, tid } from "./util.js";

export const openIn = (i) => `Open in ${SOURCES[i.source]?.of?.title ?? "the browser"}`;
export const itemOf = (r) => r?.f ?? r?.i,
  // takes(r): it can be answered here
  takes = (r) => Boolean(itemOf(r)) && !r.over && !r.gone && r.f?.kind !== "prompt";
export const later = (i) => (i.until ?? 0) > Date.now() / 1000;
export const asked = (data) => (data.follow ?? []).filter((i) => !later(i));
export const need = (data) =>
  bySource(
    [...asked(data), ...(data.inbox ?? []).filter((i) => i.show === "needs").sort((a, b) => b.ts - a.ts)],
    originOf,
  ); // what needs the user now: the count everywhere
export const toGroups = (i) => (i.groups ?? []).map((g) => `@${g}`).join(", "),
  nameOf = (i) => i.name ?? (i.source === "note" ? "You" : isMessage(i) ? null : i.key) ?? i.who;
export const two = (n) => String(n).padStart(2, "0"),
  at = (s) =>
    `${midnight(s) === midnight(Date.now() / 1000, 1) ? "tomorrow" : day(s).replace(/^(Today|Yesterday)$/, (x) => x.toLowerCase())} ${clock(s)}`,
  stamp = (s) => {
    const d = new Date(s * 1000);
    return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`;
  };

export class Item extends History {
  optionsOf(r) {
    return r?.f ? r.f.options.map((o) => [o, o]) : r?.i ? this.choices(r) : [];
  } // [what it says, what is sent]
  off(r, when, cx) {
    if (!itemOf(r) || r.over || r.gone) return false;
    this.done(r, ["later", "--", r.id, when], cx);
    this.quietTill = Date.now() + 300;
    this.keys?.focus();
  }

  times() {
    const now = Date.now() / 1000,
      nine = (n) => midnight(now, n) + 9 * 3600,
      monday = (8 - new Date().getDay()) % 7 || 7;
    return [
      ["In 2 hours", now + 2 * 3600],
      ["Tomorrow 09:00", nine(1)],
      ["Next Monday 09:00", nine(monday === 1 ? 8 : monday)],
    ];
  }

  none(r, cx) {
    this.done(r, ["dismiss", "--", r.id], cx);
  }

  parts(t, r, tight) {
    const f = r.f ?? { kind: "item", options: [] },
      prompt = f.kind === "prompt";
    const pick = (n, [label, message]) => {
      const id = `o-${r.id}-${n}`,
        on = this.armed === id;
      return h_flex()
        .id(id)
        .w_full()
        .flex_none()
        .px(tight ? 10 : 12)
        .py(tight ? 5 : 9)
        .gap(10)
        .items_center()
        .border_color(t.border)
        .when(n > 0, (el) => el.border_t(1))
        .bg(on ? t.selected : t.surface)
        .cursor_pointer()
        .hover((s) => s.bg(t.hover))
        .text_size(tight ? 12.5 : 13)
        .on_click((_e, cx) => {
          this.arm(id, cx, (cx) => this.answer(r, message, cx));
          cx.notify();
        })
        .child(key(t, String(n + 1), on))
        .child(div().flex_1().min_w(0).line_height("20px").text_color(t.foreground).child(label))
        .child(
          div()
            .flex_none()
            .text_size(12)
            .text_color(on ? t.accent : t.muted)
            .child(
              on
                ? tight
                  ? "Click again"
                  : "Click again to send"
                : n === 0 && f.kind !== "close" && !tight
                  ? "Suggested"
                  : "",
            ),
        );
    };
    const quietly =
      f.kind === "close"
        ? ["Leave it open", null]
        : f.kind === "point"
          ? ["Not needed", "This drops it for good."]
          : ["Not needed", null];
    return { f, prompt, pick, quietly };
  }

  // How far they are and the arrows, at the right of every item's first line. They never move and no button stands next
  // to them, so that a second click on › cannot land on another one.
  arrows(t, r) {
    const w = this.waiting(),
      pos = w.findIndex((x) => x.id === r.id);
    if (pos < 0 || w.length < 2) return [];
    return [steps(t, "f", `${pos + 1} of ${w.length}`, (by) => (cx) => this.move(by, cx))];
  }

  // The first line of every item: the mark, where it is from and since when, and the way to the next one.
  head(t, r, name, sub, id) {
    const src = sourceOf(r);
    return this.panelHead(t, r, [
      mark(t, src, 18),
      word(t, src, 14, r.word),
      id && tid(t, id),
      says(t, [name, sub].filter(Boolean).join(", "), "small", "muted").min_w(0).truncate(),
    ]);
  }

  page_(id, head, ...kids) {
    return v_flex()
      .flex_1()
      .min_h(0)
      .w_full()
      .child(head)
      .child(
        v_flex()
          .id(id)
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
              .gap(16)
              .children(kids.flat().filter(Boolean)),
          ),
      );
  }

  big(t, text) {
    const long = text.length > 160;
    return div()
      .w_full()
      .flex_none()
      .text_size(long ? SIZE.body : SIZE.title)
      .line_height(long ? "19px" : "21px")
      .when(!long, (el) => el.font_semibold())
      .text_color(t.foreground)
      .child(text);
  }

  card(t, el) {
    return v_flex().w_full().flex_none().p(12).rounded(12).bg(t.surface).border(1).border_color(t.border).child(el);
  }

  followDetail(t, r) {
    const f = r.f,
      p = f.prompt,
      prompt = f.kind === "prompt",
      rest = prompt ? "" : besides(f.ask, f.title),
      cut_ = rest && rest !== (f.ask ?? "").trim(); // cut_: the question itself was in it
    const more = [cut_ ? rest : "", f.context].filter(Boolean).join("\n\n"),
      links = unseen(f.links, f.ask, f.context).slice(0, 6);
    return this.page_(
      `f-${r.id}`,
      this.head(
        t,
        r,
        f.oncall
          ? `From ${pageFor(f)?.title ?? "a module that is off"}`
          : (f.about ?? (f.kind === "point" ? "Closed tasks" : "The orchestrator asks")),
        `${r.name}, ${r.over ? `settled ${at(f.ended)}` : `waits ${ago(f.ts)}, since ${at(f.ts)}`}`,
        f.task,
      ),
      this.big(t, plainText(f.title)),
      r.over && this.section(t, "How it was settled", this.md(t, `how-${r.id}`, f.how ?? "")),
      prompt &&
        p?.command &&
        this.section(
          t,
          p.exact ? "The exact command" : "The command as its tab shows it, it can be cut off",
          v_flex()
            .id(`cmd-${r.id}`)
            .w_full()
            .max_h(260)
            .overflow_y_scrollbar()
            .p(12)
            .rounded(8)
            .bg(t.background)
            .border(1)
            .border_color(t.border)
            .font_family(settings().font_family ?? "JetBrains Mono")
            .text_size(12)
            .line_height("17px")
            .text_color(t.foreground)
            .children(
              p.command.split("\n").map((l) =>
                div()
                  .w_full()
                  .child(l || " "),
              ),
            ),
        ),
      prompt && p?.why && this.section(t, "Why Claude asks", this.say(t, oneLine(p.why))),
      prompt &&
        !r.over &&
        v_flex()
          .w_full()
          .flex_none()
          .gap(8)
          .child(
            this.say(
              t,
              `Only its own tab can answer this.${p?.by && p.by > Date.now() / 1000 ? ` Without an answer Claude refuses it by itself at ${clock(p.by)}.` : ""} It leaves this list by itself.`,
            ),
          )
          .child(h_flex().child(this.button(t, "f-open", "Open its tab to answer", () => this.openTab(r), true))),
      rest &&
        !cut_ &&
        this.section(
          t,
          f.kind === "close" ? "What it reports" : f.kind === "point" ? "What is still open" : "In full",
          this.card(t, this.md(t, `a-${r.id}`, rest)),
        ),
      more && this.section(t, "What you need to know", this.md(t, `c-${r.id}`, more)),
      this.filling(t, f),
      pageFor(f) &&
        h_flex().child(this.button(t, "f-oncall", `Open ${pageFor(f).title}`, () => openSheet(pageFor(f).title))),
      links.length > 0 && this.section(t, "Links", ...links.map((l, n) => this.link(t, `fl-${n}`, l))),
    );
  }

  filling(t, i) {
    return (
      i.waiting && div().text_size(14).text_color(t.working).child("The orchestrator is adding context and choices…")
    );
  }

  // A Slack message, a Jira ticket or an own note: the same page as a follow-up.
  itemDetail(t, r) {
    const i = r.i,
      said_ = isMessage(i),
      when = `${day(r.ts)} ${clock(r.ts)}`,
      text = emoji(i.md || i.ask || i.title),
      title = titleOf(i),
      rest = said_ ? text : besides(besides(text, i.title), title),
      links = unseen(i.links?.slice(i.source === "note" ? 0 : 1), text, i.context);
    return this.page_(
      `i-${r.id}`,
      this.head(
        t,
        r,
        said_
          ? `${i.place[0].toUpperCase()}${i.place.slice(1)}, from ${r.name}`
          : i.source !== "note"
            ? (i.key ?? "")
            : "",
        [i.source !== "note" ? i.who : "", when, toGroups(i) && `to ${toGroups(i)}`].filter(Boolean).join(", "),
      ),
      !said_ && this.big(t, title),
      r.gone && this.section(t, "Why it was cleared", this.say(t, `${i.cleared}. ${day(i.ended)} ${clock(i.ended)}`)),
      i.before?.length > 0 &&
        this.section(
          t,
          "Earlier in this thread",
          v_flex()
            .w_full()
            .pl(12)
            .gap(10)
            .border_l(2)
            .border_color(t.border)
            .children(
              i.before.map((b, n) =>
                h_flex()
                  .w_full()
                  .gap(8)
                  .items_start()
                  .child(this.avatar(b.name, 20))
                  .child(
                    v_flex()
                      .flex_1()
                      .min_w(0)
                      .gap(1)
                      .child(
                        h_flex()
                          .gap(6)
                          .items_center()
                          .child(div().text_size(12).font_semibold().text_color(t.muted).child(b.name))
                          .child(div().text_size(11).text_color(t.muted).child(clock(b.ts))),
                      )
                      .child(this.md(t, `b-${i.id}-${n}`, emoji(b.md) || "(no text)")),
                  ),
              ),
            ),
        ),
      rest && this.card(t, this.md(t, `m-${i.id}`, rest)),
      i.why &&
        !r.gone &&
        this.section(
          t,
          i.show === "aside" ? "Why it is set aside" : "Why it is here",
          this.say(t, [about(i), i.why].filter(Boolean).join(". ")),
        ),
      i.context &&
        this.section(
          t,
          i.source === "note" ? "What the orchestrator found" : "Context from the orchestrator",
          this.md(t, `c-${r.id}`, i.context),
        ),
      this.filling(t, i),
      links.length > 0 && this.section(t, "Links", ...links.map((l, n) => this.link(t, `l-${n}`, l))),
    );
  }

  noButton(t, r, label, more) {
    return this.twice(
      t,
      `no-${r.id}`,
      label,
      r.f?.kind === "close"
        ? "Click again to leave the task open"
        : r.f?.kind === "point"
          ? "Click again to drop it for good"
          : "Click again to remove it from the list",
      (cx) => this.none(r, cx),
      more,
    );
  }

  // Always in sight, however long the item is, and the same for every source: choose an answer or type one, or put it
  // off.
  followAnswer(t, r) {
    const x = itemOf(r),
      { f, prompt, pick, quietly } = this.parts(t, r),
      opts = this.optionsOf(r),
      url = r.i?.links?.[0],
      back = (id, label, args, main) =>
        this.button(
          t,
          id,
          label,
          (cx) => {
            this.reset();
            crew(args, cx, label);
          },
          main,
        );
    if (r.over) return null;
    const small = { small: true },
      acts = [
        url && this.button(t, "open-url", openIn(r.i), () => exec("open", [url]), { ...small, icon: "external-link" }),
        !prompt &&
          f.terminal &&
          this.button(t, "f-tab", "Open its tab", () => this.openTab(r), { ...small, icon: "terminal" }),
        !r.gone &&
          (r.i?.show === "aside"
            ? back("back", "It needs me", ["inbox", r.id, "--back"], { kind: "main", small: true })
            : r.off && r.i?.show !== "new"
              ? back("f-now", "Bring it back now", ["later", "--", r.id, "now"], small)
              : this.button(
                  t,
                  "f-later",
                  this.putOff === r.id ? "Later: when?" : "Later",
                  () => {
                    this.putOff = this.putOff === r.id ? null : r.id;
                  },
                  { ...small, icon: "clock", on: this.putOff === r.id },
                )),
        r.gone && back("back", "Put back", ["inbox", r.id, "--back"], { kind: "main", small: true }),
        takes(r) && this.noButton(t, r, quietly[0], small),
        takes(r) &&
          !x.waiting &&
          this.button(
            t,
            "f-ctx",
            "Tell me more first",
            (cx) => crew(["context", "--", r.id], cx, "Tell me more", "The orchestrator is looking into it"),
            small,
          ),
      ].filter(Boolean),
      bar = h_flex().flex_1().min_w(0).flex_wrap().gap(6).items_center().children(acts),
      text = this.own.input.value();
    return this.dock(
      t,
      this.putOff === r.id && this.whenBox(t, (s, cx) => this.off(r, s, cx)),
      takes(r) &&
        this.putOff !== r.id &&
        opts.length > 0 &&
        v_flex()
          .w_full()
          .rounded(R.card)
          .border(1)
          .border_color(t.border)
          .bg(t.surface)
          .overflow_hidden()
          .children(opts.map((o, n) => pick(n, o))),
      takes(r) && this.putOff !== r.id
        ? composer(
            t,
            this.focus_ === "own",
            bare(t, this.own.input),
            bar,
            sendButton(
              t,
              "own-send",
              (cx) => this.own.fire(cx),
              !text.trim(),
              f.kind === "close" ? "Send what must change" : "Send your own answer",
            ),
          )
        : bar,
    );
  }

  // When it should come back: the same three times every day, or one of their own.
  whenBox(t, act, tight) {
    return v_flex()
      .w_full()
      .flex_none()
      .gap(8)
      .child(
        h_flex()
          .w_full()
          .flex_wrap()
          .gap(6)
          .children(
            this.times().map(([name, ts], n) =>
              button(t, `t-${n}`, name, (cx) => act(stamp(ts), cx), {
                small: tight,
                lead: key(t, String(n + 1), false),
              }),
            ),
          ),
      )
      .child(tight ? this.input(t, "back", this.back.input).w_full() : this.input(t, "back", this.back.input).w(300));
  }

  // A point the orchestrator keeps, or a closed task: what it is, and the way back.
  keptDetail(t, r) {
    const l = r.l,
      c = r.c,
      x = l ?? c,
      set = (args, said) => (cx) => {
        this.reset();
        crew(["points", ...args], cx, said, said);
      },
      drops = l?.drafts ? `Click again to drop it with ${l.drafts} draft${l.drafts === 1 ? "" : "s"}` : null;
    return this.page_(
      `kept-${r.id}`,
      this.head(t, r, r.name, `closed ${at(l ? l.ts : c.ended)}`, l ? l.task : c.id),
      v_flex()
        .w_full()
        .gap(16)
        .child(this.big(t, x.title))
        .when(Boolean(l), (el) =>
          el
            .child(this.section(t, "Still open", this.md(t, `l-${l.id}`, l.text)))
            .child(
              this.say(
                t,
                `${l.back ? `It comes to you ${at(l.back)}.` : "It has no day. The orchestrator looks at it once a week."}${l.who ? ` It waits for ${l.who}.` : ""}${l.about ? ` It belongs to “${l.about}”.` : ""}`,
              ),
            )
            .when(Boolean(l.note), (e2) => e2.child(div().text_size(12).text_color(t.muted).child(l.note)))
            .child(
              h_flex()
                .w_full()
                .flex_wrap()
                .gap(6)
                .child(
                  this.button(
                    t,
                    "l-when",
                    "Bring it back on…",
                    () => {
                      this.putOff = this.putOff === r.id ? null : r.id;
                    },
                    { on: this.putOff === r.id },
                  ),
                )
                .child(
                  drops
                    ? this.twice(
                        t,
                        `ld-${l.id}`,
                        "Done",
                        drops,
                        set(["done", l.id, "You said it is done"], "Marked as done"),
                      )
                    : this.button(
                        t,
                        `ld-${l.id}`,
                        "Done",
                        set(["done", l.id, "You said it is done"], "Marked as done"),
                      ),
                )
                .child(
                  this.twice(
                    t,
                    `lr-${l.id}`,
                    "Not needed",
                    drops ?? "Click again to drop it for good",
                    set(["remove", l.id], "Removed"),
                  ),
                )
                .when(Boolean(pageFor(l)), (e2) =>
                  e2.child(
                    this.button(t, "l-oncall", `Open ${pageFor(l).title}`, () =>
                      openSheet(pageFor(l).title, {
                        show: l.oncall,
                        end: { tiny: l.tiny, customer: l.customer, text: l.text, ts: l.ts },
                      }),
                    ),
                  ),
                ),
            )
            .when(this.putOff === r.id, (e2) =>
              e2.child(this.whenBox(t, (s, cx) => set(["set", l.id, "--on", s], "It comes back then")(cx))),
            ),
        )
        .when(Boolean(c), (el) =>
          el
            .child(
              this.section(
                t,
                c.closed_by === "main" ? "Closed by the orchestrator" : "How it ended",
                this.md(t, `c-${c.id}`, c.outcome || "Not recorded"),
              ),
            )
            .child(
              h_flex().child(
                this.button(
                  t,
                  "reopen",
                  "Reopen",
                  (cx) => {
                    crew(["resume", c.id], cx, "Reopen", "Open again, with its whole chat");
                  },
                  true,
                ),
              ),
            ),
        )
        .when(x.links?.length > 0, (el) =>
          el.child(this.section(t, "Links", ...x.links.slice(0, 6).map((u, n) => this.link(t, `kl-${n}`, u)))),
        ),
    );
  }

  // An item of another module: what it says, its buttons, and the way to its own page, which has everything else.
  feedPane(t, r) {
    const e = r.e,
      done = this.pressed?.[r.id] ?? {},
      open = (e.links ?? [])
        .filter(([, url]) => isWeb(url))
        .map(([label, url], n) =>
          this.button(t, `fe-l${n}`, label, () => exec("open", [url]), { small: true, icon: "external-link" }),
        );
    const click = (b) => (cx) => {
      if (this.pressed?.[r.id]?.busy) return;
      this.pressed = { ...this.pressed, [r.id]: { busy: b.busy ?? `${b.label}…` } };
      cx.notify();
      cx.spawn(async (cx) => {
        const x = await press(r, b);
        this.pressed = { ...this.pressed, [r.id]: x.stays ? {} : { ...x, b } };
        if (x.ok && b.say)
          crew(["say", "--about", this.about(r), "--", b.say], cx, "Your message", "Sent to the orchestrator");
        this.reloadFeeds?.(cx);
        cx.notify();
      });
    };
    const buttons = done.busy
      ? [this.dead(t, done.busy)]
      : done.ok
        ? [this.dead(t, done.more ? "Done, with a remark" : (done.b.done ?? "Done"))]
        : (e.buttons ?? []).map((b, n) =>
            b.sure
              ? this.twice(t, `fe-${n}-${r.id}`, b.label, b.sure, click(b), b.main)
              : this.button(t, `fe-${n}-${r.id}`, b.label, click(b), b.main),
          );
    return v_flex()
      .size_full()
      .child(
        this.page_(
          `fe-${r.id}`,
          this.head(t, r, e.name, [e.sub, e.ts && `since ${at(e.ts)}`].filter(Boolean).join(", ")),
          this.big(t, e.title),
          e.text && this.card(t, this.md(t, `fe-${r.id}`, e.text)),
          buttons.length > 0 &&
            v_flex()
              .w_full()
              .gap(8)
              .child(h_flex().w_full().flex_wrap().gap(6).children(buttons))
              .when(Boolean(e.note) && !done.ok, (el) => el.child(says(t, e.note, "small", "muted").w_full()))
              .when(Boolean(done.more), (el) =>
                el.child(says(t, cut(done.more ?? "", 220), "small", "working").w_full()),
              )
              .when(Boolean(done.why), (el) =>
                el.child(
                  says(
                    t,
                    `Not done: ${cut(done.why ?? "", 220)} ${done.b?.instead ?? ""}`,
                    "small",
                    "blocked",
                  ).w_full(),
                ),
              ),
          h_flex()
            .w_full()
            .flex_wrap()
            .gap(8)
            .child(
              this.button(
                t,
                "fe-open",
                `Open in ${r.of.title}`,
                () => openSheet(r.of.title, e.open ? { show: e.open } : {}),
                { small: true },
              ),
            )
            .children(open),
        ),
      )
      .child(this.dock(t, this.box_(t, "msg", [says(t, "To the orchestrator", "small", "muted").px(6)])));
  }

  // The keys, always in sight below the question.
  followFoot(t, r) {
    const live = itemOf(r) && !r.over && !r.gone,
      n = this.optionsOf(r).length,
      link = r?.f?.terminal ? "open its tab" : r?.i?.links?.[0] ? openIn(r.i).replace("Open", "open") : null;
    const find = this.query() ? ["Esc", "clear the filter"] : r ? ["/", "filter"] : null;
    const keys = this.finding
      ? [
          ...(this.list.length > 1 ? [["↑ ↓", "move"]] : []),
          ...(r ? [["Enter", "to the list"]] : []),
          ...(this.query() ? [["Esc", "clear the filter"]] : []),
        ]
      : [
          ...(this.waiting().length > 1 || (r && this.list.length > 1) ? [["↑ ↓", "move"]] : []),
          ...(live && takes(r)
            ? [
                ...(n
                  ? [
                      [n > 1 ? `1 to ${n}` : "1", "choose"],
                      ["Enter twice", "send"],
                    ]
                  : []),
                ["W", "own answer"],
              ]
            : []),
          ...(live && !r.off ? [["L", "later"]] : []),
          ...(live && takes(r) ? [["N twice", r.f?.kind === "close" ? "leave it open" : "not needed"]] : []),
          ...(live && link ? [["O", link]] : []),
        ];
    // not on a second line only for this one
    if (!this.finding && find && (this.query() || keys.length < 6)) keys.push(find);
    return keys.length
      ? h_flex()
          .flex_none()
          .w_full()
          .px(EDGE)
          .pb(12)
          .gap(12)
          .flex_wrap()
          .text_size(12)
          .children(
            keys.map(([k, what]) =>
              h_flex().flex_none().gap(6).items_center().child(key(t, k)).child(div().text_color(t.muted).child(what)),
            ),
          )
      : null;
  }

  // Nothing to answer: why, and the way back to the rest.
  none_(t, over) {
    const said = this.search.input.value().trim(),
      q = said && ` “${cut(said, 40)}”`,
      type = this.type(),
      where = type ? ` in ${typeName(type)}` : "",
      below = this.aside + this.ended,
      n = this.others;
    const title = !over
      ? ""
      : q
        ? below
          ? `Nothing with${q}${where} needs you`
          : `No match for${q}${where}`
        : type
          ? `Nothing${where} needs you`
          : "Nothing needs you";
    const more = n
      ? `${q ? "Found in" : "Waiting in"} other types: ${n}.`
      : q
        ? below
          ? "What was found is under “Not for you now”."
          : "“Not for you now” was searched too."
        : "New questions, and what others need from you, show up here.";
    return empty(
      t,
      title,
      more,
      (q || type) &&
        h_flex()
          .gap(6)
          .children(
            [
              type && this.button(t, "all-types", "Show all types", (cx) => this.choose("all", cx)),
              q && this.button(t, "no-filter", "Clear the filter", (cx) => this.noFilter(cx)),
            ].filter(Boolean),
          ),
    );
  }

  followPane(t, r) {
    return v_flex()
      .size_full()
      .child(r.f ? this.followDetail(t, r) : this.itemDetail(t, r))
      .children([this.followAnswer(t, r), this.followFoot(t, r)].filter(Boolean));
  }
}
