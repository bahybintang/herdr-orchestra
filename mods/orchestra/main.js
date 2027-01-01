// Crew: everything of the window that is not a terminal and not the sidebar's list. Reads ~/.crew/view/*.json (written
// by the crew recorder) and runs `crew` for the buttons.
// Roles, one per block of layouts/herdr-orchestra.json: top (the bar over everything), line (under the orchestrator's
// chat), side (the room beside it), board (the details at the right),
// panel (the head of Files and Changes), start (in the place of the chat until the first one runs), pane (under each
// terminal of a tab), foot (the icons at the sidebar's bottom), page (the pages). As a window: settings. As a menu:
// menu.
import { div } from "gpui-kit";
import { v_flex } from "gpui-base";
import {
  checking,
  focused,
  home,
  layout,
  nextCommand,
  panes,
  props,
  readTextFile,
  run,
  setShared,
  settings,
  theme,
} from "herdr";
import { SETTINGS, followPages, pageOf, pages } from "./pages.js";
import { setUp, whenThere } from "./setup.js";
import { nextUp } from "./side.js";
import { INBOX, OPEN, openSheet as sheet } from "./open.js";
import { busiest, followFeeds, path } from "./feeds.js";
import { orchestratorLine, paneLine } from "./pane.js";
import { button, empty, icon, text } from "./ui.js";
import {
  HOME,
  PAGE_,
  WORK,
  back,
  crew,
  find,
  flipMain,
  fold,
  follow,
  hold,
  pageAt,
  show,
  tell,
  typeIn,
  view,
} from "./util.js";
import { pinned, DETAILS } from "./details.js";
import { Bar } from "./bar.js";

const HOLD = 700; // ms that Escape stays away from the terminal after it closed something

export default class Crew extends Bar {
  init(p, cx) {
    super.init(p, cx);
    this.role = props()?.role ?? "board";
    this.all = null;
    this.data = { tasks: [], inbox: [], main: null, max: 10 };
    this.src = {};
    if (this.role === "panel") return;
    if (this.role === "page") {
      this.startSheet(cx);
      return;
    }
    if (this.role === "search") {
      this.startSearch(cx);
      return;
    }
    if (this.role === "settings") {
      this.startWindow(cx);
      return;
    }
    if (this.role === "menu") {
      if (!checking()) {
        follow(cx, ["board"], (_n, d) => {
          this.data = d;
        });
        OPEN.push(this);
        cx.spawn(async () => {
          for (;;)
            if ((await nextCommand()) === "esc" && OPEN.at(-1) === this) {
              this.leave();
              hold();
            }
        });
      }
      return;
    }
    if (this.role === "hold") {
      this.startHold(cx);
      return;
    }
    if (this.role === "start") {
      if (!checking())
        whenThere(cx, (there, cx) => {
          this.there = there;
          cx.notify();
        });
      return;
    }
    if (this.role === "board") {
      this.startSide(cx);
      this.field_("msg", "Ask the orchestrator about this task", (text, cx) => {
        const x = this.shown();
        if (!x) return false;
        crew(["say", "--task", x.id, "--", text], cx, "Your message", "Sent to the orchestrator");
      });
    }
    if (checking()) return;
    if (["line", "pane"].includes(this.role)) {
      follow(cx, ["board"], (_n, d) => {
        this.data = d;
      });
      return;
    }
    if (this.role !== "pane")
      followFeeds(cx, (d) => {
        this.feeds = d;
      });
    this.reload = follow(
      cx,
      this.role === "board"
        ? ["board", "sources", "history", "costs"]
        : this.role === "foot"
          ? ["board", "sources"]
          : ["board"],
      (n, d) => {
        if (n === "board") this.data = d;
        else if (n === "sources") this.src = { ...this.src, ...d };
        else if (n === "history") this.past = d;
        else this.costs = d;
      },
    );
    if (this.role === "foot") {
      const read = async (cx) => {
        const p = pages().find((p) => p.rows?.limits);
        let l = null;
        if (p)
          try {
            l = JSON.parse(await readTextFile(path(p.rows.file))).limits;
          } catch (_e) {
            /* not read yet */
          }
        this.plan = l;
        cx.notify();
      };
      cx.spawn(read);
      cx.timer.every(3000, (cx) => cx.spawn(read));
    } // a loop with cx.sleep stopped for good when the first read had no page to wait for: a new setup
    if (this.role === "foot") {
      const look = async (cx) => {
        let d = null;
        try {
          d = JSON.parse(await readTextFile(`${home()}/.crew/.recorder`));
        } catch (_e) {
          /* an older recorder, or it writes just now */
        }
        const late = Boolean(d?.at) && Date.now() / 1000 - d.at > 120,
          was = this.late;
        this.late = late;
        this.ill = late && was ? { at: d.at, why: d.bad } : !late && d?.bad ? { why: d.bad } : null;
        cx.notify();
      };
      cx.spawn(look);
      cx.timer.every(20000, (cx) => cx.spawn(look));
    } // late twice in a row: after sleep the recorder needs a moment
    // Keys reach what is on screen. The top bar always is, so it alone listens.
    if (this.role === "top") followPages(cx);
    if (this.role === "top")
      cx.spawn(async (cx) => {
        for (;;) {
          const c = await nextCommand(),
            page = c === "search" ? "Search" : c === "settings" ? SETTINGS : pageOf(c);
          if (page) sheet(page);
          if (c === "fresh") this.fresh(cx);
          if (c === "back" && pageAt()) {
            back();
            hold();
          } // the page of another module has nothing left to close
          if (c === "work") show(WORK);
          if (c === "next") this.toSide(true);
          if (c === "main") flipMain(this.data.main);
          if (c === "note") sheet(INBOX, { add: true });
          if (c === "ticket") {
            const p = pages().find((p) => p.new);
            if (p) sheet(p.title, { add: true });
            else tell({ title: "The Jira module is off", body: "New tickets are made on its page." });
          }
          if (c === "board") this.flipDetails();
          if (c === "sidebar") run("layout.toggle", { id: "sidebar" });
          if (c === "fold") fold();
        }
      });
  }

