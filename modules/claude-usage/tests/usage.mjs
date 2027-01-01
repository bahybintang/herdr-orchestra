// The Claude usage window: limits, this Mac, the costs alone and with crew, what is missing, and how it closes.
// Only Herdr and its drawing library are stand-ins. Run: node modules/claude-usage/tests/usage.mjs
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const dir = mkdtempSync(join(tmpdir(), "usage-")),
  from = fileURLToPath(new URL("../mods/orchestra-usage", import.meta.url));
const put = (name, text) => {
  const d = join(dir, "node_modules", name);
  mkdirSync(d, { recursive: true });
  writeFileSync(join(d, "package.json"), '{"type":"module","main":"i.js"}');
  writeFileSync(join(d, "i.js"), text);
};
writeFileSync(join(dir, "package.json"), '{"type":"module"}');
cpSync(from, join(dir, "m"), { recursive: true });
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
export const h_flex = el, v_flex = el, Input = { new: el }, Popup = { new: (_i, trigger) => el().child(trigger) }, Textarea = Input, ScrollHandle = { new: () => ({}) }, TextView = { markdown: (_i, text) => el().child(text) }, InputState = { new: () => ({ value: () => "", on() {} }) }, TextareaState = InputState;`,
);
const used = new Set(
  readdirSync(from)
    .filter((f) => f.endsWith(".js"))
    .flatMap((f) => [...readFileSync(join(from, f), "utf8").matchAll(/import \{([^}]*)\} from "herdr"/g)])
    .flatMap((m) => m[1].split(",").map((s) => s.trim())),
);
for (const n of [
  "exec",
  "home",
  "appHome",
  "readTextFile",
  "props",
  "shared",
  "setShared",
  "checking",
  "nextCommand",
  "openOverlay",
  "closeOverlay",
  "spaces",
  "watchFolder",
  "",
])
  used.delete(n);
put(
  "herdr",
  `export const calls = [], store = {}, files = {}, opened = [], closed = [], keys = [], bad = {};
export const exec = async (c, a) => { calls.push([c, ...a]); return bad[a.at(-1)] ?? { code: 0, stdout: "", stderr: "" }; }, home = () => "/h", appHome = () => "/app", readTextFile = async (p) => files[p.split("/").pop()] === undefined ? null : JSON.stringify(files[p.split("/").pop()]);
export const props = () => globalThis.props ?? {}, shared = (k) => store[k], setShared = (k, v) => { store[k] = v; }, checking = () => false, spaces = () => [], openOverlay = (o) => { opened.push(o); return "o"; }, closeOverlay = (id) => { closed.push(id); };
export const watchFolder = () => new Promise(() => {}), nextCommand = () => new Promise((ok) => keys.push(ok));
const none = () => ({}); export { ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
);

let wrong = 0;
const is = (name, got, want) => {
  const good = JSON.stringify(got) === JSON.stringify(want);
  if (!good) wrong++;
  console.log(
    `${good ? "ok  " : "FAIL"} ${name}${good ? "" : `: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`}`,
  );
};
const now = Date.now() / 1000,
  cx = {
    notify() {},
    spawn: (f) => f(cx),
    stop_propagation() {},
    sleep: () => new Promise(() => {}),
    timer: { every() {}, after() {} },
    focus_handle: () => ({ focus() {} }),
  };
const all = (n) => [n, ...n.kids.flatMap(all)],
  turn = async () => {
    for (let i = 0; i < 60; i++) await null;
    await new Promise((ok) => setImmediate(ok));
  };
const LIMITS = [
    { name: "5h", used: 31, resets: "3pm" },
    { name: "Week", used: 92, resets: "Jan 5" },
    { name: "Opus", used: 4, resets: "" },
  ],
  SUMS = {
    at: now,
    today: 1.5,
    week: 20,
    month: 130,
    models: [
      ["Opus 5.6", 129],
      ["Haiku 5.5", 1],
    ],
  };
