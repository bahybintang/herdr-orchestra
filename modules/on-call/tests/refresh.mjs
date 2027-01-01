// Refresh on the On-call page: seen at once, a clear end, and an agent that hangs or does not run.
// Only Herdr and its drawing library are stand-ins. Run: node modules/on-call/tests/refresh.mjs [mod folder]
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const mod = process.argv[2] ?? fileURLToPath(new URL("../mods/orchestra-oncall", import.meta.url)),
  dir = mkdtempSync(join(tmpdir(), "refresh-"));
cpSync(mod, join(dir, "oncall"), { recursive: true });
const put = (name, text) => {
  const d = join(dir, "node_modules", name);
  mkdirSync(d, { recursive: true });
  writeFileSync(join(d, "package.json"), '{"type":"module","main":"i.js"}');
  writeFileSync(join(d, "i.js"), text);
};
writeFileSync(join(dir, "package.json"), '{"type":"module"}');
// An element keeps its id, its texts, its click and its children.
put(
  "gpui-kit",
  `export class View {}
export const el = () => { const o = { texts: [], kids: [], id: null, click: null, attrs: {} }, add = (c) => { if (c === null || c === undefined) return; if (typeof c === "object") o.kids.push(c.node ?? c); else o.texts.push(String(c)); };
  const p = new Proxy({}, { get: (_t, k) => k === "node" ? o : k === "when" ? (c, f) => { if (c) f(p); return p; } : k === "child" || k === "content" ? (c) => { add(c); return p; } : k === "children" ? (l) => { [...l].forEach(add); return p; } : k === "id" ? (v) => { o.id = v; return p; } : k === "on_click" ? (f) => { o.click = f; return p; } : (...a) => { o.attrs[k] = a[0] ?? true; return p; } }); return p; };
export const div = el, image = el, svg = el;`,
);
put(
  "gpui-base",
  `import { el } from "gpui-kit";
export const h_flex = el, v_flex = el, Input = { new: el }, Popup = { new: (_i, trigger) => el().child(trigger) }, Textarea = Input, ScrollHandle = { new: () => ({ scroll_to_item() {} }) }, TextView = { markdown: (_i, text) => el().child(text) };
export const InputState = { new: (o) => { let v = o?.value ?? ""; return { value: () => v, set_value(x) { v = x; }, on() {}, focus() {} }; } }, TextareaState = InputState;`,
);
const used = new Set(
  readdirSync(mod)
    .filter((f) => f.endsWith(".js"))
    .flatMap((f) =>
      [...readFileSync(join(mod, f), "utf8").matchAll(/import \{([^}]*)\} from "herdr"/g)].flatMap((m) =>
        m[1].split(",").map((s) => s.trim()),
      ),
    ),
);
for (const n of ["exec", "home", "notify", "readTextFile", "props", "checking", ""]) used.delete(n);
put(
  "herdr",
  `export const calls = [], notes = [], files = {}, held = []; export const exec = (c, a) => { calls.push([c, ...a].join(" ")); if (c === "defaults") return Promise.resolve({ code: 0, stdout: files.calm ?? "0", stderr: "" }); return new Promise((ok, no) => held.push({ what: a.join(" "), ok, no })); }, home = () => "/home", notify = (n) => { notes.push(n); return "n"; }, readTextFile = async (p) => { const n = p.split("/").pop(); if (!(n in files)) throw new Error("none"); return JSON.stringify(files[n]); };
const none = () => ({}), props = () => ({ role: globalThis.role ?? "page" }), checking = () => false;
export { props, checking, ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
);

let bad = 0,
  clock = 1.8e12,
  agent = "down";
Date.now = () => clock;
const now = () => clock / 1000;
globalThis.fetch = async (u) => {
  if (agent === "down") throw new Error("refused");
  if (agent === "hangs") return new Promise(() => {});
  return {
    ok: true,
    json: async () =>
      /history/.test(u)
        ? []
        : {
            active: [],
            outbox: [],
            timeline: [],
            health: {},
            enabled: { on: true },
            activity: {},
            now: now(),
            heartbeat: now(),
          },
  };
};
const is = (name, got, want) => {
  const good = JSON.stringify(got) === JSON.stringify(want);
  if (!good) bad++;
  console.log(
    `${good ? "ok  " : "FAIL"} ${name}${good ? "" : `: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`}`,
  );
};
const t = new Proxy({}, { get: (_t, k) => k }),
  sleeps = [],
  later = [],
  cx = {
    notify() {},
    spawn(f) {
      return f(cx);
    },
    stop_propagation() {},
    sleep: (ms) => new Promise((ok) => sleeps.push({ ms, ok })),
    timer: {
      every() {},
      after(ms, f) {
        later.push([ms, f]);
      },
    },
  };
const all = (n) => [n, ...n.kids.flatMap(all)],
  turn = async () => {
    for (let i = 0; i < 60; i++) await null;
    await new Promise((ok) => setImmediate(ok));
  };
try {
  const { default: Crew } = await import(pathToFileURL(join(dir, "oncall", "main.js"))),
    { calls, notes, files, held } = await import(pathToFileURL(join(dir, "node_modules", "herdr", "i.js")));
  const fresh = (more = {}) => ({
    jira: [],
    prs: { review: [], mine: [] },
    at: { jira: now(), prs: now(), slack: now(), usage: now() },
    errors: {},
    ...more,
  });
  const make = (page, src = fresh({ at: { jira: now() - 600, prs: now() - 600, slack: now() - 600 } })) => {
    const v = new Crew();
    v.init({}, { ...cx, spawn() {} });
    v.page = page;
    v.wide = 1200;
    v.src = src;
    calls.length = notes.length = held.length = sleeps.length = later.length = 0;
    for (const k of Object.keys(files)) delete files[k];
    return v;
  };
  const node = (v, id) => all(v.view(t).node).find((n) => n.id === id),
    WORDS = {
      Refresh: "Refresh",
      "Loading, please wait": "Loading…",
      "Up to date. Refresh again": "Up to date",
      "Could not refresh. Try again": "Try again",
    },
    button = (v) => WORDS[node(v, "refresh").attrs.accessibility_label],
    line = (v) => node(v, "read-line")?.texts.join("") ?? "",
    click = (v, takes = 1000) => {
      node(v, "refresh").click?.({}, cx);
      clock += takes;
    },
    fetches = () => calls.filter((c) => c.endsWith("crew fetch")).length;
  const end = async (o, src = fresh(), f = { start: now() - 20, end: now(), failed: {} }) => {
    files["fetch.json"] = f;
    files["sources.json"] = src;
    held.find((h) => h.what === "fetch").ok({ stdout: "", stderr: "", ...o });
    await turn();
  };

  {
    const v = make("On-call");
    agent = "up";
    click(v, 0);
    is("On-call: seen at once", [button(v), line(v)], ["Loading…", "Loading the agent…"]);
    await turn();
    is(
      "the agent needs a few ms, it shows for half a second",
      [button(v), sleeps.map((s) => s.ms).includes(500)],
      ["Loading…", true],
    );
    sleeps.find((s) => s.ms === 500).ok();
    await turn();
    is("On-call: done, and no `crew fetch`", [button(v), line(v), fetches()], ["Up to date", "Updated just now", 0]);
    agent = "hangs";
    clock += 5000;
    sleeps.length = 0;
    click(v);
    await turn();
    is("an agent that hangs", button(v), "Loading…");
    clock += 70000;
    sleeps.find((s) => s.ms === 70000).ok();
    await turn();
    is("ends after 70 s", [button(v), line(v)], ["Try again", "No answer within 70 seconds"]);
    agent = "down";
    clock += 9000;
    sleeps.length = 0;
    click(v);
    await turn();
    is("one that does not run says so", [button(v), line(v)], ["Try again", "The agent does not answer"]);
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
console.log(bad ? `${bad} wrong` : "all right");
process.exit(bad ? 1 : 0);
