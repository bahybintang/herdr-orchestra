// What every page can do: ask before it does something, menus and fields, formatted text, and one action at a time.
import { View, div } from "gpui-kit";
import { h_flex, v_flex, InputState, ScrollHandle, TextView } from "gpui-base";
import { closeOverlay, exec, home, notify, props, settings } from "herdr";
import {
  SIZE,
  WAIT,
  area,
  bare,
  button,
  composer,
  field,
  heading,
  icon,
  menu,
  note,
  searchField,
  select,
  sendButton,
  text,
  under,
} from "./ui.js";
import { fillOf, initials, noPictures, oneLine } from "./common.js";

export class Base extends View {
  init(_props, _cx) {
    this.over = props()?.overlay; // kept: when another view calls leave(), props() are those of that view
    this.armed = null;
    this.menuAt = null;
    this.focus_ = null;
    this.scroll = ScrollHandle.new();
    this.busy = null;
    this.wanted = [];
    this.loads = [];
  }
  // wanted: one after the other, never while the page draws. loads: what an open item shows, which never waits behind
  // an action.
  startQueues(cx) {
    for (const q of ["wanted", "loads"])
      cx.spawn(async (cx) => {
        for (;;) {
          const job = this[q].shift();
          if (job) {
            await job(cx);
            cx.notify();
          } else await cx.sleep(120);
        }
      });
  }

  // Out of here: a window closes. A page that stands in a layout says itself where it goes.
  leave() {
    this.left = true;
    if (this.over) closeOverlay(this.over);
  }

  // One action at a time. A click that comes in between is not kept, so it must say so.
  wait() {
    notify({
      title: "Not done yet",
      body: `“${this.busy}” is still running. Click again when it is finished.`,
      level: "error",
    });
    return false;
  }
  // Runs a program for the user's second click. then.ok gets its JSON and returns what to say (null: nothing),
  // then.said only says it, then.bad gets the reason,
  // then.quiet: the page says it already, then.always runs at the end.
  runs(argv, label, then = {}) {
    if (this.busy) return this.wait();
    this.busy = label;
    (then.now ? this.loads : this.wanted).push(async (cx) => {
      let o, said;
      try {
        o = await exec(argv[0], argv.slice(1), { timeout: then.timeout ?? 100000 });
      } catch (e) {
        o = { code: 1, stderr: String(e), stdout: "" };
      }
      this.busy = null;
      this.quick = false;
      const why = o.code === 0 ? null : oneLine(o.stderr || o.stdout) || "no reason given";
      then.first?.();
      if (why) then.bad?.(why);
      else if (then.ok) {
        try {
          said = then.ok(JSON.parse(o.stdout), cx);
        } catch (_e) {
          said = `${label}: done`;
        }
      } else said = then.said?.(oneLine(o.stdout)) ?? `${label}: done`;
      if (then.quiet?.()) {
        /* the page says it */
      } else if (why) notify({ title: `Could not do it: ${label}`, body: why, level: "error" });
      else if (said) notify({ title: said });
      then.always?.(cx);
    });
  }

  zoom() {
    return settings()?.zoom ?? 1;
  }

  // `more`: true for the one main button of a view, or what ui.js button() takes.
  button(t, id, label, action, more) {
    return button(t, id, label, action, more === true ? { kind: "main" } : more || {});
  }

  // Does this one wait for its second click? What ui.js draws for it: false, "set" or "runs".
  asks(id) {
    return this.armed === id && (this.burns ? "runs" : "set");
  }
  // The first click asks, a second within four seconds does it. A double-click is one click: what comes in the first
  // 0.6 s does not count.
  arm(id, cx, action) {
    const now = Date.now();
    if (this.armed === id) {
      if (now - this.armedAt < 600) return;
      this.armed = null;
      action(cx);
      return;
    }
    this.armed = id;
    this.armedAt = now;
    this.burns = false;
    cx.timer.after(50, (cx) => {
      if (this.armed !== id || this.armedAt !== now) return;
      this.burns = true; // the bar is drawn full first, then it shrinks
      cx.notify();
    });
    cx.timer.after(WAIT, (cx) => {
      if (this.armed === id && this.armedAt === now) {
        this.armed = null;
        cx.notify();
      }
    });
  }
  // The button keeps its text and width; what the second click does stands below it. `always`: also while something
  // else is still running.
  twice(t, id, label, sure, action, more) {
    const o = more === true ? { kind: "main" } : more || {},
      asks = this.asks(id);
    if ((this.busy || this.frozen) && !o.always) return button(t, id, label, action, { ...o, off: true });
    return under(
      id,
      button(t, id, label, (cx) => this.arm(id, cx, action), { ...o, asks }),
      asks && note(t, sure, o.kind === "danger"),
      null,
    );
  }

  // A button that cannot work now. The reason stands near it.
  dead(t, label, more = {}) {
    return button(t, `off-${label}`, label, () => {}, { ...more, off: true });
  }

