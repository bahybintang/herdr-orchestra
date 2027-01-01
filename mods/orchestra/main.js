// Crew: everything of the window that is not a terminal and not the sidebar's list. Reads ~/.crew/view/*.json (written by the crew recorder) and runs `crew` for the buttons.
// Roles, one per block of layouts/herdr-orchestra.json: top (the bar over everything), line (under the orchestrator's chat), side (the room beside it), board (the details at the right),
// panel (the head of Files and Changes), start (in the place of the chat until the first one runs), pane (under each terminal of a tab), foot (the icons at the sidebar's bottom), page (the pages). As a window: settings. As a menu: menu.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { checking, focused, home, layout, layoutOptions, nextCommand, openOverlay, panes, props, readTextFile, run, setShared, settings, shared, spaces, theme, window } from "herdr";
import { SETTINGS, followPages, pageOf, pages } from "./pages.js";
import { setUp, whenThere } from "./setup.js";
import { Sheet } from "./sheet.js";
import { nextUp } from "./inbox.js";
import { INBOX, OPEN, openSheet as sheet } from "./open.js";
import { SOURCES, mark, moduleSources } from "./source.js";
import { busiest, followFeeds, path, waiting } from "./feeds.js";
import { orchestratorLine, paneLine } from "./pane.js";
import { R, SIDE, button, card, empty, heading, icon, letters, menu, spinner, tabs, tag, text } from "./ui.js";
import { HOME, LOOK, PAGE_, WORK, ago, back, badge, branchOf, clock, crew, cut, day, find, fitFoot, flipMain, fold, follow, go, hold, hue, lasted, model, money, narrow, oneLine, pageAt, place, plainText, show, tabName, tell, two, typeIn, view } from "./util.js";

const HOLD = 700; // ms that Escape stays away from the terminal after it closed something
const pinned = () => layoutOptions()?.keep_details === true; // chosen in Herdr's Look: the details are always there, and Herdr refuses to hide them
const DETAILS = ["crew-board", "crew-task"]; // the same panel beside the chat and beside a tab: open or closed together

export default class Crew extends Sheet {
  init(p, cx) {
    super.init(p, cx);
    this.role = props()?.role ?? "board"; this.all = null;
    this.data = { tasks: [], inbox: [], main: null, max: 10 }; this.src = {};
    if (this.role === "panel") return;
    if (this.role === "page") { this.startSheet(cx); return; }
    if (this.role === "search") { this.startSearch(cx); return; }
    if (this.role === "settings") { this.startWindow(cx); return; }
    if (this.role === "menu") { if (!checking()) { follow(cx, ["board"], (_n, d) => { this.data = d; }); OPEN.push(this); cx.spawn(async () => { for (;;) if (await nextCommand() === "esc" && OPEN.at(-1) === this) { this.leave(); hold(); } }); } return; }
    if (this.role === "hold") { this.startHold(cx); return; }
    if (this.role === "start") { if (!checking()) whenThere(cx, (there, cx) => { this.there = there; cx.notify(); }); return; }
    if (this.role === "board") { this.startSide(cx); this.field_("msg", "Ask the orchestrator about this task", (text, cx) => { const x = this.shown(); if (!x) return false; crew(["say", "--task", x.id, "--", text], cx, "Your message", "Sent to the orchestrator"); }); }
    if (checking()) return;
    if (["line", "pane"].includes(this.role)) { follow(cx, ["board"], (_n, d) => { this.data = d; }); return; }
    if (this.role !== "pane") followFeeds(cx, (d) => { this.feeds = d; });
    this.reload = follow(cx, this.role === "board" ? ["board", "sources", "history", "costs"] : this.role === "foot" ? ["board", "sources"] : ["board"], (n, d) => { if (n === "board") this.data = d; else if (n === "sources") this.src = { ...this.src, ...d }; else if (n === "history") this.past = d; else this.costs = d; });
    if (this.role === "foot") { const read = async (cx) => { const p = pages().find((p) => p.rows?.limits); let l = null; if (p) try { l = JSON.parse(await readTextFile(path(p.rows.file))).limits; } catch (_e) { /* not read yet */ } this.plan = l; cx.notify(); }; cx.spawn(read); cx.timer.every(3000, (cx) => cx.spawn(read)); } // a loop with cx.sleep stopped for good when the first read had no page to wait for: a new setup
    if (this.role === "foot") { const look = async (cx) => { let d = null; try { d = JSON.parse(await readTextFile(`${home()}/.crew/.recorder`)); } catch (_e) { /* an older recorder, or it writes just now */ } const late = Boolean(d?.at) && Date.now() / 1000 - d.at > 120, was = this.late; this.late = late; this.ill = late && was ? { at: d.at, why: d.bad } : !late && d?.bad ? { why: d.bad } : null; cx.notify(); }; cx.spawn(look); cx.timer.every(20000, (cx) => cx.spawn(look)); } // late twice in a row: after sleep the recorder needs a moment
    // Keys reach what is on screen. The top bar always is, so it alone listens.
    if (this.role === "top") followPages(cx);
    if (this.role === "top") cx.spawn(async (cx) => {
      for (;;) {
        const c = await nextCommand(), page = c === "search" ? "Search" : c === "settings" ? SETTINGS : pageOf(c);
        if (page) sheet(page);
        if (c === "fresh") this.fresh(cx);
        if (c === "back" && pageAt()) { back(); hold(); } // the page of another module has nothing left to close
        if (c === "work") show(WORK);
        if (c === "next") this.toSide(true);
        if (c === "main") flipMain(this.data.main);
        if (c === "note") sheet(INBOX, { add: true });
        if (c === "ticket") { const p = pages().find((p) => p.new); if (p) sheet(p.title, { add: true }); else tell({ title: "The Jira module is off", body: "New tickets are made on its page." }); }
        if (c === "board") this.flipDetails();
        if (c === "sidebar") run("layout.toggle", { id: "sidebar" });
        if (c === "fold") fold();
      }
    });
  }

