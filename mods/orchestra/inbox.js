// The Inbox: what needs the user, one thing at a time, and behind one click what does not. `crew` keeps the list and
// settles what
// is over; this only shows it and sends answers. A permission prompt has no answer here, only the way to its tab.
// The side panel shows the same list with one question in sight. Everything is grouped by where it comes from:
// source.js.
import { exec, home } from "herdr";
import { feedRows } from "./feeds.js";
import { INBOX } from "./open.js";
import { ORDER, SOURCES, about, bySource, moduleSources, sourceOf, titleOf, wordsOf } from "./source.js";
import { crew, go, hue, oneLine, plainText, tell } from "./util.js";
import { itemOf, takes, later, asked, toGroups, nameOf, at, stamp, Item } from "./item.js";

export const ASKS = {
  prompt: "Waits for your permission",
  question: "A worker asks",
  decision: "The orchestrator asks",
  point: "Kept for today",
  close: "Done, may it be closed?",
};
// what the user typed and did not send, by question: the side and the Inbox share it, and closing the Inbox loses
// nothing
export const DRAFTS = new Map();

export class Inbox extends Item {
  startFollow(cx) {
    this.gone = {};
    this.keys = cx.focus_handle?.();
    this.typing = false;
    this.quietTill = 0;
    this.putOff = null;
    this.wrote = null;
    this.wide = 1200;
    this.rest = false;
    this.field_("own", "Or write your own answer", (text, cx) => this.sendOwn(text, cx));
    this.own.input.on("change", (_e, cx) => {
      const v = this.own.input.value();
      this.armed = null;
      if (!v) this.wrote = null;
      else this.wrote ??= this.ownFor ?? this.current()?.id ?? null;
      const id = v ? this.wrote : this.ownFor;
      if (id) {
        if (v) DRAFTS.set(id, v);
        else DRAFTS.delete(id);
      }
      cx.notify();
    });
    this.field_("back", "Your own: 2027-01-12, 16:30 or 3h", (text, cx) => {
      const r = this.current();
      if (r?.l) {
        this.reset();
        crew(["points", "set", r.l.id, "--on", text], cx, "Bring it back", "It comes back then");
        return;
      }
      return this.off(r, text, cx);
    });
    this.takeKeys(cx);
  }

  // The letters typed in a field are no keys of the list.
  typed(name, on) {
    if (name === "search") {
      this.finding = on;
      if (on) this.typing = false;
    } else if (["own", "back", "note", "msg", "box", "who"].includes(name)) {
      this.typing = on;
      if (on) this.finding = false;
    }
  }

  takeKeys(_cx) {
    this.keys?.focus();
  }

  // The filter. It looks below "Not for you now" too, and shows what it finds there under that row, open. Without a
  // filter that part is as the user left it.
  startFilter() {
    this.finding = false;
    this.shut = false;
    this.kinds = Object.fromEntries(ORDER.map((s) => [s, 0]));
    const f = this.search.input;
    f.on("change", (_e, cx) => this.filtered(cx));
    f.on("submit", () => this.toList());
  }

  filtered(cx) {
    if (this.page === INBOX) {
      if (!this.query()) {
        this.shut = false;
        if (this.current()?.rest) this.rest = true;
      } // what is on screen stays in the list
      if (this.at[INBOX] === null) delete this.at[INBOX];
      this.reset();
      this.listAt = null;
    }
    cx.notify();
  }

  // The type: a source, or null for all. Like the choice on PRs and Jira: kept while the window is open, All takes it
  // back.
  type() {
    const s = this.tab[INBOX];
    return SOURCES[s] ? s : null;
  }

  choose(id, cx) {
    this.tab[INBOX] = id;
    this.typing = this.finding = false;
    this.keys?.focus();
    const r = this.current();
    // a text for the item before is not for this one
    if (r && !itemOf(r) && this.type() && sourceOf(r) !== id) this.msg.input.set_value("");
    this.filtered(cx);
  }

  noFilter(cx) {
    this.search.input.set_value("");
    this.filtered(cx);
  }

  toList() {
    this.search.input.blur();
    this.finding = this.typing = false;
    this.quietTill = Date.now() + 300;
    this.keys?.focus();
  }

  restOpen() {
    return this.query() ? !this.shut : this.rest;
  }

  showRest(on) {
    if (this.query()) this.shut = !on;
    else this.rest = on;
  }

