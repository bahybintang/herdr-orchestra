// One Refresh for every page: the button says at once that it reads, stays so while the read runs, and ends in "Up to
// date" or the reason.
// A page says what it is made of: running(page) a read that somebody else started, stale(page) why it is old,
// readAt(page), readNow(page, cx) and nameOf(page).
import { h_flex } from "gpui-base";
import { checking, exec } from "herdr";
import { Base } from "./base.js";
import { R, icon } from "./ui.js";
import { clock, cut, oneLine, tell } from "./common.js";

const SHOWN = 3000,
  LEAST = 500; // ms: LEAST so that a read of a few ms is still seen

let calm = null; // Reduce Motion, asked once: Herdr does not pass it on
const readCalm = async () => {
  if (calm === null) {
    calm = false;
    try {
      calm =
        (
          await exec("defaults", ["read", "com.apple.universalaccess", "reduceMotion"], { timeout: 5000 })
        ).stdout.trim() === "1";
    } catch (_e) {
      /* not a Mac */
    }
  }
};

export class Reading extends Base {
  startReading(cx) {
    this.reads = {};
    if (!checking()) cx.spawn(readCalm);
  }
  running() {
    return null;
  }
  stale() {
    return null;
  }
  readAt() {
    return 0;
  }
  nameOf(page) {
    return page;
  }

  // A read by another program, as its file says: { pid, start, end }. While it says that a read runs, look now and then
  // whether that is still true: a read that was killed cannot say so.
  readState(f, cx) {
    if (!f?.start) return;
    if (this.fetching?.start === f.start && !f.end) {
      if (!this.fetching.end) this.fetching = f;
      return;
    } // known, and maybe already found dead
    this.fetching = f;
    if (f.end) return;
    cx.spawn(async (cx) => {
      for (let gone = 0; this.fetching?.start === f.start && !this.fetching.end; ) {
        await cx.sleep(3000);
        let o;
        try {
          o = await exec("kill", ["-0", String(f.pid)], { timeout: 5000 });
        } catch (_e) {
          continue;
        }
        gone = o.code === 0 ? 0 : gone + 1; // twice: it can have ended just now, and then the file says how
        if (gone > 1 && this.fetching?.start === f.start && !this.fetching.end) {
          this.fetching = { ...this.fetching, end: Date.now() / 1000, dead: true };
          cx.notify();
        }
      }
    });
  }

  reading(page = this.page) {
    return Boolean(this.reads[page]?.on || this.running(page));
  }
  // Why the page is not fresh: [reason, when it was last read], or null.
  unread(page = this.page) {
    const x = this.reads[page];
    // a later read that worked, by the clock or elsewhere, settles it
    if (x?.why && (this.readAt(page) || 0) * 1000 <= x.at) return [x.why, null];
    return this.stale(page);
  }

  // The line in the header.
  readLine(page = this.page) {
    if (this.reading(page)) return [`Loading ${this.nameOf(page)}…`, "muted"];
    const bad = this.unread(page);
    if (bad) return [`${bad[1] ? `Not updated since ${clock(bad[1])}. ` : ""}${bad[0]}`, "blocked"];
    const at = this.readAt(page);
    if (!at) return ["", "muted"];
    return [Date.now() / 1000 - at < 60 ? "Updated just now" : `Updated ${clock(at)}`, "muted"];
  }

  // A click. A second one while it runs does nothing: it runs already.
  refresh(cx) {
    const page = this.page;
    if (this.reading(page)) return;
    this.reads[page] = { on: true, why: null };
    cx.notify();
    cx.spawn(async (cx) => {
      const began = Date.now();
      let why;
      try {
        why = await this.readNow(page, cx);
      } catch (e) {
        why = oneLine(String(e?.message ?? e));
      }
      if (Date.now() - began < LEAST) await cx.sleep(LEAST);
      this.reads[page] = { on: false, why: why || null, ok: !why && !this.unread(page), at: Date.now() };
      const said = this.unread(page)?.[0];
      if (said) tell({ title: `${page} could not be refreshed`, body: cut(said, 220), level: "error" });
      cx.notify();
      cx.timer.after(SHOWN + 50, (cx) => cx.notify());
    });
  }

  ring(t, size = 16) {
    const el = icon(t, "spinner", size);
    return calm ? el : el.spin(900);
  }

  // The same size in every state, so that nothing beside it moves. The line below the search field says the same in
  // words.
  readButton(t, id, state, act) {
    const box = h_flex()
      .id(id)
      .flex_none()
      .size(32)
      .items_center()
      .justify_center()
      .rounded(R.control)
      .border(1)
      .border_color(t.input)
      .bg(t.raised)
      .role("button");
    if (state === "on") return box.accessibility_label("Loading, please wait").tooltip("Loading").child(this.ring(t));
    const [said, pic, tone] = {
      ok: ["Up to date. Refresh again", "check", "ansi2"],
      bad: ["Could not refresh. Try again", "circle-alert", "blocked"],
    }[state] ?? ["Refresh", "refresh", "muted"];
    return box
      .accessibility_label(said)
      .tooltip(said)
      .cursor_pointer()
      .hover((s) => s.bg(t.hover))
      .on_mouse_down("left", (_e, cx) => cx.stop_propagation())
      .on_click((_e, cx) => {
        cx.stop_propagation();
        act(cx);
        cx.notify();
      })
      .child(icon(t, pic, 16, tone));
  }
  refreshButton(t) {
    const x = this.reads[this.page],
      state = this.reading() ? "on" : this.unread() ? "bad" : x?.ok && Date.now() - x.at < SHOWN ? "ok" : "idle";
    return this.readButton(t, "refresh", state, (cx) => this.refresh(cx));
  }
}
