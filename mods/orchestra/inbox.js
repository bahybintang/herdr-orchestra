// The Inbox: what needs the user, one thing at a time, and behind one click what does not. `crew` keeps the list and settles what
// is over; this only shows it and sends answers. A permission prompt has no answer here, only the way to its tab.
// The side panel shows the same list with one question in sight. Everything is grouped by where it comes from: source.js.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { exec, home, settings } from "herdr";
import { History } from "./history.js";
import { feedRows, press } from "./feeds.js";
import { pages } from "./pages.js";
import { INBOX, openSheet } from "./open.js";
import { EDGE, R, SIDE, SIZE, WIDEST, bare, button, composer, empty, icon, key, sendButton, steps, text as says } from "./ui.js";
import { ORDER, SOURCES, about, besides, bySource, emoji, mark, moduleSources, originOf, sourceOf, titleOf, typeName, unseen, word, wordsOf } from "./source.js";
import { ago, clock, crew, cut, day, go, hue, isWeb, midnight, oneLine, plainText, tell, tid, toMain } from "./util.js";

const openIn = (i) => `Open in ${{ jira: "Jira", slack: "Slack" }[i.source] ?? "the browser"}`;
const ASKS = { prompt: "Waits for your permission", question: "A worker asks", decision: "The orchestrator asks", point: "Kept for today", close: "Done, may it be closed?" };
export const DRAFTS = new Map(); // what the user typed and did not send, by question: the side and the Inbox share it, and closing the Inbox loses nothing
const points_ = (f) => f?.kind === "point" && (f.ask ?? "").startsWith("- ");
const itemOf = (r) => r?.f ?? r?.i, takes = (r) => Boolean(itemOf(r)) && !r.over && !r.gone && r.f?.kind !== "prompt"; // takes(r): it can be answered here
const later = (i) => (i.until ?? 0) > Date.now() / 1000;
export const asked = (data) => (data.follow ?? []).filter((i) => !later(i));
export const need = (data) => bySource([...asked(data), ...(data.inbox ?? []).filter((i) => i.show === "needs").sort((a, b) => b.ts - a.ts)], originOf); // what needs the user now: the count everywhere
const toGroups = (i) => (i.groups ?? []).map((g) => `@${g}`).join(", "), nameOf = (i) => i.name ?? { note: "You", jira: i.key }[i.source] ?? i.who;
const two = (n) => String(n).padStart(2, "0"), at = (s) => `${midnight(s) === midnight(Date.now() / 1000, 1) ? "tomorrow" : day(s).replace(/^(Today|Yesterday)$/, (x) => x.toLowerCase())} ${clock(s)}`, stamp = (s) => { const d = new Date(s * 1000); return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`; };

export class Inbox extends History {
  startFollow(cx) {
    this.gone = {}; this.keys = cx.focus_handle?.(); this.typing = false; this.quietTill = 0; this.putOff = null; this.wrote = null; this.wide = 1200; this.rest = false;
    this.field_("own", "Or write your own answer", (text, cx) => this.sendOwn(text, cx));
    this.own.input.on("change", (_e, cx) => { const v = this.own.input.value(); this.armed = null; if (!v) this.wrote = null; else this.wrote ??= this.ownFor ?? this.current()?.id ?? null; const id = v ? this.wrote : this.ownFor; if (id) { if (v) DRAFTS.set(id, v); else DRAFTS.delete(id); } cx.notify(); });
    this.field_("back", "Your own: 2027-01-12, 16:30 or 3h", (text, cx) => { const r = this.current(); if (r?.l) { this.reset(); crew(["points", "set", r.l.id, "--on", text], cx, "Bring it back", "It comes back then"); return; } return this.off(r, text, cx); });
    this.takeKeys(cx);
  }
  // The letters typed in a field are no keys of the list.
  typed(name, on) { if (name === "search") { this.finding = on; if (on) this.typing = false; } else if (["own", "back", "note", "msg", "box", "who"].includes(name)) { this.typing = on; if (on) this.finding = false; } }
  takeKeys(_cx) { this.keys?.focus(); }

  // The filter. It looks below "Not for you now" too, and shows what it finds there under that row, open. Without a filter that part is as the user left it.
  startFilter() {
    this.finding = false; this.shut = false; this.kinds = Object.fromEntries(ORDER.map((s) => [s, 0])); const f = this.search.input;
    f.on("change", (_e, cx) => this.filtered(cx)); f.on("submit", () => this.toList());
  }
  filtered(cx) {
    if (this.page === INBOX) {
      if (!this.query()) { this.shut = false; if (this.current()?.rest) this.rest = true; } // what is on screen stays in the list
      if (this.at[INBOX] === null) delete this.at[INBOX];
      this.reset(); this.listAt = null;
    }
    cx.notify();
  }
  // The type: a source, or null for all. Like the choice on PRs and Jira: kept while the window is open, All takes it back.
  type() { const s = this.tab[INBOX]; return SOURCES[s] ? s : null; }
  choose(id, cx) {
    this.tab[INBOX] = id; this.typing = this.finding = false; this.keys?.focus();
    const r = this.current(); if (r && !itemOf(r) && this.type() && sourceOf(r) !== id) this.msg.input.set_value(""); // a text for the item before is not for this one
    this.filtered(cx);
  }
  noFilter(cx) { this.search.input.set_value(""); this.filtered(cx); }
  toList() { this.search.input.blur(); this.finding = this.typing = false; this.quietTill = Date.now() + 300; this.keys?.focus(); }
  restOpen() { return this.query() ? !this.shut : this.rest; }
  showRest(on) { if (this.query()) this.shut = !on; else this.rest = on; }
  // Nothing that needs the user has the text: then the first one that has it. Not after an answer (null): the next Enter must not meet something that was set aside.
  found() { return this.page === INBOX && this.query() && this.at[INBOX] !== null ? this.list?.[0] ?? null : null; }
  // The item that the user is writing to stays, also when its text changes and has the words no longer.
  held(r) { return r.id === this.at[INBOX] && (this.typing || !itemOf(r) && Boolean(this.msg.input.value())); }

  askRow(t, i, group, more = {}) { return { id: i.id, f: i, group, name: i.customer ?? i.name ?? "Orchestrator", fill: i.customer ? hue(t, i.customer) : undefined, title: plainText(i.title), sub: i.about && i.kind !== "close" ? `${ASKS[i.kind]}: ${i.about}` : ASKS[i.kind], ts: i.ts, ...more }; }
  askRows(t) { return asked(this.data).filter((i) => !this.gone[i.id]).map((i) => this.askRow(t, i, "Needs you")); }

  itemRow(i, group, more = {}) { return { id: i.id, i, group, name: i.source === "note" ? "" : nameOf(i), title: titleOf(i), sub: (i.place && [i.place, about(i)].filter(Boolean).join(", ")) ?? (i.source === "note" ? (i.waiting ? "The orchestrator is filling this in" : i.context ? "Ready for you" : "") : i.who), tag: toGroups(i), ts: i.ts, ...more }; }

  inboxRows(t) {
    this.back_(); moduleSources(); const d = this.data, items = (show) => (d.inbox ?? []).filter((i) => i.show === show && !this.gone[i.id]).sort((a, b) => b.ts - a.ts);
    const row = (...a) => this.itemRow(...a);
    const now = [...feedRows(this.feeds), ...this.askRows(t), ...items("needs").map((i) => row(i, "Needs you")), ...items("new").map((i) => row(i, "new", { off: true }))];
    const up = new Set((d.follow ?? []).flatMap((i) => i.points ?? [])), points = (d.loose ?? []).filter((l) => !up.has(l.id)).map((l) => ({ id: l.id, l, off: true, group: "Kept by the orchestrator", name: l.customer, fill: hue(t, l.customer), title: plainText(l.text), word: "Open point", sub: [l.back ? `Back ${at(l.back)}` : "No day", l.who && `waits for ${l.who}`].filter(Boolean).join(", "), tag: l.unsent ? "Unsent draft" : null, ts: l.ts, by: l.back ?? Infinity })).sort((a, b) => a.by - b.by);
    const rest = [
      ...(d.follow ?? []).filter((i) => later(i) && !this.gone[i.id]).map((i) => this.askRow(t, i, "Later", { off: true, sub: `Back ${at(i.until)}` })), ...items("later").map((i) => row(i, "Later", { off: true, sub: `Back ${at(i.until)}` })),
      ...items("aside").map((i) => row(i, "Set aside", { off: true, sub: `Set aside: ${i.why ?? ""}` })), ...points,
      ...(d.closed ?? []).filter((c) => !this.gone[c.id]).map((c) => ({ id: c.id, c, off: true, word: "Closed task", group: "finished", name: c.customer, fill: hue(t, c.customer), title: c.title, sub: c.closed_by === "main" ? "Closed by the orchestrator" : "Closed by you", ts: c.ended })),
      ...(d.settled ?? []).map((i) => this.askRow(t, i, "finished", { over: true, ts: i.ended, sub: plainText(i.how ?? "") })),
      ...(d.cleared ?? []).map((i) => row(i, "finished", { gone: true, off: true, ts: i.ended }))];
    const isNew = (r) => r.group === "new", past = (r) => r.group === "finished", part = (list, name) => bySource(list, sourceOf).map((r) => { const src = sourceOf(r), head = name(SOURCES[src]); return { ...r, src, head, group: head, own: isNew(r) }; }), below = (r) => ({ ...r, rest: true, group: `rest: ${r.head}` });
    const first = [...part(now.filter((r) => !isNew(r)), (s) => s[1]), ...part(now.filter(isNew), (s) => `${s[4] ?? s[1]}, not sorted yet`)];
    const low = [...part(rest.filter((r) => !past(r)), (s) => s[4] ?? s[1]).map(below), ...rest.filter(past).sort((a, b) => b.ts - a.ts).map((r) => below({ ...r, src: sourceOf(r), head: "Finished, last 3 days", plain: true, own: true }))];
    this.known = new Set([...first, ...(this.query() || this.rest ? low : [])].map((r) => r.id));
    for (const s of ORDER) this.kinds[s] = first.filter((r) => !r.off && r.src === s).length;
    const type = this.type(), said = (r) => this.hit(wordsOf(r)), has = (r) => (!type || r.src === type) && said(r) || this.held(r), under = low.filter(has);
    this.others = type ? first.filter((r) => !r.off && r.src !== type && said(r)).length : 0;
    this.ended = under.filter((r) => r.plain).length; this.aside = under.length - this.ended;
    return [...first.filter(has), ...(this.restOpen() ? under : [])];
  }
  waiting() { return (this.list ?? []).filter((r) => !r.off && !r.over); }

  // The item after this one is up next, so that the list can be worked through without choosing.
  next(r, step = 1) { const w = r?.off || r?.over ? this.list : this.waiting(), n = w.findIndex((x) => x.id === r?.id); return n < 0 ? w[0] : w[(n + step + w.length) % w.length]; }
  move(step, cx) { const x = this.next(this.current(), step); if (x) { if (this.closed) this.closed[this.page] = false; this.at[this.page] = x.id; this.reset(); cx.notify(); } }
  // Once `crew` has written the answer, the list itself says where the item is. So one that was put off shows again when its time comes.
  back_() { const all = [...(this.data.follow ?? []), ...(this.data.inbox ?? [])]; for (const id of Object.keys(this.gone)) { const i = all.find((x) => x.id === id); if (!i || this.gone[id] !== `at ${i.until ?? 0}`) delete this.gone[id]; } }
  reset() { this.armed = null; this.putOff = null; }
  // The field shows what was typed for this question. A question that leaves while they write takes its text along only after they are asked: sendOwn().
  mine(r) {
    const id = r?.id ?? null, value = this.own.input.value(), set = (v) => { if (value !== v) this.own.input.set_value(v); };
    if (this.wrote && this.wrote !== id && value && !(this.known ? this.known.has(this.wrote) : (this.list ?? []).some((x) => x.id === this.wrote)) && !this.gone[this.wrote]) { this.ownFor = id; return; }
    if (this.ownFor === id && this.typing) return;
    this.ownFor = id; const v = DRAFTS.get(id) ?? ""; set(v); this.wrote = v ? id : null;
  }

  // It leaves the list at once and comes back when `crew` says that it did not work.
  // That it leaves is the message: a toast shows only when it failed.
  done(r, args, cx, own) {
    if (this.wrote === r.id) { this.wrote = null; this.own.input.set_value(""); } DRAFTS.delete(r.id);
    const x = this.next(r); this.gone[r.id] = `at ${(r.f ?? r.i)?.until ?? 0}`; this.at[this.page] = x && x.id !== r.id ? x.id : null; this.reset();
    cx.spawn(async (cx) => {
      let o; try { o = await exec(`${home()}/.crew/bin/crew`, args, { timeout: 150000 }); } catch (e) { o = { code: 1, stderr: String(e), stdout: "" }; }
      if (o.code !== 0) { delete this.gone[r.id]; this.at[this.page] = r.id; if (own) DRAFTS.set(r.id, own); this.ownFor = null; tell({ title: "Could not do it. It is still in the list", body: oneLine(o.stderr || o.stdout), level: "error" }); }
      this.reload?.(cx); cx.notify();
    });
    cx.notify();
  }
  answer(r, text, cx, own) { this.done(r, ["pick", "--", r.id, text], cx, own); }
  optionsOf(r) { return r?.f ? r.f.options.map((o) => [o, o]) : r?.i ? this.choices(r) : []; } // [what it says, what is sent]
  off(r, when, cx) { if (!itemOf(r) || r.over || r.gone) return false; this.done(r, ["later", "--", r.id, when], cx); this.quietTill = Date.now() + 300; this.keys?.focus(); }
  sendOwn(text, cx) {
    const r = this.current();
    if (!takes(r)) return false;
    // The list can change under a half-written answer: it must never go to another question.
    if (this.wrote && this.wrote !== r.id) { this.wrote = r.id; tell({ title: "Another question is on screen now", body: "Your text was for the one before. Press Enter again to send it here.", level: "error" }); return false; }
    this.answer(r, text, cx, text); this.quietTill = Date.now() + 300; this.keys?.focus();
  }

  times() {
    const now = Date.now() / 1000, nine = (n) => midnight(now, n) + 9 * 3600, monday = ((8 - new Date().getDay()) % 7) || 7;
    return [["In 2 hours", now + 2 * 3600], ["Tomorrow 09:00", nine(1)], ["Next Monday 09:00", nine(monday === 1 ? 8 : monday)]];
  }

  // Escape takes back one step at a time: out of the answer field, the choice, the filter's text, the filter. False: nothing to take back, so it closes the Inbox.
  // Herdr closes a dialog on Escape before the panel sees the key, so keys.json hands it over ("mod:orchestra").
  esc(cx) {
    if (this.menuAt) { this.menuAt = null; this.armed = null; cx.notify(); return true; } // an open menu goes first, on every page
    if (this.typing) { for (const n of ["own", "back", "note", "msg"]) this[n]?.input.blur(); this.typing = false; this.keys?.focus(); }
    else if (this.adding) this.adding = false;
    else if (!this.finding && (this.putOff || this.armed)) this.reset();
    else if (this.search.input.value()) this.noFilter(cx);
    else if (this.finding) this.toList();
    else if (this.page !== INBOX && this.current()) this.shutItem(); // what is open at the right
    else return false;
    cx.notify(); return true;
  }
  key(e, cx) {
    const inbox = this.page === INBOX;
    const r = this.current(), k = e.key, live = Boolean(itemOf(r)) && !r.over && !r.gone, m = e.modifiers ?? {};
    const plain = !(m.platform || m.cmd || m.control || m.ctrl || m.alt);
    if (k === "escape") { if (this.esc(cx)) cx.stop_propagation(); return; }
    if (this.finding) { // The arrows walk through what it found, Enter goes there; neither answers.
      if (plain && (k === "down" || k === "up")) this.move(k === "down" ? 1 : -1, cx);
      else if (k === "enter") this.toList();
      else return;
      cx.stop_propagation(); cx.notify(); return;
    }
    if (this.typing) return;
    if (e.is_held && !["up", "down", "j", "k"].includes(k) || Date.now() < this.quietTill || !plain) return;
    const n = Number(k), used = () => { cx.stop_propagation(); cx.notify(); };
    if (k === "/") { this.search.input.focus(); this.finding = true; return used(); }
    if (k === "down" || k === "j") { this.move(1, cx); return used(); }
    if (k === "up" || k === "k") { this.move(-1, cx); return used(); }
    if (!inbox || !live) return;
    if (this.putOff === r.id && n >= 1 && n <= this.times().length) { this.off(r, stamp(this.times()[n - 1][1]), cx); return used(); }
    if (k === "l" && !r.off) { this.putOff = this.putOff === r.id ? null : r.id; return used(); }
    if (k === "o" && (r.f?.terminal || r.i?.links?.[0])) { if (r.f) this.openTab(r); else exec("open", [r.i.links[0]]); return used(); }
    if (!takes(r)) return;
    if (k === "w") { this.own.input.focus(); this.typing = true; return used(); }
    if (k === "n") { this.arm(`no-${r.id}`, cx, (cx) => this.none(r, cx)); return used(); }
    const opts = this.optionsOf(r), id = (x) => `o-${r.id}-${x}`;
    if (n >= 1 && n <= opts.length) { const at = id(n - 1); if (this.armed !== at) this.arm(at, cx, () => {}); return used(); } // a number only chooses
    if (k === "enter" && opts.length) { const x = opts.findIndex((_o, x) => this.armed === id(x)), at = x < 0 ? 0 : x; this.arm(id(at), cx, (cx) => this.answer(r, opts[at][1], cx)); return used(); }
  }
  none(r, cx) { this.done(r, ["dismiss", "--", r.id], cx); }
  openTab(r) { this.leave("crew-worker"); go({ terminal: r.f.terminal }); }

  parts(t, r, tight) {
    const f = r.f ?? { kind: "item", options: [] }, prompt = f.kind === "prompt";
    const pick = (n, [label, message]) => { const id = `o-${r.id}-${n}`, on = this.armed === id; return h_flex().id(id).w_full().flex_none().px(tight ? 10 : 12).py(tight ? 5 : 9).gap(10).items_center().border_color(t.border).when(n > 0, (el) => el.border_t(1)).bg(on ? t.selected : t.surface).cursor_pointer().hover((s) => s.bg(t.hover)).text_size(tight ? 12.5 : 13)
      .on_click((_e, cx) => { this.arm(id, cx, (cx) => this.answer(r, message, cx)); cx.notify(); }).child(key(t, String(n + 1), on))
      .child(div().flex_1().min_w(0).line_height("20px").text_color(t.foreground).child(label)).child(div().flex_none().text_size(12).text_color(on ? t.accent : t.muted).child(on ? (tight ? "Click again" : "Click again to send") : n === 0 && f.kind !== "close" && !tight ? "Suggested" : "")); };
    const quietly = f.kind === "close" ? ["Leave it open", null] : f.kind === "point" ? ["Not needed", "This drops it for good."] : ["Not needed", null];
    return { f, prompt, pick, quietly };
  }

  // How far they are and the arrows, at the right of every item's first line. They never move and no button stands next to them, so that a second click on › cannot land on another one.
  arrows(t, r) {
    const w = this.waiting(), pos = w.findIndex((x) => x.id === r.id); if (pos < 0 || w.length < 2) return [];
    return [steps(t, "f", `${pos + 1} of ${w.length}`, (by) => (cx) => this.move(by, cx))];
  }
  // The first line of every item: the mark, where it is from and since when, and the way to the next one.
  head(t, r, name, sub, id) {
    const src = sourceOf(r); return this.panelHead(t, r, [mark(t, src, 18), word(t, src, 14, r.word), id && tid(t, id), says(t, [name, sub].filter(Boolean).join(", "), "small", "muted").min_w(0).truncate()]);
  }
  page_(id, head, ...kids) { return v_flex().flex_1().min_h(0).w_full().child(head).child(v_flex().id(id).flex_1().min_h(0).w_full().overflow_y_scrollbar().child(v_flex().w_full().max_w(WIDEST + 2 * EDGE).px(EDGE).py(18).gap(16).children(kids.flat().filter(Boolean)))); }
  big(t, text) { const long = text.length > 160; return div().w_full().flex_none().text_size(long ? SIZE.body : SIZE.title).line_height(long ? "19px" : "21px").when(!long, (el) => el.font_semibold()).text_color(t.foreground).child(text); }
  card(t, el) { return v_flex().w_full().flex_none().p(12).rounded(12).bg(t.surface).border(1).border_color(t.border).child(el); }

  followDetail(t, r) {
    const f = r.f, p = f.prompt, prompt = f.kind === "prompt", rest = prompt ? "" : besides(f.ask, f.title), cut_ = rest && rest !== (f.ask ?? "").trim(); // cut_: the question itself was in it
    const more = [cut_ ? rest : "", f.context].filter(Boolean).join("\n\n"), links = unseen(f.links, f.ask, f.context).slice(0, 6);
    return this.page_(`f-${r.id}`, this.head(t, r, f.oncall ? "What your shift left open" : f.about ?? (f.kind === "point" ? "Closed tasks" : "The orchestrator asks"), `${r.name}, ${r.over ? `settled ${at(f.ended)}` : `waits ${ago(f.ts)}, since ${at(f.ts)}`}`, f.task), this.big(t, plainText(f.title)),
      r.over && this.section(t, "How it was settled", this.md(t, `how-${r.id}`, f.how ?? "")),
      prompt && p?.command && this.section(t, p.exact ? "The exact command" : "The command as its tab shows it, it can be cut off", v_flex().id(`cmd-${r.id}`).w_full().max_h(260).overflow_y_scrollbar().p(12).rounded(8).bg(t.background).border(1).border_color(t.border).font_family(settings().font_family ?? "JetBrains Mono").text_size(12).line_height("17px").text_color(t.foreground).children(p.command.split("\n").map((l) => div().w_full().child(l || " ")))),
      prompt && p?.why && this.section(t, "Why Claude asks", this.say(t, oneLine(p.why))),
      prompt && !r.over && v_flex().w_full().flex_none().gap(8).child(this.say(t, `Only its own tab can answer this.${p?.by && p.by > Date.now() / 1000 ? ` Without an answer Claude refuses it by itself at ${clock(p.by)}.` : ""} It leaves this list by itself.`)).child(h_flex().child(this.button(t, "f-open", "Open its tab to answer", () => this.openTab(r), true))),
      rest && !cut_ && this.section(t, f.kind === "close" ? "What it reports" : f.kind === "point" ? "What is still open" : "In full", this.card(t, this.md(t, `a-${r.id}`, rest))),
      more && this.section(t, "What you need to know", this.md(t, `c-${r.id}`, more)), this.filling(t, f),
      f.oncall && this.hasPage("On-call") && h_flex().child(this.button(t, "f-oncall", "Open On-call", () => openSheet("On-call"))),
      links.length > 0 && this.section(t, "Links", ...links.map((l, n) => this.link(t, `fl-${n}`, l))));
  }
  filling(t, i) { return i.waiting && div().text_size(14).text_color(t.working).child("The orchestrator is adding context and choices…"); }

  // A Slack message, a Jira ticket or an own note: the same page as a follow-up.
  itemDetail(t, r) {
    const i = r.i, slack = i.source === "slack", when = `${day(r.ts)} ${clock(r.ts)}`, text = emoji(i.md || i.ask || i.title), title = titleOf(i), rest = slack ? text : besides(besides(text, i.title), title), links = unseen(i.links?.slice(i.source === "note" ? 0 : 1), text, i.context);
    return this.page_(`i-${r.id}`, this.head(t, r, slack ? `${i.place[0].toUpperCase()}${i.place.slice(1)}, from ${r.name}` : i.source === "jira" ? i.key : "", [i.source === "jira" ? i.who : "", when, toGroups(i) && `to ${toGroups(i)}`].filter(Boolean).join(", ")), !slack && this.big(t, title),
      r.gone && this.section(t, "Why it was cleared", this.say(t, `${i.cleared}. ${day(i.ended)} ${clock(i.ended)}`)),
      i.before?.length > 0 && this.section(t, "Earlier in this thread", v_flex().w_full().pl(12).gap(10).border_l(2).border_color(t.border).children(i.before.map((b, n) => h_flex().w_full().gap(8).items_start().child(this.avatar(b.name, 20))
        .child(v_flex().flex_1().min_w(0).gap(1).child(h_flex().gap(6).items_center().child(div().text_size(12).font_semibold().text_color(t.muted).child(b.name)).child(div().text_size(11).text_color(t.muted).child(clock(b.ts)))).child(this.md(t, `b-${i.id}-${n}`, emoji(b.md) || "(no text)")))))),
      rest && this.card(t, this.md(t, `m-${i.id}`, rest)),
      i.why && !r.gone && this.section(t, i.show === "aside" ? "Why it is set aside" : "Why it is here", this.say(t, [about(i), i.why].filter(Boolean).join(". "))),
      i.context && this.section(t, i.source === "note" ? "What the orchestrator found" : "Context from the orchestrator", this.md(t, `c-${r.id}`, i.context)), this.filling(t, i),
      links.length > 0 && this.section(t, "Links", ...links.map((l, n) => this.link(t, `l-${n}`, l))));
  }

  noButton(t, r, label, more) { return this.twice(t, `no-${r.id}`, label, r.f?.kind === "close" ? "Click again to leave the task open" : r.f?.kind === "point" ? "Click again to drop it for good" : "Click again to remove it from the list", (cx) => this.none(r, cx), more); }

  // Always in sight, however long the item is, and the same for every source: choose an answer or type one, or put it off.
  followAnswer(t, r) {
    const x = itemOf(r), { f, prompt, pick, quietly } = this.parts(t, r), opts = this.optionsOf(r), url = r.i?.links?.[0], back = (id, label, args, main) => this.button(t, id, label, (cx) => { this.reset(); crew(args, cx, label); }, main);
    if (r.over) return null;
    const small = { small: true }, acts = [
      url && this.button(t, "open-url", openIn(r.i), () => exec("open", [url]), { ...small, icon: "external-link" }),
      !prompt && f.terminal && this.button(t, "f-tab", "Open its tab", () => this.openTab(r), { ...small, icon: "terminal" }),
      !r.gone && (r.i?.show === "aside" ? back("back", "It needs me", ["inbox", r.id, "--back"], { kind: "main", small: true }) : r.off && r.i?.show !== "new" ? back("f-now", "Bring it back now", ["later", "--", r.id, "now"], small) : this.button(t, "f-later", this.putOff === r.id ? "Later: when?" : "Later", () => { this.putOff = this.putOff === r.id ? null : r.id; }, { ...small, icon: "clock", on: this.putOff === r.id })),
      r.gone && back("back", "Put back", ["inbox", r.id, "--back"], { kind: "main", small: true }),
      takes(r) && this.noButton(t, r, quietly[0], small),
      takes(r) && !x.waiting && this.button(t, "f-ctx", "Tell me more first", (cx) => crew(["context", "--", r.id], cx, "Tell me more", "The orchestrator is looking into it"), small)].filter(Boolean), bar = h_flex().flex_1().min_w(0).flex_wrap().gap(6).items_center().children(acts), text = this.own.input.value();
    return this.dock(t, this.putOff === r.id && this.whenBox(t, (s, cx) => this.off(r, s, cx)),
      takes(r) && this.putOff !== r.id && opts.length > 0 && v_flex().w_full().rounded(R.card).border(1).border_color(t.border).bg(t.surface).overflow_hidden().children(opts.map((o, n) => pick(n, o))),
      takes(r) && this.putOff !== r.id ? composer(t, this.focus_ === "own", bare(t, this.own.input), bar, sendButton(t, "own-send", (cx) => this.own.fire(cx), !text.trim(), f.kind === "close" ? "Send what must change" : "Send your own answer")) : bar);
  }

  // When it should come back: the same three times every day, or one of their own.
  whenBox(t, act, tight) {
    return v_flex().w_full().flex_none().gap(8).child(h_flex().w_full().flex_wrap().gap(6).children(this.times().map(([name, ts], n) => button(t, `t-${n}`, name, (cx) => act(stamp(ts), cx), { small: tight, lead: key(t, String(n + 1), false) }))))
      .child(tight ? this.input(t, "back", this.back.input).w_full() : this.input(t, "back", this.back.input).w(300));
  }

  // A point the orchestrator keeps, or a closed task: what it is, and the way back.
  keptDetail(t, r) {
    const l = r.l, c = r.c, x = l ?? c, set = (args, said) => (cx) => { this.reset(); crew(["points", ...args], cx, said, said); }, drops = l?.drafts ? `Click again to drop it with ${l.drafts} draft${l.drafts === 1 ? "" : "s"}` : null;
    return this.page_(`kept-${r.id}`, this.head(t, r, r.name, `closed ${at(l ? l.ts : c.ended)}`, l ? l.task : c.id), v_flex().w_full().gap(16).child(this.big(t, x.title))
      .when(Boolean(l), (el) => el.child(this.section(t, "Still open", this.md(t, `l-${l.id}`, l.text))).child(this.say(t, `${l.back ? `It comes to you ${at(l.back)}.` : "It has no day. The orchestrator looks at it once a week."}${l.who ? ` It waits for ${l.who}.` : ""}${l.about ? ` It belongs to “${l.about}”.` : ""}`)).when(Boolean(l.note), (e2) => e2.child(div().text_size(12).text_color(t.muted).child(l.note)))
        .child(h_flex().w_full().flex_wrap().gap(6).child(this.button(t, "l-when", "Bring it back on…", () => { this.putOff = this.putOff === r.id ? null : r.id; }, { on: this.putOff === r.id }))
          .child(drops ? this.twice(t, `ld-${l.id}`, "Done", drops, set(["done", l.id, "You said it is done"], "Marked as done")) : this.button(t, `ld-${l.id}`, "Done", set(["done", l.id, "You said it is done"], "Marked as done"))).child(this.twice(t, `lr-${l.id}`, "Not needed", drops ?? "Click again to drop it for good", set(["remove", l.id], "Removed")))
          .when(Boolean(l.oncall) && this.hasPage("On-call"), (e2) => e2.child(this.button(t, "l-oncall", "Open On-call", () => openSheet("On-call", { show: l.oncall, end: { tiny: l.tiny, customer: l.customer, text: l.text, ts: l.ts } })))))
        .when(this.putOff === r.id, (e2) => e2.child(this.whenBox(t, (s, cx) => set(["set", l.id, "--on", s], "It comes back then")(cx)))))
      .when(Boolean(c), (el) => el.child(this.section(t, c.closed_by === "main" ? "Closed by the orchestrator" : "How it ended", this.md(t, `c-${c.id}`, c.outcome || "Not recorded"))).child(h_flex().child(this.button(t, "reopen", "Reopen", (cx) => { crew(["resume", c.id], cx, "Reopen", "Open again, with its whole chat"); }, true))))
      .when(x.links?.length > 0, (el) => el.child(this.section(t, "Links", ...x.links.slice(0, 6).map((u, n) => this.link(t, `kl-${n}`, u))))));
  }

  hasPage(title) { return pages().some((p) => p.title === title); }

  // An item of another module: what it says, its buttons, and the way to its own page, which has everything else.
  feedPane(t, r) {
    const e = r.e, done = this.pressed?.[r.id] ?? {}, open = (e.links ?? []).filter(([, url]) => isWeb(url)).map(([label, url], n) => this.button(t, `fe-l${n}`, label, () => exec("open", [url]), { small: true, icon: "external-link" }));
    const click = (b) => (cx) => {
      if (this.pressed?.[r.id]?.busy) return; this.pressed = { ...this.pressed, [r.id]: { busy: b.busy ?? `${b.label}…` } }; cx.notify();
      cx.spawn(async (cx) => { const x = await press(r, b); this.pressed = { ...this.pressed, [r.id]: x.stays ? {} : { ...x, b } }; if (x.ok && b.say) crew(["say", "--about", this.about(r), "--", b.say], cx, "Your message", "Sent to the orchestrator"); this.reloadFeeds?.(cx); cx.notify(); });
    };
    const buttons = done.busy ? [this.dead(t, done.busy)] : done.ok ? [this.dead(t, done.more ? "Done, with a remark" : done.b.done ?? "Done")]
      : (e.buttons ?? []).map((b, n) => b.sure ? this.twice(t, `fe-${n}-${r.id}`, b.label, b.sure, click(b), b.main) : this.button(t, `fe-${n}-${r.id}`, b.label, click(b), b.main));
    return v_flex().size_full().child(this.page_(`fe-${r.id}`, this.head(t, r, e.name, [e.sub, e.ts && `since ${at(e.ts)}`].filter(Boolean).join(", ")), this.big(t, e.title),
      e.text && this.card(t, this.md(t, `fe-${r.id}`, e.text)), buttons.length > 0 && v_flex().w_full().gap(8).child(h_flex().w_full().flex_wrap().gap(6).children(buttons)).when(Boolean(e.note) && !done.ok, (el) => el.child(says(t, e.note, "small", "muted").w_full()))
        .when(Boolean(done.more), (el) => el.child(says(t, cut(done.more ?? "", 220), "small", "working").w_full())).when(Boolean(done.why), (el) => el.child(says(t, `Not done: ${cut(done.why ?? "", 220)} ${done.b?.instead ?? ""}`, "small", "blocked").w_full())),
      h_flex().w_full().flex_wrap().gap(8).child(this.button(t, "fe-open", `Open in ${r.of.title}`, () => openSheet(r.of.title, e.open ? { show: e.open } : {}), { small: true })).children(open)))
      .child(this.dock(t, this.box_(t, "msg", [says(t, "To the orchestrator", "small", "muted").px(6)])));
  }

  // The keys, always in sight below the question.
  followFoot(t, r) {
    const live = itemOf(r) && !r.over && !r.gone, n = this.optionsOf(r).length, link = r?.f?.terminal ? "open its tab" : r?.i?.links?.[0] ? openIn(r.i).toLowerCase().replace("slack", "Slack").replace("jira", "Jira") : null;
    const find = this.query() ? ["Esc", "clear the filter"] : r ? ["/", "filter"] : null;
    const keys = this.finding ? [...(this.list.length > 1 ? [["↑ ↓", "move"]] : []), ...(r ? [["Enter", "to the list"]] : []), ...(this.query() ? [["Esc", "clear the filter"]] : [])] : [...(this.waiting().length > 1 || r && this.list.length > 1 ? [["↑ ↓", "move"]] : []), ...(live && takes(r) ? [...(n ? [[n > 1 ? `1 to ${n}` : "1", "choose"], ["Enter twice", "send"]] : []), ["W", "own answer"]] : []), ...(live && !r.off ? [["L", "later"]] : []), ...(live && takes(r) ? [["N twice", r.f?.kind === "close" ? "leave it open" : "not needed"]] : []), ...(live && link ? [["O", link]] : [])];
    if (!this.finding && find && (this.query() || keys.length < 6)) keys.push(find); // not on a second line only for this one
    return keys.length ? h_flex().flex_none().w_full().px(EDGE).pb(12).gap(12).flex_wrap().text_size(12).children(keys.map(([k, what]) => h_flex().flex_none().gap(6).items_center().child(key(t, k)).child(div().text_color(t.muted).child(what)))) : null;
  }

  // Nothing to answer: why, and the way back to the rest.
  none_(t, over) {
    const said = this.search.input.value().trim(), q = said && ` “${cut(said, 40)}”`, type = this.type(), where = type ? ` in ${typeName(type)}` : "", below = this.aside + this.ended, n = this.others;
    const title = !over ? "" : q ? (below ? `Nothing with${q}${where} needs you` : `No match for${q}${where}`) : type ? `Nothing${where} needs you` : "Nothing needs you";
    const more = n ? `${q ? "Found in" : "Waiting in"} other types: ${n}.` : q ? (below ? "What was found is under “Not for you now”." : "“Not for you now” was searched too.") : "New questions, and what others need from you, show up here.";
    return empty(t, title, more, (q || type) && h_flex().gap(6).children([type && this.button(t, "all-types", "Show all types", (cx) => this.choose("all", cx)), q && this.button(t, "no-filter", "Clear the filter", (cx) => this.noFilter(cx))].filter(Boolean)));
  }

  followPane(t, r) {
    return v_flex().size_full().child(r.f ? this.followDetail(t, r) : this.itemDetail(t, r)).children([this.followAnswer(t, r), this.followFoot(t, r)].filter(Boolean));
  }
}

// The count for the header and the board, and what is up next.
export const nextUp = (data) => { const l = need(data); return { n: l.length, by: Object.fromEntries(ORDER.map((s) => [s, l.filter((i) => originOf(i) === s).length])), first: l[0], stop: l.some((i) => i.kind === "prompt"), text: l[0] ? cut(plainText(titleOf(l[0])), 200) : "" }; };

// ---- "Needs you" at the top of the side panel: one question at a time, with everything to answer it. It asks for no space when nothing needs the user.
export class Side extends Inbox {
  startSide(cx) { this.page = "Side"; this.at = {}; this.tab = {}; this.startFollow(cx); }

  // What was sent and did not go in yet, where the user clicked, with the reason. It goes when the message does. Their answers show at once;
  // what waits for the orchestrator only after half a minute, or it would come and go while they type there.
  held_(t, task) {
    const why = (h, whose) => (h.why ?? "it goes out in a moment").replace("the user is", "you are").replace("its input box", `${whose} input box`), m = this.data.main;
    const line = (id, said, label, act) => h_flex().id(id).w_full().flex_none().p(SIDE).gap(10).items_center().rounded(R.card).border(1).border_color(t.working).bg(t.surface).child(icon(t, "clock", 16, "working")).child(says(t, said, "small").flex_1().min_w(0)).child(this.button(t, `${id}-go`, label, act, { small: true }));
    return [...(this.data.tasks ?? []).filter((x) => x.held && (task ? x.id === task : x.held.mine)).map((x) => line(`held-${x.id}`, `Waiting: ${why(x.held, "the worker's")}. ${x.held.mine ? "Your answer" : "A message"} for “${cut(x.title, 60)}” goes in by itself after that.`, "Open its tab", () => this.openTab({ f: x }))),
      ...(!task && m?.held && Date.now() / 1000 - m.held.since > 30 ? [line("held-main", `Waiting: ${why(m.held, "the orchestrator's")}. The orchestrator gets its messages after that.`, "Open the chat", () => toMain(m))] : [])];
  }

  // Its rows. With a task: only what that task asks.
  sideRows(t, task) { return need(this.data).filter((i) => !this.gone[i.id] && (!task || i.kind && i.task === task)).map((i) => i.kind ? this.askRow(t, i, "") : this.itemRow(i, "")); }

  side(t, task) {
    this.back_(); this.page = task ? "Task" : "Side"; this.list = this.sideRows(t, task);
    const r = this.current(), w = this.waiting(), pos = w.findIndex((x) => x.id === r?.id); if (!r) return null;
    this.at[this.page] = r.id; this.mine(r);
    const { f, i } = r, said = f && !points_(f) && f.kind !== "prompt" ? cut(plainText(besides(f.ask, f.title) || (f.kind === "close" ? "" : f.context)), 200) : "", stop = f?.kind === "prompt", src = sourceOf(r), color = stop ? t.blocked : t.ansi5, open = () => openSheet(INBOX, { show: r.id }), wrap = (s, size, tone) => div().w_full().text_size(size).line_height(`${Math.round(size * 1.42)}px`).text_color(tone).child(s);
    const { pick, quietly } = this.parts(t, r, true), row = () => h_flex().w_full().flex_wrap().gap(6), points = points_(f) ? f.ask.split("\n") : [], link = i?.links?.[0];
    const when = this.button(t, "k-later", this.putOff === r.id ? "Later: when?" : "Later", () => { this.putOff = this.putOff === r.id ? null : r.id; }, { on: this.putOff === r.id, small: true }), more = this.button(t, "k-more", "Details", open, { small: true });
    return v_flex().id("needs-you").w_full().flex_none().p(SIDE).gap(8).rounded(R.card).bg(t.surface).border(1).border_color(`${color}80`)
      .when(!task, (el) => el.child(h_flex().w_full().gap(6).items_center().child(icon(t, "circle-question-mark", 14, color)).child(says(t, "Needs you", "small", color).flex_none().font_medium()).child(div().flex_1())
        .when(w.length > 1, (e2) => e2.child(steps(t, "k", `${pos + 1} of ${w.length}`, (by) => (cx) => this.move(by, cx))))))
      .child(h_flex().w_full().gap(8).items_start().child(mark(t, src, 18)).child(v_flex().flex_1().min_w(0).child(h_flex().w_full().gap(6).child(word(t, src, 12)).when(Boolean(f?.customer), (e2) => e2.child(div().flex_1().min_w(0).truncate().text_size(12).font_semibold().text_color(t.foreground).child(f.customer)))).child(wrap(f ? (task ? null : f.about) ?? ASKS[f.kind] : i.source === "slack" ? `${i.place}, from ${r.name}` : i.source === "jira" ? i.key : `${day(r.ts)} ${clock(r.ts)}`, 12, t.muted))))
      .child(wrap(cut(r.title, 900), 13, t.foreground).font_semibold())
      .when(Boolean(said), (el) => el.child(wrap(said, 12, t.muted)))
      .children(points.map((l) => wrap(plainText(l.replace(/^- /, "• ")), 12, t.muted)))
      .when(Boolean(i && about(i)), (el) => el.child(wrap(about(i ?? {}), 12, t.muted)))
      .when(Boolean(i), (el) => el.child(row().when(Boolean(link), (e2) => e2.child(this.button(t, "k-link", openIn(i), () => exec("open", [link]), { kind: "main", small: true }))).child(when).child(this.noButton(t, r, quietly[0], { small: true })).child(more)))
      .when(stop, (el) => el.when(Boolean(f.prompt?.command), (e2) => e2.child(div().w_full().p(8).rounded(8).bg(t.background).font_family(settings().font_family ?? "JetBrains Mono").text_size(11).line_height("16px").text_color(t.foreground).child(cut(f.prompt.command, 900)))).child(row().child(this.button(t, "k-tab", "Open its tab to answer", () => this.openTab(r), { kind: "main", small: true })).child(when).child(more)))
      .when(Boolean(f) && !stop, (el) => el.when(this.putOff !== r.id, (el) => el.child(v_flex().w_full().gap(8).child(v_flex().w_full().rounded(8).when(f.options.length > 0, (e2) => e2.border(1).border_color(t.border)).overflow_hidden().children(this.optionsOf(r).map((o, x) => pick(x, o))))
          .child(composer(t, this.focus_ === "own", bare(t, this.own.input), [says(t, "Your own answer", "small", "muted").px(6)], sendButton(t, "own-send", (cx) => this.own.fire(cx), !this.own.input.value().trim(), "Send your own answer")))))
        .child(row().child(when).child(this.noButton(t, r, quietly[0], { small: true })).when(Boolean(f.terminal) && !task, (e2) => e2.child(this.button(t, "k-tab", "Open its tab", () => this.openTab(r), { small: true }))).child(more)))
      .when(this.putOff === r.id, (el) => el.child(this.whenBox(t, (s, cx) => this.off(r, s, cx), true)));
  }
}
