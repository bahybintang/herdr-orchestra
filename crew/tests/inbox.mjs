// Works through the real Inbox page and the card at the chat with keys and clicks: what is sent, to which question, and
// what comes next.
// Only Herdr and its drawing library are stand-ins. Run: node crew/tests/inbox.mjs [mod folder]
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const mod = process.argv[2] ?? fileURLToPath(new URL("../../mods/orchestra", import.meta.url)),
  dir = mkdtempSync(join(tmpdir(), "follow-"));
cpSync(mod, join(dir, "crew"), { recursive: true });
const put = (name, text) => {
  const d = join(dir, "node_modules", name);
  mkdirSync(d, { recursive: true });
  writeFileSync(join(d, "package.json"), '{"type":"module","main":"i.js"}');
  writeFileSync(join(d, "i.js"), text);
};
writeFileSync(join(dir, "package.json"), '{"type":"module"}');
put(
  "gpui-kit",
  `export class View {}
export const el = () => { const o = { texts: [], kids: [], id: null, click: null, key: null }, add = (c) => { if (c === null || c === undefined) return; if (typeof c === "object") o.kids.push(c.node ?? c); else o.texts.push(String(c)); };
  const p = new Proxy({}, { get: (_t, k) => k === "node" ? o : k === "when" ? (c, f) => { if (c) f(p); return p; } : k === "child" || k === "content" ? (c) => { add(c); return p; } : k === "children" ? (l) => { [...l].forEach(add); return p; } : k === "id" ? (v) => { o.id = v; return p; } : k === "on_click" ? (f) => { o.click = f; return p; } : k === "on_key_down" ? (f) => { o.key = f; return p; } : () => p }); return p; };
export const div = el, image = el, svg = el;`,
);
put(
  "gpui-base",
  `import { el } from "gpui-kit";
export const h_flex = el, v_flex = el, Input = { new: el }, Popup = { new: (_i, trigger) => el().child(trigger) }, Textarea = Input, ScrollHandle = { new: () => ({ rows: [], scroll_to_item(n) { this.rows.push(n); } }) }, TextView = { markdown: (_i, text) => el().child(text) };
export const InputState = { new: (o) => { let v = o?.value ?? ""; const on = {}, say = (n, cx) => (on[n] ?? []).forEach((f) => f({}, cx)); return { value: () => v, set_value(x) { v = x; }, type(x, cx) { v = x; say("change", cx); }, submit(cx) { say("submit", cx); }, on(n, f) { (on[n] ??= []).push(f); }, focus() { say("focus"); }, blur() { say("blur"); } }; } }, TextareaState = InputState;`,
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
  "spaces",
  "props",
  "closeOverlay",
  "openOverlay",
  "run",
  "shared",
  "setShared",
  "layout",
  "focused",
  "panes",
  "",
])
  used.delete(n);
