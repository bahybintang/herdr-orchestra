// What a shift leaves behind and what comes again and again: joined alerts, repeated bugs, mutes, a word on a page, and
// the handover text.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { exec, notify } from "herdr";
import { ago, clock, day, plainText } from "./common.js";

const when = (ts) => `${day(ts) === "Today" ? "" : `${day(ts)} `}${clock(ts)}`;
const numbers = (q) => `${q.tinies.length < q.n ? "latest " : ""}${q.tinies.map((n) => `#${n}`).join(", ")}`;
// "Right" that was not said in words: the user closed the alert as the agent proposed.
export const byYou = (a) => a.feedback === "right" && a.feedback_note === "closed as proposed";

export function moreRows(oc, row) {
  const s = oc.s;
  return [
    ...(s.repeats ?? []).map((q) =>
      row(
        {
          id: q.alert,
          tiny: q.tinies.at(-1),
          customer: q.customer,
          title: q.title,
          priority: q.priority,
          created: q.last,
        },
        "The same bug again",
        {
          id: `q-${q.key}`,
          q,
          sub: `${q.n} times since ${when(q.first)}`,
          ts: q.last,
          tag: `${q.n} times`,
          tone: "working",
        },
      ),
    ),
    ...(s.opinions ?? []).map((a) =>
      row(a, "Was this page right?", {
        id: `op-${a.id}`,
        opinion: true,
        title: plainText(a.page_reason || a.title),
        ts: a.paged,
        tag: "Your opinion",
        tone: "muted",
      }),
    ),
    ...(s.mutes ?? []).map((x) =>
      row({ id: x.alert, customer: x.customer, title: x.title, created: x.at }, "Muted by you", {
        id: `m-${x.key}`,
        muted: x,
        sub: `Silent until ${when(x.until)}`,
        ts: x.at,
        tag: "Muted",
        tone: "muted",
      }),
    ),
  ];
}

// The handover text, on top while on-call is off: it is the one draft that can be settled then.
export const handoverRows = (oc) =>
  !oc.off
    ? []
    : oc.s.outbox
        .filter((d) => d.kind === "handover" && d.status === "waiting")
        .map((d) => ({
          id: `d-${d.n}`,
          d,
          group: "Your handover",
          name: "Your shift",
          title: "Copy the handover text",
          sub: "",
          ts: d.ts,
          tag: "Ready",
          tone: "ansi2",
        }));

// Alerts that are open and did not page, because another alert of the customer just had. The agent says when each
// pages; nothing is calculated here.
export const joined = (oc) => (oc?.off ? [] : (oc?.s?.grouped ?? []));
const pages = (a, old) => (old ? "" : a.pages_by ? `pages by ${when(a.pages_by)}` : "pages now");
export const joinedRows = (oc, row, old) =>
  joined(oc).map((a) =>
    row(a, "Open too, did not page you", {
      id: `g-${a.id}`,
      held: a,
      sub: [`#${a.tiny}`, pages(a, old), a.priority, `with #${a.with?.tiny ?? "?"}`].filter(Boolean).join(", "),
      tag: "Joined",
      tone: "working",
    }),
  );
// One line for each place where the user looks first.
export const alsoOpen = (list, old) =>
  `${list.length} more ${list.length === 1 ? "is" : "are"} open and did not page you: ${list.map((a) => `#${a.tiny}${old ? "" : ` (${pages(a)})`}`).join(", ")}`;

function heldText(a) {
  const w = a.with,
    n = w ? `#${w.tiny}` : "another alert";
  if (!a.pages_by) return `It joined the page of ${n}, which does not cover it any more. It pages you now.`;
  return w?.answered
    ? `It joined ${n}, which you have. It pages you at ${when(a.pages_by)} at the latest if it is still open, or earlier if ${n} ends.`
    : `It joined the page of ${n}. It pages you at ${when(a.pages_by)} at the latest if nobody answers ${n}. Taking ${n} does not take this one: it stays open and still pages you later.`;
}

const card = (t, color) =>
  v_flex().w_full().flex_none().p(12).gap(10).rounded(12).border(1).border_color(color).bg(t.surface);
const head = (t, text) =>
  div().w_full().text_size(14).line_height("20px").font_semibold().text_color(t.foreground).child(text);
const say = (t, text) => div().w_full().text_size(14).line_height("20px").text_color(t.muted).child(text);

