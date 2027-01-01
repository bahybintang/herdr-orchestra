// Crew's own: moving through its window, and talking with `crew`. What is not about crew is in common.js.
import { div } from "gpui-kit";
import {
  exec,
  focused,
  home,
  layout,
  layoutOptions,
  openOverlay,
  panes,
  readTextFile,
  run,
  setShared,
  shared,
  watchFolder,
} from "herdr";
import { find, oneLine, tell } from "./common.js";
export * from "./common.js";

// What a task's state is called, its color and its icon: the same in the sidebar, the top bar, the details and the
// lists.
export const LOOK = {
  needs: ["Needs you", "ansi5", "circle-question-mark"],
  working: ["Working", "ansi4", "loader-circle"],
  review: ["Done", "ansi2", "circle-check"],
  queued: ["Queued", "muted", "circle-dashed"],
  idle: ["Idle", "muted", "clock"],
};

// The sidebar is wide, or only icons (the window's own buttons need 76), or hidden. What its button does is an option
// of the layout. The width of before comes back.
const RAIL = 76,
  FOOT = [80, 292];
export const narrow = () => (find(layout(), "sidebar")?.size?.px ?? 999) < 212; // the seven icons in a row need that
export const fold = () => {
  if (find(layout(), "sidebar")?.hidden) {
    run("layout.show", { id: "sidebar" });
    return;
  }
  const px = find(layout(), "sidebar")?.size?.px ?? 296,
    slim = narrow();
  if (!slim) setShared("crew.sidebar", px);
  if (!slim && layoutOptions()?.sidebar_button === "hide") {
    run("layout.hide", { id: "sidebar" });
    return;
  }
  run("layout.resize", { id: "sidebar", px: slim ? (shared("crew.sidebar") ?? 296) : RAIL });
};
// The icons at the bottom stand in a row or in a column, also after the edge was dragged.
export const fitFoot = () => {
  const px = FOOT[narrow() ? 1 : 0],
    now = find(layout(), "sidebar-foot")?.size?.px;
  if (now && now !== px) run("layout.resize", { id: "sidebar-foot", px });
};

// ---- moving through the window. The main area shows one of three: the orchestrator's chat, a tab, or a page. A page
// remembers where it was opened from.
// crew's own pages share one block. The page of another module is a block of its own, named page-<id>; the recorder
// puts it there.
export const HOME = "crew-home",
  WORK = "crew-worker",
  PAGE_ = "crew-page";
export const view = () => find(layout(), "crew-body")?.active ?? WORK;
export const show = (child) => {
  if (view() !== child) run("layout.select", { stack: "crew-body", child });
};
export const go = (x) => {
  if (x.terminal) run("agent.focus", { terminal: x.terminal });
  show(WORK);
};
export const toMain = (m) => {
  show(HOME);
  if (m?.terminal) run("pane.focus", { terminal: m.terminal });
};
// The shortcut and the button in the line under the chat: to the orchestrator, and from there back to the tab.
export const flipMain = (m) => {
  if (view() === HOME) {
    show(WORK);
    typeIn(WORK);
  } else toMain(m);
};
const isPage = (v) => v === PAGE_ || v.startsWith("page-"),
  blockOf = (page) => {
    const l = shared("crew.pages");
    return (Array.isArray(l) ? l : []).find((p) => p.title === page)?.block ?? PAGE_;
  };
export const pageAt = () => (isPage(view()) ? (shared("crew.page")?.page ?? null) : null);
export const openPage = (page, more = {}) => {
  if (pageAt() === page && !Object.keys(more).length) return back(); // its icon again: back to where it was opened from
  if (!isPage(view())) setShared("crew.back", view());
  setShared("crew.page", { page, more, at: Date.now() });
  show(blockOf(page));
};
export const back = () => {
  const to = shared("crew.back") === HOME ? HOME : WORK;
  show(to);
  typeIn(to);
};
// The keyboard goes to the terminal of that view.
export const typeIn = (to = view()) => {
  const main = find(layout(), "chat")?.content?.terminal,
    pane = panes().find((p) => p.focused)?.pane ?? focused()?.pane;
  if (to === HOME && main) run("pane.focus", { terminal: main });
  else if (to === WORK && pane) run("pane.focus", { pane });
};

