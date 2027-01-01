// Where an item in the Inbox comes from. The same mark and word stand on the row, the heading, the opened item, the
// side panel and the count at the top.
import { div, svg } from "gpui-kit";
import { h_flex } from "gpui-base";
import { pages, sources } from "./pages.js";
import { oneLine, plainText } from "./util.js";

// key: [word on a row, heading, theme color, how the count's tooltip says it, short heading, its name in the choice of
// types]
export const SOURCES = {
  session: [
    "Follow-up",
    "Follow-ups from your sessions",
    "accent",
    (n) => `${n} follow-up${n === 1 ? "" : "s"} from your sessions`,
    "Follow-ups",
  ],
  note: ["Your note", "Your own notes", "working", (n) => `${n} of your own notes`, , "Notes"],
  other: Object.assign(
    ["Module", "From a module that is off", "muted", (n) => `${n} from a module that is off`, , "Other"],
    { mark: "mods/orchestra/icons/layers.svg" },
  ),
};
export const typeName = (s) => SOURCES[s][5] ?? SOURCES[s][4] ?? SOURCES[s][1];
export const ORDER = Object.keys(SOURCES);
// A module with a feed is a source too, after the follow-ups, and so is one whose rows go in the Inbox, before the
// notes. It comes and goes with the module.
export function moduleSources() {
  const now = sources().filter((p) => p.feed || p.rows?.inbox);
  for (const s of ORDER.filter((s) => SOURCES[s].of && !now.some((p) => p.id === s))) {
    delete SOURCES[s];
    ORDER.splice(ORDER.indexOf(s), 1);
  }
  for (const p of now) {
    if (!SOURCES[p.id]) ORDER.splice(p.feed ? 1 : ORDER.indexOf("note"), 0, p.id);
    SOURCES[p.id] = Object.assign([p.title, p.title, p.tone ?? "blocked", (n) => `${n} from ${p.title}`], { of: p });
  }
}
// The page of the module that an open point is from. `oncall` holds the module's own key; the name is from when only
// on-call had one.
export const pageFor = (x) => (x.oncall ? pages().find((p) => p.id === (x.page ?? "oncall")) : null);
const known = (s) => (SOURCES[s] ? s : "session"),
  from = (x) => known(x.oncall && (x.page ?? "oncall"));
export const originOf = (i) => (i.kind ? from(i) : SOURCES[i.source] ? i.source : i.source ? "other" : "note");
export const sourceOf = (r) => (r.e ? r.of.id : r.f || r.i ? originOf(r.f ?? r.i) : r.l ? from(r.l) : "session");
// keeps the order inside a source
export const bySource = (list, of) => [...list].sort((a, b) => ORDER.indexOf(of(a)) - ORDER.indexOf(of(b)));

const picture = (src) => {
  const { of, mark } = SOURCES[src];
  return of ? (of.mark ?? `mods/orchestra/icons/${of.icon}.svg`) : (mark ?? `mods/orchestra/src-${src}.svg`);
};
export const mark = (t, src, size = 28) =>
  h_flex()
    .size(size)
    .flex_none()
    .rounded(Math.round(size * 0.26))
    .items_center()
    .justify_center()
    .bg(t[SOURCES[src][2]])
    .child(
      svg(picture(src))
        .size(Math.round(size * 0.6))
        .text_color(t.background),
    );
export const word = (t, src, size = 11.5, label) =>
  div()
    .flex_none()
    .text_size(size)
    .font_semibold()
    .text_color(t[SOURCES[src][2]])
    .child(label ?? SOURCES[src][0]);

