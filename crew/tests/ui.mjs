// The shared parts and what is built from them: both copies are equal, menus, switches, numbers, saved settings, and
// the task page's field.
// Only Herdr and its drawing library are stand-ins. Run: node crew/tests/ui.mjs [mod folder]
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
  const p = new Proxy({}, { get: (_t, k) => k === "node" ? o : k === "when" ? (c, f) => { if (c) f(p); return p; } : k === "child" || k === "content" ? (c) => { add(c); return p; } : k === "children" ? (l) => { [...l].forEach(add); return p; } : k === "id" ? (v) => { o.id = v; return p; } : k === "on_click" ? (f) => { o.click = f; return p; } : k === "aria_selected" ? (on) => { o.on = on; return p; } : () => p }); return p; };
export const div = el, image = el, svg = el;`,
);
put(
  "gpui-base",
  `import { el } from "gpui-kit";
export const h_flex = el, v_flex = el, Input = { new: el }, Popup = { new: (_i, trigger) => el().child(trigger) }, Textarea = Input, ScrollHandle = { new: () => ({ scroll_to_item() {} }) }, TextView = { markdown: (_i, text) => el().child(text) };
export const InputState = { new: (o) => { let v = o?.value ?? ""; const h = {}; return { value: () => v, set_value(x) { v = x; }, on(k, f) { (h[k] ??= []).push(f); }, fire(k, cx) { for (const f of h[k] ?? []) f({}, cx); }, focus() {}, blur() {}, set_selected_range(r) { this.sel = r; } }; } }, TextareaState = InputState;`,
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
for (const n of [
  "exec",
  "home",
  "notify",
  "readTextFile",
  "writeTextFile",
  "appHome",
  "props",
  "panes",
  "spaces",
  "focused",
  "shared",
  "checking",
  "run",
  "window",
  "",
])
  used.delete(n);
put(
  "herdr",
  `export const panes = () => [], spaces = () => [], focused = () => null, shared = () => undefined, checking = () => false; export const calls = [], notes = [], answers = [], exec = async (c, a) => { calls.push([c, ...a]); return answers.shift() ?? { code: 0, stdout: "{}", stderr: "" }; }, home = () => "/home", notify = (n) => { notes.push(n); }, files = {}, appHome = () => "/app", readTextFile = async (p) => files[p] ?? "{}", writeTextFile = async (p, text, was) => { if (files.locked) throw new Error("Permission denied"); if (was !== (files[p] ?? "{}")) throw new Error("stale"); files[p] = text; };
const none = () => ({}), runs = [], run = (...a) => { runs.push(a); }, window = () => ({ platform: "macos" }), props = () => ({ role: globalThis.role ?? "page" });
export { props, runs, run, window, ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
);

globalThis.fetch = async () => {
  throw new Error("refused");
}; // never the real agent
let bad = 0,
  clock = 1e12;
Date.now = () => clock;
const later = [];
const is = (name, got, want) => {
  const good = JSON.stringify(got) === JSON.stringify(want);
  if (!good) bad++;
  console.log(
    `${good ? "ok  " : "FAIL"} ${name}${good ? "" : `: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`}`,
  );
};
const t = new Proxy({}, { get: () => "#000" }),
  cx = {
    notify() {},
    spawn(f) {
      void f(cx);
    },
    stop_propagation() {},
    sleep: () => new Promise(() => {}),
    timer: {
      every() {},
      after(_ms, f) {
        later.push(f);
      },
    },
  };
const all = (n) => [n, ...n.kids.flatMap(all)],
  text = (n) =>
    all(n)
      .flatMap((x) => x.texts)
      .join(" | ");
