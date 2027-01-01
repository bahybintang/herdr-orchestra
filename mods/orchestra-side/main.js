// The sidebar: its top (part "top") and the tree of what runs (part "list"). Also the menus of a space, a tab and the
// project filter.
import { View, div } from "gpui-kit";
import { h_flex } from "gpui-base";
import { checking, layoutOptions, props, run, theme, updates, window } from "herdr";
import { SidebarMenu, leftByEscape } from "./menus.js";
import { Tree } from "./tree.js";
import { SIZE, button, icon, text } from "./ui.js";
import { fold, follow, hold, narrow } from "./util.js";

export default class CrewSide extends View {
  init(_props, cx) {
    const options = props();
    if (options?.menu) {
      this.menu = new SidebarMenu(options, cx);
      return;
    }
    this.part = options?.part ?? "list";
    if (this.part !== "list") return;
    this.tree = new Tree(cx, !checking());
    if (!checking())
      follow(cx, ["board", "costs"], (n, d) => {
        if (n === "costs") this.tree.costs = d;
        else this.tree.data = d;
      });
  }

  async close() {
    if (this.menu && leftByEscape()) hold();
  }

  top(t) {
    const w = window(),
      lights = w?.platform === "macos" && !w.fullscreen,
      { app = {}, mode } = updates() ?? {},
      update = app.ready || (app.available && !(mode === "auto" && app.downloading));
    // the window's own buttons fill it; the list below has the way back
    if (narrow()) return div().size_full().bg(t.chrome);
    return h_flex()
      .size_full()
      .pl(lights ? 80 : 12)
      .pr(12)
      .gap(6)
      .items_center()
      .bg(t.chrome)
      .child(
        button(t, "side-hide", "", () => fold(), {
          icon: "sidebar",
          kind: "quiet",
          small: true,
          tip: layoutOptions()?.sidebar_button === "hide" ? "Hide the sidebar" : "Only icons",
        }),
      )
      .child(text(t, "Orchestra").font_semibold())
      .child(div().flex_1())
      .when(Boolean(update), (el) =>
        el.child(
          h_flex()
            .id("update")
            .h(24)
            .px(8)
            .gap(6)
            .items_center()
            .rounded_full()
            .bg(`${t.accent}2e`)
            .text_size(SIZE.small)
            .font_medium()
            .text_color(t.foreground)
            .cursor_pointer()
            .tooltip("A new version of Herdr")
            .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
            .on_click(() => run("app.settings", { section: "updates" }))
            .child(icon(t, "download", 13, "foreground"))
            .child("Update"),
        ),
      );
  }

  render() {
    const t = theme();
    return this.menu
      ? this.menu.render(t)
      : this.part === "top"
        ? this.top(t)
        : this.tree
          ? this.tree.render(t)
          : div().size_full();
  }
}
