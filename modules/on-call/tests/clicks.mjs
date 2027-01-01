// Clicks buttons on the real pages: a double-click must not pass "Click again", a slower second click must.
// Only Herdr and its drawing library are stand-ins. Run: node modules/on-call/tests/clicks.mjs [mod folder]
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const mod = process.argv[2] ?? fileURLToPath(new URL("../mods/orchestra-oncall", import.meta.url)),
  dir = mkdtempSync(join(tmpdir(), "clicks-"));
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
  const { default: Crew } = await import(pathToFileURL(join(dir, "oncall", "main.js"))),
    { calls, notes, answers } = await import(pathToFileURL(join(dir, "node_modules", "herdr", "i.js")));
  const make = (page) => {
    globalThis.role = page === "Settings" ? "settings" : "page";
    const v = new Crew(),
      idle = { ...cx, spawn() {} };
    v.init({}, idle);
    v.crew = true;
    v.wanted = [];
    v.loads = [];
    return v;
  };
  const draw = (v) => (v.role === "settings" ? v.settingsWindow(t) : v.view(t)).node,
    find = (v, id) => all(draw(v)).find((n) => n.id === id);
  const click = (v, id) => {
    const n = find(v, id);
    if (!n?.click) throw new Error(`no button ${id}`);
    n.click({}, cx);
  };
  const run = async (v) => {
    calls.length = 0;
    for (const job of [...v.wanted.splice(0), ...v.loads.splice(0)]) await job(cx);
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
  // The settings page
  const now = clock / 1000,
    alert = {
      id: "a1",
      tiny: "7",
      priority: "P1",
      customer: "acme",
      title: "Payment API",
      created: now,
      state: "done",
      paged: now,
    },
    state = {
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
      phone_access: true,
      exposed: "100.64.0.1",
    };
  const group = {
    id: "work",
    title: "Investigations",
    used: "Used at once.",
    fields: [{ key: "n", label: "Number", kind: "number", value: "4" }],
  };
  const set = (at, oc = {}) => {
    const v = make(at === "work" ? "Settings" : "On-call");
    if (at === "work") {
      const src = {
        id: "oncall",
        title: "On-call",
        icon: "siren",
        read: ["oncall", "form"],
        save: ["oncall", "act", "-", "settings"],
        page: { rev: "r", groups: [{ ...group, src: null }], blank: [] },
      };
      src.page.groups[0].src = src;
      src.page.groups[0].key = "oncall:work";
      v.set = { at: "oncall:work", forms: {}, said: {}, sources: [src] };
      v.makeForms(src);
      return v;
    }
    v.ocTab = "set";
    v.linkAt = at;
    v.oc = { s: state, at: now, pw: { managed: true, power: { on: true } }, ...oc };
    v.remote = { phones: [{ id: "n2", name: "iPad", on: false }], agents: [], screen: {} };
    v.vpn = { available: true, profiles: [{ name: "Acme", status: "Disconnected", takes: [], drops: [] }] };
    return v;
  };
  const shows = (v, s) => text(draw(v)).includes(s),
    after = async (v) => {
      notes.length = 0;
      await run(v);
      return notes.map((n) => n.title);
    };
  await three("Settings, open the phone page without a password", () => set("phone"), "pb-n2", "phone");
  await three("Settings, connect a VPN", () => set("vpn"), "vp-Acme", "vpn");
  let v = set("vpn");
  v.busy = "Turn on";
  v.doing = "Turning on";
  ok(
    "while on-call turns on, a VPN button is grey and the page says why",
    !find(v, "vp-Acme")?.click &&
      shows(v, "Connect") &&
      shows(v, "Turning on-call on. This can take up to 4 minutes. The switches work again after that."),
    text(draw(v)),
  );
  notes.length = 0;
  ok(
    "a click that comes in between is not lost without a word",
    v.tell("hold", "-", "", "VPN") === false && notes[0]?.title === "Not done yet" && notes.length === 1,
  );
  v = set("vpn", { error: "no answer" });
  ok(
    "an agent that does not answer: grey buttons and the reason",
    !find(v, "vp-Acme")?.click && shows(v, "Connect") && shows(v, "The agent does not answer"),
  );
  v = set("vpn");
  let looked = 0;
  v.reloadOncall = () => {
    looked++;
  };
  globalThis.fetch = async () => {
    throw new Error("refused");
  };
  answers.push({ code: 1, stdout: "", stderr: "It does not answer." });
  const got = await v.askOncall("/api/vpn", cx);
  ok("a read that fails makes the page look at the agent at once", got.error === "It does not answer." && looked === 1);
  v.openLink("phone");
  v.refreshOncall(cx);
  await run(v);
  ok("every read of Connections can fail without a crash", Boolean(v.vpn) && looked > 1, `${looked}`);
  looked = 1;
  v.oc = { ...v.oc, off: true };
  answers.push({ code: 1, stdout: "", stderr: "x" });
  await v.askOncall("/api/vpn", cx);
  ok("while on-call is off it does not", looked === 1);
  draw(set("vpn"));
  v = set("vpn");
  draw(v);
  v.vpn = { error: "it does not answer" };
  ok(
    "the VPNs stay on the page when they cannot be read",
    !find(v, "vp-Acme")?.click && shows(v, "Acme") && shows(v, "Not known now"),
  );
  v = set("mac");
  v.remote.agents = [
    { id: "c9", name: "A task", state: "works", ts: now, task: true },
    { id: "aaaaaaaa", name: "Ended one", state: "ended", ts: now, task: false },
  ];
  const calm = !shows(v, "outside Herdr") && !shows(v, "A task") && !shows(v, "Ended one");
  v.remote.agents.push({
    id: "bbbbbbbb",
    name: "Old one",
    state: "waits",
    ts: now,
    task: false,
    link: "https://claude.ai/code/session_1",
  });
  ok(
    "only an old session that still runs is listed as outside Herdr",
    calm && shows(v, "outside Herdr") && shows(v, "Old one") && find(v, "as-bbbbbbbb")?.click && !shows(v, "A task"),
  );
  const saving = () => {
    const v = set("work");
    const f = v.set.forms["oncall:work"];
    f.inputs.n.set_value("5");
    answers.push({ code: 0, stdout: JSON.stringify({ ok: true, rev: "r2" }), stderr: "" });
    v.save(f);
    return v;
  };
  v = saving();
  ok(
    "after a save the footer speaks, not a notification",
    !(await after(v)).length && v.set.said["oncall:work"] === "Saved. Used at once.",
    JSON.stringify(v.set.said),
  );
  v = saving();
  await v.close();
  ok("a save that ends when the window is closed sends a notification", (await after(v))[0]?.startsWith("Saved."));
  v = set("vpn", { s: { ...state, active: [alert] } });
  ok("an alert that waits stays in the list beside Connections", shows(v, "Payment API"));
  click(v, "r-a-a1");
  ok("a click opens it", v.ocTab === "alerts" && v.at["On-call"] === "a-a1" && v.current()?.id === "a-a1");
  answers.length = 0;
  // "I have it" next to other actions
  const paging = () => {
    const v = make("On-call");
    v.oc = { s: { ...state, active: [alert] }, at: now, pw: { managed: true, power: { on: true } } };
    v.at["On-call"] = v.picked = "a-a1";
    return v;
  };
  let done;
  const spawned = {
      ...cx,
      spawn: (f) => {
        done = f(cx);
      },
    },
    have = async (v, id = "have-a1") => {
      calls.length = 0;
      notes.length = 0;
      for (const gap of [0, 700]) {
        clock += gap;
        const n = find(v, id);
        if (!n?.click) throw new Error(`no button ${id}`);
        n.click({}, spawned);
      }
    };
  v = paging();
  v.busy = "Turn off";
  v.doing = "Turning off";
  ok("while on-call turns off, I have it can be clicked", Boolean(find(v, "have-a1")));
  let confirm;
  answers.push(
    new Promise((r) => {
      confirm = r;
    }),
  );
  await have(v);
  ok(
    "it goes out at once, not behind the other action",
    calls.some((c) => c.join(" ").endsWith("act -- a1 answer")) && v.busy === "Turn off",
    JSON.stringify(calls),
  );
  ok(
    "before Opsgenie answered it does not say yours",
    shows(v, "Telling Opsgenie") && !shows(v, "Yours, confirmed") && !find(v, "have-a1"),
  );
  confirm({ code: 0, stdout: "Done.", stderr: "" });
  await done;
  ok(
    "after the confirmation it does",
    shows(v, "Yours, confirmed") && notes[0]?.title === "#7 is yours",
    JSON.stringify(notes),
  );
  v = paging();
  answers.push({ code: 1, stdout: "", stderr: "Opsgenie did not confirm it" });
  await have(v);
  await done;
  ok(
    "not confirmed: the page says where to answer, and it can be tried again",
    shows(v, "Answer in the Opsgenie app") &&
      shows(v, "Not confirmed, so it is not yours yet") &&
      !shows(v, "confirmed it. It") &&
      Boolean(find(v, "have-a1")) &&
      notes[0]?.level === "error",
    text(draw(v)),
  );
  ok(
    "what the click does stands there only before an answer",
    !shows(v, "stops the escalation") && shows(paging(), "stops the escalation"),
  );
  answers.push({ code: 0, stdout: "Done.", stderr: "" });
  await have(v);
  await done;
  ok("the second try works", shows(v, "Yours, confirmed") && !shows(v, "Not confirmed"));
  // Opsgenie and PagerDuty together
  const src = (o = {}) => ({
    who: "Opsgenie and PagerDuty",
    usual: "Opsgenie and PagerDuty notify you as usual",
    sources: [
      { id: "opsgenie", name: "Opsgenie", duty: true, primary: true, waits: 0 },
      { id: "pagerduty", name: "PagerDuty", duty: false, primary: false, waits: 0, ...o },
    ],
  });
  const refs = (w = null) => [
    { source: "opsgenie", name: "Opsgenie", id: "a1", tiny: "7", link: "https://og.example/a1", waits: null },
    { source: "pagerduty", name: "PagerDuty", id: "pd-Q1", tiny: "PD8", link: "https://pd.example/Q1", waits: w },
  ];
  const both = (w, o, x = {}) => {
    const v = paging();
    v.oc.s = { ...v.oc.s, ...src(o), active: [{ ...alert, refs: refs(w), ...x }] };
    return v;
  };
  v = both();
  ok(
    "the same alert in both is one row that names both",
    v.oncallRows().filter((r) => r.a?.id === "a1").length === 1 && shows(v, "#7, P1, Opsgenie and PagerDuty"),
    text(draw(v)),
  );
  ok("each tool has its own line when they differ", shows(v, "Opsgenie on duty, PagerDuty not your shift"));
  calls.length = 0;
  click(v, "oc-in-pd-Q1");
  click(v, "oc-in-a1");
  ok(
    "each link opens its own tool",
    calls.map((c) => c.join(" ")).join() === "open https://pd.example/Q1,open https://og.example/a1",
    JSON.stringify(calls),
  );
  v = both(null, {}, { refs: [{ ...refs()[1], link: "file:///etc/x" }] });
  ok("a link that is no web address gets no button", !find(v, "oc-in-pd-Q1") && !shows(v, "Open in PagerDuty"));
  v = both("ack", { waits: 1 });
  ok(
    "what a tool did not confirm is said",
    shows(v, "PagerDuty did not confirm the answer yet and may still ring") && shows(v, "(1 not confirmed yet)"),
  );
  v = both(null, { problem: "cannot be read" });
  ok("a tool with a problem is named", shows(v, "PagerDuty has a problem"));
  v = both();
  answers.push({
    code: 0,
    stdout: "PagerDuty did not confirm it yet and may still ring. It is tried again.",
    stderr: "",
  });
  await have(v);
  await done;
  ok(
    "yours, with the tool that did not confirm it",
    shows(v, "Yours, one tool has not confirmed it") &&
      shows(v, "may still ring") &&
      notes[0]?.body?.includes("PagerDuty"),
    text(draw(v)),
  );
  v = both();
  answers.push({ code: 1, stdout: "", stderr: "no" });
  await have(v);
  await done;
  ok("no tool confirmed: both are named", shows(v, "Answer in the Opsgenie and PagerDuty app"));
  v = make("On-call");
  v.oc = {
    s: state,
    at: now,
    off: true,
    pw: { at: now, managed: true, ...src(), power: { on: false }, enabled: { on: false }, shift: null },
  };
  ok("off: both notify you", shows(v, "Opsgenie and PagerDuty notify you as usual"));
  v = paging();
  ok(
    "an agent from before PagerDuty: as it was",
    !shows(v, "PagerDuty") && shows(v, "Acknowledges it in Opsgenie and stops"),
  );
  v = make("On-call");
  v.oc = {
    s: { ...state, active: [alert] },
    at: now,
    off: true,
    pw: {
      at: now,
      managed: true,
      due: true,
      power: { on: false },
      enabled: { on: false },
      shift: { from: now - 60, to: now + 9999 },
    },
  };
  ok(
    "off during a shift: the page that waits comes before the reminder and opens first",
    Boolean(find(v, "have-a1")) &&
      v.list
        .slice(0, 2)
        .map((r) => r.id)
        .join() === "a-a1,due",
    v.list?.map((r) => r.id).join(),
  );
  // Drafts while on-call is off, and links that open an alert
  const off = {
    s: {
      ...state,
      outbox: [
        { n: 3, kind: "handover", text: "x", status: "waiting", ts: now },
        { n: 4, kind: "jira", text: "y", status: "waiting", ts: now },
      ],
    },
    at: now,
    off: true,
    pw: { at: now, managed: true, power: { on: false }, enabled: { on: false }, shift: null },
  };
  v = make("On-call");
  v.oc = off;
  v.at["On-call"] = v.picked = "d-3";
  ok("off: the handover shows once", text(draw(v)).split("I posted it").length === 2, text(draw(v)));
  v = make("On-call");
  v.oc = off;
  v.at["On-call"] = v.picked = "d-4";
  ok("off: another draft can be answered", Boolean(find(v, "no-4")));
  v = set("vpn", { s: { ...state, active: [alert] } });
  v.show("alert:a1");
  draw(v);
  ok("a link to an alert leaves the settings", v.ocTab === "alerts" && v.current()?.id === "a-a1");
  // Times and hours that are typed
  const { endOf } = await import(pathToFileURL(join(dir, "oncall", "oncall.js"))),
    eight = new Date(now * 1000);
  eight.setHours(8, 0, 0, 0);
  if (eight / 1000 <= now) eight.setDate(eight.getDate() + 1);
  const ends = [
    ["90m", now + 5400],
    ["3h", now + 10800],
    ["2 d", now + 172800],
    ["8:00", eight / 1000],
    [" 08:00 ", eight / 1000],
    ["2027-01-06 09:00", new Date(2027, 0, 6, 9) / 1000],
    ["25:00", null],
    ["soon", null],
    ["3w", null],
    ["-3h", null],
    ["1.5h", null],
    ["2027-02-30 09:00", null],
    ["", null],
  ].filter(([s, want]) => endOf(s, now) !== want);
  ok("an end can be typed as a length, a time or a date", !ends.length, JSON.stringify(ends));
  const plans = (way, typed) => {
    const v = make("On-call");
    v.oc = {
      s: state,
      at: now,
      pw: { at: now, managed: true, power: { on: true }, enabled: { on: true }, shift: null },
    };
    v.choice = way;
    v[way === "now" ? "nowAt" : "offAt"].input.set_value(typed);
    return v;
  };
  for (const [way, id] of [
    ["now", "now-at"],
    ["off", "off-at"],
  ]) {
    await three(`${way} until a typed time`, () => plans(way, "5h"), id, "--value=until ");
    for (const [typed, why] of [
      ["later", "Write 90m, 3h, 2d"],
      ["8d", "within the next 7 days"],
      ["0h", "within the next 7 days"],
    ]) {
      v = plans(way, typed);
      ok(`${way} until “${typed}” has no button, and says why`, !find(v, id)?.click && shows(v, why), text(draw(v)));
    }
    v = plans(way, "");
    ok(`${way} until nothing has no button and no complaint`, !find(v, id)?.click && !find(v, `${id}-bad`));
  }
  v = plans("now", "5h");
  calls.length = 0;
  click(v, "now-at");
  clock += 700;
  click(v, "now-at");
  const sent = (await run(v)).find((c) => c.includes("until "))?.match(/until (\d+) -- - on$/);
  ok(
    "the time that was shown is the one that goes out",
    Number(sent?.[1]) === Math.round(clock / 1000 + 5 * 3600),
    JSON.stringify(calls),
  );
  const bug = {
    key: "0123456789abcdef",
    alert: "a1",
    tinies: ["7"],
    customer: "acme",
    title: "Payment API",
    priority: "P2",
    last: now,
    first: now - 9e4,
    n: 3,
    cost: 1,
    mute_hours: 24,
    rest_days: 30,
    can_mute: true,
  };
  const again = async (more = {}) => {
    const v = make("On-call");
    v.oc = {
      s: {
        ...state,
        active: [],
        repeats: [{ ...bug, ...more }],
        timeline: [alert],
        outbox: [
          {
            n: 5,
            kind: "mute",
            goes: "6 h",
            text: "x",
            status: "waiting",
            ts: now,
            alert: "a1",
            tiny: "7",
            customer: "acme",
          },
        ],
      },
      at: now,
      pw: { managed: true, power: { on: true } },
    };
    return v;
  };
  for (const [what, row, id, usual, want] of [
    ["a bug", `q-${bug.key}`, `mute-${bug.key}`, 24, `--value=mute -- ${bug.key} repeat`],
    ["an alert", "d-5", "yes-5", 6, "--value=mute|6 h -- 5 yes"],
  ]) {
    v = await again();
    v.at["On-call"] = v.picked = row;
    draw(v);
    await run(v);
    const box = Object.values(v.silent)[0]?.inputs?.h;
    ok(
      `mute ${what}: the usual hours first`,
      shows(v, `Mute for ${usual} h`) && box?.pick === String(usual),
      text(draw(v)),
    );
    for (const wrong of ["0", "169", "2.5", "", "x"]) {
      box.box.set_value(wrong);
      box.typed = true;
      ok(`mute ${what} for “${wrong}” h has no button`, !find(v, id)?.click);
    }
    box.box.set_value("48");
    box.typed = true;
    click(v, id);
    clock += 700;
    click(v, id);
    const c = (await run(v)).filter((x) => x.includes(" act "));
    ok(`mute ${what} for 48 h`, c.length === 1 && c[0].includes("--text=48") && c[0].endsWith(want), JSON.stringify(c));
  }
  v = await again();
  v.at["On-call"] = v.picked = "d-5";
  draw(v);
  await run(v);
  const g5 = Object.values(v.silent)[0];
  g5.inputs.h.box.blur = () => {};
  g5.inputs.h.box.set_selected_range = () => {};
  v.enterNumber(g5, g5.x, cx);
  g5.inputs.h.box.set_value("500");
  g5.inputs.h.typed = true;
  ok(
    "Escape in the hours brings the usual ones back and closes nothing",
    v.esc(cx) === true && g5.inputs.h.box.value() === "6" && v.current()?.id === "d-5" && shows(v, "Mute for 6 h"),
    g5.inputs.h.box.value(),
  );
  v = await again({ can_mute: false });
  v.at["On-call"] = v.picked = `q-${bug.key}`;
  draw(v);
  await run(v);
  ok("a P1 has no field to mute it", !Object.keys(v.silent).length && shows(v, "cannot be muted"));
  // Past alerts, read from /api/history
  const old = (n, days, x = {}) => ({
    id: `h${n}`,
    tiny: `${n}`,
    priority: "P2",
    customer: "acme",
    title: `Past ${n}`,
    created: now - days * 86400 - n,
    state: "done",
    verdict: "noise",
    lead: null,
    ...x,
  });
  const past = async (rows, o = {}) => {
      const v = make("On-call");
      v.oc = { s: { ...state, ...o.s }, at: now, pw: { managed: true, power: { on: true } }, ...o.oc };
      globalThis.fetch = async (u) => {
        if (!rows) throw new Error("refused");
        const b = Number(/before=([\d.]+)/.exec(u)?.[1] ?? Infinity);
        return { ok: true, json: async () => rows.filter((a) => a.created < b).slice(0, 200) };
      };
      await v.loadPast(cx);
      return v;
    },
    ids = (v) => {
      draw(v);
      return v.list.map((r) => r.id.slice(2)).join();
    };
  calls.length = 0;
  v = await past([old(1, 0), old(2, 2), old(3, 2), old(4, 3, { lead: "h3" }), old(5, 5, { id: "pd-h5" })], {
    s: { timeline: [old(1, 0)] },
  });
  ok(
    "past alerts follow the last 24 hours, by day, none twice, joined ones counted",
    ids(v) === "h1,h2,h3,pd-h5" &&
      new Set(v.list.map((r) => r.group)).size === 3 &&
      v.list[0].group === "Last 24 hours" &&
      shows(v, "#3, P2, 1 of the same"),
    ids(v),
  );
  ok(
    "nothing waits: the list is alone until a click, and nothing is written",
    v.current() === null && !v.picked && !calls.length,
  );
  click(v, "r-a-pd-h5");
  ok("a click opens a past alert", v.current().a.id === "pd-h5" && shows(v, "Open web page"));
  v = await past([]);
  ok("no alert at all: the page says so", text(draw(v)).split("No alerts yet.").length === 2, text(draw(v)));
  const lots = Array.from({ length: 250 }, (_x, i) => old(i, 2 + Math.floor(i / 10)));
  v = await past(lots);
  draw(v);
  const n0 = v.list.length;
  ok("a long history starts with whole days", n0 >= 30 && n0 <= 45 && Boolean(find(v, "past-more")), String(n0));
  for (let i = 0; i < 12; i++) {
    if (!find(v, "past-more")) break;
    click(v, "past-more");
    await null;
    await new Promise((r) => setTimeout(r));
  }
  draw(v);
  ok(
    "Show more ends with every alert, once",
    v.list.length === 250 && !find(v, "past-more") && new Set(v.list.map((r) => r.id)).size === 250,
    String(v.list.length),
  );
  await v.loadPast(cx);
  draw(v);
  ok("a refresh keeps what was opened", v.list.length === 250, String(v.list.length));
  globalThis.fetch = async () => {
    throw new Error("refused");
  };
  await v.loadPast(cx);
  v.oc.error = "no answer";
  ok(
    "an agent that stops answering: the rows stay, and one line says so",
    ids(v).split(",").length === 250 && shows(v, "Older alerts are from"),
  );
  v = await past(null, {
    s: { timeline: [old(1, 0)] },
    oc: { off: true, pw: { at: now, managed: true, power: { on: false }, enabled: { on: false } } },
  });
  ok(
    "off: the last 24 hours and one line",
    ids(v) === "h1" && shows(v, "Older alerts can be read only while on-call is on."),
  );
  v = await past(null, { oc: { s: null, error: "no answer" } });
  ok("nothing readable: the page says so", text(draw(v)).split("No alert to show now.").length === 2, text(draw(v)));
} finally {
  rmSync(dir, { recursive: true, force: true });
}
process.exit(bad ? 1 : 0);
