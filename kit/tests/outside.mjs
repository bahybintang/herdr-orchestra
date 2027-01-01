// The PRs and Jira pages: alone and with crew, two clicks for every write, the menus, Escape, Refresh, and what is
// missing.
// Only Herdr and its drawing library are stand-ins. Run: node kit/tests/outside.mjs
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const dir = mkdtempSync(join(tmpdir(), "outside-")),
  HAS = { "github-prs": "orchestra-prs", jira: "orchestra-jira" },
  from = (m) => fileURLToPath(new URL(`../../modules/${m}/mods/${HAS[m]}`, import.meta.url)),
  MODS = ["github-prs", "jira"];
const put = (name, text) => {
  const d = join(dir, "node_modules", name);
  mkdirSync(d, { recursive: true });
  writeFileSync(join(d, "package.json"), '{"type":"module","main":"i.js"}');
  writeFileSync(join(d, "i.js"), text);
};
writeFileSync(join(dir, "package.json"), '{"type":"module"}');
for (const m of MODS) cpSync(from(m), join(dir, m), { recursive: true });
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
export const InputState = { new: (o) => { let v = o?.value ?? ""; return { value: () => v, set_value(x) { v = x; }, on() {}, focus() {}, blur() {} }; } }, TextareaState = InputState;`,
);
const used = new Set(
  MODS.flatMap((m) =>
    readdirSync(from(m))
      .filter((f) => f.endsWith(".js"))
      .map((f) => readFileSync(join(from(m), f), "utf8")),
  ).flatMap((s) =>
    [...s.matchAll(/import \{([^}]*)\} from "herdr"/g)].flatMap((m) => m[1].split(",").map((x) => x.trim())),
  ),
);
const MADE = [
  "exec",
  "home",
  "appHome",
  "notify",
  "readTextFile",
  "props",
  "shared",
  "setShared",
  "layout",
  "run",
  "checking",
  "nextCommand",
  "openOverlay",
  "closeOverlay",
  "window",
  "watchFolder",
];
for (const n of [...MADE, ""]) used.delete(n);
put(
  "herdr",
  `export const calls = [], notes = [], ran = [], store = {}, files = {}, answers = [], keys = [], opened = [];
export const exec = async (c, a) => { calls.push([c, ...a]); return answers.shift() ?? { code: c === "test" ? 1 : 0, stdout: "{}", stderr: "" }; }, home = () => "/home", appHome = () => "/app", notify = (n) => { notes.push(n); return "n"; }, readTextFile = async (p) => { const n = p.split("/").pop(); if (!(n in files)) return null; return JSON.stringify(files[n]); };
export const props = () => globalThis.props ?? {}, shared = (k) => store[k], setShared = (k, v) => { store[k] = v; }, layout = () => globalThis.tree ?? {}, run = (...a) => { ran.push(a); }, checking = () => false, nextCommand = () => new Promise((r) => keys.push(r)), openOverlay = (o) => { opened.push(o); return "o"; }, closeOverlay = () => { ran.push(["close"]); }, window = () => ({ visible: true }), watchFolder = () => new Promise(() => {});
const none = () => ({}); export { ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
);

let bad = 0,
  clock = 1.8e12;
Date.now = () => clock;
const now = () => clock / 1000;
const is = (name, got, want) => {
  const good = JSON.stringify(got) === JSON.stringify(want);
  if (!good) bad++;
  console.log(
    `${good ? "ok  " : "FAIL"} ${name}${good ? "" : `: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`}`,
  );
};
const t = new Proxy({}, { get: (_t, k) => k }),
  cx = {
    notify() {},
    spawn(f) {
      return f(cx);
    },
    stop_propagation() {},
    sleep: () => new Promise(() => {}),
    timer: { every() {}, after() {} },
    focus_handle: () => ({ focus() {} }),
  },
  idle = { ...cx, spawn() {} };