  // See hold() in util.js. Every Escape that comes makes it wait again, so a held key never gets through.
  startHold(cx) {
    this.keys = cx.focus_handle();
    this.keys.focus();
    this.till = Date.now() + HOLD;
    if (checking()) return;
    OPEN.push(this);
    cx.spawn(async () => {
      for (;;) if ((await nextCommand()) === "esc") this.till = Date.now() + HOLD;
    });
    cx.timer.every(50, () => {
      if (Date.now() > this.till) this.endHold();
    });
  }

  // Then the keyboard is the terminal's, not the page's that was closed.
  endHold() {
    if (this.gone) return;
    this.gone = true;
    this.leave();
    if (view() !== PAGE_ && OPEN.at(-1) === this) typeIn();
  }

  holdKey(e) {
    if (e.key === "escape") {
      this.till = Date.now() + HOLD;
      return;
    }
    const m = e.modifiers ?? {},
      to =
        view() === HOME
          ? find(layout(), "chat")?.content?.terminal
          : view() === WORK
            ? (panes().find((p) => p.focused) ?? focused())?.terminal
            : null;
    this.endHold();
    if (to && !(m.platform || m.cmd)) run("terminal.send_key", { terminal: to, keys: e.keystroke });
  }

  fresh(cx) {
    show(HOME);
    crew(["fresh"], cx, "New orchestrator chat");
  }

  flipDetails(on = !this.detailsOpen()) {
    if (pinned()) return;
    for (const id of DETAILS)
      if (Boolean(find(layout(), id)?.hidden) === on) run(on ? "layout.show" : "layout.hide", { id });
    if (on && view() === WORK && !find(layout(), "panel")?.hidden) run("layout.hide", { id: "panel" });
  }

  // One panel beside a tab: opening the files closes the details, and the other way round.
  flipFiles() {
    const open = !find(layout(), "panel")?.hidden;
    if (!open && !pinned() && !find(layout(), "crew-task")?.hidden) run("layout.hide", { id: "crew-task" });
    run(open ? "layout.hide" : "layout.show", { id: "panel" });
  }

  // cmd-shift-j: the details with the question; when they show that already, the next one. One toast when there is
  // nothing, however often it is pressed.
  toSide(step) {
    const up = nextUp(this.data);
    const p = busiest(this.feeds);
    if (!up.n && p) {
      sheet(p.title);
      return;
    }
    if (!up.n) {
      tell({ title: "Nothing needs you" });
      return;
    }
    if (pageAt()) back();
    const shut = !this.detailsOpen();
    if (shut) this.flipDetails(true);
    setShared("crew.side", { at: Date.now(), step: Boolean(step) && !shut });
  }

  render(cx) {
    const t = theme();
    switch (this.role) {
      case "top":
        return this.top(t);
      case "foot":
        return this.foot(t);
      case "line":
        return orchestratorLine(this, t);
      case "start":
        if (this.there === undefined) return div().size_full().bg(t.background);
        if (!this.there)
          return v_flex()
            .id("setup")
            .size_full()
            .bg(t.background)
            .items_center()
            .justify_center()
            .overflow_y_scrollbar()
            .p(24)
            .child(
              v_flex()
                .w_full()
                .max_w(520)
                .gap(6)
                .child(icon(t, "diamond", 22, "accent"))
                .child(text(t, "Not set up yet", "title").font_semibold().w_full())
                .child(setUp(t, this)),
            );
        return v_flex()
          .size_full()
          .bg(t.background)
          .child(
            empty(
              t,
              "Start your orchestrator",
              "It is the one agent you talk to. Tell it what you want done: it starts a worker for each task, follows them, and brings you their questions.",
              button(
                t,
                "start",
                this.began ? "Starting" : "Start",
                (cx) => {
                  this.began = true;
                  this.fresh(cx);
                  cx.notify();
                },
                { kind: "main", off: Boolean(this.began) },
              ),
              "diamond",
            ),
          );
      case "pane":
        return paneLine(this, t);
      case "panel":
        return this.panel(t);
      case "page":
        return this.sheet(t, cx);
      case "settings":
        return this.settingsWindow(t);
      case "search":
        return this.searchWindow(t);
      case "menu":
        return this.popMenu(t);
      case "hold":
        return div()
          .size(1)
          .track_focus(this.keys)
          .on_key_down((e, cx) => {
            this.holdKey(e);
            cx.stop_propagation();
          });
      default: {
        this.called();
        const x = this.shown();
        return v_flex()
          .size_full()
          .bg(t.background)
          .pt(4)
          .child(x ? this.task(t, x) : this.board(t));
      }
    }
  }

  measured(el) {
    return el.id("head").on_size_change((size, cx) => {
      const w = Math.round(size.width / (settings()?.zoom ?? 1));
      if (w !== this.room) {
        this.room = w;
        cx.notify();
      }
    });
  }
}
