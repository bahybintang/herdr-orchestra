// Refresh on the Inbox: seen at once, one read at a time, and a clear end. Also a read that someone else started, one
// that fails, and one that dies.
// Only Herdr and its drawing library are stand-ins. Run: node crew/tests/refresh.mjs [mod folder]
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const mod = process.argv[2] ?? fileURLToPath(new URL("../../mods/orchestra", import.meta.url)),
  dir = mkdtempSync(join(tmpdir(), "refresh-"));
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
for (const n of ["exec", "home", "notify", "readTextFile", "props", "checking", "shared", ""]) used.delete(n);
put(
  "herdr",
  `export const calls = [], notes = [], files = {}, held = []; export const exec = (c, a) => { calls.push([c, ...a].join(" ")); if (c === "defaults") return Promise.resolve({ code: 0, stdout: files.calm ?? "0", stderr: "" }); return new Promise((ok, no) => held.push({ what: a.join(" "), ok, no })); }, home = () => "/home", notify = (n) => { notes.push(n); return "n"; }, readTextFile = async (p) => { const n = p.split("/").pop(); if (!(n in files)) throw new Error("none"); return JSON.stringify(files[n]); };
const none = () => ({}), props = () => ({ role: globalThis.role ?? "page" }), checking = () => false, shared = (k) => k === "crew.pages" ? [{ id: "slack", title: "Slack", hidden: true, rows: { file: "s", inbox: true } }, { id: "prs", title: "PRs", rows: { file: "p" } }, { id: "jira", title: "Jira", rows: { file: "j", inbox: true } }] : undefined;
export { props, checking, shared, ${[...used].map((n) => `none as ${n}`).join(", ")} };`,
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
  const { default: Crew } = await import(pathToFileURL(join(dir, "crew", "main.js"))),
    { calls, notes, files, held } = await import(pathToFileURL(join(dir, "node_modules", "herdr", "i.js")));
  const fresh = (more = {}) => ({ at: { jira: now(), prs: now(), slack: now(), usage: now() }, errors: {}, ...more });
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
  const node = (v, id) => all(v.sheet(t).node).find((n) => n.id === id),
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
    const v = make("Inbox");
    is("before", [button(v), line(v)], ["Refresh", `Updated ${new Date(clock - 6e5).toTimeString().slice(0, 5)}`]);
    click(v);
    is("seen in the same moment", [button(v), line(v).startsWith("Loading")], ["Loading…", true]);
    is(
      "it has a ring",
      all(node(v, "refresh")).some((n) => n.attrs.spin === 900),
      true,
    );
    click(v);
    click(v);
    is("more clicks start nothing", [fetches(), node(v, "refresh").click], [1, null]);
    v.page = "History";
    is("History has no Refresh, it is always live", node(v, "refresh"), undefined);
    v.page = "Inbox";
    clock += 20000;
    await end({ code: 0 });
    is("a clear end", [button(v), line(v), notes.length], ["Up to date", "Updated just now", 0]);
    clock += 3100;
    is("and back", button(v), "Refresh");
    is("a redraw is planned for that", later.at(-1)?.[0], 3050);
  }
  {
    const v = make("Inbox");
    click(v);
    await end(
      { code: 1, stderr: "Could not read Slack: rate limited" },
      fresh({ errors: { slack: "rate limited" }, at: { jira: now(), slack: now() - 3600 } }),
    );
    is(
      "a failure says why, and how old the page is",
      [button(v), line(v)],
      [
        "Try again",
        `Not updated since ${new Date(clock - 36e5).toTimeString().slice(0, 5)}. Could not load Slack: rate limited`,
      ],
    );
    is("and one toast", [notes.length, notes[0]?.body], [1, "Could not load Slack: rate limited"]);
    clock += 60000;
    is("it does not go away by itself", button(v), "Try again");
    v.wide = 700;
    is(
      "a narrow window shows the reason under the header",
      all(v.sheet(t).node).filter((n) => n.texts.some((x) => x.includes("rate limited"))).length,
      1,
    );
    held.length = 0;
    click(v);
    is("try again reads again", [button(v), fetches()], ["Loading…", 2]);
    await end({ code: 0 });
    is("and settles it", button(v), "Up to date");
  }
  {
    const v = make("Inbox", fresh({ errors: { jira: "no site" }, at: { jira: now() - 60, slack: now() } }));
    is(
      "a module that brings items here counts too, by its own name",
      line(v).endsWith("Could not load Jira: no site"),
      true,
    );
  }
  {
    const v = make("Inbox");
    click(v);
    await end({ code: 1, stderr: "Could not read PRs: no" }, fresh({ errors: { prs: "no" } }));
    is("a failure of one that brings nothing here does not show", [button(v), notes.length], ["Up to date", 0]);
  }
  {
    const v = make("Inbox", fresh({ at: { slack: now() - 5 } }));
    is("a module that was not read yet does not make the page old", line(v), "Updated just now");
  }
  {
    const v = make("Inbox");
    click(v);
    held[0].no(new Error("timed out"));
    await turn();
    is(
      "a read that never came back is no endless ring",
      [button(v), line(v).includes("timed out"), notes.length],
      ["Try again", true, 1],
    );
    clock += 1000;
    v.src = fresh();
    is("a later read by the clock settles it", [button(v), line(v)], ["Refresh", "Updated just now"]);
  }
  {
    const v = make("Inbox");
    click(v);
    await end({ code: -9 }, fresh({ at: { jira: now() - 300, slack: now() - 300 } }), {
      start: now(),
      end: null,
      only: null,
      now: "jira",
    });
    is(
      "a read that was killed shows at once",
      [button(v), line(v)],
      ["Try again", "The read did not finish: no reason given"],
    );
  }
  {
    const v = make("Inbox"),
      f = { pid: 9, start: now() - 5, end: null, only: null, now: "jira" },
      look = async (code) => {
        clock += 3000;
        sleeps.splice(0).forEach((s) => s.ok());
        await turn();
        held.splice(0).forEach((h) => h.ok({ code, stdout: "", stderr: "" }));
        await turn();
      };
    v.readState(f, cx);
    is("a read of someone else", button(v), "Loading…");
    await look(0);
    await look(0);
    v.readState({ ...f, now: "slack" }, cx);
    is("still runs", [button(v), line(v)], ["Loading…", "Loading Slack…"]);
    is("it looks at that program only", calls.at(-1), "kill -0 9");
    await look(1);
    is("gone once can be its end", button(v), "Loading…");
    await look(1);
    is("gone twice: it was killed", [button(v), line(v).includes("stopped half-way")], ["Try again", true]);
    v.readState({ ...f }, cx);
    is("the same old file does not bring it back", button(v), "Try again");
    v.readState({ ...f, start: now(), end: now() + 1 }, cx);
    v.src = fresh();
    is("the next one does", button(v), "Refresh");
  }
  {
    const v = make("Inbox");
    v.fetching = { start: now() - 12, end: null, only: null, now: "prs" };
    is("a read by the clock shows too", [button(v), line(v)], ["Loading…", "Loading PRs…"]);
    click(v);
    is("and needs no second one", fetches(), 0);
    v.fetching = { start: now() - 12, end: now() };
    v.src = fresh();
    is("its end is quiet", [button(v), line(v)], ["Refresh", "Updated just now"]);
    v.src = fresh({ at: { jira: now() - 500, slack: now() - 500 } });
    v.fetching = { start: now() - 200, end: null, only: null, now: "jira" };
    is(
      "one that died says so and can be started again",
      [button(v), line(v).includes("The last read stopped half-way")],
      ["Try again", true],
    );
    click(v);
    is("again", fetches(), 1);
  }
  {
    const v = make("Inbox");
    v.fetching = { start: now(), end: null, only: "prs", now: "prs" };
    is("a read of pull requests only is not this page's", button(v), "Refresh");
    v.fetching = { ...v.fetching, only: "jira", now: "jira" };
    is("one of Jira only is", button(v), "Loading…");
  }
  {
    const v = make("Inbox");
    v.reads.Inbox = { on: true };
    const n = node(v, "refresh");
    is(
      "a screen reader hears it",
      [n.attrs.role, n.attrs.accessibility_label, node(v, "read-line").attrs.role],
      ["button", "Loading, please wait", "status"],
    );
    const w = n.attrs.w;
    v.reads = {};
    is("the width does not change", node(v, "refresh").attrs.w, w);
  }
  {
    const v = make("Inbox");
    files.calm = "1";
    const { Refresh } = await import(pathToFileURL(join(dir, "crew", "refresh.js")) + "?calm");
    const x = new Refresh();
    x.startRefresh(cx);
    await turn();
    is("with Reduce Motion the ring stands still", x.ring(t).node.attrs.spin, undefined);
    void v;
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
console.log(bad ? `${bad} wrong` : "all right");
process.exit(bad ? 1 : 0);