const all = (n) => [n, ...n.kids.flatMap(all)],
  text = (n) =>
    all(n)
      .flatMap((x) => x.texts)
      .join(" | "),
  turn = async () => {
    for (let i = 0; i < 80; i++) await null;
    await new Promise((ok) => setImmediate(ok));
  };
const url = (n) => `https://github.com/acme/site/pull/${n}`,
  pr = (n, more = {}) => ({
    url: url(n),
    repo: "acme/site",
    n,
    title: `Change ${n}`,
    who: "robin",
    account: "me",
    created: now() - 9000,
    updated: now() - 60,
    draft: false,
    ...more,
  });
const DATA = {
  "github-prs": { at: now() - 60, review: [pr(1), pr(2, { created: now() - 40 * 86400 })], mine: [pr(3)] },
  jira: {
    at: now() - 60,
    rows: [
      { key: "ACME-1", title: "Rotate keys", status: "TO DO", group: "To Do", priority: "High", url: "u1" },
      { key: "ACME-2", title: "Renew", status: "In Progress", group: "In Progress", url: "u2" },
    ],
    projects: ["ACME"],
  },
};
const OPEN_PR = {
    md: "Why",
    head: "a".repeat(40),
    state: "OPEN",
    write: true,
    gate: "CLEAN",
    methods: ["squash", "merge"],
    base: "main",
    account: "me",
    facts: [],
    talk: [],
  },
  TICKET = { md: "Text", statuses: ["Done"], desk: false, facts: [], talk: [] };
