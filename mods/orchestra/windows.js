// Settings: only what Herdr Orchestra and its modules keep themselves. It opens over the window and has nothing of the
// other pages in it. Escape, the cross or a press beside it closes it.
import { div } from "gpui-kit";
import { h_flex, InputState } from "gpui-base";
import { checking, home, nextCommand, props, run, setShared, window } from "herdr";
import { Side } from "./side.js";
import { OPEN } from "./open.js";
import { sources } from "./pages.js";
import { path } from "./feeds.js";
import { setUp, whenThere } from "./setup.js";
import { button, rows, setting, text } from "./ui.js";
import { crew, cut, hold } from "./util.js";

// Herdr's own settings are not repeated here: they change with Herdr. The list has a way to each of its pages
// (`app.settings {section}`). Herdr does not tell which pages it has, so they stand here, and only here:
// one that is new there is found with the last row, and one that is gone opens its first page.
const HERDR = [
  [
    "look",
    "Look",
    "palette",
    [
      ["Layout and its options", "theme colors"],
      ["Light or dark", "appearance"],
      ["Zoom and fonts", "text size font"],
    ],
  ],
  ["keyboard", "Keyboard", "keyboard", [["Option key", "alt shortcuts"]], "macos"],
  ["machines", "Machines", "server", []],
  ["alerts", "Alerts", "bell", [["Sounds", "notifications"]]],
  ["updates", "Updates", "refresh", []],
  ["privacy", "Privacy", "shield", []],
  [null, "All Herdr settings", "app-window", []],
];

export class Windows extends Side {
  startWindow(cx) {
    this.page = "Settings";
    this.startPage(cx);
    this.tab = {};
    this.data = { tasks: [], inbox: [] };
    this.src = { errors: {}, at: {} };
    this.startQueues(cx);
    this.startRefresh(cx);
    this.typed = (_n, on) => {
      this.typing = on;
    };
    this.field_("search", "Search", () => false);
    this.search.input.on("change", (_e, cx) => cx.notify());
    this.startForms(checking() ? [] : this.formSources(), props()?.at ?? null);
    whenThere(cx, (there, cx) => {
      if (!there) this.set.sources = [];
      else if (this.there === false) this.startForms(this.formSources(), null);
      this.there = there;
      cx.notify();
    });
    OPEN.push(this);
    this.keys?.focus();
    if (!checking())
      cx.spawn(async (cx) => {
        for (;;)
          if ((await nextCommand()) === "esc" && OPEN.at(-1) === this) {
            if (this.numberBack(cx)) {
              /* the saved number is back, the window stays */
            } else if (this.menuAt) {
              this.menuAt = null;
              cx.notify();
            } else if (this.search.input.value()) {
              this.search.input.set_value("");
              cx.notify();
            } else {
              this.leave();
              hold();
            }
          }
      });
  }
  async close(cx) {
    const n = OPEN.indexOf(this);
    if (n >= 0) OPEN.splice(n, 1);
    setShared("crew.keys", Date.now());
    if (["search", "menu"].includes(this.role) && !this.left) hold();
    if (this.set) await this.flush(cx);
  }