// What a person wrote, in their own words: the part that asks when `crew` marked one, else the message. Never a
// rewritten one.
const same = (s) => plainText(s).replace(/[’‘]/g, "'").replace(/[“”]/g, '"').toLowerCase();
// Slack writes an emoji as :pray:. The common ones show as what they are, the others go.
const EMOJI = {
  pray: "🙏",
  bow: "🙇",
  bowing: "🙇",
  slightly_smiling_face: "🙂",
  smile: "😄",
  grin: "😁",
  joy: "😂",
  sweat_smile: "😅",
  wink: "😉",
  thinking_face: "🤔",
  sob: "😭",
  "+1": "👍",
  thumbsup: "👍",
  ok_hand: "👌",
  clap: "👏",
  raised_hands: "🙌",
  muscle: "💪",
  wave: "👋",
  eyes: "👀",
  tada: "🎉",
  rocket: "🚀",
  fire: "🔥",
  heart: "❤️",
  warning: "⚠️",
  rotating_light: "🚨",
  white_check_mark: "✅",
  heavy_check_mark: "✔️",
  x: "❌",
  camera_with_flash: "📸",
};
export const emoji = (s) =>
  (s ?? "").replace(
    /(^|\s):([a-z+][a-z0-9_+-]*|\+1):(?=:|\s|$|[.,!?])/g,
    (_all, gap, name) => gap + (EMOJI[name.replace(/::skin-tone-\d$/, "")] ?? ""),
  );
const noEmoji = (s) => oneLine(emoji(s));
export const said = (i) => {
  const all = noEmoji(plainText(i.md || i.ask || i.title)) || plainText(i.title),
    part = noEmoji(i.todo ?? "");
  return part && same(all).includes(same(part)) ? part : all;
};
export const quoted = (s) => `“${s}”`;
// The pull requests it is about, by name: a fact read from its links.
export const isMessage = (i) => Boolean(i.place); // somebody wrote it somewhere: it is shown as their words
export const about = (i) => (isMessage(i) && /^Review \S+ #\d/.test(i.todo ?? "") ? i.todo : null);
export const titleOf = (i) =>
  isMessage(i) ? quoted(said(i)) : i.key && i.title.startsWith(`${i.key} `) ? i.title.slice(i.key.length + 1) : i.title;
// What a text says besides its question: nothing is shown twice.
export function besides(text, title) {
  const all = (text ?? "").trim(),
    q = oneLine(plainText(title));
  if (!all || oneLine(plainText(all)) === q) return "";
  const at = all.indexOf(title.trim());
  return at < 0 ? all : `${all.slice(0, at).trim()}\n\n${all.slice(at + title.trim().length).trim()}`.trim();
}
// links that no text on the page has
export const unseen = (links, ...texts) => (links ?? []).filter((l) => l && !texts.some((s) => (s ?? "").includes(l)));
// Everything that a row and its opened page say, for the filter. A pull request or issue is also found by its number,
// as #12.
const NUMBER = /\/(?:pull|pull-requests|merge_requests|issues)\/(\d+)/g;
export function wordsOf(r) {
  const x = r.f ?? r.i ?? r.l ?? r.c ?? r.e ?? {},
    links = (x.links ?? []).flat().join(" "),
    long = [
      x.md,
      x.ask,
      x.context,
      x.text,
      x.note,
      x.outcome,
      x.how,
      x.cleared,
      x.why,
      x.summary,
      x.prompt?.why,
      ...(x.before ?? []).flatMap((b) => [b.name, b.md]),
    ];
  return [
    SOURCES[sourceOf(r)][0],
    r.word,
    r.head,
    r.name,
    r.sub,
    r.tag,
    r.title,
    r.c ? x.id : x.task,
    x.key,
    x.customer,
    x.about,
    x.place,
    x.who,
    r.i && about(x),
    ...long.map((s) => plainText(emoji(typeof s === "string" ? s : ""))),
    oneLine(x.prompt?.command),
    ...(x.options ?? []),
    links,
    ...[...`${links} ${long.join(" ")}`.matchAll(NUMBER)].map((m) => `#${m[1]}`),
  ]
    .filter(Boolean)
    .join(" ");
}