const ONE = { "github-prs": [url(1), OPEN_PR, "PRs", "prs"], jira: ["ACME-1", TICKET, "Jira", "jira"] };
try {
  const H = await import(pathToFileURL(join(dir, "node_modules", "herdr", "i.js"))),
    { calls, notes, ran, store, files, answers, keys, opened } = H,
    C = {};
  for (const m of MODS) C[m] = (await import(pathToFileURL(join(dir, m, "main.js")))).default;
  const IN = (id) => ({
    id: "root",
    children: [{ id: "crew-body", active: `page-${id}`, children: [{ id: `page-${id}` }] }],
  });
  const make = (m, { crew = false, props = {}, wide = 1200, item = false } = {}) => {
    globalThis.props = props;
    globalThis.tree = crew ? IN(ONE[m][3]) : {};
    for (const k of Object.keys(store)) delete store[k];
    for (const l of [calls, notes, ran, answers, keys, opened]) l.length = 0;
    for (const k of Object.keys(files)) delete files[k];
    const v = new C[m]();
    v.init({}, idle);
    v.d = structuredClone(DATA[m]);
    v.crew = crew;
    v.wide = wide;
    v.wanted = [];
    if (item) {
      v.pick(ONE[m][0]);
      v.full[ONE[m][0]] = structuredClone(ONE[m][1]);
    }
    return v;
  };
  const draw = (v) => v.render(cx).node,
    find = (v, id) => all(draw(v)).find((n) => n.id === id),
    click = (v, id) => {
      const n = find(v, id);
      if (!n?.click) throw new Error(`no button ${id}`);
      n.click({}, cx);
    },
    jobs = async (v) => {
      for (let i = 0; i < 3; i++) for (const j of [...v.wanted.splice(0), ...v.loads.splice(0)]) await j(cx);
      await turn();
    };
  const acts = () => calls.filter((c) => c.includes("act")).map((c) => c.slice(c.indexOf("act")).join(" "));

  for (const m of MODS)
    for (const crew of [false, true])
      for (const wide of [420, 700, 1200])
        for (const item of [false, true]) {
          let why = "";
          const v = make(m, { crew, wide, item });
          try {
            draw(v);
            v.d = {};
            draw(v);
          } catch (e) {
            why = e.stack;
          }
          is(`${m} draws: ${crew ? "with crew" : "alone"}, ${wide} wide${item ? ", one open" : ""}`, why, "");
        }

  // The lists
  let v = make("github-prs");
  is("PRs in three groups", (draw(v), v.list.map((r) => [r.group, r.num])), [
    ["Waits for your review", "#1"],
    ["Yours", "#3"],
    ["Waits for your review, open for more than 30 days", "#2"],
  ]);
  v.tab = "mine";
  draw(v);
  is(
    "the filter",
    v.list.map((r) => r.num),
    ["#3"],
  );
  v.tab = "all";
  v.search.input.set_value("ROBIN");
  draw(v);
  is("the search finds who", v.list.length, 3);
  v.search.input.set_value("none");
  is("no match says so", text(draw(v)).includes("No match for “none”"), true);
  v = make("jira");
  is("tickets by status", (draw(v), v.list.map((r) => [r.group, r.num])), [
    ["To do", "ACME-1"],
    ["In Progress", "ACME-2"],
  ]);
  v.d.rows = [];
  is("none", text(draw(v)).includes("No tickets assigned to you"), true);

  // Alone: nothing of crew is there. With crew: the orchestrator is.
  for (const m of MODS) {
    v = make(m, { item: true });
    let seen = text(draw(v));
    is(
      `${m} alone: no orchestrator, no worker, a comment first`,
      [/rchestrator|worker/.test(seen), Boolean(find(v, `send-comment-${ONE[m][0]}`))],
      [false, true],
    );
    v = make(m, { item: true, crew: true });
    seen = text(draw(v));
    is(
      `${m} with crew: both`,
      [/Orchestrator/.test(seen), /Hand it to a worker/.test(seen), Boolean(find(v, "msg-send"))],
      [true, true, true],
    );
  }
  v = make("jira");
  is("Jira alone has its own settings", Boolean(find(v, "settings-open")), true);
  click(v, "settings-open");
  is("in a window", opened[0]?.props, { role: "settings" });
  v = make("jira", { crew: true });
  is("with crew they are in crew's Settings", find(v, "settings-open"), undefined);
  v = make("jira", { props: { role: "settings" } });
  let why = "";
  try {
    draw(v);
  } catch (e) {
    why = e.stack;
  }
  is("the settings window draws", why, "");

  // Every write: a double-click only asks, a later second click does it
  const SURE = [
    ["github-prs", `ok-${url(1)}`, null, `-- ${url(1)} approve`],
    ["github-prs", `rare-${url(1)}-menu-m-squash`, `rare-${url(1)}`, "merge"],
    ["github-prs", `close-pr-${url(1)}`, null, "close"],
    ["jira", "move-ACME-1-menu-st-0", "move-ACME-1", "--value=Done -- ACME-1 status"],
    ["jira", "give-ACME-1-menu-none", "give-ACME-1", "--value=none -- ACME-1 assign"],
  ];
  for (const [m, button, menu, want] of SURE) {
    for (const [how, gap, yes] of [
      ["a double-click only asks", 120, false],
      ["a second click after 0.7 s does it", 700, true],
    ]) {
      v = make(m, { item: true });
      clock += 60000;
      if (menu) {
        click(v, menu);
        clock += 60000;
      }
      click(v, button);
      clock += gap;
      click(v, button);
      await jobs(v);
      is(
        `${button}: ${how}`,
        acts().some((c) => c.includes(want)),
        yes,
      );
    }
  }
  v = make("github-prs", { item: true });
  clock += 60000;
  click(v, `ok-${url(1)}`);
  clock += 700;
  click(v, `ok-${url(1)}`);
  await jobs(v);
  is(
    "an approval carries the commit on screen and the account",
    acts()[0].includes(`--head ${OPEN_PR.head} --account me`),
    true,
  );
  is(
    "and the list is read again",
    calls.some((c) => c.includes("--fresh")),
    true,
  );
  const post = async (v, id, words) => {
    v.box.set_value(words);
    clock += 60000;
    click(v, id);
    const asked = text(draw(v));
    clock += 700;
    click(v, id);
    await jobs(v);
    return asked;
  };
  v = make("github-prs", { item: true });
  is(
    "a comment is posted as typed",
    [(await post(v, `send-comment-${url(1)}`, "Looks good")).includes("Click again to post it"), acts()[0]],
    [true, `act --text=Looks good --value= --head ${OPEN_PR.head} --account me -- ${url(1)} comment`],
  );
  is("and the box is empty again", v.box.value(), "");
  v = make("github-prs", { item: true });
  v.box.set_value("ok\n/apply prod");
  is(
    "a comment that starts an apply warns",
    text(draw(v)).includes("makes the pipeline apply the change for real"),
    true,
  );
  v = make("jira", { item: true });
  v.full["ACME-1"].desk = true;
  is(
    "a service desk ticket warns that the customer reads it",
    text(draw(v)).includes("comments here are public"),
    true,
  );
  v = make("jira", { item: true });
  answers.push({ code: 1, stdout: "", stderr: "no such user" });
  await post(v, "send-comment-ACME-1", "Hi");
  is("a refusal says why, and keeps the text", [notes[0]?.body, v.box.value()], ["no such user", "Hi"]);
  v = make("github-prs", { item: true });
  v.full[url(1)] = { md: "Why", head: "b", state: "MERGED", facts: [], talk: [] };
  is("a merged one cannot be approved", [text(draw(v)).includes("Merged"), find(v, `ok-${url(1)}`)], [true, undefined]);
  v = make("github-prs", { item: true });
  v.full[url(1)].own = true;
  is("your own cannot be approved", find(v, `ok-${url(1)}`), undefined);

  // The changed files and a comment on a line
  v = make("github-prs", { item: true });
  v.view_[url(1)] = "files";
  draw(v);
  answers.push({
    code: 0,
    stdout: JSON.stringify({
      files: [
        {
          path: "a.txt",
          add: 1,
          del: 0,
          more: 0,
          rows: [
            ["@", null, "@@"],
            ["+", 4, "new"],
          ],
        },
      ],
    }),
    stderr: "",
  });
  await jobs(v);
  click(v, "d-0-1");
  is("a click on a line writes there", [v.mode({ id: url(1) }), v.compose.line], ["line", "a.txt:RIGHT:4"]);
  await post(v, `send-line-${url(1)}`, "Why?");
  is("as a comment on that line", acts()[0].includes("--value=a.txt:RIGHT:4"), true);

  // A new ticket, also from crew's button
  v = make("jira", { crew: true });
  store["crew.page"] = { page: "Jira", at: clock, more: { add: true } };
  draw(v);
  await jobs(v);
  is("crew's New ticket opens it", Boolean(find(v, "mk-go")), true);
  v.making.project = "ACME";
  await post(v, "mk-go", "Title\nMore");
  is("and it is created", acts()[0], "act --text=Title\nMore --value=Task -- ACME create");
  for (const m of MODS) {
    v = make(m, { crew: true });
    store["crew.page"] = { page: ONE[m][2], at: clock, more: { show: ONE[m][0] } };
    draw(v);
    is(`${m}: crew's Search opens one`, v.current()?.id, ONE[m][0]);
  }

  // Menus and Escape
  v = make("jira", { item: true });
  click(v, "move-ACME-1");
  is("a menu opens", Boolean(find(v, "move-ACME-1-menu-st-0")), true);
  is(
    "Escape: the menu, the ticket, the page",
    [v.esc(cx), Boolean(find(v, "move-ACME-1-menu-st-0")), v.esc(cx), Boolean(find(v, "move-ACME-1")), v.esc(cx)],
    [true, false, true, false, false],
  );
  v = make("jira", { item: true });
  click(v, "move-ACME-1");
  clock += 500;
  click(v, "give-ACME-1");
  is(
    "one menu at a time",
    [Boolean(find(v, "move-ACME-1-menu-st-0")), Boolean(find(v, "give-ACME-1-menu-me"))],
    [false, true],
  );
  v = make("jira", { crew: true });
  v.out();
  is("leaving: back to crew", ran, [["orchestra.back"]]);
  v = make("jira", { props: { overlay: "o1" } });
  v.out();
  is("leaving: its window closes", ran.length, 1);
  v = make("jira");
  v.out();
  is("in a tab of its own it stays", ran, []);
  globalThis.tree = IN("jira");
  globalThis.props = { overlay: "o1" };
  ran.length = 0;
  new C.jira().init({}, idle);
  is(
    "opened as a window while crew is there: crew's page instead",
    ran.map((r) => r[0]).includes("orchestra.jira"),
    true,
  );

  // Reading
  const label = (v) => find(v, "refresh").attrs.accessibility_label,
    line = (v) => find(v, "read-line")?.texts.join("") ?? "";
  v = make("jira");
  is("how old it is", line(v), `Updated ${new Date(DATA.jira.at * 1000).toTimeString().slice(0, 5)}`);
  v.d = { ...v.d, error: "no login", at: now() - 3600 };
  is(
    "a failure stays, with its reason",
    [label(v), line(v).includes("Could not load Jira: no login")],
    ["Could not refresh. Try again", true],
  );
  v = make("jira");
  v.d.at = now() - 600;
  files["data.json"] = { ...DATA.jira, at: now() };
  {
    const wait = cx.sleep;
    cx.sleep = async () => {};
    click(v, "refresh");
    await turn();
    cx.sleep = wait;
  }
  is("Refresh runs its own program", calls[0].slice(0, 4), [
    "/usr/bin/python3",
    "-I",
    "/app/mods/orchestra-jira/jira.py",
    "read",
  ]);
  is("and ends", label(v), "Up to date. Refresh again");
  v = make("jira");
  await v.load_(cx);
  await v.byItself(cx);
  v.d = {};
  await v.load_(cx);
  why = "";
  try {
    draw(v);
  } catch (e) {
    why = e.stack;
  }
  is("nothing read yet, and no file", why, "");
  for (const [crew, at, want] of [
    [false, 600, 1],
    [false, 60, 0],
    [true, 600, 0],
    [true, null, 1],
  ]) {
    v = make("jira", { crew });
    files["data.json"] = v.d = { ...v.d, at: at === null ? undefined : now() - at };
    answers.push({ code: crew ? 0 : 1, stdout: "", stderr: "" });
    await v.byItself(cx);
    is(
      `by itself, ${crew ? "with crew" : "alone"}, ${at === null ? "never read" : `${at} s old`}: ${want ? "reads" : "does not"}`,
      calls.filter((c) => c.at(-1) === "read").length,
      want,
    );
  }
  v = make("jira", { item: true });
  v.full["ACME-1"].md = "Old text";
  draw(v);
  answers.push({ code: 1, stdout: "", stderr: "gone" });
  await v.reload_(v.current());
  is(
    "when one cannot be read again, its old text stays",
    [v.full["ACME-1"].md, text(draw(v)).includes("Could not refresh this. gone")],
    ["Old text", true],
  );

  // Text and links from outside: no picture loads by itself, and only a web page opens
  const words = await import(pathToFileURL(join(dir, "jira", "common.js")));
  is(
    "pictures become links",
    words.noPictures("See ![a chart](https://x.test/p.png), ![](https://x.test/q) and ![b][1]. Wow!"),
    "See [a chart](https://x.test/p.png), [picture](https://x.test/q) and [b][1]. Wow!",
  );
  is(
    "only web pages open",
    ["https://a.test", "http://a.test", "file:///etc/x", "/Applications/X.app", "javascript:1", "", undefined].map(
      words.isWeb,
    ),
    [true, true, false, false, false, false, false],
  );
} catch (e) {
  bad++;
  console.log("FAIL", e.stack);
} finally {
  rmSync(dir, { recursive: true, force: true });
}
console.log(bad ? `${bad} wrong` : "all right");
process.exit(bad ? 1 : 0);
