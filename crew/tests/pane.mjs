// The line under each terminal: who reads what is typed there. Only Herdr and its drawing library are stand-ins. Run:
// node crew/tests/pane.mjs
import { cpSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const dir = mkdtempSync(join(tmpdir(), "pane-"));
for (const f of ["pane.js", "util.js", "common.js", "place.js", "ui.js"])
  cpSync(fileURLToPath(new URL(`../../mods/orchestra/${f}`, import.meta.url)), join(dir, f));
const put = (name, text) => {
  const d = join(dir, "node_modules", name);
  mkdirSync(d, { recursive: true });
  writeFileSync(join(d, "package.json"), '{"type":"module","main":"i.js"}');
  writeFileSync(join(d, "i.js"), text);
};
writeFileSync(join(dir, "package.json"), '{"type":"module"}');
put(
  "gpui-kit",
  `export const el = () => { const o = { texts: [], kids: [], clicks: [], attrs: {} }; const p = new Proxy({}, { get: (_t, k) => k === "node" ? o : k === "when" ? (c, f) => { if (c) f(p); return p; } : k === "child" ? (c) => { if (c?.node) o.kids.push(c.node); else if (c) o.texts.push(String(c)); return p; } : k === "children" ? (l) => { for (const c of l) p.child(c); return p; } : (...a) => { o.attrs[k] = a[0]; if (k === "on_click") o.clicks.push(a[0]); return p; } }); return p; };
export const div = el, image = el, svg = el;`,
);
put(
  "gpui-base",
  'export { el as h_flex, el as v_flex } from "gpui-kit"; import { el } from "gpui-kit"; export const Input = { new: el }, Textarea = Input, TextView = { markdown: el }, Popup = { new: el }, ScrollHandle = { new: () => ({}) };',
);
put(
  "herdr",
  `export const runs = [], S = { panes: [], spaces: [], pane: "p" }; export const panes = () => S.panes, spaces = () => S.spaces, props = () => ({ pane: S.pane }), home = () => "/Users/x", run = (...a) => runs.push(a), exec = async (c, a) => { runs.push([c, a]); return { code: 0, stdout: "", stderr: "" }; };
export const focused = () => null, openOverlay = () => {}, settings = () => ({}), setShared = () => {}, layoutOptions = () => ({}); export const layout = () => ({ id: "crew-body", active: S.view ?? "crew-worker" }), closeOverlay = () => {}, notify = () => 1, readTextFile = async () => "{}", shared = () => [{ id: "inbox" }], watchFolder = async () => {};`,
);
const { S, runs } = await import(pathToFileURL(join(dir, "node_modules/herdr/i.js"))),
  { paneLine, orchestratorLine } = await import(pathToFileURL(join(dir, "pane.js"))),
  { el } = await import(pathToFileURL(join(dir, "node_modules/gpui-kit/i.js")));

let bad = 0;
const t = new Proxy({}, { get: (_t, k) => k }),
  now = Date.now() / 1000,
  all = (n) => [n, ...n.kids.flatMap(all)],
  cx = { notify() {}, stop_propagation() {}, spawn: (f) => f(cx) };
const is = (name, got, want) => {
  const good = JSON.stringify(got) === JSON.stringify(want);
  if (!good) bad++;
  console.log(
    `${good ? "ok  " : "FAIL"} ${name}${good ? "" : `: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`}`,
  );
};
const self = {
  data: {
    main: { terminal: "t1" },
    tasks: [
      { id: "c1", title: "DNS import", terminal: "t2", typed: { at: now - 60, text: "run the report" } },
      { id: "c2", title: "Queued", terminal: null },
    ],
  },
  measured: (e) => e,
  room: 900,
};
S.spaces = [
  { name: "ACME", tabs: [{ id: "a" }] },
  { name: "Orchestrator (past)", tabs: [{ id: "old" }] },
];
const claude = { name: "Claude", agent: true },
  shell = { name: "zsh", shell: true };
const draw = (p, more = {}) => {
  S.panes = [{ pane: "p", tab: "a", focused: true, ...p }];
  const n = paneLine({ ...self, ...more }, t).node;
  return {
    n,
    texts: all(n).flatMap((k) => k.texts),
    press: (label) =>
      all(n)
        .find((k) => k.texts.includes(label))
        ?.clicks[0]?.({}, cx),
  };
};
const line = (main = {}, more = {}) => {
  const n = orchestratorLine({ ...self, ...more, data: { ...self.data, main } }, t).node;
  return {
    n,
    texts: all(n).flatMap((k) => k.texts),
    press: (label) =>
      all(n)
        .find((k) => k.texts.includes(label))
        ?.clicks[0]?.({}, cx),
  };
};
let o = line({ terminal: "t1", status: "idle" });
is(
  "the orchestrator's line is blue and says so, with a way back",
  [o.n.attrs.bg, o.texts],
  ["accent1f", ["Orchestrator", "Reads what you type here", "Back to your tab ⇧⌘H"]],
);
is(
  "it has the form of a worker's line",
  ["pl", "pr", "gap", "border_t"].map((k) => o.n.attrs[k]),
  ["pl", "pr", "gap", "border_t"].map((k) => draw({ terminal: "t2", program: claude }).n.attrs[k]),
);
is(
  "it says when the orchestrator waits",
  line({ terminal: "t1", status: "blocked" }).texts.includes("Needs you"),
  true,
);
is("not running: no blue", [line(null).n.attrs.bg, line(null).texts[1]], ["background", "Not running"]);
is("narrow: only the keys", line({}, { room: 340 }).texts.at(-1), "⇧⌘H");
S.view = "crew-home";
o.press("Back to your tab ⇧⌘H");
is("the button goes back to the tab, and the keyboard with it", runs.slice(-2), [
  ["layout.select", { stack: "crew-body", child: "crew-worker" }],
  ["pane.focus", { pane: "p" }],
]);
S.view = null;
let d = draw({ terminal: "t2", program: claude });
is("a worker: its task, the way back, and the net", d.texts, [
  "Worker",
  "c1",
  "DNS import",
  "Meant for the orchestrator?",
  "To orchestrator ⇧⌘H",
]);
is(
  "never the orchestrator's fill",
  all(d.n).some((k) => k.attrs.bg === "accent1f"),
  false,
);
is("a screen reader hears it", d.n.attrs.accessibility_label, "You are typing to a worker: DNS import");
d.press("Meant for the orchestrator?");
is("one click sends the message on", runs.at(-1), ["/Users/x/.crew/bin/crew", ["wrong-tab", "c1"]]);
is(
  "and the button goes at once",
  draw({ terminal: "t2", program: claude }).texts.includes("Meant for the orchestrator?"),
  false,
);
self.data.tasks[0].typed = { at: now - 700, text: "x" };
is("not offered for an old message", draw({ terminal: "t2", program: claude }).texts.length, 4);
self.data.tasks[0].typed = { at: now, text: "x" };
is("narrow: the name stays, the buttons shrink", draw({ terminal: "t2", program: claude }, { room: 340 }).texts, [
  "Worker",
  "c1",
  "DNS import",
  "Not for it?",
]);
is(
  "a plain terminal stays quiet",
  draw({ terminal: "t3", program: shell, cwd: "/Users/x/work", branch: "main" }).texts,
  ["zsh", "~/work, main"],
);
is(
  "a queued task without a terminal claims no pane",
  draw({ terminal: null, program: shell, cwd: "/" }).texts[0],
  "zsh",
);
is("Claude without a task", draw({ terminal: "t4", program: claude, title: "Some work" }).texts, [
  "Own chat",
  "Some work",
  "To orchestrator ⇧⌘H",
]);
is(
  "an older orchestrator chat is not taken for the one that runs",
  draw({ terminal: "t5", program: claude, tab: "old" }).texts.slice(0, 2),
  ["Old orchestrator chat", "Not the one that runs now"],
);
rmSync(dir, { recursive: true });
console.log(bad ? `${bad} wrong` : "all right");
process.exit(bad ? 1 : 0);
