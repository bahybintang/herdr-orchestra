// The On-call page of the on-call agent. Alone it opens as a window, or in a tab of its own. With crew it stands in
// crew's main area, and can also write to the orchestrator.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { appHome, checking, exec, layout, nextCommand, openOverlay, props, run, setShared, shared, theme } from "herdr";
import { Links } from "./links.js";
import { ONCALL } from "./oncall.js";
import { button, empty, group, icon, letters, loading } from "./ui.js";
import { clock, find, hue, two } from "./common.js";

const PAGE = "On-call",
  BLOCK = "page-oncall"; // the block that crew's recorder puts in its main area
const OPEN = []; // settings windows that are open: Escape is for them
const inCrew = () => {
  const body = find(layout(), "crew-body");
  return body && find(body, BLOCK) ? body : null;
};

export default class OncallPage extends Links {
  init(p, cx) {
    super.init(p, cx);
    this.role = props()?.role ?? "page";
    this.page = PAGE;
    this.src = {};
    this.startPage(cx);
    this.startQueues(cx);
    this.field_("search", "Search", () => false);
    this.search.input.on("change", (_e, cx) => cx.notify());
    if (this.role === "settings") return this.startSettings(cx);
    this.startReading(cx);
    this.startLinks();
    this.crew = false;
    this.field_("msg", "Ask the orchestrator about this", (text, cx) =>
      this.toOrchestrator(this.alertOf(this.current()), text, cx),
    );
    this.startOncall(cx);
    if (checking()) return;
    if (props()?.overlay && inCrew()) {
      this.leave();
      run("orchestra.oncall");
      return;
    } // it has a place of its own there
    cx.spawn((cx) => this.findCrew(cx));
    cx.timer.every(60000, (cx) => cx.spawn((cx) => this.findCrew(cx)));
    cx.spawn(async (cx) => {
      for (;;) if ((await nextCommand()) === "esc" && !OPEN.length && this.onScreen() && !this.esc(cx)) this.out();
    });
    if (this.onScreen()) this.keys?.focus();
  }
  async findCrew(cx) {
    let on = false;
    try {
      on = (await exec("test", ["-f", `${appHome()}/mods/orchestra/mod.json`], { timeout: 5000 })).code === 0;
    } catch (_e) {
      /* no */
    }
    if (on !== this.crew) {
      this.crew = on;
      cx.notify();
    }
  }
  onScreen() {
    if (this.role === "settings") return OPEN.includes(this);
    const body = inCrew();
    return !this.left && (!body || Boolean(props()?.overlay) || body.active === BLOCK);
  }
  // Escape with nothing left to close. In a tab of its own the page stays.
  out() {
    if (props()?.overlay) this.leave();
    else if (inCrew()) run("orchestra.back");
  }

  // ---- the settings: crew's window when crew is there, else one of its own
  openSettings(at = "work") {
    const crew = this.crew && inCrew();
    openOverlay({
      mod: crew ? "orchestra" : "orchestra-oncall",
      kind: "dialog",
      width: 880,
      props: { role: "settings", at: `oncall:${at}` },
    });
  }
  startSettings(cx) {
    this.typed = (_n, on) => {
      this.typing = on;
    };
    this.startForms(
      checking()
        ? []
        : [
            {
              id: "oncall",
              title: PAGE,
              icon: "siren",
              read: [ONCALL, "form"],
              save: [ONCALL, "act", "-", "settings"],
            },
          ],
      props()?.at,
    );
    if (checking()) return;
    OPEN.push(this);
    this.keys?.focus();
    cx.spawn(async (cx) => {
      for (;;)
        if ((await nextCommand()) === "esc" && OPEN.at(-1) === this) {
          if (this.numberBack(cx)) {
            /* the saved number is back, the window stays */
          } else if (this.menuAt) this.menuAt = null;
          else if (this.search.input.value()) this.search.input.set_value("");
          else this.leave();
          cx.notify();
        }
    });
  }
  async close(cx) {
    const n = OPEN.indexOf(this);
    if (n >= 0) OPEN.splice(n, 1);
    if (this.role === "settings") {
      setShared("oncall.keys", Date.now());
      await this.flush(cx);
    }
  }

  // ---- what it is read from
  fields() {
    return ["msg", "follow", "nowAt", "offAt"];
  }
  nameOf() {
    return "the agent";
  }
  readAt() {
    return this.oc?.error ? 0 : (this.oc?.at ?? 0);
  }
  readNow(_page, cx) {
    return this.readAgent(cx);
  }