  // See hold() in util.js. Every Escape that comes makes it wait again, so a held key never gets through.
  startHold(cx) {
    this.keys = cx.focus_handle(); this.keys.focus(); this.till = Date.now() + HOLD; if (checking()) return; OPEN.push(this);
    cx.spawn(async () => { for (;;) if (await nextCommand() === "esc") this.till = Date.now() + HOLD; }); cx.timer.every(50, () => { if (Date.now() > this.till) this.endHold(); });
  }
  // Then the keyboard is the terminal's, not the page's that was closed.
  endHold() { if (this.gone) return; this.gone = true; this.leave(); if (view() !== PAGE_ && OPEN.at(-1) === this) typeIn(); }
  holdKey(e) { if (e.key === "escape") { this.till = Date.now() + HOLD; return; } const m = e.modifiers ?? {}, to = view() === HOME ? find(layout(), "chat")?.content?.terminal : view() === WORK ? (panes().find((p) => p.focused) ?? focused())?.terminal : null; this.endHold(); if (to && !(m.platform || m.cmd)) run("terminal.send_key", { terminal: to, keys: e.keystroke }); }

  fresh(cx) { show(HOME); crew(["fresh"], cx, "New orchestrator chat"); }

  // ---- the details at the right
  detailsOpen() { return pinned() || !find(layout(), view() === HOME ? DETAILS[0] : DETAILS[1])?.hidden; }
  flipDetails(on = !this.detailsOpen()) { if (pinned()) return; for (const id of DETAILS) if (Boolean(find(layout(), id)?.hidden) === on) run(on ? "layout.show" : "layout.hide", { id }); if (on && view() === WORK && !find(layout(), "panel")?.hidden) run("layout.hide", { id: "panel" }); }
  // One panel beside a tab: opening the files closes the details, and the other way round.
  flipFiles() { const open = !find(layout(), "panel")?.hidden; if (!open && !pinned() && !find(layout(), "crew-task")?.hidden) run("layout.hide", { id: "crew-task" }); run(open ? "layout.hide" : "layout.show", { id: "panel" }); }
  // cmd-shift-j: the details with the question; when they show that already, the next one. One toast when there is nothing, however often it is pressed.
  toSide(step) {
    const up = nextUp(this.data);
    const p = busiest(this.feeds); if (!up.n && p) { sheet(p.title); return; }
    if (!up.n) { tell({ title: "Nothing needs you" }); return; }
    if (pageAt()) back();
    const shut = !this.detailsOpen(); if (shut) this.flipDetails(true);
    setShared("crew.side", { at: Date.now(), step: Boolean(step) && !shut });
  }
  // The panel's own part of that: from a task's page back to the questions, or one further.
  called() {
    const s = shared("crew.side"), fresh = s?.at && s.at !== this.callAt && Date.now() - s.at < 5000; this.callAt = s?.at;
    if (!fresh) return;
    const x = this.shown(); if (x) { this.all = x.id; return; }
    if (s.step && this.page === "Side") { const n = this.next(this.current()); if (n) { this.at.Side = n.id; this.reset(); } }
  }
  // The task whose terminal has the screen, unless the user went back to the list.
  shown() {
    if (view() !== WORK) return null;
    const x = this.data.tasks.find((x) => x.terminal && x.terminal === focused()?.terminal);
    if (this.all && this.all !== x?.id) this.all = null;
    return x && this.all !== x.id ? x : null;
  }