const LENT = {
  at: now,
  today: 9,
  items: [
    { id: "main", group: "Today", name: "The orchestrator's chat", icon: "diamond", usd: 4 },
    { id: "c1", group: "Open tasks", name: "Small", sub: "Acme, c1", space: "Acme", usd: 1 },
    { id: "c2", group: "Open tasks", name: "Large", sub: "Acme, c2", space: "Acme", usd: 3 },
  ],
};
try {
  const H = await import(pathToFileURL(join(dir, "node_modules", "herdr", "i.js"))),
    { default: Usage } = await import(pathToFileURL(join(dir, "m", "main.js"))),
    { calls, store, files, opened, closed, keys, bad } = H;
  const make = async (f, props = { overlay: "w" }) => {
    for (const k of Object.keys(files)) delete files[k];
    for (const k of Object.keys(bad)) delete bad[k];
    for (const l of [calls, opened, closed, keys]) l.length = 0;
    Object.assign(files, f);
    globalThis.props = props;
    const v = new Usage();
    v.init({}, cx);
    await turn();
    return v;
  };
  const face = (v) => v.render(cx).node,
    text = (v) =>
      all(face(v))
        .flatMap((n) => n.texts)
        .join(" | "),
    press = (v, id) =>
      all(face(v))
        .find((n) => n.id === id)
        .click({ stop_propagation() {} }, cx),
    ran = (w) => calls.filter((c) => c.at(-1) === w).length,
    jobs = async (v) => {
      for (const q of [v.loads, v.wanted]) while (q.length) await q.shift()(cx);
    };

  let v = await make({});
  is(
    "nothing read yet: it says so and reads",
    [text(v).includes("Reading Claude's limits"), v.loads.length],
    [true, 1],
  );
  await jobs(v);
  is(
    "with its own program",
    calls.find((c) => c.at(-1) === "read"),
    ["/usr/bin/python3", "-I", "/app/mods/orchestra-usage/usage.py", "read"],
  );
  v = await make({ "data.json": { at: now, limits: LIMITS } });
  v.mac = [12, 60, 91];
  let seen = text(v);
  is(
    "limits and this Mac",
    [
      "The last 5 hours | 31% used",
      "Starts again 3pm",
      "This week | 92% used",
      "Opus, this week | 4% used",
      "Processor | 12% used",
      "Disk | 91% used",
    ].filter((s) => !seen.includes(s)),
    [],
  );
  is("fresh: no read", v.loads.length, 0);
  v = await make({ "data.json": { at: now - 400, limits: LIMITS, error: null } });
  is("five minutes old: it reads", v.loads.length, 1);
  v = await make({
    "data.json": { limits: [], error: "Claude Code is not installed", run: { start: now - 5, end: now - 1 } },
  });
  is(
    "a reason instead of numbers, and no read after read",
    [text(v).includes("Claude Code is not installed"), v.loads.length],
    [true, 0],
  );
  v = await make({
    "data.json": { at: now - 200, limits: LIMITS, error: "no answer", run: { start: now - 5, end: now - 1 } },
  });
  is(
    "old numbers stay, with the reason",
    ["31% used", "no answer"].filter((s) => !text(v).includes(s)),
    [],
  );

  v = await make({ "data.json": { at: now, limits: LIMITS } });
  press(v, "usage-cost");
  is(
    "the costs are worked out when they are looked at",
    [text(v).includes("Working out the costs"), v.loads.length],
    [true, 1],
  );
  files["days.json"] = SUMS;
  await jobs(v);
  seen = text(v);
  is(
    "alone: all of Claude Code, by model",
    ["Today | $1.50", "The last 30 days | $130", "Opus 5.6 | $129"].filter((s) => !seen.includes(s)),
    [],
  );
  is("and nothing of crew", /rchestrator|Open tasks/.test(seen), false);
  v = await make({ "data.json": { at: now, limits: LIMITS } });
  bad.days = { code: 1, stdout: "", stderr: "disk full" };
  press(v, "usage-cost");
  await jobs(v);
  is("costs that fail say why", text(v).includes("disk full"), true);
  v = await make({ "data.json": { at: now, limits: LIMITS }, "items.json": LENT, "days.json": SUMS });
  press(v, "usage-cost");
  seen = text(v);
  is(
    "with crew: the day, the chat and the tasks, the largest first",
    seen.slice(seen.indexOf("Today |")),
    "Today | Everything today | An estimate at list prices | $9.00 | The orchestrator's chat | $4.00 | Open tasks | Large | Acme, c2 | $3.00 | Small | Acme, c1 | $1.00"
      .replace("Large | ", "AC | Large | ")
      .replace("Small | ", "AC | Small | "),
  );
  is("and no search through all chats", v.loads.length, 0);
  v = await make({
    "data.json": { at: now, limits: LIMITS },
    "items.json": { ...LENT, at: now - 900 },
    "days.json": SUMS,
  });
  v.tab = "cost";
  is("crew is gone: its own costs again", text(v).includes("The last 7 days"), true);

  const after = { mod: "x" };
  v = await make({}, { overlay: "w", held: "crew.window", after });
  store["crew.window"] = { page: "Usage", id: "w" };
  keys.shift()("esc");
  await turn();
  is("Escape closes it, and opens what was asked for", [closed, opened], [["w"], [after]]);
  await v.close(cx);
  is("the keys go back", [store["crew.window"], store["crew.keys"] > 0], [null, true]);
  v = await make({});
  press(v, "close");
  is("the cross closes it", [closed, opened], [["w"], []]);
} catch (e) {
  wrong++;
  console.log(`FAIL ${e.stack}`);
} finally {
  rmSync(dir, { recursive: true, force: true });
}
console.log(wrong ? `${wrong} wrong` : "all right");
process.exit(wrong ? 1 : 0);