  // Nothing that needs the user has the text: then the first one that has it. Not after an answer (null): the next
  // Enter must not meet something that was set aside.
  found() {
    return this.page === INBOX && this.query() && this.at[INBOX] !== null ? (this.list?.[0] ?? null) : null;
  }

  // The item that the user is writing to stays, also when its text changes and has the words no longer.
  held(r) {
    return r.id === this.at[INBOX] && (this.typing || (!itemOf(r) && Boolean(this.msg.input.value())));
  }

  askRow(t, i, group, more = {}) {
    return {
      id: i.id,
      f: i,
      group,
      name: i.customer ?? i.name ?? "Orchestrator",
      fill: i.customer ? hue(t, i.customer) : undefined,
      title: plainText(i.title),
      sub: i.about && i.kind !== "close" ? `${ASKS[i.kind]}: ${i.about}` : ASKS[i.kind],
      ts: i.ts,
      ...more,
    };
  }

  askRows(t) {
    return asked(this.data)
      .filter((i) => !this.gone[i.id])
      .map((i) => this.askRow(t, i, "Needs you"));
  }

  itemRow(i, group, more = {}) {
    return {
      id: i.id,
      i,
      group,
      name: i.source === "note" ? "" : nameOf(i),
      title: titleOf(i),
      sub:
        (i.place && [i.place, about(i)].filter(Boolean).join(", ")) ??
        (i.source === "note"
          ? i.waiting
            ? "The orchestrator is filling this in"
            : i.context
              ? "Ready for you"
              : ""
          : i.who),
      tag: toGroups(i),
      ts: i.ts,
      ...more,
    };
  }

  inboxRows(t) {
    this.back_();
    moduleSources();
    const d = this.data,
      items = (show) => (d.inbox ?? []).filter((i) => i.show === show && !this.gone[i.id]).sort((a, b) => b.ts - a.ts);
    const row = (...a) => this.itemRow(...a);
    const now = [
      ...feedRows(this.feeds),
      ...this.askRows(t),
      ...items("needs").map((i) => row(i, "Needs you")),
      ...items("new").map((i) => row(i, "new", { off: true })),
    ];
    const up = new Set((d.follow ?? []).flatMap((i) => i.points ?? [])),
      points = (d.loose ?? [])
        .filter((l) => !up.has(l.id))
        .map((l) => ({
          id: l.id,
          l,
          off: true,
          group: "Kept by the orchestrator",
          name: l.customer,
          fill: hue(t, l.customer),
          title: plainText(l.text),
          word: "Open point",
          sub: [l.back ? `Back ${at(l.back)}` : "No day", l.who && `waits for ${l.who}`].filter(Boolean).join(", "),
          tag: l.unsent ? "Unsent draft" : null,
          ts: l.ts,
          by: l.back ?? Infinity,
        }))
        .sort((a, b) => a.by - b.by);
    const rest = [
      ...(d.follow ?? [])
        .filter((i) => later(i) && !this.gone[i.id])
        .map((i) => this.askRow(t, i, "Later", { off: true, sub: `Back ${at(i.until)}` })),
      ...items("later").map((i) => row(i, "Later", { off: true, sub: `Back ${at(i.until)}` })),
      ...items("aside").map((i) => row(i, "Set aside", { off: true, sub: `Set aside: ${i.why ?? ""}` })),
      ...points,
      ...(d.closed ?? [])
        .filter((c) => !this.gone[c.id])
        .map((c) => ({
          id: c.id,
          c,
          off: true,
          word: "Closed task",
          group: "finished",
          name: c.customer,
          fill: hue(t, c.customer),
          title: c.title,
          sub: c.closed_by === "main" ? "Closed by the orchestrator" : "Closed by you",
          ts: c.ended,
        })),
      ...(d.settled ?? []).map((i) =>
        this.askRow(t, i, "finished", { over: true, ts: i.ended, sub: plainText(i.how ?? "") }),
      ),
      ...(d.cleared ?? []).map((i) => row(i, "finished", { gone: true, off: true, ts: i.ended })),
    ];
    const isNew = (r) => r.group === "new",
      past = (r) => r.group === "finished",
      part = (list, name) =>
        bySource(list, sourceOf).map((r) => {
          const src = sourceOf(r),
            head = name(SOURCES[src]);
          return { ...r, src, head, group: head, own: isNew(r) };
        }),
      below = (r) => ({ ...r, rest: true, group: `rest: ${r.head}` });
    const first = [
      ...part(
        now.filter((r) => !isNew(r)),
        (s) => s[1],
      ),
      ...part(now.filter(isNew), (s) => `${s[4] ?? s[1]}, not sorted yet`),
    ];
    const low = [
      ...part(
        rest.filter((r) => !past(r)),
        (s) => s[4] ?? s[1],
      ).map(below),
      ...rest
        .filter(past)
        .sort((a, b) => b.ts - a.ts)
        .map((r) => below({ ...r, src: sourceOf(r), head: "Finished, last 3 days", plain: true, own: true })),
    ];
    this.known = new Set([...first, ...(this.query() || this.rest ? low : [])].map((r) => r.id));
    for (const s of ORDER) this.kinds[s] = first.filter((r) => !r.off && r.src === s).length;
    const type = this.type(),
      said = (r) => this.hit(wordsOf(r)),
      has = (r) => ((!type || r.src === type) && said(r)) || this.held(r),
      under = low.filter(has);
    this.others = type ? first.filter((r) => !r.off && r.src !== type && said(r)).length : 0;
    this.ended = under.filter((r) => r.plain).length;
    this.aside = under.length - this.ended;
    return [...first.filter(has), ...(this.restOpen() ? under : [])];
  }