  // ---- the bar over everything: where you are at the left, the panels at the right
  top(t) {
    const at = view(), page = pageAt(), hid = find(layout(), "sidebar")?.hidden, w = window(), lights = w?.platform === "macos" && !w.fullscreen;
    const crumb = (pic, name, ...kids) => [pic, text(t, name, "body", "muted").flex_none().font_medium(), text(t, "/", "body", "dim").flex_none(), ...kids];
    const act = (id, pic, tip, does, on) => button(t, id, "", does, { icon: pic, kind: "quiet", small: true, tip, on });
    const home = () => { const m = this.data.main; return crumb(icon(t, "diamond", 16, "accent"), "Orchestrator", button(t, "home-menu", h_flex().gap(4).items_center().child(text(t, m ? `Chat since ${day(m.started).toLowerCase()} ${clock(m.started)}` : pages().length ? "Not running" : "Not set up yet").font_medium()).child(icon(t, "chevron-down", 14)), () => this.pop("home", 260, 4), { kind: "quiet", small: true, tip: "Chat menu", name: "Chat menu" }).px(6)); };
    const details = pinned() ? [] : [act("details", "details", this.detailsOpen() ? "Hide details" : "Show details", () => this.flipDetails(), this.detailsOpen())], files = !find(layout(), "panel")?.hidden;
    return h_flex().size_full().overflow_hidden().pl(hid && lights ? 84 : hid ? 12 : 24).pr(12).gap(8).items_center().bg(t.background)
      .when(Boolean(hid), (el) => el.child(act("side-show", "sidebar", "Show the sidebar", () => run("layout.show", { id: "sidebar" }))))
      .child(h_flex().flex_1().min_w(0).gap(8).items_center().overflow_hidden().children(page ? [text(t, page).flex_none().font_medium()] : at === HOME ? home() : this.where(t, crumb)))
      .when(!page, (el) => el.child(h_flex().flex_none().gap(4).children(at === HOME ? details : [...details, act("split", "panel-bottom", "New terminal below", () => run("pane.split", { direction: "down" })), act("files", "panel-right", files ? "Hide files and changes" : "Show files and changes", () => this.flipFiles(), files)])));
  }
  // The project, then its tabs: the one on screen is the title, the others stand beside it.
  where(t, crumb) {
    const w = spaces().find((s) => s.active); if (!w) return [text(t, "No space open", "body", "muted")];
    const all = panes(), list = w.tabs ?? [], one = list.length < 2, at = focused()?.tab ?? list[0]?.id;
    const tab = (b) => {
      const ps = all.filter((p) => p.tab === b.id), on = b.id === at, x = this.data.tasks.find((x) => x.terminal && ps.some((p) => p.terminal === x.terminal)), name = tabName(b, ps, this.data.tasks), state = x && ["needs", "working"].includes(x.group) ? x.group : null;
      const menu = () => openOverlay({ mod: "orchestra-side", kind: "popup", width: 220, height: 260, props: { menu: "tab", tab: b.id, space: w.id } });
      return h_flex().id(`t-${b.id}`).h(28).px(8).gap(6).items_center().min_w(on ? 90 : 40).max_w(one ? 640 : 260).rounded(R.control).cursor_pointer().tooltip(name).when(on && !one, (el) => el.bg(t.selected)).when(!on, (el) => el.flex_initial()).hover((s) => s.bg(on && !one ? t.selected : t.hover))
        .on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_mouse_down("right", (_e, cx) => { cx.stop_propagation(); menu(); }).on_mouse_down("middle", (_e, cx) => { cx.stop_propagation(); run("tab.close", { id: b.id }); })
        .on_click((e, cx) => { cx.stop_propagation(); if ((e.click_count ?? 1) > 1) run("tab.rename", { id: b.id }); else if (on) menu(); else run("tab.select", { id: b.id }); })
        .when(Boolean(state) && !on, (el) => el.child(state === "working" ? spinner(t, 12) : icon(t, LOOK.needs[2], 13, LOOK.needs[1]))).child(text(t, name, "body", on ? "foreground" : "muted").min_w(0).truncate().font_medium()).when(on, (el) => el.child(icon(t, "chevron-down", 14)));
    };
    return [...crumb(letters(t, two(w.name), hue(t, w.name)), w.name), ...list.map(tab), button(t, "tab-new", "", () => openOverlay({ mod: "new-menu", kind: "popup", width: 260, height: 500 }), { icon: "plus", kind: "quiet", small: true, tip: "New tab, agent or space" })];
  }
  pop(kind, width, rows) { openOverlay({ mod: "orchestra", kind: "popup", width, height: rows * 28 + 18 + 9, props: { role: "menu", kind } }); }
  popMenu(t) {
    const shut = () => this.leave(), does = (id, label, pic, act, more) => ({ id, label, icon: pic, act: (cx) => { shut(); act(cx); }, ...more });
    const rows = [does("board", "Show or hide details", "details", () => this.flipDetails()), does("chats", "Earlier chats", "history", () => sheet("History", { chats: true })), does("note", "New note", "notebook-pen", () => sheet(INBOX, { add: true })), null,
      { id: "fresh", label: "New orchestrator chat", icon: "compose", sub: "⇧⌘N", arm: "fresh", sure: "Click again. This chat moves to History", act: (cx) => this.arm("fresh", cx, (cx) => { this.fresh(cx); shut(); }) }];
    return menu(t, "pop", rows, this.armed, 258).mt(0).border(0).rounded(0).shadow_none();
  }

