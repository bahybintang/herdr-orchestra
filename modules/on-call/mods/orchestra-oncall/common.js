// What every page needs and no module owns: finding a block, times, texts, colours and the one toast.
import { closeOverlay, notify, shared, spaces } from "herdr";

export const find = (n, id) =>
  !n ? null : n.id === id ? n : (n.children ?? []).reduce((got, c) => got ?? find(c, id), null);

const pad = (n) => String(n).padStart(2, "0");
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const hour2 = pad;
export const clock = (s) => {
  const d = new Date(s * 1000);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
};
export const midnight = (s, days = 0) => {
  const d = new Date(s * 1000);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + days).getTime() / 1000;
};
export const day = (s) => {
  const d = new Date(s * 1000),
    now = Date.now() / 1000;
  return midnight(s) === midnight(now)
    ? "Today"
    : midnight(s) === midnight(now, -1)
      ? "Yesterday"
      : `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
};
export const lasted = (secs) => {
  const m = Math.max(0, Math.floor(secs / 60));
  return m < 1 ? "now" : m < 90 ? `${m}m` : m < 2880 ? `${Math.floor(m / 60)}h` : `${Math.floor(m / 1440)}d`;
};
export const ago = (s) => lasted(Date.now() / 1000 - s);
export const oneLine = (s) => (s ?? "").replace(/\s+/g, " ").trim();
export const cut = (s, n) => (s.length > n ? `${s.slice(0, n).trim()}…` : s);
export const money = (n) => (n === undefined || n === null ? "–" : n >= 100 ? `$${Math.round(n)}` : `$${n.toFixed(2)}`);

// A customer has its space's color, so the sidebar, the top bar and every list agree.
export const hue = (t, customer) => {
  const id = spaces().find((s) => s.name.toLowerCase() === (customer ?? "").toLowerCase())?.id,
    c = shared("space.colors")?.[id];
  return /^#[0-9a-f]{6}$/i.test(c ?? "") ? c : (t[c] ?? t.muted);
};
// White text on one of a few strong colors, the same one each time for the same name.
const FILLS = ["#1b8a7e", "#c8653a", "#3f74d9", "#7461e0", "#2f8f55", "#c24f84", "#8a6d1b", "#4b7a94"];
export const fillOf = (name) =>
  FILLS[[...(name ?? "?")].reduce((n, c) => (n * 31 + c.codePointAt(0)) >>> 0, 7) % FILLS.length];
export const initials = (name) => {
  const w = (name ?? "?")
    .replace(/[^\p{L}\p{N} ._-]/gu, "")
    .split(/[\s._-]+/)
    .filter(Boolean);
  return ((w[0]?.[0] ?? "?") + (w.length > 1 ? w[w.length - 1][0] : "")).toUpperCase();
};
export const two = (name) =>
  (name ?? "?")
    .replace(/[^\p{L}\p{N}]/gu, "")
    .slice(0, 2)
    .toUpperCase() || "?"; // the letters of a project
// A link from outside (a ticket, a message, a module) opens only as a web page, never as a file or a program. A
// worker's own link may be a file.
export const isWeb = (url) => /^https?:\/\//i.test(url ?? "");
// Pictures in such a text would load from their server and say that it was read. They become links.
export const noPictures = (s) => (s ?? "").replace(/!\[([^\]]*)\](?=[([])/g, (_m, alt) => `[${alt || "picture"}]`);
export const plainText = (s) =>
  oneLine(
    (s ?? "")
      .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
      .replace(/^\s*(#+|>)\s+/gm, "")
      .replace(/[*`]+/g, ""),
  );

// One toast at a time: a new one takes the place of the last one.
let toast = null;
export const tell = (n) => {
  if (toast) closeOverlay(toast);
  toast = notify(n);
  return toast;
};
