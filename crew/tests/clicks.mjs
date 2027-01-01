// Clicks buttons on the real pages: a double-click must not pass "Click again", a slower second click must.
// Only Herdr and its drawing library are stand-ins. Run: node crew/tests/clicks.mjs [mod folder]
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const mod = process.argv[2] ?? fileURLToPath(new URL("../../mods/orchestra", import.meta.url)),
  dir = mkdtempSync(join(tmpdir(), "clicks-"));
cpSync(mod, join(dir, "crew"), { recursive: true });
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
export const el = () => { const o = { texts: [], kids: [], id: null, click: null }, add = (c) => { if (c === null || c === undefined) return; if (typeof c === "object") o.kids.push(c.node ?? c); else o.texts.push(String(c)); };
  const p = new Proxy({}, { get: (_t, k) => k === "node" ? o : k === "when" ? (c, f) => { if (c) f(p); return p; } : k === "child" || k === "content" ? (c) => { add(c); return p; } : k === "children" ? (l) => { [...l].forEach(add); return p; } : k === "id" ? (v) => { o.id = v; return p; } : k === "on_click" ? (f) => { o.click = f; return p; } : () => p }); return p; };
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
for (const n of ["exec", "home", "notify", "readTextFile", "props", "spaces", "panes", "shared", "checking", ""])
  used.delete(n);
put(
  "herdr",
  `export const calls = [], notes = [], answers = [], exec = async (c, a) => { calls.push([c, ...a]); return answers.shift() ?? { code: 0, stdout: "{}", stderr: "" }; }, home = () => "/home", notify = (n) => { notes.push(n); }, readTextFile = async () => "{}";
const none = () => ({}), props = () => ({ role: globalThis.role ?? "page" }), spaces = () => [], panes = () => [], shared = () => undefined, checking = () => false;
export { props, spaces, panes, shared, checking, ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
);

globalThis.fetch = async () => {
  throw new Error("refused");
}; // never the real agent
let bad = 0,
  clock = 1e12;
Date.now = () => clock;
const ok = (name, good, why = "") => {
  if (!good) bad++;
  console.log(`${good ? "ok  " : "FAIL"} ${name}${good ? "" : `: ${why}`}`);
};
const t = new Proxy({}, { get: () => "#000" }),
  cx = {
    notify() {},
    spawn(f) {
      void f(cx);
    },
    stop_propagation() {},
    sleep: () => new Promise(() => {}),
    timer: { every() {}, after() {} },
  };
const all = (n) => [n, ...n.kids.flatMap(all)],
  text = (n) =>
    all(n)
      .flatMap((x) => x.texts)
      .join(" | ");
try {
  const { default: Crew } = await import(pathToFileURL(join(dir, "crew", "main.js"))),
    { calls, notes, answers } = await import(pathToFileURL(join(dir, "node_modules", "herdr", "i.js")));
  const make = (page) => {
    globalThis.role = page === "Settings" ? "settings" : page === "Board" ? "board" : "page";
    const v = new Crew(),
      idle = { ...cx, spawn() {} };
    v.init({}, idle);
    v.page = page;
    v.wanted = [];
    return v;
  };
  const draw = (v) => (v.role === "settings" ? v.settingsWindow(t) : v.sheet(t)).node,
    find = (v, id) => all(draw(v)).find((n) => n.id === id);
  const click = (v, id) => {
    const n = find(v, id);
    if (!n?.click) throw new Error(`no button ${id}`);
    n.click({}, cx);
  };
  const run = async (v) => {
    calls.length = 0;
    for (const job of v.wanted.splice(0)) await job(cx);
    await null;
    return calls.map((c) => c.join(" "));
  };
  // the same button three ways; `did` says if the action went out
  const three = async (name, build, id, want, menu) => {
    for (const [how, gap, times, yes] of [
      ["a double-click", 120, 2, false],
      ["a triple-click", 120, 3, false],
      ["a second click after 0.7 s", 700, 2, true],
    ]) {
      try {
        const v = build();
        calls.length = 0;
        clock += 60000;
        if (menu) {
          click(v, menu);
          clock += 60000;
        }
        for (let i = 0; i < times; i++) {
          if (i) clock += gap;
          click(v, id);
        }
        const now = calls.map((c) => c.join(" ")),
          did = [...now, ...(await run(v))].some((c) => c.includes(want));
        ok(`${name}, ${how} ${yes ? "does it" : "only asks"}`, did === yes, did ? "it was done" : "it was not done");
      } catch (e) {
        ok(`${name}, ${how}`, false, e.message);
      }
    }
  };
  await three(
    "Inbox, a choice",
    () => {
      const v = make("Inbox");
      v.data.inbox = [
        { id: "i1", source: "note", title: "T", who: "you", options: ["Do it"], ts: 1, links: [], show: "needs" },
      ];
      return v;
    },
    "o-i1-0",
    "pick",
  );
} finally {
  rmSync(dir, { recursive: true, force: true });
}
process.exit(bad ? 1 : 0);