  // ---- the sidebar's bottom: the limits in one line, and the fixed place of every page. On a page the line is the way back.
  // In the place of the limits when crew's recorder stopped or a file of it is broken: without this, all would look quiet.
  illLine(t, slim) {
    const { at, why } = this.ill, title = at ? `crew has not followed your work since ${clock(at)}` : why, tip = at && why ? `${title}. ${why}` : title, again = (cx) => crew(["restart"], cx, "Start crew again", "crew starts again");
    if (slim) return button(t, "ill", "", again, { icon: "circle-alert", kind: "quiet", tip: `${tip}. Click to start it again.` });
    return h_flex().id("ill").h(32).px(10).gap(8).items_center().rounded(R.row).bg(`${t.blocked}1f`).tooltip(tip).child(icon(t, "circle-alert", 14, "blocked")).child(text(t, at ? `Not followed since ${clock(at)}` : why, "small").flex_1().min_w(0).truncate()).when(Boolean(at), (el) => el.child(button(t, "ill-go", "Start again", again, { small: true })));
  }

  foot(t) {
    const page = pageAt(), up = nextUp(this.data).n + waiting(this.feeds), meter = pages().find((p) => p.rows?.limits), plan = (meter && this.plan) ?? [], get = (n) => plan.find((u) => u.name === n), all = [["5h", get("5h")], ["Week", get("Week")]].filter(([, u]) => u), tone = (n) => n >= 90 ? "blocked" : n >= 75 ? "working" : "muted";
    const pic = ({ title: name, icon: pic_ }, tip, sign) => button(t, `go-${name}`, "", () => sheet(name), { icon: pic_, kind: "quiet", tip: tip ?? name, name: tip ?? name, on: page === name }).relative().when(Boolean(sign), (el) => el.child(sign));
    const count = up > 0 && h_flex().absolute().top(1).right(0).h(14).min_w(14).px(3).items_center().justify_center().rounded_full().bg(t.accent).text_size(9).font_bold().text_color(t.accent_foreground).child(up > 99 ? "99" : String(up));
    const signs = { // what a page's icon says besides its name
      inbox: [up ? `Inbox: ${up} need${up === 1 ? "s" : ""} you` : "Inbox", count],
    };
    for (const p of pages()) { const f = this.feeds?.[p.id]; if (p.feed) signs[p.id] = [f ? `${p.title}: ${f.word}. ${f.title}` : p.title, f && div().absolute().top(5).right(5).size(7).rounded_full().bg(t[f.tone] ?? t.dim).border(1).border_color(t.chrome)]; }
    const line = page ? h_flex().id("back").h(32).px(10).gap(8).items_center().rounded(R.row).cursor_pointer().text_color(t.muted).hover((s) => s.bg(t.hover)).on_click(() => back()).role("button").child(icon(t, "arrow-left", 16)).child(text(t, "Back", "body", "muted").font_medium()).child(div().flex_1()).child(text(t, "Esc", "small", "dim"))
      : !meter ? div().h(32) : h_flex().id("limits").h(32).px(10).gap(10).items_center().rounded(R.row).cursor_pointer().hover((s) => s.bg(t.hover)).on_click(() => sheet(meter.title)).tooltip("Claude's limits. Click for usage and cost").role("button").child(text(t, "Claude", "small", "muted").flex_1()).children(all.length ? all.map(([n, u]) => h_flex().flex_none().gap(4).child(text(t, n, "small", "dim")).child(text(t, `${u.used}%`, "small", tone(u.used)).font_medium())) : [text(t, this.src.errors?.[meter.id] ? "Not known" : "Loading", "small", "dim")]);
    fitFoot(); const slim = narrow(), most = Math.max(0, ...all.map(([, u]) => u.used)), short = page ? button(t, "back", "", () => back(), { icon: "arrow-left", kind: "quiet", tip: "Back (Esc)" }) : !meter ? div().h(28) : h_flex().id("limits").h(28).items_center().cursor_pointer().tooltip("Claude's limits. Click for usage and cost").on_click(() => sheet(meter.title)).child(text(t, all.length ? `${most}%` : "–", "small", tone(most)).font_medium());
    return v_flex().size_full().px(8).pb(8).justify_end().gap(2).bg(t.chrome).when(slim, (el) => el.items_center()).child(this.ill && !page ? this.illLine(t, slim) : slim ? short : line)
      .child((slim ? v_flex().items_center().gap(2) : h_flex().w_full().justify_between()).children([...pages().filter((p) => p.title === SETTINGS), ...pages().filter((p) => p.title !== SETTINGS)].map((p) => pic(p, ...(signs[p.id] ?? [])))));
  }