// After Escape closed something the keyboard is the terminal's again at once. The second press of a fast double Escape
// would then stop Claude's answer or open its rewind.
// So an unseen part (role "hold" in main.js) keeps Escape away from it for a moment; any other key goes through.
export const HOLDER = {
    mod: "orchestra",
    kind: "popup",
    width: 1,
    height: 1,
    at: { x: 0, y: 0 },
    frame: "none",
    props: { role: "hold" },
  },
  hold = () => openOverlay(HOLDER);

// What a tab is called: its task, the name the user gave it, or what runs in it.
const clean = (s) => (s ?? "").replace(/^[^\p{L}\p{N}\p{Ps}\p{Pi}~/]+/u, "").trim();
export const tabName = (tab, ps, tasks) => {
  const x = tasks.find((x) => x.terminal && ps.some((p) => p.terminal === x.terminal));
  if (x && !tab.named) return x.title;
  const p = ps[0],
    title = clean(p?.title);
  return tab.named
    ? tab.name
    : (x?.title ?? (p?.program?.agent && title && title !== "Claude Code" ? title : (p?.program?.name ?? "Terminal")));
};

export const place = (p) => {
  const parts = (p ?? "").replace(home(), "~").split("/");
  return parts.length > 3 ? `…/${parts.slice(-2).join("/")}` : parts.join("/");
};
export const model = (m) =>
  m
    ? m
        .replace(/^claude-/, "")
        .replace(/-(\d+)-(\d+)$/, " $1.$2")
        .replace(/^./, (c) => c.toUpperCase())
    : null;
export const quiet = (x) => x.group === "working" && x.wrote && Date.now() / 1000 - x.wrote > 1200;

export const badge = (t, kind) => {
  const [n, c] = LOOK[kind];
  return div()
    .flex_none()
    .h(18)
    .px(6)
    .rounded(4)
    .bg(`${t[c]}24`)
    .text_size(11)
    .font_medium()
    .line_height("18px")
    .text_color(t[c])
    .child(n);
};

export async function readView(name) {
  try {
    return JSON.parse(await readTextFile(`${home()}/.crew/view/${name}.json`));
  } catch (_e) {
    return null;
  }
}
// Reads the named views now, whenever the recorder writes, and every half minute for ages.
export function follow(cx, names, got) {
  const load = async (cx) => {
    for (const n of names) {
      const d = await readView(n);
      if (d) got(n, d);
    }
    cx.notify();
  };
  cx.spawn(load);
  cx.timer.every(30000, (cx) => cx.spawn(load));
  cx.spawn(async (cx) => {
    for (;;) {
      try {
        await watchFolder(`${home()}/.crew/view`);
      } catch (_e) {
        await cx.sleep(3000);
      }
      await load(cx);
    }
  });
  return (cx) => cx.spawn(load);
}
export function crew(args, cx, title, said) {
  cx.spawn(async (cx) => {
    let r;
    try {
      r = await exec(`${home()}/.crew/bin/crew`, args, { timeout: 120000 });
    } catch (e) {
      r = { code: 1, stderr: String(e), stdout: "" };
    }
    if (r.code !== 0) tell({ title: `Could not do it: ${title}`, body: oneLine(r.stderr || r.stdout), level: "error" });
    else if (said) tell({ title: said });
    cx.notify();
  });
}
export const branchOf = (terminal) => panes().find((p) => p.terminal === terminal)?.branch;

// A task's id, quiet: the name the orchestrator and `crew` use for it.
export const tid = (t, id, size = 11) => div().flex_none().text_size(size).text_color(t.muted).child(id);