  waiting() {
    return (this.list ?? []).filter((r) => !r.off && !r.over);
  }

  // The item after this one is up next, so that the list can be worked through without choosing.
  next(r, step = 1) {
    const w = r?.off || r?.over ? this.list : this.waiting(),
      n = w.findIndex((x) => x.id === r?.id);
    return n < 0 ? w[0] : w[(n + step + w.length) % w.length];
  }

  move(step, cx) {
    const x = this.next(this.current(), step);
    if (x) {
      if (this.closed) this.closed[this.page] = false;
      this.at[this.page] = x.id;
      this.reset();
      cx.notify();
    }
  }

  // Once `crew` has written the answer, the list itself says where the item is. So one that was put off shows again
  // when its time comes.
  back_() {
    const all = [...(this.data.follow ?? []), ...(this.data.inbox ?? [])];
    for (const id of Object.keys(this.gone)) {
      const i = all.find((x) => x.id === id);
      if (!i || this.gone[id] !== `at ${i.until ?? 0}`) delete this.gone[id];
    }
  }

  reset() {
    this.armed = null;
    this.putOff = null;
  }

  // The field shows what was typed for this question. A question that leaves while they write takes its text along only
  // after they are asked: sendOwn().
  mine(r) {
    const id = r?.id ?? null,
      value = this.own.input.value(),
      set = (v) => {
        if (value !== v) this.own.input.set_value(v);
      };
    if (
      this.wrote &&
      this.wrote !== id &&
      value &&
      !(this.known ? this.known.has(this.wrote) : (this.list ?? []).some((x) => x.id === this.wrote)) &&
      !this.gone[this.wrote]
    ) {
      this.ownFor = id;
      return;
    }
    if (this.ownFor === id && this.typing) return;
    this.ownFor = id;
    const v = DRAFTS.get(id) ?? "";
    set(v);
    this.wrote = v ? id : null;
  }

  // It leaves the list at once and comes back when `crew` says that it did not work.
  // That it leaves is the message: a toast shows only when it failed.
  done(r, args, cx, own) {
    if (this.wrote === r.id) {
      this.wrote = null;
      this.own.input.set_value("");
    }
    DRAFTS.delete(r.id);
    const x = this.next(r);
    this.gone[r.id] = `at ${(r.f ?? r.i)?.until ?? 0}`;
    this.at[this.page] = x && x.id !== r.id ? x.id : null;
    this.reset();
    cx.spawn(async (cx) => {
      let o;
      try {
        o = await exec(`${home()}/.crew/bin/crew`, args, { timeout: 150000 });
      } catch (e) {
        o = { code: 1, stderr: String(e), stdout: "" };
      }
      if (o.code !== 0) {
        delete this.gone[r.id];
        this.at[this.page] = r.id;
        if (own) DRAFTS.set(r.id, own);
        this.ownFor = null;
        tell({
          title: "Could not do it. It is still in the list",
          body: oneLine(o.stderr || o.stdout),
          level: "error",
        });
      }
      this.reload?.(cx);
      cx.notify();
    });
    cx.notify();
  }