  // ---- the details
  // A thing to open: who, what, since when.
  sideCard(t, id, pic, name, tone, title, when, sub, act, line) {
    return v_flex().id(id).w_full().flex_none().p(SIDE).gap(3).rounded(R.card).bg(t.surface).border(1).border_color(line ?? t.border).cursor_pointer().hover((s) => s.bg(t.hover)).on_click(act)
      .child(h_flex().w_full().gap(8).items_center().child(pic).child(text(t, name, "small", tone).flex_1().min_w(0).truncate().font_medium()).child(when)).child(text(t, title).w_full().font_medium()).when(Boolean(sub), (el) => el.child(text(t, sub, "small", "muted").w_full()));
  }
  // What needs the user now, and what is done. What works or waits stands in the sidebar.
  board(t) {
    const all = this.data.tasks, of = (g) => all.filter((x) => x.group === g).sort((a, b) => b.since - a.since), ask = this.side(t), mods = pages().map((p) => [p, this.feeds?.[p.id]]).filter(([, f]) => f), cards = mods.flatMap(([p, f]) => (f.cards ?? []).map((c) => [p, c])), rests = mods.filter(([, f]) => f.rest), busy = of("working").length;
    const asks = new Set((this.data.follow ?? []).filter((i) => i.kind !== "decision").map((i) => i.task)), age = (s) => text(t, ago(s), "small", "muted").flex_none();
    moduleSources();
    const task = (x) => this.sideCard(t, `k-${x.id}`, letters(t, two(x.customer), hue(t, x.customer)), x.customer, "muted", x.title, age(x.since), cut(plainText(x.now ?? ""), x.group === "needs" ? 260 : 110), () => { this.all = null; go(x); });
    const list = (name, g) => { const rows = of(g).filter((x) => !asks.has(x.id)); return rows.length ? [heading(t, name, rows.length).px(4).pt(8), ...rows.map(task)] : []; }, calm = !ask && !cards.length && !rests.length && !of("needs").length && !of("review").length;
    return v_flex().id("board").size_full().px(SIDE).pb(SIDE).gap(8).overflow_y_scrollbar()
      .children(cards.map(([p, c]) => this.sideCard(t, `pg-${c.id}`, icon(t, p.icon, 16, "blocked"), c.name, c.tone === "blocked" ? "blocked" : "muted", c.title, text(t, c.end ?? "", "small", "muted").flex_none(), c.sub && cut(c.sub, 200), () => sheet(p.title, { show: c.open }), t[c.tone])))
      .children(this.held_(t)).when(Boolean(ask), (el) => el.child(ask)).children(rests.map(([p, f]) => h_flex().id(`rest-${p.id}`).w_full().flex_none().p(SIDE).gap(8).items_center().rounded(R.card).border(1).border_color(t.border).bg(t.surface).cursor_pointer().hover((s) => s.bg(t.hover)).on_click(() => sheet(p.title)).child(SOURCES[p.id] ? mark(t, p.id, 18) : icon(t, p.icon)).child(text(t, f.rest).flex_1().min_w(0)).child(icon(t, "chevron-right", 14))))
      .children([...list("Needs you", "needs"), ...list("Done", "review")]).when(calm, (el) => el.child(card(t, text(t, "Nothing needs you").font_medium(), text(t, busy ? `${busy} of ${this.data.max} tasks work now. They are in the sidebar.` : "New questions show up here.", "small", "muted"))));
  }

