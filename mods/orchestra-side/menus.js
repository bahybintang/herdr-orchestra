// The menus of the sidebar and the top bar: a space, a tab, and the filter with every project and machine. Arrows move,
// Enter runs, Escape closes.
import { div } from "gpui-kit";
import { h_flex, v_flex, ScrollHandle } from "gpui-base";
import {
  closeOverlay,
  exec,
  keys,
  machines,
  openOverlay,
  panes,
  props,
  run,
  setShared,
  shared,
  spaces,
  window,
} from "herdr";
import { coreMachines, DEFAULT_COLOR, PALETTE, markFill, place } from "./spaces.js";
import { button, icon, letters, text } from "./ui.js";
import { WORK, hold, show, two } from "./util.js";

export function formatShortcut(keys, mac) {
  const labels = mac
    ? { control: "⌃", alt: "⌥", shift: "⇧", platform: "⌘", function: "Fn" }
    : { control: "Ctrl", alt: "Alt", shift: "⇧", platform: "Super", function: "Fn" };
  const modifier = new Map([
    ["ctrl", "control"],
    ["alt", "alt"],
    ["shift", "shift"],
    ["fn", "function"],
    ["cmd", "platform"],
    ["super", "platform"],
    ["win", "platform"],
    ["secondary", mac ? "platform" : "control"],
  ]);
  const keyLabels = new Map([
    ...Object.entries(labels),
    ["escape", "Esc"],
    ["pageup", "Page Up"],
    ["pagedown", "Page Down"],
  ]);
  const lowerAscii = (text) => text.replace(/[A-Z]/g, (letter) => letter.toLowerCase());

  return (keys ?? "")
    .split(/\p{White_Space}+/u)
    .filter(Boolean)
    .map((stroke) => {
      const parts = stroke.split("-");
      const held = new Set();
      let key;
      for (let i = 0; i < parts.length; i++) {
        const part = parts[i];
        const lower = lowerAscii(part);
        const mod = modifier.get(lower);
        if (mod) {
          held.add(mod);
        } else if (i === parts.length - 1) {
          if (/^[A-Z]$/.test(part)) held.add("shift");
          key = lower;
        } else if (parts[i + 1] === "" && stroke.endsWith("-")) {
          key = "-";
          break;
        } else if (parts[i + 1].length > 1 && parts[i + 1].startsWith(">")) {
          key = part;
          i++;
        } else {
          return stroke;
        }
      }
      // A modifier-only stroke presses the first held key in GPUI's priority order.
      if (key === undefined) {
        key = ["shift", "control", "alt", "platform", "function"].find((mod) => held.has(mod));
        if (key === undefined) return stroke;
        held.delete(key);
      }
      const first = [...key][0] ?? "";
      const label = keyLabels.get(key) ?? first.toUpperCase() + key.slice(first.length);
      return [
        ...Object.keys(labels)
          .filter((mod) => held.has(mod))
          .map((mod) => labels[mod]),
        label,
      ].join(mac ? "" : " ");
    })
    .join(", ");
}

// Herdr itself closes a menu on Escape. When nothing here closed it, it was that: see hold() in util.js.
let shutAt = 0;
const shut = () => {
  shutAt = Date.now();
  closeOverlay(props().overlay);
};
export const leftByEscape = () => Date.now() - shutAt > 500;

export class SidebarMenu {
  constructor(options, cx) {
    this.options = options;
    this.at = 0;
    this.colors = false;
    this.focus = cx.focus_handle();
    this.focus.focus();
    if (options.menu === "tab") return;
    if (options.menu !== "space") {
      this.scroll = ScrollHandle.new();
      cx.spawn(async (cx) => {
        try {
          this.coreMachines = await coreMachines();
          cx.notify();
        } catch {}
      });
      return;
    }
    const space = spaces().find((s) => s.id === options.space);
    const cwd = space && place(space, panes());
    if (!cwd) return;
    cx.spawn(async (cx) => {
      try {
        const on = space.machine;
        const [top, common] = await Promise.all([
          exec("git", ["rev-parse", "--path-format=absolute", "--show-toplevel"], { cwd, on }),
          exec("git", ["rev-parse", "--path-format=absolute", "--git-common-dir"], { cwd, on }),
        ]);
        if (top.code === 0 && common.code === 0) {
          this.git = common.stdout.replace(/\n$/, "") === `${top.stdout.replace(/\n$/, "")}/.git` ? "main" : "linked";
          cx.notify();
        }
      } catch {}
    });
  }