  // A button that opens a list. A row with `sure` asks for a second click; the others work at once.
  menuButton(t, id, label, list, more = {}) {
    const open = this.menuAt === id,
      shut = (cx) => {
        this.menuAt = null;
        this.armed = null;
        this.shutAt = [id, Date.now()];
        cx.notify();
      };
    const items = open
      ? list.map((r) =>
          !r || r.el
            ? r
            : {
                ...r,
                arm: `${id}-${r.id}`,
                act: (cx) => {
                  const go = (cx) => {
                    shut(cx);
                    r.act(cx);
                  };
                  if (r.sure) this.arm(`${id}-${r.id}`, cx, go);
                  else go(cx);
                },
              },
        )
      : [];
    return under(
      id,
      button(
        t,
        id,
        label,
        () => {
          const same = this.shutAt?.[0] === id && Date.now() - this.shutAt[1] < 300;
          this.menuAt = open || same ? null : id;
          this.armed = null;
          if (this.menuAt) more.opened?.();
        },
        { ...more, on: open, off: more.off || this.busy || this.frozen },
      ),
      open && menu(t, `${id}-menu`, items, (arm) => this.asks(arm), more.width),
      (cx) => shut(cx),
      more.anchor,
    );
  }

  // One of five or more.
  pickOne(t, id, options, at, pick, more = {}) {
    return select(t, id, options, at, this.menuAt === id, {
      pick,
      off: this.busy || this.frozen,
      flip: (open) => {
        const same = this.shutAt?.[0] === id && Date.now() - this.shutAt[1] < 300;
        if (!open) this.shutAt = [id, Date.now()];
        this.menuAt = open && !same ? id : null;
      },
      ...more,
    });
  }

  // Which field has the keyboard, so that every one of them shows it.
  watch(name, input) {
    input.on("focus", (_e, cx) => {
      this.focus_ = name;
      this.typed?.(name, true);
      cx?.notify();
    });
    input.on("blur", (_e, cx) => {
      if (this.focus_ === name) this.focus_ = null;
      this.typed?.(name, false);
      cx?.notify();
    });
    return input;
  }
  input(t, name, input, more = {}) {
    return field(t, input, { focus: this.focus_ === name, ...more });
  }
  area(t, name, input, h) {
    return area(t, input, h, { focus: this.focus_ === name });
  }

  // A one-line message field: Enter or the button sends, then it empties.
  field_(name, placeholder, send) {
    const input = InputState.new({ value: "", placeholder });
    const fire = (cx) => {
      const text = input.value().trim();
      if (text && send(text, cx) !== false) input.set_value("");
      cx.notify();
    };
    input.on("submit", (_e, cx) => fire(cx));
    this.watch(name, input);
    let had = false;
    input.on("change", (_e, cx) => {
      const has = Boolean(input.value().trim());
      if (has !== had) {
        had = has;
        cx.notify();
      }
    }); // Send works only with a text
    this[name] = { input, fire };
  }
  // The one filter of the Inbox, PRs, Jira and History: the same field and the same text, found anywhere in what a row
  // says.
  filterBox(t) {
    return div()
      .w_full()
      .flex_none()
      .on_mouse_down("left", (_e, cx) => {
        this.finding = true;
        this.typing = false;
        cx?.notify();
      })
      .child(searchField(t, this.search.input, { focus: this.finding || this.focus_ === "search" }));
  }
  query() {
    return this.search.input.value().trim().toLowerCase();
  }
  hit(...said) {
    const q = this.query();
    return !q || said.join(" ").toLowerCase().includes(q);
  }
  // A message of one line in the box that every page has. `left` stands below the text: what it is for, or what else
  // can be done.
  box_(t, name, left, label = "Send") {
    const f = this[name];
    return composer(
      t,
      this.focus_ === name,
      bare(t, f.input),
      left,
      sendButton(t, `${name}-send`, (cx) => f.fire(cx), !f.input.value().trim(), label),
    ).on_mouse_down("left", () => {
      if (this.finding !== undefined) {
        this.typing = true;
        this.finding = false;
      }
    });
  }

  link(t, id, l) {
    return h_flex()
      .id(id)
      .w_full()
      .gap(8)
      .items_center()
      .cursor_pointer()
      .on_click((_e, cx) => {
        cx.stop_propagation();
        exec("open", [l.replace(/^~/, home())]);
      })
      .child(icon(t, "link", 14))
      .child(
        div()
          .flex_1()
          .min_w(0)
          .truncate()
          .text_size(SIZE.small)
          .text_color(t.ansi4)
          .hover((s) => s.underline())
          .child(l.replace(/^https?:\/\//, "")),
      );
  }

  section(t, name, ...body) {
    return v_flex().w_full().flex_none().gap(6).child(heading(t, name)).children(body);
  }
  // Formatted text. The id follows the text, so another item never shows the last one's.
  md(t, id, text, size = SIZE.body) {
    return div()
      .w_full()
      .flex_none()
      .text_size(size)
      .line_height(`${Math.round(size * 1.55)}px`)
      .text_color(t.foreground)
      .child(TextView.markdown(`${id}-${text.length}`, noPictures(text)).raw_html(false).selectable(true));
  }
  avatar(name, size = 28, fill) {
    return h_flex()
      .size(size)
      .flex_none()
      .rounded_full()
      .bg(fill ?? fillOf(name))
      .items_center()
      .justify_center()
      .text_size(size * 0.38)
      .font_semibold()
      .text_color("#ffffff")
      .child(initials(name));
  }
  say(t, s, tone) {
    return text(t, s, "body", tone).w_full();
  }
}