try {
  const at = (m, f) => readFileSync(join(mod, "..", m, f), "utf8");
  for (const f of ["ui.js", "util.js"])
    is(`${f} is the same in crew and orchestra-side`, at("orchestra", f) === at("orchestra-side", f), true);
  const { default: Crew } = await import(pathToFileURL(join(dir, "crew", "main.js"))),
    { calls, answers, runs } = await import(pathToFileURL(join(dir, "node_modules", "herdr", "i.js")));
  const make = (page) => {
    globalThis.role = page === "Settings" ? "settings" : page === "Board" ? "board" : "page";
    const v = new Crew(),
      idle = { ...cx, spawn() {} };
    v.init({}, idle);
    v.page = page;
    v.wanted = [];
    v.loads = [];
    calls.length = answers.length = later.length = 0;
    clock += 60000;
    return v;
  };
  const draw = (v) => (v.role === "settings" ? v.settingsWindow(t) : v.sheet(t)).node,
    find = (v, id) => all(draw(v)).find((n) => n.id === id),
    shows = (v, s) => text(draw(v)).includes(s);
  const click = (v, id, wait = 700) => {
    const n = find(v, id);
    if (!n?.click) throw new Error(`no button ${id}`);
    n.click({}, cx);
    clock += wait;
  };
  const run = async (v) => {
      for (const job of v.wanted.splice(0)) await job(cx);
    },
    sent = () =>
      calls
        .filter((c) => c.includes("settings"))
        .map((c) => JSON.parse(c.find((a) => a.startsWith("--text=")).slice(7)).values);

  // The forms as they come from a module: see docs/modules.md
  const give = (v, id, groups, more = {}) => {
    const s = {
      id,
      title: id === "crew" ? "Crew" : "On-call",
      icon: "x",
      keeps: id === "crew",
      read: [id, ...(id === "crew" ? ["settings", "--json"] : ["form"])],
      save: [id, "act", "x", "settings"],
      page: { rev: "r1", groups, blank: [], ...more },
    };
    for (const g of groups) {
      g.src = s;
      g.key = g.id.startsWith(`${id}:`) ? g.id : `${id}:${g.id}`;
    }
    v.set ??= { at: null, forms: {}, said: {}, sources: [] };
    v.set.sources = [...v.set.sources.filter((x) => x.id !== id), s];
    v.makeForms(s);
    return s;
  };
  // Settings: what a click changes is saved at once, text is not
  const fields = [
    {
      key: "opsgenie_on",
      label: "Opsgenie",
      kind: "choice",
      value: "true",
      ask: ["false", "Click again to turn it off"],
      options: [
        ["true", "On"],
        ["false", "Off"],
      ],
    },
    {
      key: "watch_mentions",
      label: "Watch",
      kind: "choice",
      value: "true",
      options: [
        ["true", "On"],
        ["false", "Off"],
      ],
    },
    { key: "max_parallel", label: "At the same time", kind: "number", range: [1, 9, 1, ""], value: "4" },
    {
      key: "model",
      label: "Model",
      kind: "choice",
      value: "a",
      options: [
        ["a", "A"],
        ["b", "B"],
      ],
    },
    { key: "note", label: "Note", kind: "text", value: "x" },
  ];
  const set = () => {
    const v = make("Settings");
    give(v, "oncall", [{ id: "work", title: "Work", fields: fields.map((x) => ({ ...x })) }]);
    v.set.at = "oncall:work";
    v.loads = [];
    return v;
  };
  let v = set();
  const go = async (v) => {
      for (const job of v.loads.splice(0)) await job(cx);
    },
    good = () => answers.push({ code: 0, stdout: '{"rev":"r2"}', stderr: "" });
  good();
  click(v, "c-oncall:work|model-b");
  await go(v);
  is("a choice is saved by its click, alone", sent(), [{ model: "b" }]);
  is("and says so", shows(v, "Saved"), true);
  is("the next save knows the new version", v.set.forms["oncall:work"].rev, "r2");
  v = set();
  answers.push({ code: 1, stdout: "", stderr: "not allowed" });
  click(v, "c-oncall:work|model-b");
  await go(v);
  is(
    "not saved: the old value is back, with the reason",
    [v.set.forms["oncall:work"].inputs.model.pick, shows(v, "not allowed")],
    ["a", true],
  );
  v = set();
  good();
  for (let i = 0; i < 2; i++) click(v, "c-oncall:work|max_parallel-plus", 100);
  is("a number waits for the last click", sent().length, 0);
  later.splice(0).forEach((f) => f(cx));
  await go(v);
  is("and is saved once", sent(), [{ max_parallel: "6" }]);
  v = set();
  click(v, "c-oncall:work|max_parallel-plus", 100);
  v.busy = "Model";
  v.quick = true;
  click(v, "c-oncall:work|max_parallel-plus", 100);
  later.splice(0).forEach((f) => f(cx));
  is("a number clicked while another setting is saved waits for it", [sent().length, later.length], [0, 1]);
  v.busy = null;
  v.quick = false;
  good();
  later.splice(0).forEach((f) => f(cx));
  await go(v);
  is("and is saved after it", sent(), [{ max_parallel: "6" }]);
  v = set();
  click(v, "c-oncall:work|max_parallel-plus", 100);
  good();
  await v.close(cx);
  is("a page that closes at once still saves the number", sent(), [{ max_parallel: "5" }]);
  await set().close(cx);
  is("and saves nothing when nothing was counted", sent().length, 0);
  v = set();
  click(v, "c-oncall:work|opsgenie_on");
  await go(v);
  is("a switch that gives alerts away asks first", [sent().length, shows(v, "Click again to turn it off")], [0, true]);
  good();
  click(v, "c-oncall:work|opsgenie_on");
  await go(v);
  is("the second click does it", sent(), [{ opsgenie_on: "false" }]);
  v = set();
  good();
  click(v, "c-oncall:work|watch_mentions");
  await go(v);
  is("a plain switch saves with one click", sent(), [{ watch_mentions: "false" }]);
  v = set();
  v.busy = "Other";
  v.put(
    v.set.forms["oncall:work"],
    v.set.sources.find((x) => x.id === "oncall").page.groups[0].fields.find((x) => x.key === "model"),
    "b",
  );
  is(
    "while another action runs nothing changes",
    [v.set.forms["oncall:work"].inputs.model.pick, v.loads.length],
    ["a", 0],
  );
  v = set();
  v.set.forms["oncall:work"].inputs.note.set_value("new");
  is(
    "text shows Not saved, and a Save button",
    [shows(v, "Not saved"), Boolean(find(v, "save-oncall:work")?.click), sent().length],
    [true, true, 0],
  );

  // Two settings clicked at once: the second one waits its turn, and nothing is lost
  v = set();
  answers.push({ code: 0, stdout: '{"rev":"r2"}' }, { code: 0, stdout: '{"rev":"r3"}' });
  click(v, "c-oncall:work|watch_mentions", 50);
  click(v, "c-oncall:work|model-b", 50);
  is("the second of two fast clicks shows at once", v.set.forms["oncall:work"].inputs.model.pick, "b");
  await go(v);
  await go(v);
  is(
    "and both are saved, one after the other",
    [sent(), calls.filter((c) => c.includes("settings")).map((c) => JSON.parse(c.at(-1).slice(7)).rev)],
    [
      [{ watch_mentions: "false" }, { model: "b" }],
      ["r1", "r2"],
    ],
  );
  v = set();
  answers.push({ code: 1, stdout: "", stderr: "not allowed" }, { code: 0, stdout: '{"rev":"r3"}' });
  click(v, "c-oncall:work|watch_mentions", 50);
  click(v, "c-oncall:work|model-b", 50);
  await go(v);
  await go(v);
  is(
    "when the first one is refused the second one is still saved",
    [
      v.set.forms["oncall:work"].inputs.watch_mentions.pick,
      v.set.forms["oncall:work"].inputs.model.pick,
      sent().length,
    ],
    ["true", "b", 2],
  );
  // Changed somewhere else while the window is open
  const form = (rev, model) => ({
    code: 0,
    stdout: JSON.stringify({
      rev,
      groups: [
        {
          id: "work",
          title: "Work",
          fields: fields.map((x) => ({ ...x, ...(x.key === "model" ? { value: model } : {}) })),
        },
      ],
    }),
  });
  v = set();
  answers.push(
    { code: 1, stdout: "", stderr: "The settings changed in the meantime. Close this and open it again." },
    form("r9", "b"),
  );
  click(v, "c-oncall:work|watch_mentions");
  await go(v);
  await go(v);
  is(
    "refused because it changed elsewhere: the new values are there and it says so",
    [v.set.forms["oncall:work"].inputs.model.pick, shows(v, "choose again")],
    ["b", true],
  );
  good();
  click(v, "c-oncall:work|watch_mentions");
  await go(v);
  is(
    "and the next click counts",
    [
      sent().at(-1),
      JSON.parse(
        calls
          .findLast((c) => c.includes("settings"))
          .at(-1)
          .slice(7),
      ).rev,
    ],
    [{ watch_mentions: "false" }, "r9"],
  );
  v = set();
  const follow = async (rev, model) => {
    let tick;
    v.followForms({
      timer: {
        every: (_ms, f) => {
          tick = f;
        },
      },
    });
    v.onScreen = () => true;
    answers.length = 0;
    answers.push(form(rev, model));
    tick();
    await go(v);
  };
  await follow("r8", "b");
  is("a value changed in the file shows by itself", v.set.forms["oncall:work"].inputs.model.pick, "b");
  v.focus_ = "x";
  await follow("r9", "a");
  is("but never while the user types", v.set.forms["oncall:work"].inputs.model.pick, "b");

  // A number is typed
  const num = (v, key = "max_parallel", f = "oncall:work") => v.set.forms[f].inputs[key],
    type = (v, s, key) => {
      const n = num(v, key);
      v.enterNumber(
        v.set.forms["oncall:work"],
        v.set.forms["oncall:work"].g.fields.find((x) => x.key === (key ?? "max_parallel")),
        cx,
      );
      n.box.set_value(s);
      n.box.fire("change", cx);
      return n;
    };
  v = set();
  let n = type(v, "7");
  is("the old number is selected when the field is entered", n.box.sel, { start: 0, end: 1 });
  is("nothing is saved while it is typed", [sent().length, v.loads.length], [0, 0]);
  good();
  n.box.fire("submit", cx);
  await go(v);
  is("Enter saves it", [sent(), v.focus_], [[{ max_parallel: "7" }], null]);
  v = set();
  n = type(v, "8");
  good();
  n.box.fire("blur", cx);
  await go(v);
  is("leaving the field saves it", sent(), [{ max_parallel: "8" }]);
  v = set();
  n = type(v, "8");
  good();
  v.held = true;
  v.clicked(cx);
  is("a click on its own plus does not leave the field", [v.focus_, sent().length], ["oncall:work|max_parallel", 0]);
  v.clicked(cx);
  await go(v);
  is("a click elsewhere leaves it and saves", [v.focus_, sent()], [null, [{ max_parallel: "8" }]]);
  for (const wrong of ["0", "10", "", "abc", "2.5", "-1", "1e1"]) {
    v = set();
    n = type(v, wrong);
    n.box.fire("submit", cx);
    await go(v);
    is(
      `"${wrong}" is not saved, stays, and the field says what is allowed`,
      [sent().length, n.box.value(), shows(v, "Whole number, 1 to 9"), v.focus_],
      [0, wrong, true, "oncall:work|max_parallel"],
    );
  }
  n.box.set_value("3");
  n.box.fire("change", cx);
  is("typing again takes the message away", shows(v, "1 to 9"), false);
  v = set();
  n = type(v, "99");
  n.box.fire("submit", cx);
  is(
    "Escape brings the saved number back, and only that",
    [v.numberBack(cx), n.box.value(), shows(v, "1 to 9"), v.focus_, v.numberBack(cx)],
    [true, "4", false, null, false],
  );
  n.box.fire("blur", cx);
  is("and saves nothing", [sent().length, v.loads.length], [0, 0]);
  v = set();
  n = type(v, "7");
  click(v, "c-oncall:work|max_parallel-plus");
  is("plus goes on from what is typed", n.box.value(), "8");
  good();
  later.splice(0).forEach((f) => f(cx));
  await go(v);
  is("and is saved once", sent(), [{ max_parallel: "8" }]);
  v = set();
  n = type(v, "7");
  answers.push(form("r9", "b"));
  v.loadForm(v.set.sources.find((x) => x.id === "oncall"));
  await go(v);
  is("a refresh does not touch a number that is being typed", num(v).box.value(), "7");
  v = set();
  type(v, "6");
  answers.push({ code: 0, stdout: "{}" });
  await v.close(cx);
  is("a window that closes saves the typed number", sent(), [{ max_parallel: "6" }]);
  v = set();
  type(v, "0");
  await v.close(cx);
  is("but not a wrong one", sent().length, 0);
  v = set();
  answers.push({ code: 1, stdout: "", stderr: "too many" });
  n = type(v, "9");
  n.box.fire("submit", cx);
  await go(v);
  is(
    "refused by the program: the old number is back, with the reason",
    [n.box.value(), shows(v, "too many")],
    ["4", true],
  );
  const money = () => {
    const v = set(),
      f = v.set.sources.find((x) => x.id === "oncall").page.groups[0];
    f.fields.push({ key: "budget", label: "Cost", kind: "number", range: [0.1, 1000, 1, "", "$", 2], value: "3" });
    v.form(f);
    return v;
  };
  for (const [typed, want] of [
    ["2,5", "2.5"],
    ["2.50", "2.5"],
    ["12", "12"],
    ["0.1", "0.1"],
  ]) {
    v = money();
    n = type(v, typed, "budget");
    good();
    n.box.fire("submit", cx);
    await go(v);
    is(`money: ${typed}`, sent(), [{ budget: want }]);
  }
  for (const wrong of ["0", "1.234", "1001", "1,000.5"]) {
    v = money();
    n = type(v, wrong, "budget");
    n.box.fire("submit", cx);
    is(`money: ${wrong} is not taken`, [v.loads.length, shows(v, "0.1 to 1000")], [0, true]);
  }

  // Herdr's own settings: only ways to them
  {
    const v = make("Settings");
    give(v, "crew", [
      {
        id: "crew:workers",
        title: "Workers",
        crew: true,
        fields: [{ key: "name", label: "Name", kind: "text", value: "a" }],
      },
    ]);
    v.there = true;
    v.set.at = "crew:workers";
    v.set.forms["crew:workers"].inputs.name.set_value("typed");
    is(
      "nothing of Herdr's is set here",
      ["look-dark", "c-look|zoom"].filter((id) => find(v, id)),
      [],
    );
    is(
      "the list ends with Herdr's pages",
      all(draw(v))
        .map((n) => n.id)
        .filter((x) => /^set-herdr-/.test(x ?? "")),
      ["look", "keyboard", "machines", "alerts", "updates", "privacy", "all"].map((x) => `set-herdr-${x}`),
    );
    click(v, "set-herdr-alerts", 50);
    click(v, "set-herdr-all", 50);
    is(
      "they open Herdr's window on that page",
      runs.filter((r) => r[0] === "app.settings").map((r) => r[1]),
      [{ section: "alerts" }, {}],
    );
    is(
      "this one stays below it: the same page, with the text that is not saved",
      [v.left ?? false, v.set.at, v.set.forms["crew:workers"].inputs.name.value(), shows(v, "Not saved")],
      [false, "crew:workers", "typed", true],
    );
    v.set.at = "herdr-look";
    is("a way is no page", shows(v, "Name"), true);
    v.there = false;
    v.set.sources = [];
    v.set.at = null;
    is(
      "without the program: how to get it, and Herdr's settings",
      [shows(v, "Paste this to Claude Code"), Boolean(find(v, "set-herdr-look"))],
      [true, true],
    );
  }

  // Crew's own settings: the same rows, saved by crew, whatever another module does
  const own = () => [
    {
      id: "crew:workers",
      title: "Workers",
      crew: true,
      fields: [
        { key: "max_working", label: "Workers at the same time", kind: "number", range: [1, 20, 1, ""], value: "10" },
        {
          key: "adopt",
          label: "Take over",
          kind: "choice",
          value: "true",
          options: [
            ["true", "On"],
            ["false", "Off"],
          ],
        },
        { key: "slack_host", label: "Jira site", kind: "text", value: "a.net" },
      ],
    },
    {
      id: "crew:slack",
      title: "Slack messages",
      crew: true,
      fields: [
        {
          key: "slack_skip",
          label: "Senders",
          kind: "list",
          value: "bot hub",
          names: { U0123456: "Kim Park", "bot hub": "Bot Hub", U0999999: "Sam Lee" },
          known: ["U0123456", "bot hub", "U0999999"],
          kinds: { "bot hub": "App", U0123456: "Person" },
          find: "Find a person or app",
          free: "App",
        },
        {
          key: "pr_worker",
          label: "Let workers approve PRs",
          kind: "choice",
          ask: ["true", "Click again to turn it on. Workers then approve PRs in your name"],
          value: "false",
          options: [
            ["true", "On"],
            ["false", "Off"],
          ],
        },
      ],
    },
  ];
  const mine = (at = "crew:workers") => {
    const v = make("Settings");
    give(v, "crew", own());
    v.set.at = at;
    v.loads = [];
    return v;
  };
  const last = () => {
      const c = calls.findLast((c) => c.includes("act"));
      if (!c) return c;
      const { values, was } = JSON.parse(c.find((a) => a.startsWith("--text=")).slice(7));
      return [c[0], { values, was }];
    },
    yes = (groups = own()) =>
      answers.push({ code: 0, stdout: '{"ok":true}' }, { code: 0, stdout: JSON.stringify({ groups }) });
  v = mine();
  yes();
  click(v, "c-crew:workers|adopt");
  await go(v);
  is("a crew switch goes to crew with the value that was seen", last(), [
    "crew",
    { values: { adopt: "false" }, was: { adopt: "true" } },
  ]);
  await go(v);
  is(
    "read again after the save, and it says Saved",
    [calls.at(-1).slice(1), shows(v, "Saved")],
    [["settings", "--json"], true],
  );
  v = mine();
  answers.push({ code: 1, stdout: "", stderr: "Take over: changed in the meantime" });
  click(v, "c-crew:workers|adopt");
  await go(v);
  const other = own();
  other[0].fields[0].value = "7";
  answers.push({ code: 0, stdout: JSON.stringify({ groups: other }) });
  await go(v);
  is(
    "refused: the reason, and the values of the file",
    [
      shows(v, "changed in the meantime"),
      v.set.forms["crew:workers"].inputs.adopt.pick,
      v.set.forms["crew:workers"].inputs.max_working.pick,
    ],
    [true, "true", "7"],
  );
  v = mine();
  give(v, "oncall", [{ id: "work", title: "Investigations", fields: [] }]);
  answers.push(
    { code: 0, stdout: '{"ok":true,"rev":"crew2"}' },
    { code: 0, stdout: JSON.stringify({ groups: own() }) },
  );
  click(v, "c-crew:workers|adopt");
  await go(v);
  is(
    "saving a crew setting leaves the version of the on-call forms",
    [v.set.forms["oncall:work"].rev, v.set.sources.find((x) => x.id === "oncall").page.rev],
    ["r1", "r1"],
  );
  const pair = (crew, key) => ({
    id: crew ? "crew:workers" : "work",
    title: "W",
    ...(crew ? { crew } : {}),
    fields: [
      {
        key: `model${key}`,
        label: "Model",
        kind: "choice",
        help: "For new tasks.",
        value: "opus",
        options: [
          ["opus", "Newest Opus (now 5.6)"],
          ["claude-opus-5-5", "Opus 5.5"],
        ],
      },
      {
        key: `effort${key}`,
        label: "Effort",
        kind: "choice",
        help: "Thinks longer.",
        beside: `model${key}`,
        both: "Model and effort",
        value: "auto",
        options: [
          ["auto", "Standard (medium)"],
          ["low", "Low"],
        ],
      },
    ],
  });
  for (const crew of [true, false]) {
    const id = crew ? "crew:workers" : "oncall:work";
    v = mine(id);
    give(v, crew ? "crew" : "oncall", [pair(crew, ".P1")]);
    v.loads = [];
    is(
      "model and effort stand in one row with one name",
      [
        shows(v, "Model and effort"),
        shows(v, "For new tasks. Thinks longer."),
        shows(v, "Newest Opus (now 5.6)"),
        shows(v, "Standard (medium)"),
      ],
      [true, true, true, true],
    );
    v.put(v.set.forms[id], v.set.forms[id].g.fields[1], "low");
    is("the effort is saved alone", v.set.forms[id].inputs["effort.P1"].pick, "low");
    if (crew) {
      yes([pair(crew, ".P1")]);
      await go(v);
      is("to crew, with what was seen", last()[1], { values: { "effort.P1": "low" }, was: { "effort.P1": "auto" } });
      await go(v);
    }
  }
  v = mine();
  yes();
  for (let i = 0; i < 3; i++) click(v, "c-crew:workers|max_working-plus", 100);
  later.splice(0).forEach((f) => f(cx));
  await go(v);
  is("a number is saved once, in its limits", last()[1].values, { max_working: "13" });
  v = mine();
  click(v, "c-crew:workers|max_working-plus", 100);
  answers.push({ code: 0, stdout: "{}" });
  await v.close(cx);
  is("a number is saved when the window closes at once", last(), [
    "crew",
    { values: { max_working: "11" }, was: { max_working: "10" } },
  ]);
  v = mine();
  v.set.forms["crew:workers"].inputs.slack_host.set_value("b.net");
  const newer = own();
  newer[0].fields[2].value = "c.net";
  newer[0].fields[1].value = "false";
  yes(newer);
  click(v, "c-crew:workers|adopt");
  await go(v);
  await go(v);
  is(
    "typed text stays when a switch beside it is saved",
    [v.set.forms["crew:workers"].inputs.slack_host.value(), shows(v, "Not saved")],
    ["b.net", true],
  );
  yes(newer);
  click(v, "c-crew:workers|adopt");
  await go(v);
  is("the next switch sends the new value as seen", last()[1].was, { adopt: "false" });
  await go(v);
  answers.push({
    code: 1,
    stdout: "",
    stderr: "Jira site: changed in the meantime, somewhere else. Nothing was saved.",
  });
  click(v, "save-crew:workers");
  await go(v);
  is(
    "typed text is sent with the value it started from; refused, it stays and can be thrown away",
    [last()[1], shows(v, "Your text is not saved"), find(v, "undo-crew:workers") !== undefined],
    [{ values: { slack_host: "b.net" }, was: { slack_host: "a.net" } }, true, true],
  );
  answers.push({ code: 0, stdout: JSON.stringify({ groups: newer }) });
  click(v, "undo-crew:workers");
  await go(v);
  is(
    "then the new value is there",
    [v.set.forms["crew:workers"].inputs.slack_host.value(), shows(v, "Not saved")],
    ["c.net", false],
  );
  v = mine("crew:slack");
  is("a list shows the name", shows(v, "Bot Hub"), true);
  yes();
  click(v, "rm-crew:slack|slack_skip-0");
  await go(v);
  is("a name is removed", last()[1].values, { slack_skip: "" });
  v = mine("crew:slack");
  is(
    "who can be added: not who is there",
    v.toAdd(v.set.forms["crew:slack"], v.set.sources[0].page.groups[1].fields[0]).map((r) => r[1]),
    ["Kim Park", "Sam Lee"],
  );
  const box = v.set.forms["crew:slack"].inputs.slack_skip.find;
  v.menuAt = "c-crew:slack|slack_skip";
  box.set_value("sam");
  is(
    "typing finds one, or adds an app by its name",
    v.toAdd(v.set.forms["crew:slack"], v.set.sources[0].page.groups[1].fields[0]).map((r) => r[0]),
    ["U0999999", "sam"],
  );
  v = mine("crew:slack");
  click(v, "c-crew:slack|pr_worker");
  is(
    "workers that approve ask first",
    [last(), shows(v, "Click again to turn it on. Workers then approve PRs in your name")],
    [undefined, true],
  );
  yes();
  click(v, "c-crew:slack|pr_worker");
  await go(v);
  is("the second click does it", last()[1].values, { pr_worker: "true" });
  v = make("Settings");
  v.set.at = "crew:workers";
  answers.push({ code: 1, stdout: "", stderr: "config.json cannot be read" });
  give(v, "crew", []);
  v.set.sources[0].page = null;
  v.loads = [];
  v.loadForm(v.set.sources[0]);
  await go(v);
  is(
    "a broken file says so, with Try again",
    [shows(v, "config.json cannot be read"), Boolean(find(v, "set-again")?.click)],
    [true, true],
  );

  // The task page always has the field to the orchestrator
  for (const [name, follow] of [
    ["without a question", []],
    [
      "with an open question",
      [
        {
          id: "f1",
          kind: "question",
          task: "c1",
          title: "Which one?",
          ask: "Which one?",
          options: ["A", "B"],
          ts: 1,
          links: [],
        },
      ],
    ],
  ]) {
    v = make("Board");
    const x = { id: "c1", title: "T", customer: "acme", group: "review", since: 1, links: [], tags: [] };
    v.data = { tasks: [x], inbox: [], follow, max: 10 };
    const page = v.task(t, x).node;
    is(
      `the task page ${name}: the field and its Send`,
      [all(page).some((n) => n.id === "msg-send"), text(page).includes("Which one?")],
      [true, follow.length > 0],
    );
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
process.exit(bad ? 1 : 0);
