// The layout alone is only a picture of it: the work is done by the program `crew`, which a layout cannot bring. Until
// it is there, the chat and Settings say how to get it.
import { h_flex, v_flex } from "gpui-base";
import { home, readTextFile } from "herdr";
import { R, button, icon, text } from "./ui.js";

const PROMPT =
  "Add the crew orchestrator to my Herdr: clone https://github.com/bahybintang/herdr-orchestra and follow its SETUP.md for the module crew only.";
// Says it at once, and again when it changes.
export function whenThere(cx, say) {
  let was;
  cx.spawn(async (cx) => {
    for (;;) {
      const now = Boolean(await readTextFile(`${home()}/.crew/bin/crew`).catch(() => null));
      if (now !== was) say((was = now), cx);
      await cx.sleep(now ? 30000 : 2000);
    }
  });
}
export function setUp(t, self) {
  return v_flex()
    .w_full()
    .max_w(520)
    .gap(14)
    .child(
      text(
        t,
        "The layout is here. Its program is not yet: it starts a worker for each task, follows them and brings you their questions.",
        "body",
        "muted",
      ).w_full(),
    )
    .child(text(t, "Paste this to Claude Code, in any tab:", "body").w_full())
    .child(
      v_flex()
        .w_full()
        .p(14)
        .gap(12)
        .rounded(R.control)
        .border(1)
        .border_color(t.border)
        .bg(t.surface)
        .child(text(t, PROMPT).w_full())
        .child(
          h_flex()
            .w_full()
            .child(
              button(
                t,
                "setup-copy",
                self.copied ? "Copied" : "Copy",
                (cx) => {
                  cx.write_to_clipboard(PROMPT);
                  self.copied = true;
                  cx.notify();
                },
                { kind: "main" },
              ),
            ),
        ),
    )
    .child(
      h_flex()
        .w_full()
        .gap(8)
        .items_start()
        .child(icon(t, "clock", 14, "dim").mt(2))
        .child(
          text(
            t,
            "It asks you a few questions and says what it changes. This page goes away by itself when the program is there.",
            "small",
            "muted",
          )
            .flex_1()
            .min_w(0),
        ),
    );
}