  // ---- the list and what is open. The first thing that waits opens by itself, until the user closes it.
  current() {
    const rows = this.list ?? [],
      hit = rows.find((r) => r.id === this.at[PAGE]);
    if (hit) return hit;
    return this.closed[PAGE] || this.wide < 880
      ? null
      : (rows.find((r) => !r.past && r.group !== "Running now") ?? null);
  }
  shutItem() {
    this.picked = null;
    this.ocTab = "alerts";
    super.shutItem();
  }
  send(text, cx) {
    this.toOrchestrator(this.alertOf(this.current()), text, cx);
  }
  esc(cx) {
    if (this.numberBack(cx)) return true;
    if (
      this.ocTab === "set" &&
      !this.menuAt &&
      !this.typing &&
      !this.armed &&
      !this.search.input.value() &&
      !this.finding
    ) {
      this.shutItem();
      cx.notify();
      return true;
    }
    return super.esc(cx);
  }
  // crew asks for an alert or a draft to be shown, and gives the keyboard back when one of its windows closes.
  asked() {
    const w = shared("crew.page"),
      k = `${shared("crew.keys")}|${shared("oncall.keys")}|${this.onScreen()}`;
    if (k !== this.keyAt) {
      this.keyAt = k;
      this.wanted.push((cx) =>
        cx.timer.after(150, () => {
          if (this.onScreen() && !OPEN.length && !this.typing) this.keys?.focus();
        }),
      );
    }
    if (w?.page !== PAGE || w.at === this.askedAt) return;
    this.askedAt = w.at;
    if (Date.now() - w.at < 10000) {
      this.reset();
      this.menuAt = null;
      if (w.more?.show) this.show(w.more.show, w.more.end);
      this.wanted.push((cx) => this.refreshOncall(cx));
    }
  }
  item(t, x, on) {
    // the environment stands first in an alert's title: it belongs to the customer's name
    const [, env, rest] = x.title.match(/^\[([^\]]+)\]\s*(.+)$/s) ?? [],
      same = env?.toLowerCase().startsWith(x.name.toLowerCase()),
      who = same ? env : x.name;
    return this.line(
      t,
      {
        ...x,
        title: same ? rest : x.title,
        sub: [who, x.sub].filter(Boolean).join(", "),
        when: x.past && x.group !== "Last 24 hours" ? clock(x.ts) : undefined,
      },
      on,
      x.due ? icon(t, "calendar-clock", 16, "working") : letters(t, two(x.name), hue(t, x.name)),
      () => this.pick(x.id),
      x.past,
    );
  }
  view(t) {
    this.asked();
    const groups = new Map();
    for (const x of this.oncallRows().filter((r) => r.id === this.at[PAGE] || this.hit(r.name, r.title, r.sub, r.tag)))
      groups.set(x.group, [...(groups.get(x.group) ?? []), x]);
    this.list = [...groups.values()].flat();
    const links = this.ocTab === "set",
      r = links ? null : this.current(),
      q = this.query();
    this.pairs(r || links);
    // It stays on this item only after a click or while the user writes, so that a new page shows itself.
    if (r) this.at[PAGE] = this.picked === r.id || this.msg.input.value() || this.follow.input.value() ? r.id : null;
    const tight = this.paired || this.wide < 620,
      tools = [
        button(
          t,
          "links",
          tight ? "" : "Connections",
          () => {
            if (links) this.shutItem();
            else this.openLink();
          },
          {
            icon: "cable",
            on: links,
            tip: this.links()
              .map(([id, n]) => ({ phone: "phone access", mac: "screen", run: "restart" })[id] ?? n)
              .join(", "),
            name: "Connections",
          },
        ),
        !(this.crew && inCrew()) &&
          button(t, "settings-open", "", () => this.openSettings(), {
            icon: "settings",
            tip: "Settings",
            name: "Settings",
          }),
        this.refreshButton(t),
      ];
    const list = this.listPane(
      this.toolbar_(t, tools, this.readLine()),
      v_flex()
        .id("list-oncall")
        .flex_1()
        .min_h(0)
        .w_full()
        .px(12)
        .pb(20)
        .gap(1)
        .overflow_y_scrollbar()
        .child(div().w_full().flex_none().px(12).pb(8).child(this.stateCard(t)))
        .when(!this.list.length, (el) =>
          el.child(
            v_flex()
              .w_full()
              .flex_1()
              .min_h(240)
              .child(
                this.reading()
                  ? h_flex().size_full().justify_center().child(loading(t, "the page"))
                  : empty(
                      t,
                      this.nothing(),
                      q ? "" : "New ones show up here by themselves.",
                      q && button(t, "no-filter", "Clear the search", (cx) => this.noFilter(cx)),
                      "siren",
                    ),
              ),
          ),
        )
        .children(
          [...groups].flatMap(([name, l], n) => [
            div()
              .w_full()
              .flex_none()
              .px(12)
              .pt(n ? 16 : 4)
              .pb(4)
              .child(group(t, name, l.length)),
            ...l.map((x) => this.item(t, x, x === r)),
          ]),
        )
        .child(this.pastFoot(t)),
    );
    return this.frame_(
      t,
      list,
      links
        ? this.linksPane(t)
        : r &&
            v_flex()
              .size_full()
              .child(this.oncallDetail(t, r))
              .children([this.oncallComposer(t, r)].filter(Boolean)),
      [
        props()?.overlay &&
          div()
            .w_full()
            .flex_none()
            .pb(12)
            .child(this.windowHead(t, [PAGE])),
      ],
    );
  }
  render(_cx) {
    const t = theme();
    return this.left ? div() : this.role === "settings" ? this.settingsWindow(t) : this.view(t);
  }
}
