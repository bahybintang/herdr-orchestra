// The window as a whole: every page has one fixed place, Settings and Usage stand alone, Escape goes back step by step,
// one panel at a time beside a tab,
// and the layout, its parts and its colors fit together. Only Herdr and its drawing library are stand-ins. Run: node
// crew/tests/whole.mjs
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
for (const n of [
  "exec",
  "home",
  "notify",
  "readTextFile",
  "props",
  "panes",
  "spaces",
  "focused",
  "shared",
  "checking",
  "run",
  "layout",
  "openOverlay",
  "closeOverlay",
  "setShared",
  "window",
  "nextCommand",
  "",
])
  used.delete(n);
put(
  "herdr",
  `export const panes = () => [], spaces = () => [], focused = () => globalThis.here ?? null, window = () => ({ platform: "macos" }), ran = [], opened = [], closed = [], run = (...a) => { ran.push(a); }, openOverlay = (o) => { opened.push(o); return "o" + opened.length; }, closeOverlay = (id) => { closed.push(id); }, layout = () => globalThis.tree, store = {}, setShared = (k, v) => { store[k] = v; }, shared = (k) => store[k], checking = () => false; export const keys = [], nextCommand = () => new Promise((r) => keys.push(r)), calls = [], notes = [], answers = [], exec = async (c, a) => { calls.push([c, ...a]); return answers.shift() ?? { code: 0, stdout: "{}", stderr: "" }; }, home = () => "/home", notify = (n) => { notes.push(n); }, readTextFile = async () => "{}";
const none = () => ({}), props = () => ({ role: globalThis.role ?? "page", overlay: globalThis.over });
export { props, ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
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
const find = (n, id) => all(n).find((x) => x.id === id),
  press = (n, id) => {
    const b = find(n, id);
    if (!b?.click) throw new Error(`no button ${id}`);
    b.click({}, cx);
  };
try {
  const { default: Crew } = await import(pathToFileURL(join(dir, "crew", "main.js"))),
    { OPEN } = await import(pathToFileURL(join(dir, "crew", "open.js"))),
    { ran, opened, closed, store, keys } = await import(pathToFileURL(join(dir, "node_modules", "herdr", "i.js")));
  const file = JSON.parse(readFileSync(join(mod, "../../layouts/herdr-orchestra.json"), "utf8")),
    nodes = (n) => [n, ...(n.children ?? []).flatMap(nodes)],
    ids = nodes(file)
      .map((n) => n.id)
      .filter(Boolean),
    node = (id) => nodes(globalThis.tree).find((n) => n.id === id);
  is("the layout has every part once", ids.length, new Set(ids).size);
  const PAGES = [
    join(mod, "mod.json"),
    ...[
      "on-call/mods/orchestra-oncall",
      "github-prs/mods/orchestra-prs",
      "jira/mods/orchestra-jira",
      "claude-usage/mods/orchestra-usage",
    ].map((m) => fileURLToPath(new URL(`../../modules/${m}/mod.json`, import.meta.url))),
  ]
    .flatMap((f) => JSON.parse(readFileSync(f, "utf8")).crew.pages.map((p) => ({ ...p, mod: f.split("/").at(-2) })))
    .map((p) => (p.own ? { ...p, block: `page-${p.id}` } : p))
    .sort((a, b) => a.order - b.order);
  const make = (role, wide = 1200) => {
      for (const k of Object.keys(store)) delete store[k];
      store["crew.pages"] = PAGES;
      globalThis.role = role;
      globalThis.tree = structuredClone(file);
      node("crew-body").active = "crew-home";
      const v = new Crew();
      v.init({}, { ...cx, spawn() {} });
      v.wide = wide;
      ran.length = opened.length = 0;
      OPEN.length = 0;
      return v;
    },
    face = (v) => v.render(cx).node;
  for (const n of nodes(file).filter((n) => n.content?.mod === "crew")) {
    const v = make(n.content.props.role);
    let why = "";
    try {
      face(v);
    } catch (e) {
      why = e.message;
    }
    is(`${n.id} draws`, why, "");
  }

  const ICONS = ["Settings", "Inbox", "On-call", "PRs", "Jira", "History", "Usage"];
  let v = make("foot");
  is(
    "the way to every page, in one place and one order",
    all(face(v))
      .map((n) => n.id)
      .filter((x) => /^go-/.test(x ?? "")),
    ICONS.map((x) => `go-${x}`),
  );
  for (const p of ICONS) {
    v = make("foot");
    press(face(v), `go-${p}`);
    const over = ["Settings", "Usage"].includes(p);
    is(
      `${p} opens as ${over ? "a window over everything" : "a page beside the sidebar"}`,
      [
        opened.length,
        ran.some((a) => a[0] === "layout.select" && (a[1].child === "crew-page" || a[1].child.startsWith("page-"))),
      ],
      over ? [1, false] : [0, true],
    );
  }
  v = make("foot");
  press(face(v), "go-Usage");
  is(
    "a window of another module gets the keys back and the pause after Escape",
    [opened[0].mod, opened[0].props.held, opened[0].props.after.props.role, store["crew.window"]],
    ["orchestra-usage", "crew.window", "hold", { page: "Usage", id: "o1" }],
  );
  press(face(v), "go-Usage");
  is("its icon again closes it", [opened.length, closed.at(-1), store["crew.window"]], [1, "o1", null]);
  press(face(v), "go-Usage");
  press(face(v), "go-Settings");
  is("another window takes its place", [closed.at(-1), opened.at(-1).props.role], ["o2", "settings"]);
  v = make("foot");
  v.plan = [
    { name: "5h", used: 31 },
    { name: "Week", used: 91 },
  ];
  is("the line above the icons has the limits", text(find(face(v), "limits")), "Claude | 5h | 31% | Week | 91%");
  store["crew.pages"] = PAGES.filter((p) => p.id !== "usage");
  is("without the module there is no such line", Boolean(find(face(v), "limits")), false);
  v = make("foot");
  store["crew.pages"] = PAGES.filter((p) => !["oncall", "jira"].includes(p.id));
  is(
    "a module that is off has no icon",
    all(face(v))
      .map((n) => n.id)
      .filter((x) => /^go-/.test(x ?? "")),
    ["go-Settings", "go-Inbox", "go-PRs", "go-History", "go-Usage"],
  );
  v = make("foot");
  v.ill = { at: clock / 1000 - 600, why: null };
  const seen0 = text(face(v));
  is(
    "a stopped recorder is said, with a button",
    [seen0.includes("Not followed since"), Boolean(find(face(v), "ill-go")), Boolean(find(face(v), "limits"))],
    [true, true, false],
  );
  v = make("foot");
  v.ill = { why: "config.json cannot be read" };
  is("a broken file too", text(face(v)).includes("config.json cannot be read"), true);
  v = make("search");
  store["crew.pages"] = PAGES.filter((p) => p.id !== "oncall");
  v.search.input.set_value("vpn");
  is(
    "and the search does not offer its page",
    v.finds().map((r) => r.id),
    [],
  );
  v = make("foot");
  node("crew-body").active = "crew-page";
  store["crew.page"] = { page: "PRs", at: clock };
  is("on a page the line above the icons is the way back", Boolean(find(face(v), "back")), true);

  // Settings alone
  v = make("settings");
  {
    const src = {
      id: "oncall",
      title: "On-call",
      icon: "siren",
      page: {
        rev: "r",
        many: "Customers",
        blank_title: "New customer",
        blank: [{ key: "vpn", label: "VPN profile", kind: "text", value: "" }],
        groups: [
          {
            id: "work",
            title: "Investigations",
            used: "",
            fields: [{ key: "poll_seconds", label: "Look for new alerts every", kind: "number", value: "15" }],
          },
          {
            id: "customer:acme",
            title: "acme",
            customer: true,
            used: "",
            fields: [{ key: "vpn", label: "VPN profile", kind: "text", value: "Acme" }],
          },
        ],
      },
    };
    for (const g of src.page.groups) {
      g.src = src;
      g.key = `oncall:${g.id}`;
    }
    v.set.sources = [src];
    v.makeForms(src);
  }
  let seen = text(face(v));
  is(
    "Settings has no way to another page in it",
    [
      all(face(v)).filter((n) => /^(go-|p-|tab-|r-|refresh)/.test(n.id ?? "")).length,
      ...["Inbox", "PRs", "History"].map((w) => seen.split(" | ").includes(w)),
    ],
    [0, false, false, false],
  );
  is(
    "its sections stand in groups",
    ["Herdr", "Look", "All Herdr settings", "On-call", "Investigations", "Customers", "Acme", "Add customer"].filter(
      (w) => !seen.split(" | ").includes(w),
    ),
    [],
  );
  for (const [q, want] of [
    ["vpn", ["VPN profile"]],
    ["new alerts", ["Look for new alerts every"]],
    ["dark", ["Light or dark"]],
    ["zzz", []],
  ]) {
    v.search.input.set_value(q);
    is(
      `the search finds “${q}”`,
      all(face(v))
        .filter((n) => /^set-f\d/.test(n.id ?? ""))
        .map((n) =>
          all(n)
            .flatMap((x) => x.texts)
            .find((x) => x.length > 2),
        ),
      want,
    );
  }
  v.search.input.set_value("vpn");
  press(face(v), "set-f0");
  is("a click on what was found opens its section", v.set.at, "oncall:customer:acme");
  is("a cross closes it", Boolean(find(face(v), "close")?.click), true);
  await v.close(cx);
  is("closed: Escape is for the page below again", [OPEN.length, Boolean(store["crew.keys"])], [0, true]);

  globalThis.over = "w7";
  v = make("settings");
  globalThis.over = undefined;
  v.leave();
  is("another part of crew can close a window", closed.at(-1), "w7");

  // Search
  v = make("search");
  v.data = {
    tasks: [{ id: "c1", customer: "Acme", title: "Import the zones", group: "needs", terminal: "t9", tags: [] }],
  };
  const of = (id) => PAGES.find((p) => p.id === id);
  v.listed = [
    { id: "u1", group: "Pull requests", title: "Change 1", sub: "acme/site #1", of: of("prs") },
    { id: "ACME-3", group: "Tickets", title: "Import all zones", sub: "ACME-3, To Do", of: of("jira") },
  ];
  v.past = {
    tasks: [
      {
        id: "c0",
        customer: "Acme",
        title: "Zones, first part",
        outcome: "Imported",
        ended: clock / 1000 - 99,
        created: 1,
      },
    ],
  };
  is(
    "search starts with the actions and the open tasks",
    [...new Set(v.finds().map((r) => r.group))],
    ["Actions", "Open tasks"],
  );
  for (const [q, want] of [
    ["zones", ["x-c1", "jira-ACME-3", "h-c0"]],
    ["ACME-3", ["jira-ACME-3"]],
    ["change 1", ["prs-u1"]],
    ["vpn", ["p-On-call"]],
    ["zzz", []],
  ]) {
    v.search.input.set_value(q);
    is(
      `search finds “${q}”`,
      v.finds().map((r) => r.id),
      want,
    );
    face(v);
  }
  v.search.input.set_value("zones");
  v.stepTo(1, cx);
  is("the arrows choose, Enter opens", v.chosen, 1);
  v.search.fire(cx);
  is("a ticket opens on its page", store["crew.page"]?.page + " " + store["crew.page"]?.more.show, "Jira ACME-3");

  // The second Escape of a fast double press must not reach the chat: whatever closes on the first starts the part that
  // holds it back, and goes on listening
  for (const role of ["page", "search", "settings"]) {
    v = make(role);
    keys.length = 0;
    if (role === "page") {
      store["crew.page"] = { page: "History", at: clock };
      node("crew-body").active = "crew-page";
    }
    v = new Crew();
    globalThis.role = role;
    v.init(
      {},
      {
        ...cx,
        spawn: (f) => {
          f(cx)?.catch?.((e) => {
            throw e;
          });
        },
      },
    );
    if (role === "page") {
      v.page = "History";
    }
    opened.length = 0;
    for (let i = 0; i < 20; i++) await null;
    const n = keys.length;
    for (const k of keys.splice(0)) k("esc");
    for (let i = 0; i < 50; i++) await null;
    is(
      `${role}: Escape is held back from the chat, and heard again`,
      [opened.map((o) => o.props.role), keys.length === n && n > 0],
      [["hold"], true],
    );
    await v.close?.(cx);
  }

  // Pages: one thing at the right, Escape first closes that
  v = make("page");
  v.page = "History";
  v.past = {
    tasks: [1, 2].map((n) => ({
      id: `u${n}`,
      customer: "Acme",
      title: `Task ${n}`,
      ask: "",
      outcome: "",
      state: "closed",
      created: clock / 1000 - 99,
      ended: clock / 1000 - n,
    })),
    mains: [],
  };
  is(
    "a page starts with its list alone",
    [Boolean(find(face(v), "item-close")), Boolean(find(face(v), "r-u1"))],
    [false, true],
  );
  press(face(v), "r-u1");
  is(
    "a click opens it beside the list",
    [Boolean(find(face(v), "item-close")), Boolean(find(face(v), "r-u2"))],
    [true, true],
  );
  v.wide = 700;
  is(
    "in a narrow window it covers the list",
    [Boolean(find(face(v), "item-close")), Boolean(find(face(v), "r-u2"))],
    [true, false],
  );
  is("Escape: the item, then the page", [v.esc(cx), Boolean(find(face(v), "r-u2")), v.esc(cx)], [true, true, false]);
  for (const p of ["Inbox", "History"])
    for (const wide of [560, 900, 1500]) {
      v = make("page", wide);
      v.page = p;
      let why = "";
      try {
        face(v);
      } catch (e) {
        why = e.message;
      }
      is(`${p}, empty, ${wide} wide`, why, "");
    }

  // One panel beside a tab, and the details never open by themselves
  v = make("top");
  node("crew-body").active = "crew-worker";
  node("crew-task").hidden = false;
  node("panel").hidden = true;
  press(face(v), "files");
  is(
    "Files take the place of the details",
    ran.map((a) => `${a[0]} ${a[1].id}`),
    ["layout.hide crew-task", "layout.show panel"],
  );
  v = make("top");
  v.data = { ...v.data, follow: [{ id: "i1", kind: "question", title: "Q", ask: "Q", options: [], links: [], ts: 1 }] };
  face(v);
  is("a new question opens no panel", ran.length, 0);

  // Colors
  const light = (h) => {
      const [r, g, b] = [1, 3, 5]
        .map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
        .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    },
    ratio = (a, b) => {
      const [x, y] = [light(a), light(b)].sort((p, q) => q - p);
      return (x + 0.05) / (y + 0.05);
    };
  for (const name of ["herdr-orchestra", "herdr-orchestra-light"]) {
    const c = JSON.parse(readFileSync(join(mod, `../../themes/${name}.json`), "utf8")),
      k = {
        ...c.colors,
        background: c.colors.background ?? c.background,
        foreground: c.colors.foreground ?? c.foreground,
      },
      low = [];
    for (const on of ["background", "chrome", "surface"])
      for (const [ink, least] of [
        ["foreground", 7],
        ["muted", 4.5],
        ["accent", 3],
        ["blocked", 4.5],
        ["working", 4.5],
      ])
        if (/^#\w{6}$/.test(k[on] ?? "") && /^#\w{6}$/.test(k[ink] ?? "") && ratio(k[ink], k[on]) < least)
          low.push(`${ink} on ${on} ${ratio(k[ink], k[on]).toFixed(1)}`);
    is(`${name}: text can be read`, low, []);
  }
  for (const m of ["orchestra", "orchestra-side"]) {
    const have = new Set(readdirSync(join(mod, "icons"))),
      miss = readdirSync(join(mod, "..", m))
        .filter((f) => f.endsWith(".js"))
        .flatMap((f) =>
          [...readFileSync(join(mod, "..", m, f), "utf8").matchAll(/icon\(t, "([\w-]+)"/g)].map((x) => x[1]),
        )
        .filter((n) => n !== "spinner" && !have.has(`${n}.svg`));
    is(`${m}: every icon is there`, [...new Set(miss)], []);
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
process.exit(bad ? 1 : 0);