  task(t, x) {
    const ask = this.side(t, x.id), past = this.past.tasks.find((p) => p.id === x.id), branch = branchOf(x.terminal), needs = x.group === "needs";
    const ran = (past?.spans ?? []).reduce((n, [a, b]) => n + (b ?? Date.now() / 1000) - a, 0), fact = ([pic, n, v]) => h_flex().w_full().h(30).px(4).gap(10).items_center().child(icon(t, pic, 16)).child(text(t, n, "body", "muted").flex_none()).child(text(t, v).flex_1().min_w(0).truncate().text_right());
    const events = (past?.events ?? []).filter((e) => !["working", "stopped", "continued"].includes(e.kind)).slice(-14).reverse(), part = (name, ...body) => v_flex().w_full().px(14).py(12).gap(6).border_t(1).border_color(t.border).child(heading(t, name)).children(body);
    const all = v_flex().w_full().flex_none().rounded(R.card).border(1).border_color(t.border).bg(t.surface).overflow_hidden()
      .child(v_flex().w_full().px(14).py(12).gap(6).child(h_flex().w_full().gap(8).items_center().child(letters(t, two(x.customer), hue(t, x.customer))).child(text(t, x.customer, "small", "muted").flex_1().min_w(0).truncate().font_medium()).child(badge(t, x.group)).child(button(t, "back", "", () => { this.all = x.id; }, { small: true, kind: "quiet", icon: "inbox", tip: "Show what needs you" }))).child(text(t, x.title).w_full().font_semibold())
        .when(x.tags?.length > 0, (el) => el.child(h_flex().flex_wrap().gap(4).children(x.tags.map((g) => tag(t, g))))))
      .child(v_flex().w_full().px(10).py(6).border_t(1).border_color(t.border).children([["ticket", "Task", x.id], ...(pages().some((p) => p.cost) ? [["wallet", "Cost", money(this.costs.tasks?.[x.id])]] : []), ["timer", "Ran for", ran ? lasted(ran) : "–"], ["sparkles", "Model", model(x.model) ?? "–"], ["folder", "Folder", place(x.folder)], ["git-branch", "Branch", branch ?? "–"]].map(fact)))
      .when(!ask, (el) => el.child(part(needs ? "Question" : "Latest message", this.md(t, `now-${x.id}`, (needs ? x.now : x.said_md || x.now) || "Nothing yet", 13))))
      .when(Boolean(x.outcome), (el) => el.child(part("Result", this.md(t, `out-${x.id}`, x.outcome, 13)))).child(part("You asked", text(t, cut(oneLine(x.ask) || "–", 260), "small").w_full()))
      .when(x.links?.length > 0, (el) => el.child(part("Links", ...x.links.map((l, i) => this.link(t, `l-${i}`, l)))))
      .when(events.length > 0, (el) => el.child(part("What happened", ...events.map((e) => h_flex().id(`e-${e.ts}-${e.kind}`).w_full().gap(8).items_start().tooltip(day(e.ts)).child(text(t, clock(e.ts), "small", "dim").w(36).flex_none()).child(text(t, `${e.kind[0].toUpperCase()}${e.kind.slice(1)}${e.text ? `: ${cut(oneLine(e.text), 160)}` : ""}`, "small", "muted").flex_1().min_w(0))))))
      .child(h_flex().w_full().px(10).py(10).gap(6).items_center().border_t(1).border_color(t.border).when(x.group === "review", (el) => el.child(button(t, "ok", "Mark reviewed", (cx) => crew(["review", x.id], cx, "Mark reviewed"), { kind: "main", small: true })))
        .child(this.twice(t, `c-${x.id}`, "Close task", x.group === "working" ? "Click again to stop the worker and close it" : "Click again to close it. History keeps it", (cx) => crew(["close", "--force", "--", x.id, oneLine(x.outcome || x.now) || "Closed from the panel."], cx, "Close task"), { small: true })));
    return v_flex().size_full().child(v_flex().id(`task-${x.id}`).flex_1().min_h(0).w_full().px(SIDE).pb(SIDE).gap(8).overflow_y_scrollbar().children([...this.held_(t, x.id), ask, all].filter(Boolean)))
      .child(div().w_full().flex_none().px(SIDE).pb(SIDE).child(this.box_(t, "msg", [text(t, "To the orchestrator", "small", "muted").px(6)])));
  }