  answer(r, text, cx, own) {
    this.done(r, ["pick", "--", r.id, text], cx, own);
  }

  sendOwn(text, cx) {
    const r = this.current();
    if (!takes(r)) return false;
    // The list can change under a half-written answer: it must never go to another question.
    if (this.wrote && this.wrote !== r.id) {
      this.wrote = r.id;
      tell({
        title: "Another question is on screen now",
        body: "Your text was for the one before. Press Enter again to send it here.",
        level: "error",
      });
      return false;
    }
    this.answer(r, text, cx, text);
    this.quietTill = Date.now() + 300;
    this.keys?.focus();
  }

  // Escape takes back one step at a time: out of the answer field, the choice, the filter's text, the filter. False:
  // nothing to take back, so it closes the Inbox.
  // Herdr closes a dialog on Escape before the panel sees the key, so keys.json hands it over ("mod:orchestra").
  esc(cx) {
    if (this.menuAt) {
      this.menuAt = null;
      this.armed = null;
      cx.notify();
      return true;
    } // an open menu goes first, on every page
    if (this.typing) {
      for (const n of ["own", "back", "note", "msg"]) this[n]?.input.blur();
      this.typing = false;
      this.keys?.focus();
    } else if (this.adding) this.adding = false;
    else if (!this.finding && (this.putOff || this.armed)) this.reset();
    else if (this.search.input.value()) this.noFilter(cx);
    else if (this.finding) this.toList();
    else if (this.page !== INBOX && this.current())
      this.shutItem(); // what is open at the right
    else return false;
    cx.notify();
    return true;
  }

  key(e, cx) {
    const inbox = this.page === INBOX;
    const r = this.current(),
      k = e.key,
      live = Boolean(itemOf(r)) && !r.over && !r.gone,
      m = e.modifiers ?? {};
    const plain = !(m.platform || m.cmd || m.control || m.ctrl || m.alt);
    if (k === "escape") {
      if (this.esc(cx)) cx.stop_propagation();
      return;
    }
    if (this.finding) {
      // The arrows walk through what it found, Enter goes there; neither answers.
      if (plain && (k === "down" || k === "up")) this.move(k === "down" ? 1 : -1, cx);
      else if (k === "enter") this.toList();
      else return;
      cx.stop_propagation();
      cx.notify();
      return;
    }
    if (this.typing) return;
    if ((e.is_held && !["up", "down", "j", "k"].includes(k)) || Date.now() < this.quietTill || !plain) return;
    const n = Number(k),
      used = () => {
        cx.stop_propagation();
        cx.notify();
      };
    if (k === "/") {
      this.search.input.focus();
      this.finding = true;
      return used();
    }
    if (k === "down" || k === "j") {
      this.move(1, cx);
      return used();
    }
    if (k === "up" || k === "k") {
      this.move(-1, cx);
      return used();
    }
    if (!inbox || !live) return;
    if (this.putOff === r.id && n >= 1 && n <= this.times().length) {
      this.off(r, stamp(this.times()[n - 1][1]), cx);
      return used();
    }
    if (k === "l" && !r.off) {
      this.putOff = this.putOff === r.id ? null : r.id;
      return used();
    }
    if (k === "o" && (r.f?.terminal || r.i?.links?.[0])) {
      if (r.f) this.openTab(r);
      else exec("open", [r.i.links[0]]);
      return used();
    }
    if (!takes(r)) return;
    if (k === "w") {
      this.own.input.focus();
      this.typing = true;
      return used();
    }
    if (k === "n") {
      this.arm(`no-${r.id}`, cx, (cx) => this.none(r, cx));
      return used();
    }
    const opts = this.optionsOf(r),
      id = (x) => `o-${r.id}-${x}`;
    if (n >= 1 && n <= opts.length) {
      const at = id(n - 1);
      if (this.armed !== at) this.arm(at, cx, () => {});
      return used();
    } // a number only chooses
    if (k === "enter" && opts.length) {
      const x = opts.findIndex((_o, x) => this.armed === id(x)),
        at = x < 0 ? 0 : x;
      this.arm(id(at), cx, (cx) => this.answer(r, opts[at][1], cx));
      return used();
    }
  }

  openTab(r) {
    this.leave("crew-worker");
    go({ terminal: r.f.terminal });
  }
}
