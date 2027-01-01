// What the other modules have for the user. Each writes a feed (docs/feed.md): a file, and while its service runs an
// address on this Mac. crew shows it and keeps nothing of it.
// The file says whether the service should answer; when it then does not, the feed's own `silent` says what that means.
import { exec, home, notify, readTextFile, window } from "herdr";
import { pages } from "./pages.js";
import { cut, oneLine } from "./util.js";

export const path = (p) => p.replace(/^~/, home());
const withFeed = () => pages().filter((p) => p.feed);

async function readFeed(p, cx) {
  let f;
  try {
    f = JSON.parse(await readTextFile(path(p.feed.file)));
  } catch (_e) {
    return null;
  }
  if (!f.live || !p.feed.port) return f;
  try {
    const port = Number(await readTextFile(path(p.feed.port))),
      r = await Promise.race([fetch(`http://127.0.0.1:${port}${p.feed.path}`), cx.sleep(5000)]);
    if (r?.ok) return await r.json();
  } catch (_e) {
    /* silent */
  }
  return { ...f, ...f.silent };
}
// got(feeds): { <page id>: feed }, every 10 seconds while the window is visible. Draws only when something changed.
export function followFeeds(cx, got) {
  let last = "",
    of = ""; // of: the feeds that were there. A module that comes is read at once, also behind another window.
  const load = async (cx) => {
    const all = {};
    for (const p of withFeed()) {
      const f = await readFeed(p, cx);
      if (f) all[p.id] = f;
    }
    const key = JSON.stringify(all, (k, v) => (k === "at" ? undefined : v));
    if (key !== last) {
      last = key;
      got(all);
      cx.notify();
    }
  };
  cx.spawn(async (cx) => {
    for (let n = 0; ; n++) {
      const now = withFeed()
        .map((p) => p.id)
        .join();
      if (now !== of || (n % 10 === 0 && window()?.visible !== false)) {
        of = now;
        await load(cx);
      }
      await cx.sleep(1000);
    }
  });
  return (cx) => cx.spawn(load);
}
export const waiting = (feeds) => Object.values(feeds ?? {}).reduce((n, f) => n + (Number(f.count) || 0), 0);
export const busiest = (feeds) => pages().find((p) => feeds?.[p.id]?.count); // the page to open for them

// What is not in order is left out: one bad item of a module must not take the Inbox away.
const list = (l) =>
  Array.isArray(l) ? l.filter((e) => e && typeof e === "object" && e.id && typeof e.title === "string") : [];
// The rows of the Inbox: r.e is the item, r.of its page.
export const feedRows = (feeds) =>
  withFeed().flatMap((p) =>
    list(feeds?.[p.id]?.items).map((e) => ({
      id: `${p.id}/${e.id}`,
      e,
      of: p,
      group: p.title,
      name: e.name,
      title: e.title,
      sub: [cap(e.group), e.sub].filter(Boolean).join(", "),
      ts: e.ts,
      tag: e.tag,
      tone: e.tone,
    })),
  );
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

// The user's second click on a button of an item. It waits for nothing else, so that "I have it" always goes out at
// once, and it says "done" only after the module said so.
export async function press(r, b) {
  if (b.copy !== undefined) {
    await exec("sh", ["-c", 'printf %s "$1" | pbcopy', "_", b.copy]);
    notify({ title: "Copied" });
    return { ok: true, stays: true };
  }
  let o;
  try {
    o = await exec(path(r.of.act[0]), [...r.of.act.slice(1), `--value=${b.value ?? ""}`, "--", ...b.args], {
      timeout: b.slow ? 290000 : 180000,
    });
  } catch (e) {
    o = { code: 1, stdout: "", stderr: String(e) };
  }
  const out = oneLine(o.stdout),
    why = o.code === 0 ? null : oneLine(o.stderr || o.stdout) || "no reason given",
    // the module's own words, such as a tool that has not confirmed it yet
    more = !why && !/^(Done\.?|\{.*)?$/.test(out) ? out : null;
  notify(
    why
      ? {
          title: b.failed ?? `Could not do it: ${b.label}`,
          body: [cut(why, 200), b.instead].filter(Boolean).join(" "),
          level: "error",
        }
      : { title: b.said ?? `${b.label}: done`, ...(more ? { body: more } : {}) },
  );
  return why ? { why } : { ok: true, more };
}