  // ---- Settings: crew's own, and those of every other module that is on
  formSources() {
    const crew = `${home()}/.crew/bin/crew`,
      bin = ([a, ...b]) => [path(a), ...b];
    return [
      {
        id: "crew",
        title: "Crew",
        icon: "users",
        keeps: true,
        read: [crew, "settings", "--json"],
        save: [crew, "act", "crew", "-", "settings"],
      },
      ...sources()
        .filter((p) => p.settings)
        .sort((a, b) => (b.settings.with === "crew") - (a.settings.with === "crew"))
        .map((p) => ({
          id: p.id,
          title: p.settings.with === "crew" ? "Crew" : p.title,
          icon: p.icon,
          read: bin(p.settings.read),
          save: bin(p.settings.save),
        })),
    ];
  }
  // A list of names: each with its own remove button, and a menu that finds the next one. Saved at once.
  finder(f, x) {
    const s = f.inputs[x.key];
    s.find = this.watch(`${f.id}|${x.key}`, InputState.new({ value: "", placeholder: x.find ?? "Find" }));
    s.find.on("change", (_e, cx) => cx.notify());
    s.find.on("submit", (_e, cx) => {
      const r = this.toAdd(f, x)[0];
      if (r && s.find.value().trim()) {
        this.menuAt = null;
        this.addName(f, x, r[0]);
      }
      cx.notify();
    });
  }
  toAdd(f, x) {
    const s = f.inputs[x.key],
      have = new Set(s.pick.split("\n").map((v) => v.toLowerCase())),
      q = s.find.value().trim().replace(/\s+/g, " "),
      low = q.toLowerCase(),
      name = (v) => x.names[v] ?? v;
    const out = x.known
      .filter((v) => !have.has(v.toLowerCase()) && name(v).toLowerCase().includes(low))
      .slice(0, 8)
      .map((v) => [v, name(v), null]);
    return q && x.free && !have.has(low) && !out.some(([, n]) => n.toLowerCase() === low)
      ? [...out, [low, `Add “${cut(q, 40)}”`, x.free]]
      : out;
  }
  addName(f, x, v) {
    const s = f.inputs[x.key];
    s.find.set_value("");
    this.put(f, x, [...s.pick.split("\n").filter(Boolean), v].join("\n"));
  }
  listOf(t, f, x, id, more, off) {
    const s = f.inputs[x.key],
      all = s.pick.split("\n").filter(Boolean),
      found = this.menuAt === `c-${id}` ? this.toAdd(f, x) : [];
    const kind = (v) => x.kinds?.[v] ?? x.free ?? "Not known";
    const add = this.menuButton(
      t,
      `c-${id}`,
      "Add",
      [
        {
          id: "find",
          el: div()
            .w_full()
            .p(4)
            .child(this.input(t, id, s.find).w_full()),
        },
        ...found.map(([v, label, sub]) => ({ id: v, label, sub, act: () => this.addName(f, x, v) })),
        ...(found.length ? [] : [{ head: "Nothing to add with this name" }]),
      ],
      {
        icon: "plus",
        off,
        width: 280,
        anchor: "top_right",
        opened: () => {
          s.find.set_value("");
          s.find.focus();
        },
      },
    );
    const line = (v, n) =>
      h_flex()
        .id(`l-${id}-${n}`)
        .w_full()
        .h(32)
        .pl(12)
        .pr(4)
        .gap(8)
        .items_center()
        .child(
          text(t, x.names[v] ?? v)
            .min_w(0)
            .truncate(),
        )
        .child(
          div()
            .flex_1()
            .children(kind(v) ? [text(t, kind(v), "small", "muted")] : []),
        )
        .child(
          button(t, `rm-${id}-${n}`, "", () => this.put(f, x, all.filter((o) => o !== v).join("\n")), {
            icon: "close",
            kind: "quiet",
            small: true,
            off,
            tip: "Remove",
            name: `Remove ${x.names[v] ?? v}`,
          }),
        );
    return setting(t, `s-${id}`, x.label, x.help, add, {
      ...more,
      below: all.length ? rows(t, all.map(line)) : text(t, "None", "small", "muted"),
    });
  }
  onScreen() {
    return OPEN.includes(this);
  }
  ownPages() {
    return this.there === false ? [["setup", "Set up", "wrench", "Herdr Orchestra", [], (t) => setUp(t, this)]] : [];
  }
  // Herdr's window opens over this one, in the same size and place. This one stays as it is below it, with what is
  // typed, and is there again when that one closes.
  outPages() {
    const os = window()?.platform;
    return HERDR.filter((x) => !x[4] || !os || x[4] === os).map(([section, title, pic, words]) => [
      `herdr-${section ?? "all"}`,
      title,
      pic,
      "Herdr",
      words,
      null,
      () => run("app.settings", section ? { section } : {}),
    ]);
  }
}
