// Opens every kind of row on the On-call page, and writes a message from it, with crew and without.
// The real page code runs; only Herdr and its drawing library are stand-ins. Run: node modules/on-call/tests/rows.mjs
// [mod folder]
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const mod = process.argv[2] ?? fileURLToPath(new URL("../mods/orchestra-oncall", import.meta.url)),
  dir = mkdtempSync(join(tmpdir(), "rows-"));
cpSync(mod, join(dir, "oncall"), { recursive: true });
const put = (name, text) => {
  const d = join(dir, "node_modules", name);
  mkdirSync(d, { recursive: true });
  writeFileSync(join(d, "package.json"), '{"type":"module","main":"i.js"}');
  writeFileSync(join(d, "i.js"), text);
};
writeFileSync(join(dir, "package.json"), '{"type":"module"}');
// An element keeps its texts. A function given to when() runs only when its condition holds, as in Herdr.
put(
  "gpui-kit",
  `export class View {}
export const el = () => { const texts = [], p = new Proxy({ texts }, { get: (o, k) => k === "texts" ? texts : k === "when" ? (c, f) => { if (c) f(p); return p; } : k === "child" || k === "content" || k === "children" ? (x) => { for (const y of [x].flat()) { if (y === undefined || y === null) throw new Error("an empty child"); texts.push(...(y.texts ?? [String(y)])); } return p; } : () => p }); return p; };
export const div = el, image = el, svg = el;`,
);
put(
  "gpui-base",
  `import { el } from "gpui-kit";
export const h_flex = el, v_flex = el, Input = { new: el }, Popup = { new: (_i, trigger) => el().child(trigger) }, Textarea = Input, ScrollHandle = { new: () => ({ scroll_to_item() {} }) }, TextView = { markdown: (_i, text) => el().child(text) };
export const InputState = { new: () => ({ value: () => "", set_value() {}, on() {}, focus() {} }) }, TextareaState = InputState;`,
);
const used = new Set(
  readdirSync(mod)
    .filter((f) => f.endsWith(".js"))
    .flatMap((f) =>
      [...readFileSync(join(mod, f), "utf8").matchAll(/import \{([^}]*)\} from "herdr"/g)].flatMap((m) =>
        m[1].split(",").map((n) => n.trim()),
      ),
    ),
);
for (const n of ["exec", "home", "readTextFile", "run", "spaces", "panes", ""]) used.delete(n);
put(
  "herdr",
  `export const exec = async () => ({ code: 0, stdout: "", stderr: "" }), home = () => "/home", readTextFile = async () => "{}", run = async () => ({}), spaces = () => [], panes = () => [];
const none = () => ({});
export { ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
);

let bad = 0;
try {
  const { default: Page } = await import(pathToFileURL(join(dir, "oncall", "main.js")));
  const now = Date.now() / 1000,
    t = new Proxy({}, { get: () => "#000" }),
    H = 3600;
  const alert = {
    id: "a1",
    tiny: "1",
    priority: "P1",
    customer: "acme",
    title: "Payment API",
    created: now - 60,
    state: "done",
    verdict: "real",
    paged: now - 30,
    summary: "s",
  };
  const state = {
    now,
    heartbeat: now,
    enabled: { on: true },
    on_duty: true,
    ready: true,
    active: [],
    outbox: [],
    timeline: [],
    health: {},
    activity: {},
  };
  const shift = { from: now - 60, to: now + 8 * H },
    off = { at: now, managed: true, power: { on: false }, shift, enabled: { on: false }, left: [] };
  const on = { ...off, power: { on: true } },
    held = {
      ...alert,
      id: "a2",
      tiny: "2",
      title: "Queue",
      verdict: "unsure",
      paged: null,
      held: now,
      held_by: "a1",
      with: { id: "a1", tiny: "1", answered: null },
      pages_by: now + 150,
    };
  const bug = {
    key: "k1",
    customer: "acme",
    n: 3,
    first: now - 9 * H,
    last: now,
    cost: 1.5,
    tinies: ["7", "8", "9"],
    priority: "P3",
    alert: "a3",
    title: "Disk",
    can_mute: true,
    mute_hours: 24,
    rest_days: 30,
  };
  const cases = {
    "shift reminder": [{ s: state, at: now, off: true, pw: { ...off, due: true } }, "Turn on-call on?"],
    "shift reminder before the shift": [
      { s: state, at: now, off: true, pw: { ...off, due: true, shift: { from: now + 600, to: now + 8 * H } } },
      "Turn on-call on?",
    ],
    "page": [{ s: { ...state, active: [alert] }, at: now, pw: { ...off, power: { on: true } } }, "I have it"],
    "draft": [
      {
        s: { ...state, outbox: [{ n: 1, kind: "jira", text: "x", status: "waiting", ts: now }] },
        at: now,
        pw: { ...off, power: { on: true } },
      },
      "No ticket",
    ],
    "draft while off": [
      {
        s: { ...state, outbox: [{ n: 1, kind: "jira", text: "x", status: "waiting", ts: now }] },
        at: now,
        off: true,
        pw: off,
      },
      null,
    ],
    "joined, nobody answered": [
      { s: { ...state, active: [alert], grouped: [held] }, at: now, pw: on },
      "It pages you at",
      "g-a2",
    ],
    "joined, the first is taken": [
      {
        s: {
          ...state,
          active: [{ ...alert, answered: now }],
          grouped: [{ ...held, with: { id: "a1", tiny: "1", answered: now } }],
        },
        at: now,
        pw: on,
      },
      "which you have",
      "g-a2",
    ],
    "joined, pages now, the first is unknown": [
      { s: { ...state, grouped: [{ ...held, with: null, pages_by: null }] }, at: now, pw: on },
      "It pages you now",
      "g-a2",
    ],
    "page with a second open alert": [
      { s: { ...state, active: [alert], grouped: [held] }, at: now, pw: on },
      "Taking #1 does not take it",
      "a-a1",
    ],
    "same bug again": [{ s: { ...state, repeats: [bug] }, at: now, pw: on }, "does not page you", "q-k1"],
    "same bug again, a P1": [
      { s: { ...state, repeats: [{ ...bug, can_mute: false }] }, at: now, pw: on },
      "cannot be muted",
      "q-k1",
    ],
    "opinion on a page": [
      { s: { ...state, opinions: [{ ...alert, settled: now }] }, at: now, pw: on },
      "Was this page right?",
      "op-a1",
    ],
    "muted": [
      {
        s: {
          ...state,
          mutes: [{ key: "k1", customer: "acme", title: "Disk", alert: "a3", at: now, until: now + 24 * H, n: 2 }],
        },
        at: now,
        pw: on,
      },
      "Silent until",
      "m-k1",
      "On-call",
    ],
    "page while off": [
      { s: { ...state, active: [alert], timeline: [alert] }, at: now, off: true, pw: off },
      "I have it",
      "a-a1",
      "On-call",
    ],
    "page while the agent does not answer": [
      { s: { ...state, active: [alert] }, at: now, error: "no answer", pw: on },
      "I have it",
      "a-a1",
    ],
    "page while turning off": [
      {
        s: { ...state, active: [{ ...alert, state: "released" }] },
        at: now,
        pw: { ...off, power: { on: true, stopping: now }, left: ["1 alert"] },
      },
      "I have it",
      "a-a1",
    ],
    "yours while off": [
      { s: { ...state, active: [{ ...alert, answered: now }], timeline: [alert] }, at: now, off: true, pw: off },
      "It is over",
      "a-a1",
      "On-call",
    ],
    "same bug again while off": [
      { s: { ...state, repeats: [bug] }, at: now, off: true, pw: off },
      "Leave it",
      "q-k1",
      "On-call",
    ],
    "opinion while off": [
      { s: { ...state, opinions: [{ ...alert, settled: now }] }, at: now, off: true, pw: off },
      "Was this page right?",
      "op-a1",
      "On-call",
    ],
    "muted while off": [
      {
        s: {
          ...state,
          mutes: [{ key: "k1", customer: "acme", title: "Disk", alert: "a3", at: now, until: now + 24 * H, n: 2 }],
        },
        at: now,
        off: true,
        pw: off,
      },
      "End the mute",
      "m-k1",
      "On-call",
    ],
    "handover while off": [
      {
        s: { ...state, outbox: [{ n: 3, kind: "handover", text: "x", status: "waiting", ts: now }] },
        at: now,
        off: true,
        pw: off,
      },
      "I posted it",
      "d-3",
      "On-call",
    ],
    "handover while off, in its group": [
      {
        s: { ...state, outbox: [{ n: 3, kind: "handover", text: "x", status: "waiting", ts: now }] },
        at: now,
        off: true,
        pw: off,
      },
      "Your handover",
      "d-3",
      "On-call",
    ],
    "handover": [
      { s: { ...state, outbox: [{ n: 3, kind: "handover", text: "x", status: "waiting", ts: now }] }, at: now, pw: on },
      "Hand over your shift?",
      "d-3",
    ],
    "a question to the investigator runs": [
      {
        s: {
          ...state,
          follows: [{ ...alert, id: "a6", tiny: "6", paged: null, follow: now }],
          timeline: [{ ...alert, id: "a6", tiny: "6", paged: null }],
        },
        at: now,
        pw: on,
      },
      "Stop the question",
      "a-a6",
      "On-call",
    ],
    "the answer in full": [
      { s: { ...state, timeline: [{ ...alert, id: "a6", tiny: "6", paged: null }] }, at: now, pw: on },
      "end of the answer",
      "a-a6",
      "On-call",
      {
        log: {
          a6: [
            { n: 1, ts: now, kind: "ask", text: "Is it back?" },
            { n: 2, ts: now, kind: "answer", text: "x ".repeat(300) + "end of the answer" },
          ],
        },
      },
    ],
    "from a loose end, in no list": [
      { s: { ...state, active: [alert] }, at: now, pw: on },
      "Alert #9 (P2)",
      null,
      "On-call",
      { show: "alert:a9", end: { tiny: "9", customer: "Acme", text: "Alert #9 (P2) is open.", ts: now - 90 * H } },
    ],
    "from a loose end": [
      {
        s: { ...state, timeline: [alert, { ...alert, id: "a5", tiny: "5", title: "The fifth" }] },
        at: now,
        off: true,
        pw: off,
      },
      "The fifth",
      null,
      "On-call",
      { show: "alert:a5", at: "a-a5" },
    ],
    "nothing": [{ s: state, at: now, off: true, pw: { ...off, shift: null } }, "Loading alerts…"],
    "off": [{ s: state, at: now, off: true, pw: off }, "Turn on for this shift", null, "On-call", { choice: "plan" }],
    "off without a shift": [
      { s: state, at: now, off: true, pw: { ...off, shift: null } },
      "No shift of yours found",
      null,
      "On-call",
      { choice: "plan" },
    ],
    "on": [
      { s: state, at: now, pw: { ...off, power: { on: true } } },
      "Off until I turn it on",
      null,
      "On-call",
      { choice: "off" },
    ],
    "on, folded": [{ s: state, at: now, pw: { ...off, power: { on: true } } }, "When it works", null, "On-call"],
    "off, folded": [{ s: state, at: now, off: true, pw: off }, "Off until I turn it on", null, "On-call"],
    // "On now": what comes after its end, in each way that power.py can end it
    ...Object.fromEntries(
      [
        ["it was off", { period: now + 2 * H }, "Takes every alert of the team. Then it turns off."],
        ["it followed the schedule", { stay: true }, "Then it follows your schedule again."],
        [
          "on for this shift, which goes on",
          { stay: false, until: now + 8 * H },
          "Then it follows your schedule again.",
        ],
        [
          "on for this shift, which ends earlier",
          { stay: false, until: now + H },
          "Then it turns off.",
          { from: now - H, to: now + H },
        ],
        ["off until later", { period: now + 2 * H, again: { at: now + 5 * H } }, "Then it is off until"],
        [
          "off until a time before its end",
          { period: now + 2 * H, again: { at: now + H } },
          "Then it follows your schedule again.",
        ],
      ].map(([n, power, want, sh]) => [
        `on now: ${n}`,
        [
          {
            s: { ...state, enabled: { on: true, force: true, until: now + 2 * H } },
            at: now,
            pw: { ...off, shift: sh ?? shift, power: { on: true, ...power } },
          },
          want,
          null,
          "On-call",
        ],
      ]),
    ),
    "only PagerDuty here": [
      { s: { ...state, parts: { vpn: false, aws: false, phone: false, screen: false } }, at: now },
      null,
      null,
      "On-call",
      { without: ["AWS login", "VPN", "Phone access"] },
    ],
    "turning off": [
      { s: state, at: now, pw: { ...off, power: { on: true, stopping: now }, left: ["1 alert"] } },
      "Still to hand back",
      null,
      "On-call",
    ],
  };
  for (const [name, [oc, want, row, _only, link]] of Object.entries(cases))
    for (const crew of [true, false]) {
      try {
        const page = "On-call",
          v = new Page(),
          cx = { notify() {}, spawn() {}, timer: { every() {}, after() {} } };
        v.init({}, cx);
        v.crew = crew;
        v.oc = oc;
        if (row) v.at[page] = v.picked = row;
        if (link?.show) v.show(link.show, link.end);
        if (link?.choice) v.choice = link.choice;
        if (link?.log) v.logs = link.log;
        v.wanted = [];
        const texts = v.view(t).texts;
        if (want && !texts.join(" ").includes(want))
          throw new Error(`the page does not show "${want}": ${texts.join(" | ").slice(0, 600)}`);
        for (const w of link?.without ?? [])
          if (texts.includes(w)) throw new Error(`it shows "${w}", which this Mac does not have`);
        if (row && v.current()?.id !== row) throw new Error(`there is no row ${row}`);
        if (new Set(v.list.map((r) => r.id)).size !== v.list.length) throw new Error("a row is listed twice");
        if (link?.show) {
          if (link.at && v.current().id !== link.at) throw new Error("the wrong row is open");
          if (link.end) {
            v.at[page] = v.picked = "a-a1";
            v.view(t);
            if (v.current().id !== "a-a1") throw new Error("no other row can be opened");
          }
        }
        let sent = null;
        v.toOrchestrator = (_a, text) => {
          sent = text;
        };
        if (!crew && /orchestrator|a worker/i.test(texts.join(" ")))
          throw new Error(
            `without crew it offers what only crew has: ${texts.filter((x) => /orchestrator|a worker/i.test(x))}`,
          );
        if (v.current() && crew) {
          v.send("hello", cx);
          if (sent !== "hello") throw new Error("the message did not go to the orchestrator");
        }
        console.log(`ok   ${name}, ${crew ? "with crew" : "alone"}`);
      } catch (e) {
        bad++;
        console.log(`FAIL ${name}, ${crew ? "with crew" : "alone"}: ${e.message}`);
      }
    }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
process.exit(bad ? 1 : 0);
