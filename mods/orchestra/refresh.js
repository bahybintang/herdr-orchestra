// What the Inbox is read from. The modules that read something (Slack, Jira, GitHub, the limits) are one round (`crew
// fetch`, one at a time, about 20 seconds). view/fetch.json says that it runs, whoever
// started it: this page, one that was closed since, or the recorder.
import { exec, home, closeOverlay } from "herdr";
import { Forms } from "./forms.js";
import { INBOX } from "./open.js";
import { sources } from "./pages.js";
import { back, oneLine, readView, show } from "./util.js";

const NAMES = { checks: "what is done" },
  nameOf = (k) => NAMES[k] ?? sources().find((p) => p.id === k)?.title;
const of = (page) =>
  page === INBOX
    ? sources()
        .filter((p) => p.rows?.inbox)
        .map((p) => p.id)
    : null; // what a page is made of
const LIMIT = 180; // seconds: `crew fetch` stops itself after 170, so a longer one is dead

export class Refresh extends Forms {
  init(p, cx) {
    super.init(p, cx);
    this.past = { tasks: [], mains: [] };
    this.costs = { tasks: {} };
    this.open = null;
    this.customer = null;
    this.day = new Date().setHours(0, 0, 0, 0) / 1000;
    this.width = 0;
    this.jump = null;
  }
  // A page goes back to where it was opened from. `child`: straight to that part of the window.
  leave(child) {
    this.left = true;
    if (this.over) closeOverlay(this.over);
    if (child) show(child);
    else if (this.role === "page") back();
  }

  startRefresh(cx) {
    this.fetching = null;
    this.startReading(cx);
  }

  // The shared read that runs now and brings this page something, or null.
  running(page = this.page) {
    const f = this.fetching,
      l = of(page);
    if (!l || !f || f.end || Date.now() / 1000 - f.start > LIMIT) return null;
    return f.only && !l.includes(f.only) ? null : f;
  }
  readAt(page = this.page) {
    const l = of(page)?.filter((k) => this.src.at?.[k]);
    return l?.length ? Math.min(...l.map((k) => this.src.at?.[k] ?? 0)) : 0;
  } // a module that was just turned on has no time
  nameOf(page) {
    return nameOf(this.running(page)?.now) ?? "what is new";
  }
  stale(page = this.page) {
    const l = of(page);
    if (!l) return null;
    const k = l.find((k) => this.src.errors?.[k]);
    if (k) return [`Could not load ${nameOf(k)}: ${this.src.errors[k]}`, this.src.at?.[k]];
    const f = this.fetching;
    return f &&
      !f.only &&
      (f.dead || (!f.end && Date.now() / 1000 - f.start > LIMIT)) &&
      !(this.readAt(page) >= f.start - 1)
      ? ["The last read stopped half-way", this.readAt(page) || null]
      : null;
  }

  // One round for everything. Returns what went wrong that sources.json does not say.
  async readNow(_page, cx) {
    const began = Date.now() / 1000;
    let o;
    try {
      o = await exec(`${home()}/.crew/bin/crew`, ["fetch"], { timeout: 2 * LIMIT * 1000 });
    } catch (e) {
      o = { code: 1, stdout: "", stderr: String(e) };
    }
    const f = await readView("fetch"),
      src = await readView("sources");
    if (src) this.src = { ...this.src, ...src };
    // ours is over, so one without an end was killed
    if (f) this.fetching = f.end || o.code === 0 ? f : { ...f, end: Date.now() / 1000, dead: true };
    cx.notify();
    return o.code !== 0 && !(f?.end >= began && !f.failed?.all)
      ? `The read did not finish: ${oneLine(o.stderr || o.stdout) || "no reason given"}`
      : null; // else each page shows its own
  }
}