put(
  "herdr",
  `export const calls = [], notes = [], closed = [], opened = [], ran = [], openOverlay = (o) => { opened.push(o); return "o"; }, run = (...a) => { ran.push(a); }, answers = [], exec = async (c, a) => { calls.push(a.join(" ")); return answers.shift() ?? { code: 0, stdout: "", stderr: "" }; }, home = () => "/home", notify = (n) => { notes.push(n); return "n" + notes.length; }, readTextFile = async () => "{}", spaces = () => [];
const none = () => ({}), store = {}, shared = (k) => store[k], setShared = (k, v) => { store[k] = v; }, layout = () => globalThis.tree, focused = () => ({ terminal: "t1" }), panes = () => [], props = () => ({ role: globalThis.role }), closeOverlay = (id) => { closed.push(id); };
export { store, props, closeOverlay, shared, setShared, layout, focused, panes, ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
);

globalThis.fetch = async () => {
  throw new Error("refused");
};
let bad = 0,
  clock = Date.parse("2026-12-31T10:00:00");
const RealDate = Date;
Date.now = () => clock;
globalThis.Date = class extends RealDate {
  constructor(...a) {
    a.length ? super(...a) : super(clock);
  }
  static now() {
    return clock;
  }
};
const is = (name, got, want) => {
  const good = JSON.stringify(got) === JSON.stringify(want);
  if (!good) bad++;
  console.log(
    `${good ? "ok  " : "FAIL"} ${name}${good ? "" : `: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`}`,
  );
};
const t = new Proxy({}, { get: () => "#000" }),
  jobs = [],
  cx = {
    notify() {},
    spawn(f) {
      jobs.push(f(cx));
    },
    stop_propagation() {},
    sleep: () => new Promise(() => {}),
    timer: { every() {}, after() {} },
    focus_handle: () => ({ focus() {} }),
  };
const all = (n) => [n, ...n.kids.flatMap(all)],
  text = (n) =>
    all(n)
      .flatMap((x) => x.texts)
      .join(" | ");
try {
  const { default: Crew } = await import(pathToFileURL(join(dir, "crew", "main.js"))),
    { DRAFTS } = await import(pathToFileURL(join(dir, "crew", "inbox.js"))),
    { nextUp } = await import(pathToFileURL(join(dir, "crew", "side.js"))),
    { calls, notes, answers, closed, opened, ran, store } = await import(
      pathToFileURL(join(dir, "node_modules", "herdr", "i.js"))
    );
  store["crew.pages"] = ["slack", "jira"].flatMap(
    (m) =>
      JSON.parse(
        readFileSync(
          fileURLToPath(new URL(`../../modules/${m}/mods/orchestra-${m}/mod.json`, import.meta.url)),
          "utf8",
        ),
      ).crew.pages,
  ); // the real ones: what crew shows of Slack and Jira comes from there
  const now = () => clock / 1000,
    f = (id, kind, more = {}) => ({
      id,
      kind,
      title: `Question ${id}?`,
      ask: `Question ${id}?`,
      options: ["First", "Second"],
      links: [],
      ts: now() - 60,
      context: "",
      customer: "Acme",
      about: "Job",
      task: "c1",
      terminal: "t1",
      ...more,
    });
  const make = (...follow) => {
    globalThis.role = "page";
    DRAFTS.clear();
    const v = new Crew(),
      idle = { ...cx, spawn() {} };
    v.init({}, idle);
    v.page = "Inbox";
    v.data = { tasks: [], inbox: [], follow, settled: [] };
    v.reload = () => {};
    calls.length = notes.length = answers.length = 0;
    clock += 60000;
    return v;
  };
  const draw = (v) => v.sheet(t).node,
    on = (v) => {
      draw(v);
      return v.current()?.id ?? null;
    },
    key = (v, ...ks) => {
      for (const k of ks) {
        clock += 700;
        all(draw(v))
          .find((n) => n.key)
          .key(typeof k === "string" ? { key: k, modifiers: {} } : { modifiers: {}, ...k }, cx);
      }
    };
  const click = (v, id) => {
      const n = all(draw(v)).find((x) => x.id === id);
      if (!n?.click) throw new Error(`no button ${id}`);
      n.click({}, cx);
    },
    settle = async () => {
      while (jobs.length) await jobs.shift();
    },
    type = (v, id) => {
      clock += 400;
      click(v, "tab");
      click(v, `tab-menu-${id}`);
    };

  let v = make(f("i1", "question"), f("i2", "decision"), f("i3", "close", { options: ["Close it."] }));
  key(v, "2");
  is("a number only chooses", calls.length, 0);
  key(v, "enter");
  is("Enter sends the chosen answer", calls, ["pick -- i1 Second"]);
  is("the next one is ready at once", on(v), "i2");
  key(v, "enter");
  is("the first Enter only marks the suggested one", calls.length, 1);
  key(v, "enter");
  is("two answers after each other go to their own question", calls[1], "pick -- i2 First");
  is("then the last one", on(v), "i3");
  key(v, "1", "enter");
  is("close it", calls[2], "pick -- i3 Close it.");
  is("then nothing is left", [on(v), text(draw(v)).includes("Nothing needs you")], [null, true]);
  await settle();

  v = make(f("i1", "question"), f("i2", "decision"));
  answers.push({ code: 1, stdout: "", stderr: "not confirmed" });
  key(v, "1", "enter");
  is("it moves on", on(v), "i2");
  await settle();
  is("an answer that failed comes back, with the reason", [on(v), notes.at(-1).body], ["i1", "not confirmed"]);
  v = make(f("i1", "question"));
  key(v, "1");
  clock += 100;
  all(draw(v))
    .find((n) => n.key)
    .key({ key: "enter", modifiers: {} }, cx);
  is("a too fast second press sends nothing", calls.length, 0);
  key(v, { key: "enter", is_held: true });
  is("a held key sends nothing", calls.length, 0);
  key(v, { key: "1", modifiers: { platform: true } });
  key(v, "escape");
  is("Escape takes the choice back", v.armed, null);

  v = make(f("i1", "question"), f("i2", "decision"));
  on(v);
  key(v, "w");
  is("W writes", v.typing, true);
  v.own.input.type("Do both 1", cx);
  key(v, "1", "enter", "n");
  is("letters in the field are not keys", [calls.length, v.armed], [0, null]);
  v.own.input.submit(cx);
  v.typing = false;
  is("own words are sent", calls, ["pick -- i1 Do both 1"]);
  all(draw(v))
    .find((n) => n.key)
    .key({ key: "enter", modifiers: {} }, cx);
  is("the same Enter does not touch the next question", [on(v), v.armed], ["i2", null]);
  v = make(f("i1", "question"));
  on(v);
  answers.push({ code: 1, stdout: "", stderr: "no" });
  v.own.input.type("mine", cx);
  v.own.input.submit(cx);
  is("the field empties", v.own.input.value(), "");
  await settle();
  is("their words come back when it failed", [on(v), v.own.input.value()], ["i1", "mine"]);
  v = make(f("i1", "question"), f("i2", "decision"));
  on(v);
  v.own.input.type("half", cx);
  click(v, "f-next");
  on(v);
  const second = v.own.input.value();
  click(v, "f-next");
  on(v);
  is("typed text stays with its own question", [second, v.own.input.value()], ["", "half"]);
  {
    const again = new Crew();
    globalThis.role = "page";
    again.init({}, { ...cx, spawn() {} });
    again.page = "Inbox";
    again.data = v.data;
    is("closing the Inbox loses no text and no place", [on(again), again.own.input.value()], ["i1", "half"]);
  }
  v = make(f("i1", "question"), f("i2", "decision"));
  on(v);
  v.own.input.focus();
  v.own.input.type("for one", cx);
  v.data = { ...v.data, follow: [f("i2", "decision")] };
  is("the question goes while they write", on(v), "i2");
  v.own.input.submit(cx);
  is("their text does not go to another question", [calls.length, v.own.input.value()], [0, "for one"]);
  v.own.input.submit(cx);
  is("a second Enter sends it there", calls, ["pick -- i2 for one"]);

  v = make(f("i1", "question"), f("i2", "decision"));
  key(v, "l", "2");
  is("later: tomorrow at nine", calls, ["later -- i1 2027-01-01 09:00"]);
  is("and the next one", on(v), "i2");
  key(v, "n");
  is("N asks first", calls.length, 1);
  key(v, "n");
  is("not needed", calls[1], "dismiss -- i2");
  v = make(f("i1", "decision"));
  key(v, "l");
  v.back.input.type("3h", cx);
  v.back.input.submit(cx);
  is("later: a time of their own", calls, ["later -- i1 3h"]);
  v = make(f("i1", "question"), f("i2", "question"), f("i3", "question", { until: now() + 9e5 }));
  key(v, "down");
  is("down", on(v), "i2");
  key(v, "down");
  is("around, without what is put off", on(v), "i1");
  key(v, "up");
  is("up", on(v), "i2");

  const p = f("i1", "prompt", {
    options: [],
    prompt: { what: "x", command: "rm -rf /tmp/a\necho done", exact: true, why: "Dangerous rm", by: now() + 100 },
  });
  v = make(p);
  const shown = text(draw(v)),
    ids = all(draw(v))
      .map((n) => n.id)
      .filter(Boolean);
  is(
    "a prompt shows its command and why",
    [shown.includes("rm -rf /tmp/a"), shown.includes("Dangerous rm"), shown.includes("The exact command")],
    [true, true, true],
  );
  is(
    "a prompt has no answer button",
    ids.filter((x) => /^(o-|own-|no-)/.test(x)),
    [],
  );
  is("it has a button to its tab", ids.includes("f-open"), true);
  key(v, "1", "enter", "enter", "w", "n", "n");
  v.own.input.type("yes", cx);
  v.own.input.submit(cx);
  is("no key answers a prompt", calls.length, 0);
  v = make();
  v.data.settled = [f("i9", "question", { how: "You answered: First", ended: now() })];
  is("an empty list says so", [on(v), text(draw(v)).includes("Nothing needs you")], [null, true]);
  v.rest = true;
  v.at.Inbox = "i9";
  key(v, "enter", "enter", "n", "n");
  is(
    "a settled one shows how, and takes no answer",
    [text(draw(v)).includes("How it was settled"), calls.length],
    [true, 0],
  );
  v = make(f("i1", "question"));
  for (const [gap, want] of [
    [120, 0],
    [700, 1],
  ]) {
    v.armed = null;
    clock += 9000;
    click(v, "o-i1-0");
    clock += gap;
    click(v, "o-i1-0");
    is(`click, then click after ${gap} ms`, calls.length, want);
  }
  const s = (id, show, more = {}) => ({
    id,
    show,
    source: "slack",
    title: `Text ${id}`,
    name: "Sam",
    place: "#team",
    ask: "",
    md: "",
    options: [],
    links: [],
    ts: now() - 60,
    state: "open",
    ...more,
  });
  v = make(f("i1", "question"));
  v.data.inbox = [
    s("i2", "needs", {
      md: "Hi all, could you **approve these**? Thanks",
      todo: "could you approve these?",
      why: "Asks for a review",
    }),
    s("i3", "aside", { why: "Only thanks" }),
    s("i4", "new"),
  ];
  v.data.loose = [
    {
      id: "l1",
      task: "c1",
      customer: "Acme",
      title: "Job",
      text: "Old name is still there",
      links: [],
      ts: now(),
      back: now() + 9e5,
      who: "Sam",
    },
  ];
  v.data.closed = [
    { id: "c7", customer: "Acme", title: "Old job", outcome: "Good.", ended: now(), closed_by: "main", links: [] },
  ];
  let seen = text(draw(v));
  is(
    "the Inbox shows what needs the user, and counts the rest",
    [seen.includes("“could you approve these?”"), seen.includes("Only thanks"), seen.includes("Not for you now | 2")],
    [true, false, true],
  );
  is("the count", nextUp(v.data).n, 2);
  key(v, "down");
  is("down goes on to Slack items", on(v), "i2");
  key(v, "down");
  is("and around, past what is not sorted", on(v), "i1");
  click(v, "rest");
  seen = text(draw(v));
  is(
    "the rest opens",
    [seen.includes("Only thanks"), seen.includes("Open point"), seen.includes("Closed by the orchestrator")],
    [true, true, true],
  );
  v.at.Inbox = "i3";
  click(v, "back");
  v.at.Inbox = "c7";
  click(v, "reopen");
  v.at.Inbox = "l1";
  click(v, "ld-l1");
  click(v, "l-when");
  click(v, "t-2");
  await settle();
  is("one click each: needs me, reopen, done; a day in two", calls, [
    "inbox i3 --back",
    "resume c7",
    "points done l1 You said it is done",
    "points set l1 --on 2027-01-04 09:00",
  ]);
  v = make();
  v.data.inbox = [s("i2", "needs")];
  on(v);
  click(v, "f-later");
  click(v, "t-0");
  await settle();
  is("a Slack item can wait too", calls, [
    "later -- i2 2026-12-31 " +
      `${String(new Date(clock + 72e5).getHours()).padStart(2, "0")}:${String(new Date(clock).getMinutes()).padStart(2, "0")}`,
  ]);
  // Where it comes from: groups in a fixed order, sessions first, each with its own count, and the words a person
  // wrote.
  const heads = (v) =>
    all(draw(v))
      .filter(
        (n) => n.texts.some((x) => /^(Follow-ups|Slack|Jira|Your own notes|On-call)/.test(x)) && n.texts.length === 1,
      )
      .map((n) => n.texts[0])
      .filter((x) => x.length > 5 || x === "Slack" || x === "Jira");
  v = make(f("i1", "question"), f("i2", "point", { task: null, about: null }));
  v.data.inbox = [
    s("n1", "needs", { source: "note", title: "Buy a cable" }),
    s("j1", "needs", { source: "jira", key: "ACME-1", title: "Fix it", todo: "Do something" }),
    s("s1", "needs", { md: "Hello, is the cake ordered yet?", todo: "Join the call now" }),
    s("s2", "aside", { why: "Only thanks" }),
  ];
  v.data.closed = [{ id: "c7", customer: "Acme", title: "Old", outcome: "", ended: now(), links: [] }];
  draw(v);
  is(
    "groups by source, sessions first",
    [...new Set(v.list.map((x) => x.group))],
    ["Follow-ups from your sessions", "Slack", "Jira", "Your own notes"],
  );
  is(
    "every row knows its source",
    v.list.map((x) => x.src),
    ["session", "session", "slack", "jira", "note"],
  );
  seen = text(draw(v));
  is(
    "a rewritten text is never shown, their own words are",
    [seen.includes("Join the call now"), seen.includes("“Hello, is the cake ordered yet?”")],
    [false, true],
  );
  v.at.Inbox = "s1";
  seen = text(draw(v));
  is("the opened item says where it is from", seen.includes("#team, from Sam"), true);
  v.at.Inbox = "i1";
  is("and a follow-up too", text(draw(v)).includes("Follow-up | c1 | Job"), true);
  v.rest = true;
  draw(v);
  is("the same groups below", [...new Set(v.list.map((x) => x.group))].slice(4), [
    "rest: Slack",
    "rest: Finished, last 3 days",
  ]);
  is("the counts by source", nextUp(v.data).by, { session: 2, slack: 1, jira: 1, note: 1, other: 0 });

  // The side panel.
  const side = (...follow) => {
      DRAFTS.clear();
      globalThis.role = "board";
      globalThis.tree = {
        id: "r",
        children: [{ id: "crew-body", active: "crew-chat" }, { id: "crew-board" }, { id: "crew-task" }],
      };
      const v = new Crew();
      v.init({}, { ...cx, spawn() {} });
      v.data = { tasks: [], inbox: [], follow, max: 10 };
      v.reload = () => {};
      calls.length = notes.length = opened.length = ran.length = 0;
      return v;
    },
    face = (c) => c.render(cx).node,
    press = (c, id) => {
      const n = all(face(c)).find((n) => n.id === id);
      if (!n?.click) throw new Error(`no button ${id}`);
      n.click({}, cx);
    };
  v = side(f("i1", "question"), f("i2", "close", { options: ["Close it."] }));
  is(
    "the side shows the first question",
    [text(face(v)).includes("Question i1?"), text(face(v)).includes("Question i2?"), text(face(v)).includes("1 of 2")],
    [true, false, true],
  );
  press(v, "o-i1-1");
  clock += 700;
  press(v, "o-i1-1");
  is("its answer is sent", calls, ["pick -- i1 Second"]);
  is("the next one is ready", text(face(v)).includes("Question i2?"), true);
  v.own.input.type("Not yet", cx);
  v.own.input.submit(cx);
  is("own words from the side", calls[1], "pick -- i2 Not yet");
  await settle();
  is(
    "nothing left, nothing shown",
    all(face(v)).some((n) => n.id === "needs-you"),
    false,
  );
  v = side(f("i1", "question"));
  v.data.inbox = [s("i2", "needs", { md: "Please approve four PRs" })];
  press(v, "k-next");
  is(
    "Slack items are at the side too",
    [
      text(face(v)).includes("“Please approve four PRs”"),
      text(face(v)).includes("#team, from Sam"),
      text(face(v)).includes("2 of 2"),
    ],
    [true, true, true],
  );
  press(v, "no-i2");
  clock += 700;
  press(v, "no-i2");
  v.own.input.type("x", cx);
  await settle();
  is("not needed takes it out", calls, ["dismiss -- i2"]);
  v = side(f("i1", "point", { ask: "- First point\n- Second point" }));
  is("points are named", text(face(v)).includes("Second point"), true);
  is(
    "later: the same three every day",
    v.times().map((x) => x[0]),
    ["In 2 hours", "Tomorrow 09:00", "Next Monday 09:00"],
  );
  press(v, "k-later");
  press(v, "t-1");
  is("tomorrow", calls, ["later -- i1 2027-01-01 09:00"]);
  await settle();
  v = side(f("i1", "decision"));
  press(v, "k-later");
  press(v, "t-0");
  const shown1 = () => all(face(v)).some((n) => n.id === "needs-you"),
    before = shown1();
  await settle();
  v.data = { ...v.data, follow: [f("i1", "decision", { until: now() + 7200 })] };
  const during = shown1();
  clock += 7300e3;
  is("put off: away at once, and back when its time has come", [before, during, shown1()], [false, false, true]);
  clock -= 7300e3;
  v = side(f("i1", "decision"));
  press(v, "k-later");
  face(v);
  v.back.input.type("2027-01-12", cx);
  v.back.input.submit(cx);
  is("a day of their own", calls, ["later -- i1 2027-01-12"]);
  await settle();
  v = side(f("i1", "prompt", { options: [], prompt: { command: "rm x", exact: true } }));
  face(v);
  v.own.input.type("yes", cx);
  v.own.input.submit(cx);
  is(
    "the side answers no prompt",
    [calls.length, all(face(v)).some((n) => /^(o-|own-|no-)/.test(n.id ?? ""))],
    [0, false],
  );
  is(
    "but it can wait",
    all(face(v)).some((n) => n.id === "k-later"),
    true,
  );
  v = side(f("i1", "question"), f("i2", "decision"));
  v.data.inbox = [s("i3", "needs")];
  const at = () => {
      face(v);
      return v.current().id;
    },
    seen3 = [];
  for (const b of ["k-next", "k-next", "k-next", "k-prev", "k-prev", "k-prev"]) {
    press(v, b);
    seen3.push(at());
  }
  is("its arrows go through all items and around", seen3, ["i2", "i3", "i1", "i3", "i2", "i1"]);
  is("and say nothing", notes.length, 0);
  v.data.tasks = [
    {
      id: "c1",
      group: "needs",
      terminal: "t1",
      title: "Job",
      customer: "Acme",
      now: "Question i1?",
      since: now(),
      links: [],
      ask: "",
    },
  ];
  is(
    "the board does not repeat it",
    all(face(v)).some((n) => n.id === "k-c1"),
    false,
  );
  globalThis.tree.children[0].active = "crew-worker";
  seen = text(face(v));
  is(
    "a task's page keeps its place, with its own question",
    [all(face(v)).some((n) => n.id === "task-c1"), seen.includes("Question i1?"), seen.includes("1 of"), v.page],
    [true, true, false, "Task"],
  );
  {
    const bar = new Crew();
    globalThis.role = "bar";
    bar.init({}, { ...cx, spawn() {} });
    bar.data = v.data;
    bar.toSide(true);
    clock += 10;
    is("the key goes from there to the questions", [(face(v), v.page), v.current().id, ran.length], ["Side", "i1", 0]);
    bar.toSide(true);
    clock += 10;
    face(v);
    is("pressed again: the next one", v.current().id, "i2");
    globalThis.tree.children[1].hidden = globalThis.tree.children[2].hidden = true;
    bar.toSide(true);
    clock += 10;
    face(v);
    is(
      "a hidden side opens, on the same question",
      [ran.some((x) => x[0] === "layout.show" && x[1].id === "crew-board"), v.current().id],
      [true, "i2"],
    );
  }
  {
    const v = make(f("i1", "question"), f("i2", "decision", { terminal: null }));
    v.data.inbox = [s("i3", "needs"), s("i4", "needs", { source: "jira", key: "ACME-1" })];
    const first = [];
    for (const id of ["i1", "i2", "i3", "i4"]) {
      v.at.Inbox = id;
      const b = all(draw(v))
        .filter((n) => n.click && /^(f-(tab|prev|next|later)|open-url|no-.*)$/.test(n.id ?? ""))
        .map((n) => n.id);
      first.push(b.slice(0, 2));
    }
    is("the arrows come first on every kind of item, above its title", first, Array(4).fill(["f-prev", "f-next"]));
  }
  v = make(f("i1", "question"), f("i2", "decision"));
  on(v);
  click(v, "f-next");
  is("the page's arrow", on(v), "i2");
  click(v, "f-next");
  click(v, "f-prev");
  is("the page's arrows, around", on(v), "i2");
  // Every source has the same page: choices, own words, the same keys and the same words on the buttons.
  for (const [src, more] of [
    ["slack", {}],
    ["jira", { place: "", key: "ACME-1", title: "ACME-1 Fix it", ask: "ACME-1 Fix it" }],
    ["note", { place: "", title: "Buy a cable", ask: "Buy a cable", options: ["Order it."] }],
  ]) {
    v = make();
    v.data.inbox = [
      s("i2", "needs", { source: src, md: "", ...more, links: ["https://x.example/1"] }),
      s("i3", "needs"),
    ];
    v.at.Inbox = "i2";
    const ids = all(draw(v))
      .map((n) => n.id)
      .filter((x) => /^(o-i2|own-send|f-later|no-|f-ctx|open-url)/.test(x ?? ""));
    is(
      `${src}: the same buttons`,
      ids.filter((x) => !x.startsWith("o-")),
      ["open-url", "f-later", "no-i2", "f-ctx", "own-send"],
    );
    if (src !== "slack")
      is(
        `${src}: its text is shown once`,
        text(draw(v)).split(src === "jira" ? "Fix it" : "Buy a cable").length - 1,
        2,
      ); // the row and the page
    key(v, "1", "enter");
    is(
      `${src}: 1 and Enter answer it, and the next one is up`,
      [calls[0].startsWith("pick -- i2 "), on(v)],
      [true, "i3"],
    );
    key(v, "l", "2");
    is(`${src}: and L`, calls[1], "later -- i3 2027-01-01 09:00");
    await settle();
  }
  v = make(
    f("i1", "question", {
      title: "Shall I order a bigger box?",
      ask: "It holds the plates, not the cups. Shall I order a bigger box?",
      links: ["https://a.example", "https://b.example"],
      context: "See https://a.example",
    }),
  );
  seen = text(draw(v));
  is(
    "a question stands once on its page, a link too",
    [seen.split("bigger box?").length - 1, seen.includes("not the cups"), seen.split("a.example").length - 1],
    [2, true, 1],
  );
  v = side(
    f("i1", "question", {
      title: "Shall I order a bigger box?",
      ask: "It holds the plates, not the cups. Shall I order a bigger box?",
    }),
  );
  is("the side shows what is needed to decide", text(face(v)).includes("It holds the plates, not the cups."), true);
  // The filter: the same field as PRs, Jira and History, over everything a row and its page say.
  const find = (v, q) => {
      draw(v);
      v.search.input.focus();
      v.search.input.type(q, cx);
      draw(v);
    },
    ids_ = (v) => {
      draw(v);
      return v.list.map((x) => x.id);
    },
    sizes = (v) =>
      all(draw(v))
        .filter(
          (n) =>
            n.kids.length === 3 &&
            n.kids[1].texts.length === 1 &&
            /^\d+$/.test(n.kids[1].texts[0]) &&
            !n.id &&
            !["Not for you now", "Finished, last 3 days"].includes(n.kids[0].texts[0]),
        )
        .map((n) => `${n.kids[0].texts[0]} ${n.kids[1].texts[0]}`);
  const full = () => {
    const v = make(
      f("i1", "question", {
        task: "c41",
        title: "Restart the *gateway*?",
        customer: "Globex",
        links: ["https://git.example/acme/infra/pull/128"],
      }),
      f("i2", "decision", { task: "c42", customer: "Initech", context: "The certificate ends soon" }),
      f("i7", "question", { task: "c43", title: "Later gateway?", until: now() + 9e5 }),
    );
    v.data.inbox = [
      s("s1", "needs", { md: "The gateway is slow, can you look?", name: "Robin", place: "#globex-ops" }),
      s("j1", "needs", { source: "jira", key: "ACME-12", title: "ACME-12 Rotate keys", place: undefined, who: "Kim" }),
      s("s2", "aside", { md: "Thanks for the gateway fix", why: "Only thanks" }),
      s("n1", "needs", { source: "note", title: "Buy a cable" }),
    ];
    v.data.loose = [
      {
        id: "l1",
        task: "c44",
        customer: "Globex",
        title: "Job",
        text: "Old name is still there",
        links: [],
        ts: now(),
        who: "Sam",
      },
    ];
    v.data.closed = [
      {
        id: "c45",
        customer: "Initech",
        title: "Gateway upgrade",
        outcome: "Good.",
        ended: now(),
        closed_by: "main",
        links: [],
      },
    ];
    return v;
  };
  v = full();
  for (const [q, want] of [
    ["GATEWAY", ["i1", "s1", "i7", "s2", "c45"]],
    ["robin", ["s1"]],
    ["#globex-ops", ["s1"]],
    ["globex", ["i1", "s1", "l1"]],
    ["c42", ["i2"]],
    ["c45", ["c45"]],
    ["acme-12", ["j1"]],
    ["#128", ["i1"]],
    ["certificate ends", ["i2"]],
    ["slack", ["s1", "s2"]],
    ["your own", ["n1"]],
    ["only thanks", ["s2"]],
    ["  cable ", ["n1"]],
    ["restart the gateway", ["i1"]],
    ["zzz", []],
  ]) {
    find(v, q);
    is(`the filter finds “${q}”`, ids_(v), want);
  }
  v = full();
  const tops = () => JSON.stringify(nextUp(v.data)),
    top0 = tops();
  is("five wait", text(draw(v)).includes("1 of 5"), true);
  find(v, "gateway");
  seen = text(draw(v));
  is("groups stay, empty ones go, their counts follow", sizes(v), [
    "Follow-ups from your sessions 1",
    "Slack 1",
    "Follow-ups 1",
    "Slack 1",
  ]);
  is("so does 1 of N, and the counts at the top do not", [seen.includes("1 of 2"), tops() === top0], [true, true]);
  is(
    "what was found below stands under its own row, with its count",
    [seen.includes("Not for you now | 2"), seen.includes("Later gateway?")],
    [true, true],
  );
  click(v, "rest");
  is("it can be hidden", ids_(v), ["i1", "s1"]);
  v.noFilter(cx);
  is("without the filter it is closed as before", [v.rest, ids_(v)], [false, ["i1", "i2", "s1", "j1", "n1"]]);
  v = full();
  find(v, "only thanks");
  is("only something set aside has it: that one is on screen", on(v), "s2");
  key(v, "escape");
  is("and it stays when the filter goes", [v.search.input.value(), on(v), v.rest], ["", "s2", true]);
  v = full();
  on(v);
  find(v, "zzz");
  seen = text(draw(v));
  is(
    "nothing found: it says so, with a way out",
    [
      on(v),
      seen.includes("No match for “zzz”"),
      seen.includes("Clear"),
      seen.includes("Nothing needs you"),
      seen.includes("Not for you now |"),
    ],
    [null, true, true, false, false],
  );
  key(v, "1", "enter", "enter", "n", "n", "w");
  v.toList();
  clock += 700;
  key(v, "1", "enter", "enter", "n", "n", "l");
  is("and no key does anything", calls.length, 0);
  click(v, "no-filter");
  is("cleared: back where they were", [on(v), v.list.length], ["i1", 5]);
  v = full();
  find(v, "g");
  key(v, "1", "2", "w", "l", "n", "n", "o", "j", "k", "/");
  is(
    "letters in the filter are no keys",
    [calls.length, v.armed, v.putOff, v.typing, on(v)],
    [0, null, null, false, "i1"],
  );
  find(v, "gateway");
  key(v, "down");
  is("the arrows walk through what was found", on(v), "s1");
  key(v, "down");
  is("and around, never to what is hidden", on(v), "i1");
  all(draw(v))
    .find((n) => n.key)
    .key({ key: "enter", modifiers: {} }, cx);
  is("Enter goes to the list and sends nothing", [v.finding, v.armed, calls.length], [false, null, 0]);
  all(draw(v))
    .find((n) => n.key)
    .key({ key: "enter", modifiers: {} }, cx);
  is("nor does the same Enter once more", v.armed, null);
  key(v, "2", "enter");
  is(
    "then the keys answer the one on screen, and the next one found is up",
    [calls, on(v)],
    [["pick -- i1 Second"], "s1"],
  );
  key(v, "n", "n");
  is(
    "after the last one nothing that was set aside comes up by itself",
    [calls[1], on(v), text(draw(v)).includes("Nothing with “gateway” needs you")],
    ["dismiss -- s1", null, true],
  );
  key(v, "enter", "enter");
  is("so Enter meets nothing", calls.length, 2);
  await settle();
  v = full();
  find(v, "gateway");
  v.toList();
  clock += 700;
  key(v, "1");
  key(v, "escape");
  is("Escape takes the choice back first", [v.armed, v.search.input.value()], [null, "gateway"]);
  key(v, "escape");
  is("then it clears the filter", v.search.input.value(), "");
  {
    let kept = false;
    all(draw(v))
      .find((n) => n.key)
      .key(
        { key: "escape", modifiers: {} },
        {
          ...cx,
          stop_propagation() {
            kept = true;
          },
        },
      );
    is("then it closes the Inbox, as before", kept, false);
  }
  key(v, "/");
  is("/ goes to the filter", v.finding, true);
  key(v, "escape");
  is("Escape in an empty filter goes back to the list", v.finding, false);
  v = full();
  on(v);
  v.own.input.focus();
  v.own.input.type("half", cx);
  v.own.input.blur();
  find(v, "certificate");
  is("a half-written answer does not go to the item that was found", [on(v), v.own.input.value()], ["i2", ""]);
  v.own.input.submit(cx);
  is("so nothing can be sent there", calls.length, 0);
  v.own.input.type("other", cx);
  v.own.input.submit(cx);
  is("their words for this one go to this one", calls, ["pick -- i2 other"]);
  v.noFilter(cx);
  v.at.Inbox = "i1";
  is("and the half one waits at its own item", [on(v), v.own.input.value()], ["i1", "half"]);
  await settle();
  v = full();
  find(v, "certificate");
  v.search.input.blur();
  on(v);
  v.own.input.focus();
  v.own.input.type("mine", cx);
  v.data = { ...v.data, follow: v.data.follow.map((i) => (i.id === "i2" ? { ...i, context: "" } : i)) };
  is("an item they write to stays, also when its text changes", [on(v), v.own.input.value()], ["i2", "mine"]);
  v.own.input.submit(cx);
  is("and gets its answer", calls, ["pick -- i2 mine"]);
  await settle();
  v = full();
  find(v, "gateway");
  answers.push({ code: 1, stdout: "", stderr: "no" });
  v.toList();
  clock += 700;
  key(v, "1", "enter");
  await settle();
  is("an answer that failed is back in what was found", on(v), "i1");
  v = full();
  v.listScroll.rows.length = 0;
  v.at.Inbox = "n1";
  draw(v);
  find(v, "cable");
  v.noFilter(cx);
  draw(v);
  is("the list goes to the chosen one again when it grows back", v.listScroll.rows.length, 3);
  // The choice of types, as on PRs and Jira: what needs the user is counted, whatever is chosen or typed.
  const chips = (v) => {
    v.menuAt = "tab";
    const l = all(draw(v))
      .filter((n) => /^tab-menu-./.test(n.id ?? ""))
      .map((n) =>
        all(n)
          .flatMap((x) => x.texts)
          .join(" "),
      );
    v.menuAt = null;
    return l;
  };
  v = full();
  is("every source has its choice, with its count, an empty one too", chips(v), [
    "All 5",
    "Follow-ups 2",
    "Slack 1",
    "Jira 1",
    "Notes 1",
  ]);
  type(v, "slack");
  is("one type: only that", [on(v), ids_(v)], ["s1", ["s1"]]);
  seen = text(draw(v));
  is(
    "no heading that says it again, and below only that type",
    [sizes(v), seen.includes("Not for you now | 1"), chips(v)[0]],
    [[], true, "All 5"],
  );
  click(v, "rest");
  is("below, opened", ids_(v), ["s1", "s2"]);
  type(v, "all");
  click(v, "rest");
  type(v, "session");
  is(
    "1 of N and the arrows follow the type",
    [text(draw(v)).includes("1 of 2"), (key(v, "down"), on(v)), (key(v, "down"), on(v))],
    [true, "i2", "i1"],
  );
  v.data = { ...v.data, inbox: [...v.data.inbox, s("s9", "needs")] };
  is(
    "a new item of another type shows in the counts",
    [chips(v)[0], chips(v)[2], nextUp(v.data).n, on(v)],
    ["All 6", "Slack 2", 6, "i1"],
  );
  find(v, "gateway");
  is("type and text both apply", [ids_(v), chips(v)[1]], [["i1", "i7", "c45"], "Follow-ups 2"]);
  type(v, "jira");
  seen = text(draw(v));
  is(
    "nothing of this type has it: it says where else",
    [on(v), seen.includes("No match for “gateway” in Jira"), seen.includes("Found in other types: 2.")],
    [null, true, true],
  );
  key(v, "enter", "enter", "n", "n");
  is("and no key does anything", calls.length, 0);
  click(v, "all-types");
  is("back to all types, the text stays", ids_(v), ["i1", "s1", "i7", "s2", "c45"]);
  type(v, "slack");
  key(v, "escape");
  is("Escape clears the text, not the type", [v.search.input.value(), ids_(v)], ["", ["s9", "s1"]]);
  v = full();
  type(v, "slack");
  key(v, "1", "enter");
  seen = text(draw(v));
  is(
    "the last one of a type is answered: no other type comes up by itself",
    [calls.length, on(v), seen.includes("Nothing in Slack needs you"), seen.includes("Waiting in other types: 4.")],
    [1, null, true, true],
  );
  key(v, "enter", "enter");
  is("so Enter meets nothing here either", calls.length, 1);
  await settle();
  v = full();
  on(v);
  v.own.input.focus();
  v.own.input.type("half", cx);
  type(v, "jira");
  is(
    "a half-written answer stays with its item when the type changes",
    [on(v), v.own.input.value(), v.typing],
    ["j1", "", false],
  );
  type(v, "all");
  v.at.Inbox = "i1";
  is("and is there again", [on(v), v.own.input.value()], ["i1", "half"]);
  v = full();
  type(v, "slack");
  v.page = "History";
  draw(v);
  v.page = "Inbox";
  is("the type stays while the window is open", ids_(v), ["s1"]);
  {
    const again = new Crew();
    globalThis.role = "page";
    again.init({}, { ...cx, spawn() {} });
    again.page = "Inbox";
    again.data = v.data;
    is("a new window shows all", ids_(again).length, 5);
  }
  v = full();
  v.data.inbox.push(s("w1", "new"));
  type(v, "slack");
  is("what is not sorted yet keeps its heading", [sizes(v), chips(v)[2]], [["Slack, not sorted yet 1"], "Slack 1"]);
  v = full();
  draw(v);
  click(v, "new");
  key(v, "1", "enter", "enter", "n", "n", "/", "j", "l");
  is(
    "letters in a quick note are no keys",
    [calls.length, v.armed, v.finding, v.putOff, on(v)],
    [0, null, false, null, "i1"],
  );
  v.note.input.type("Call them", cx);
  v.note.input.submit(cx);
  all(draw(v))
    .find((n) => n.key)
    .key({ key: "enter", modifiers: {} }, cx);
  await settle();
  is("saved, and its Enter chooses nothing", [calls, v.armed, v.typing], [["note -- Call them"], null, false]);
  click(v, "new");
  is("Escape leaves the note first", [v.esc(cx), v.typing, v.adding], [true, false, true]);
  // Another module with a feed: its items, its choice of type and its buttons. Without it nothing of it is there.
  store["crew.pages"] = [
    ...store["crew.pages"].filter((p) => p.hidden),
    {
      id: "oncall",
      title: "On-call",
      icon: "siren",
      order: 20,
      feed: { file: "~/feed.json" },
      act: ["~/bin/agent", "act"],
    },
  ];
  const item = {
    id: "a-1",
    group: "your decision",
    name: "Globex",
    title: "Disk full",
    sub: "#77, P1",
    ts: now(),
    tag: "P1",
    tone: "blocked",
    text: "The log volume",
    note: "It stops the escalation.",
    links: [["Open web page", "https://x.example/77"]],
    open: "alert:1",
    buttons: [
      {
        label: "I have it",
        sure: "Click again to take it",
        args: ["1", "answer"],
        main: true,
        said: "#77 is yours",
        done: "Yours, confirmed",
        failed: "Not confirmed",
        instead: "Answer in the app.",
      },
    ],
  };
  const fed = () => {
      const v = full();
      v.feeds = { oncall: { count: 1, word: "needs you", title: "1 page", items: [item] } };
      return v;
    },
    plain = (v, q, type) => {
      v.search.input.set_value(q);
      v.tab.Inbox = type;
      return v.inboxRows(t).map((r) => r.id);
    };
  v = fed();
  draw(v);
  is(
    "another module's items come too, by number, text and type",
    [plain(v, "#77"), plain(v, "log volume"), plain(v, "", "oncall"), plain(v, "#77", "slack"), v.kinds.oncall],
    [["oncall/a-1"], ["oncall/a-1"], ["oncall/a-1"], [], 1],
  );
  plain(v, "", "all");
  is("with a choice of its own", chips(v).includes("On-call 1"), true);
  v.at.Inbox = "oncall/a-1";
  v.msg.input.set_value("ask them");
  is("an item with an unsent message stays, so the text goes to no other", plain(v, "robin"), ["oncall/a-1", "s1"]);
  v.list = v.inboxRows(t);
  v.choose("slack", cx);
  is(
    "another type leaves it, and empties the message",
    [v.msg.input.value(), v.inboxRows(t).map((r) => r.id)],
    ["", ["s1"]],
  );
  const taken = (v) => calls.filter((c) => c.includes("answer")),
    id = "fe-0-oncall/a-1";
  v = fed();
  v.reloadFeeds = null;
  v.at.Inbox = "oncall/a-1";
  seen = text(draw(v));
  is(
    "its text, its note and the way to its page",
    ["The log volume", "It stops the escalation.", "Open in On-call", "Open web page"].filter((w) => !seen.includes(w)),
    [],
  );
  click(v, id);
  await settle();
  is("the first click only asks", [taken(v).length, text(draw(v)).includes("Click again to take it")], [0, true]);
  clock += 900;
  click(v, id);
  await settle();
  is(
    "the second runs the module's own command",
    [taken(v), text(draw(v)).includes("Yours, confirmed")],
    [["act --value= -- 1 answer"], true],
  );
  {
    const feeds = {
      oncall: { ...v.feeds?.oncall, items: [null, { id: "x" }, { id: "ok", title: "Fine", ts: now() }] },
    };
    const w = fed();
    w.feeds = feeds;
    draw(w);
    is(
      "a bad item of a module takes nothing else away",
      w
        .inboxRows(t)
        .filter((r) => r.e)
        .map((r) => r.title),
      ["Fine"],
    );
  }
  store["crew.pages"] = [];
  v = fed();
  draw(v);
  is(
    "a module that is off leaves nothing behind",
    [chips(v).some((c) => c.startsWith("On-call")), v.inboxRows(t).some((r) => r.e)],
    [false, false],
  );
  // Escape as the app gives it: Herdr hands it to the panel, one step at a time, and only to the page on top.
  v = full();
  find(v, "gateway");
  is(
    "Escape: the text, then the field, then nothing is left to take back",
    [v.esc(cx), v.search.input.value(), v.finding, v.esc(cx), v.finding, v.esc(cx)],
    [true, "", true, true, false, false],
  );
  v.own.input.focus();
  is("Escape leaves the answer field first", [v.esc(cx), v.typing], [true, false]);
  v.page = "PRs";
  v.search.input.type("x", cx);
  is(
    "on another page too: the text, then nothing is left",
    [v.esc(cx), v.search.input.value(), v.esc(cx)],
    [true, "", false],
  );
  v = make(f("i1", "question"), f("i2", "question"), f("i3", "question"));
  draw(v);
  click(v, "f-prev");
  draw(v);
  is("the list follows the arrows", v.listScroll.rows, [1, 3]);
  v = side();
  v.data.inbox = [s("i2", "needs", { links: ["https://x.example/1"] })];
  press(v, "no-i2");
  {
    const b = all(face(v)).find((n) => n.id === "no-i2");
    is(
      "the second click on Not needed is in the same place, and says what it does",
      [text(b), text(face(v)).includes("Click again to remove it from the list")],
      ["Not needed", true],
    );
  }
  v = make(f("i1", "question"), f("i2", "question"));
  draw(v);
  click(v, "f-later");
  is(
    "Later: its times take the place of the choices",
    all(draw(v))
      .filter((n) => /^(o-|own-|t-0)/.test(n.id ?? ""))
      .map((n) => n.id),
    ["t-0"],
  );
  v = make(f("i1", "question"));
  v.data.settled = [f("i8", "question", { ended: now() }), f("i9", "question", { ended: now() - 5 })];
  v.rest = true;
  v.at.Inbox = "i8";
  is(
    "down from a finished item goes to the one below it",
    [on(v), (v.move(1, cx), on(v)), text(draw(v)).includes("Finished, last 3 days | 2")],
    ["i8", "i9", true],
  );
  globalThis.role = "chat";
  v = make();
  v.toSide(true);
  v.toSide(true);
  v.toSide(true);
  is("cmd-shift-j with nothing: one toast at a time", [notes.length, closed.slice(-2)], [3, ["n1", "n2"]]);
  is("its words", notes[0].title, "Nothing needs you");
  {
    const over = [],
      own = Object.getOwnPropertyNames;
    for (
      let c = Crew.prototype;
      c && own(c).includes("constructor") && c !== Object.prototype;
      c = Object.getPrototypeOf(c)
    )
      for (let p = Object.getPrototypeOf(c); p && p !== Object.prototype; p = Object.getPrototypeOf(p))
        for (const n of own(c)) if (!["constructor", "init"].includes(n) && own(p).includes(n)) over.push(n);
    is("only these methods of the shared pages are crew's own version", [...new Set(over)].sort(), [
      "current",
      "esc",
      "key",
      "leave",
      "move",
      "nameOf",
      "noFilter",
      "onScreen",
      "outPages",
      "ownPages",
      "readAt",
      "reset",
      "running",
      "stale",
      "steps",
      "toList",
      "typed",
    ]);
  }
  // An answer that could not go in yet: said where they clicked, with the reason, and gone when it is in.
  {
    const job = (more) => ({
        id: "c1",
        customer: "Acme",
        title: "Job",
        terminal: "t1",
        group: "working",
        since: now(),
        ...more,
      }),
      waits = (why, mine = true) => ({ why, since: now(), mine }),
      all_ = (v) => text(draw(v));
    v = make(f("i1", "question"));
    key(v, "1", "enter");
    await settle();
    v.data = { ...v.data, follow: [], tasks: [job({ held: waits("text in its input box") })] };
    is(
      "a held answer says so and why",
      all_(v).includes("Waiting: text in the worker's input box. Your answer for “Job” goes in by itself after that."),
      true,
    );
    is(
      "with the way to its tab",
      all(draw(v)).some((n) => n.id === "held-c1-go"),
      true,
    );
    v.data = { ...v.data, tasks: [job({ held: waits("the user is using its tab") })] };
    is("in words for the user", all_(v).includes("Waiting: you are using its tab."), true);
    v.data = { ...v.data, tasks: [job({ held: waits("text in its input box", false) })] };
    is("what the orchestrator sent is not shown as theirs", all_(v).includes("Waiting:"), false);
    is(
      "but the task's own details say it",
      text({ texts: [], kids: v.held_(t, "c1").map((n) => n.node) }).includes("A message for “Job”"),
      true,
    );
    v.data = {
      ...v.data,
      tasks: [job({ held: null })],
      main: { terminal: "t9", held: { why: "text in its input box", since: now() - 5 } },
    };
    is("gone when it is in; the orchestrator's not while they type", all_(v).includes("Waiting:"), false);
    v.data.main.held.since -= 60;
    is("after a while it is said", all_(v).includes("The orchestrator gets its messages after that."), true);
  }
  is(
    "the count leaves out what is put off",
    [nextUp({ follow: [f("a", "question"), f("b", "close", { until: now() + 50 })] }).n, nextUp({}).n],
    [1, 0],
  );
} finally {
  rmSync(dir, { recursive: true, force: true });
}
process.exit(bad ? 1 : 0);