  // The projects: a click shows only that one in the list, its dots open its menu. Then the machines.
  scopeItems() {
    const close = () => shut(),
      sp = spaces(),
      at = sp.find((s) => s.id === shared("crew.scope"))?.id ?? null,
      active = sp.find((s) => s.active)?.machine ?? null,
      next = machinesFromSpaces(),
      colors = shared("space.colors") ?? {},
      set = (id) => () => {
        setShared("crew.scope", id);
        close();
      };
    for (const m of [
      ...new Set([...machines(), ...(this.coreMachines ?? [])].map((m) => m.name).filter(Boolean)),
    ].sort())
      if (!next.has(m)) next.set(m, null);
    return [
      { head: "Projects", label: "All projects", icon: "layers", checked: !at, action: set(null) },
      ...sp.map((s) => ({
        label: s.name,
        lead: (t) => letters(t, two(s.name), markFill(t, colors[s.id])),
        hint: s.machine ?? "",
        checked: s.id === at,
        action: set(s.id),
        more: () => {
          close();
          openOverlay({ mod: "orchestra-side", kind: "popup", width: 220, props: { menu: "space", space: s.id } });
        },
      })),
      {
        label: "New space",
        icon: "folder-plus",
        action: () => {
          close();
          run("space.new");
        },
      },
      ...[...next].map(([name, space], n) => ({
        head: n ? null : "Machines",
        separated: !n,
        label: name ?? "This computer",
        icon: name ? "server" : "laptop",
        checked: name === active,
        action: () => {
          close();
          if (space) run("space.select", { id: space.id });
          else run("space.new", { machine: name ?? "" });
        },
      })),
      {
        label: "Add machine",
        icon: "plus",
        action: () => {
          close();
          run("mod.open", { name: "orchestra-machine-add" });
        },
      },
      {
        label: "Manage machines",
        icon: "settings",
        action: () => {
          close();
          run("app.settings", { section: "machines" });
        },
      },
    ];
  }

  hint(name, id) {
    return formatShortcut(
      keys().find((b) => b.section === "global" && (b.action === name || b.action === `${name}:${id}`))?.keys,
      window()?.platform === "macos",
    );
  }

  tabItems() {
    const { tab: id, space } = this.options,
      w = spaces().find((s) => s.id === space),
      list = w?.tabs ?? [],
      at = list.findIndex((b) => b.id === id),
      pane = panes().find((p) => p.tab === id)?.pane,
      does = (label, pic, name, args, more) => ({
        label,
        icon: pic,
        hint: this.hint(name, id),
        action: () => {
          shut();
          run(name, args);
        },
        ...more,
      });
    return [
      does("Rename", "pencil", "tab.rename", { id }),
      ...(at > 0 ? [does("Move left", "chevron-left", "tab.move", { id, by: -1 })] : []),
      ...(at >= 0 && at < list.length - 1 ? [does("Move right", "chevron-right", "tab.move", { id, by: 1 })] : []),
      ...(pane
        ? [
            does("Split right", "columns-2", "pane.split", { direction: "right", pane }, { separated: true }),
            does("Split down", "rows-2", "pane.split", { direction: "down", pane }),
          ]
        : []),
      does("New tab", "plus", "tab.new", { space }),
      {
        label: `Project ${w?.name ?? ""}`,
        icon: "folder",
        separated: true,
        action: () => {
          shut();
          openOverlay({ mod: "orchestra-side", kind: "popup", width: 220, props: { menu: "space", space } });
        },
      },
      does("Close", "x", "tab.close", { id }),
    ];
  }

  spaceItems() {
    const { space: id } = this.options;
    const at = spaces().findIndex((s) => s.id === id),
      last = spaces().length - 1,
      step = (label, icon, index) => ({
        label,
        icon,
        action: () => {
          shut();
          run("space.move", { id, index });
        },
      });
    const command = (label, icon, name) => ({
      label,
      icon,
      hint: this.hint(name, id),
      action: () => {
        shut();
        run(name, { id });
      },
    });
    const worktree = (label, action) => ({
      label,
      icon: "git-branch",
      action: () => {
        shut();
        openOverlay({
          mod: "worktree",
          kind: "dialog",
          ...(action === "open" ? { width: 560, height: 480 } : { width: 440, height: 260 }),
          props: { space: id, action },
        });
      },
    });
    return [
      {
        label: "New tab",
        icon: "plus",
        action: () => {
          shut();
          run("tab.new", { space: id });
          show(WORK);
        },
      },
      command("Rename", "pencil", "space.rename"),
      ...(at > 0 ? [step("Move up", "chevron-up", at)] : []),
      ...(at >= 0 && at < last ? [step("Move down", "chevron-down", at + 2)] : []),
      ...(this.git ? [worktree("New worktree", "new"), worktree("Open worktree", "open")] : []),
      ...(this.git === "linked" ? [worktree("Remove worktree", "remove")] : []),
      {
        label: "Color",
        icon: "circle-dot",
        action: () => {
          this.colors = !this.colors;
          this.colorAt = -1;
        },
      },
      { ...command("Close", "x", "space.close"), separated: true },
    ];
  }