  panel(t) {
    const at = find(layout(), "panel-body")?.active ?? "files";
    return h_flex().size_full().px(10).gap(6).items_center().bg(t.background).border_b(1).border_color(t.border).child(tabs(t, "panel", [["files", "Files"], ["changes", "Changes"]], at, (id) => run("layout.select", { stack: "panel-body", child: id }))).child(div().flex_1())
      .child(button(t, "panel-x", "", () => run("layout.hide", { id: "panel" }), { icon: "close", kind: "quiet", small: true, tip: "Close" }));
  }

  render(cx) {
    const t = theme();
    switch (this.role) {
      case "top": return this.top(t);
      case "foot": return this.foot(t);
      case "line": return orchestratorLine(this, t);
      case "start": if (this.there === undefined) return div().size_full().bg(t.background); if (!this.there) return v_flex().id("setup").size_full().bg(t.background).items_center().justify_center().overflow_y_scrollbar().p(24).child(v_flex().w_full().max_w(520).gap(6).child(icon(t, "diamond", 22, "accent")).child(text(t, "Not set up yet", "title").font_semibold().w_full()).child(setUp(t, this)));
        return v_flex().size_full().bg(t.background).child(empty(t, "Start your orchestrator", "It is the one agent you talk to. Tell it what you want done: it starts a worker for each task, follows them, and brings you their questions.", button(t, "start", this.began ? "Starting" : "Start", (cx) => { this.began = true; this.fresh(cx); cx.notify(); }, { kind: "main", off: Boolean(this.began) }), "diamond"));
      case "pane": return paneLine(this, t);
      case "panel": return this.panel(t);
      case "page": return this.sheet(t, cx);
      case "settings": return this.settingsWindow(t);
      case "search": return this.searchWindow(t);
      case "menu": return this.popMenu(t);
      case "hold": return div().size(1).track_focus(this.keys).on_key_down((e, cx) => { this.holdKey(e); cx.stop_propagation(); });
      default: { this.called(); const x = this.shown(); return v_flex().size_full().bg(t.background).pt(4).child(x ? this.task(t, x) : this.board(t)); }
    }
  }
  measured(el) { return el.id("head").on_size_change((size, cx) => { const w = Math.round(size.width / (settings()?.zoom ?? 1)); if (w !== this.room) { this.room = w; cx.notify(); } }); }
}