// The card on top of an alert, for the rows above.
export function moreCards(p, t, r, a, can) {
  if (!can) return [];
  const { q, muted: x, held } = r,
    quiet = q?.can_mute ? p.muteFor(t, `q${q.key}`, q.mute_hours) : null,
    acts = (...b) => h_flex().w_full().flex_wrap().gap(6).children(b.filter(Boolean));
  if (q)
    return [
      card(t, t.working)
        .child(head(t, `The same known bug came ${q.n} times since ${when(q.first)}`))
        .child(
          say(
            t,
            `Alerts ${numbers(q)}. Investigating them cost $${q.cost.toFixed(2)}. ${p.crew ? `“Start a worker” and “Leave it” stop` : "“Leave it” stops"} this question for ${q.rest_days} days.`,
          ),
        )
        .child(
          say(
            t,
            q.can_mute
              ? `Mute: until it ends, the agent acknowledges this alert on this resource by itself. It does not investigate it and does not page you. A P1, or a higher priority than before, still comes through.`
              : "It includes a P1, so it cannot be muted.",
          ),
        )
        .when(Boolean(quiet?.field), (el) => el.child(quiet.field))
        .child(
          acts(
            p.crew &&
              p.twice(
                t,
                `fix-${q.key}`,
                "Start a worker to fix it",
                "Click again to start a worker",
                (cx) => {
                  p.toOrchestrator(
                    a,
                    `Start a worker on this known on-call bug. It came ${q.n} times (${numbers(q)}). Fix the cause, up to an open pull request. Do not merge or deploy, and do not touch the alert or the on-call agent.`,
                    cx,
                  );
                  p.tell("repeat", q.key, "fix", "Fix this bug");
                },
                true,
              ),
            quiet &&
              (quiet.hours
                ? p.twice(
                    t,
                    `mute-${q.key}`,
                    `Mute for ${quiet.hours} h`,
                    `Click again to keep it silent until ${when(Date.now() / 1000 + quiet.hours * 3600)}`,
                    () => p.tell("repeat", q.key, "mute", "Mute this bug", String(quiet.hours)),
                  )
                : p.dead(t, "Mute")),
            p.twice(t, `leave-${q.key}`, "Leave it", `Click again to stop this question for ${q.rest_days} days`, () =>
              p.tell("repeat", q.key, "leave", "Leave this bug"),
            ),
          ),
        ),
    ];
  if (x)
    return [
      card(t, t.border)
        .child(head(t, `Silent until ${when(x.until)}`))
        .child(
          say(
            t,
            "You muted this bug: the agent acknowledges it by itself, does not investigate it and does not page you. A P1, or a higher priority than before, still comes through.",
          ),
        )
        .child(
          say(
            t,
            x.n
              ? `${x.n} alert${x.n === 1 ? " was" : "s were"} acknowledged since then and not investigated.`
              : "It has not come back since then.",
          ),
        )
        .child(
          acts(
            p.twice(t, `unmute-${x.key}`, "End the mute", "Click again to investigate it again from now on", () =>
              p.tell("repeat", x.key, "unmute", "End the mute"),
            ),
          ),
        ),
    ];
  if (held)
    return [
      card(t, t.working)
        .child(head(t, "Open, but it did not page you"))
        .child(say(t, heldText(held)).text_color(t.foreground))
        .child(
          acts(
            held.with && p.button(t, `lead-${a.id}`, `Show #${held.with.tiny}`, () => p.show(`alert:${held.with.id}`)),
            p.haveButton(t, "held", a, `I have #${a.tiny} too`),
            p.haveNote(t, a),
          ),
        ),
    ];
  return [];
}

// While on-call is off: the one draft that needs nothing from the agent.
export function handoverCard(p, t, d) {
  return card(t, t.accent)
    .child(
      say(
        t,
        `Written ${ago(d.ts) === "now" ? "just now" : `${ago(d.ts)} ago`}. Copy it, change what you like and post it where your team hands over. The agent does not send it.`,
      ),
    )
    .child(
      div()
        .w_full()
        .p(10)
        .rounded(8)
        .bg(t.background)
        .border(1)
        .border_color(t.border)
        .child(p.md(t, `ho-${d.n}`, d.text.replace(/!\[/g, "[").replace(/\n(?!\n)/g, "  \n"), 12.5)),
    )
    .child(
      h_flex()
        .w_full()
        .flex_wrap()
        .gap(6)
        .child(
          p.button(
            t,
            `ho-copy-${d.n}`,
            "Copy",
            () => {
              exec("sh", ["-c", 'printf %s "$1" | pbcopy', "_", d.text]);
              notify({ title: "Copied" });
            },
            true,
          ),
        )
        .child(
          p.twice(t, `ho-done-${d.n}`, "I posted it", "Click again to take it off the list", () =>
            p.tell("handed", d.n, "", "Handover"),
          ),
        ),
    );
}