  chooseColor(token) {
    const id = this.options.space;
    if (spaces().some((s) => s.id === id))
      setShared("space.colors", { ...(shared("space.colors") ?? {}), [id]: token });
    shut();
  }

  render(t) {
    const menu =
      this.options.menu === "space"
        ? this.spaceItems()
        : this.options.menu === "tab"
          ? this.tabItems()
          : this.scopeItems();
    const selected = shared("space.colors")?.[this.options.space] ?? DEFAULT_COLOR;
    return v_flex()
      .id("sheet-side-menu")
      .track_focus(this.focus)
      .w_full()
      .min_h(0)
      .p(4)
      .bg(t.popover)
      .when(Boolean(this.scroll) && menu.length > 14, (el) =>
        el.h(420).overflow_y_scrollbar().mode("hover").track_scroll(this.scroll),
      )
      .on_key_down((e, cx) => {
        if (e.key === "escape") {
          if (this.colors) {
            this.colors = false;
            this.colorAt = -1;
          } else {
            shut();
            hold();
          }
        } else if (e.key === "up" || e.key === "down") {
          this.colorAt = -1;
          this.at = (this.at + (e.key === "down" ? 1 : menu.length - 1)) % menu.length;
          this.scroll?.scroll_to_item(this.at);
        } else if (this.colors && (e.key === "left" || e.key === "right")) {
          const count = PALETTE.length;
          this.colorAt =
            this.colorAt < 0
              ? e.key === "right"
                ? 0
                : count - 1
              : (this.colorAt + (e.key === "right" ? 1 : count - 1)) % count;
        } else if (e.key === "enter") {
          if (this.colors && this.colorAt >= 0) this.chooseColor(PALETTE[this.colorAt][0]);
          else menu[this.at]?.action();
        } else return;
        cx.stop_propagation();
        cx.notify();
      })
      .children(
        menu.flatMap((item, i) => {
          const color = item.label === "Color";
          const row = h_flex()
            .id(`menu-item-${i}`)
            .w_full()
            .min_h(28)
            .py(4)
            .pl(8)
            .pr(item.more ? 0 : 8)
            .gap(8)
            .rounded(4)
            .items_center()
            .flex_none()
            .role("menu_item")
            .when(i === this.at, (el) => el.bg(t.selected))
            .hover((s) => s.bg(t.selected))
            .cursor_pointer()
            .on_click((_e, cx) => {
              this.at = i;
              item.action();
              cx.notify();
            })
            .child(item.lead ? item.lead(t) : icon(t, item.icon, 16))
            .child(text(t, item.label).flex_1().min_w(0))
            .when(Boolean(item.hint), (el) => el.child(text(t, item.hint, "small", "dim").flex_none()))
            .when(Boolean(item.checked), (el) => el.child(icon(t, "check", 14, "foreground")))
            .when(color, (el) => el.child(icon(t, `chevron-${this.colors ? "down" : "right"}`, 14)))
            .when(Boolean(item.more), (el) =>
              el.child(
                button(t, `more-${i}`, "", item.more, {
                  icon: "more",
                  kind: "quiet",
                  small: true,
                  tip: "Rename, color, worktrees, close",
                }),
              ),
            );
          const head = item.head && text(t, item.head, "small", "muted").px(8).pt(6).pb(4);
          if (item.separated || head)
            return [
              v_flex()
                .w_full()
                .flex_none()
                .when(Boolean(item.separated), (el) => el.child(div().my(4).h(1).bg(t.border)))
                .children(head ? [head] : [])
                .child(row),
            ];
          if (!color || !this.colors) return [row];
          return [
            row,
            h_flex()
              .h(33)
              .px(6)
              .gap(3)
              .items_center()
              .children(
                PALETTE.map(([token, name], j) =>
                  h_flex()
                    .id(`swatch-${token}`)
                    .size(28)
                    .items_center()
                    .justify_center()
                    .rounded(5)
                    .tooltip(name)
                    .cursor_pointer()
                    .hover((s) => s.bg(t.hover))
                    .when(j === this.colorAt, (el) => el.bg(t.selected))
                    .on_click(() => this.chooseColor(token))
                    .child(
                      h_flex()
                        .size(16)
                        .items_center()
                        .justify_center()
                        .rounded(4)
                        .bg(markFill(t, token))
                        .when(token === selected, (el) => el.child(icon(t, "check", 11, "chrome"))),
                    ),
                ),
              ),
          ];
        }),
      );
  }
}

function machinesFromSpaces() {
  const result = new Map([[null, null]]);
  for (const space of spaces()) {
    const name = space.machine ?? null;
    if (!result.get(name) || space.active) result.set(name, space);
  }
  return result;
}
