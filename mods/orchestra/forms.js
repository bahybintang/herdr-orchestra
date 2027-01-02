// The Settings window. Each module that is on gives a form (docs/modules.md): `read` prints it, `save` with
// --text=<JSON> checks and saves a part of it.
// A switch, a choice or a number is saved at once, text has one Save for its group.
import { div } from "gpui-kit";
import { h_flex, v_flex, InputState, TextareaState } from "gpui-base";
import { exec, settings } from "herdr";
import { hue, oneLine, two } from "./common.js";
import { Page } from "./page.js";
import {
  again,
  button,
  dot,
  heading,
  icon,
  letters,
  loading,
  numberIn,
  rows,
  searchField,
  segmented,
  setting,
  stepper,
  text,
  toggle,
} from "./ui.js";

const MANY = ["lines", "map"];
// x.range: lowest, highest, step, unit, what stands before it, decimals
const allowed = ([low, high, , , , decimals]) => `${decimals ? "" : "Whole number, "}${low} to ${high}`;
const set_ = (s, v) => {
  s.pick = v;
  if (s.box && !s.typed && s.box.value() !== v) s.box.set_value(v);
}; // text that is being typed stays
const flag = (x) => x.kind === "choice" && x.options?.length === 2 && x.options[0][0] === "true"; // on or off
export const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const count = (n) => `${n} change${n === 1 ? "" : "s"} not saved`;

export class Forms extends Page {
  // sources: [{ id, title, icon, read: [program, ...], save: [program, ...], keeps }]. keeps: it compares each value
  // with the one that was on screen, so an open form can take new values;
  // without it the form keeps its `rev`, and the module refuses to overwrite what changed meanwhile.
  startForms(sources, at) {
    this.turns = [];
    this.set = {
      at: at ?? null,
      forms: {},
      said: {},
      sources: sources.map((s) => ({ ...s, page: null, error: null, busy: false })),
    };
    for (const s of this.set.sources) this.loadForm(s);
    if (sources.length) this.loads.push((cx) => this.followForms(cx));
  }
  ownPages() {
    return [];
  } // pages that are no form: [id, title, icon, group, [[name, help]], draw]
  outPages() {
    return [];
  } // ways to another window, below the rest: [id, title, icon, group, [[name, help]], null, what a click does]
  onScreen() {
    return !this.left;
  }

  // What is changed elsewhere (the file, the web page) shows here within 10 seconds, but never under the user's hands.
  followForms(cx) {
    cx.timer.every(10000, () => {
      if (this.onScreen() && !this.busy && !this.menuAt && !this.armed && !this.focus_ && !this.loads.length)
        for (const s of this.set.sources) if (s.page?.rev && !s.busy && !s.error) this.loadForm(s, true);
    });
  }
  loadForm(s, look = false) {
    s.busy = true;
    this.loads.push(async (cx) => {
      let d, why;
      try {
        const o = await exec(s.read[0], s.read.slice(1), { timeout: 60000 });
        if (o.code === 0) d = JSON.parse(o.stdout);
        else why = oneLine(o.stderr || o.stdout);
      } catch (e) {
        why = String(e?.message ?? e);
      }
      s.busy = false;
      if (look && (!d?.groups || d.rev === s.page?.rev || this.busy || this.focus_ || this.menuAt)) return;
      s.error = d?.groups ? null : why || "It gave no answer.";
      if (d?.groups) {
        s.page = d;
        for (const g of d.groups) {
          g.src = s;
          g.key = g.id.startsWith(`${s.id}:`) ? g.id : `${s.id}:${g.id}`;
        }
        this.makeForms(s);
      }
      if (s.page?.stuck)
        cx.timer.after(10000, () => {
          if (this.onScreen() && !s.busy) this.loadForm(s);
        }); // it ends by itself
    });
  }
  newKey(s) {
    return `${s.id}:new`;
  }
  blank(s) {
    return {
      id: "new",
      key: this.newKey(s),
      src: s,
      add: true,
      title: s.page.blank_title,
      customer: true,
      fields: s.page.blank,
      used: s.page.used,
    };
  }
  groups(s) {
    return !s.page ? [] : [...s.page.groups, ...(s.page.blank?.length ? [this.blank(s)] : [])];
  }

  // Herdr makes no input while it draws, so all forms are made when the settings arrive.
  // A form in which something is not saved yet stays; the others are made again.
  makeForms(s) {
    const forms = this.set.forms;
    for (const g of this.groups(s)) {
      const f = forms[g.key],
        stays =
          f &&
          (this.changes(f) ||
            Object.values(f.inputs).some((i) => i.at || i.typed || (i.name && i.name === this.focus_)));
      if (!stays) {
        const n = this.form(g);
        if (f && (s.keeps || f.again)) ((n.did = f.did), (n.bad = f.bad));
      } else if (s.keeps) this.renew(f, g);
    }
  }
  // New values in a form that stays. Text that is typed keeps the value it started from, so that the module sees when
  // that one changed meanwhile.
  renew(f, g) {
    for (const x of g.fields) {
      const s = f.inputs[x.key],
        old = f.g.fields.find((y) => y.key === x.key);
      if (s.pick !== undefined) {
        if (!s.at) set_(s, x.value);
      } else if (s.value() !== old.value) x.value = old.value;
      else if (x.value !== old.value) s.set_value(x.value);
    }
    f.g = g;
  }
  form(g) {
    const f = { id: g.key, g, rev: g.src.page?.rev, inputs: {}, name: null, error: null },
      watch = (s) => {
        s.on("change", (_e, cx) => {
          this.armed = null;
          f.error = null;
          delete this.set.said[g.key];
          cx.notify();
        });
        return s;
      };
    for (const x of g.fields)
      f.inputs[x.key] = x.range
        ? this.numberBox(f, x)
        : x.kind === "choice" || x.kind === "list"
          ? {
              pick: x.value,
              value() {
                return this.pick;
              },
            }
          : this.watch(
              `${g.key}|${x.key}`,
              watch(
                MANY.includes(x.kind)
                  ? TextareaState.new({ value: x.value, rows: 2 })
                  : InputState.new({ value: x.value }),
              ),
            );
    for (const x of g.fields) if (x.kind === "list") this.finder(f, x);
    if (g.add) f.name = this.watch("new-name", watch(InputState.new({ value: "", placeholder: "acme" })));
    return (this.set.forms[g.key] = f);
  }
  edited(f) {
    return Object.fromEntries(
      f.g.fields
        .map((x) => [x.key, f.inputs[x.key].value(), x.value])
        .filter(([k, v, was]) => v !== was && (f.g.add || f.inputs[k].pick === undefined))
        .map(([k, v]) => [k, v]),
    );
  }
  changes(f) {
    return Object.keys(this.edited(f)).length + (f.name?.value().trim() ? 1 : 0);
  }
  body(f, values, more = {}) {
    return JSON.stringify({
      group: f.g.id,
      values,
      was: Object.fromEntries(Object.keys(values).map((k) => [k, f.g.fields.find((x) => x.key === k).value])),
      rev: f.rev,
      add: false,
      ...more,
    });
  }
  saves(f, body, label, then) {
    return this.runs([...f.g.src.save, `--text=${body}`], label, { now: true, ...then });
  }
  same(f) {
    return Object.values(this.set.forms).filter((o) => o !== f && o.g.src === f.g.src && o.rev === f.rev);
  }

  save(f, more = {}) {
    const s = f.g.src,
      add = f.g.add,
      id = add ? `customer:${f.name.value().trim()}` : f.g.id,
      first = () => this.groups(s)[0].key,
      to = () => (more.remove ? first() : add ? `${s.id}:${id}` : f.id);
    this.saves(
      f,
      this.body(f, more.remove ? {} : this.edited(f), { group: id, add: Boolean(add), ...more }),
      more.remove ? `Remove ${cap(f.g.title)}` : "Save",
      {
        ok: (r) => {
          for (const o of this.same(f)) o.rev = r.rev;
          this.form(f.g);
          this.set.at = to();
          this.set.said[this.set.at] = more.remove
            ? `${cap(f.g.title)} is removed. A copy of the old settings is in the backup folder.`
            : f.g.used
              ? `Saved. ${f.g.used}`
              : "Saved.";
          this.loadForm(s);
          return this.set.said[this.set.at];
        },
        bad: (why) => {
          f.error = why;
        },
        // the footer says it; elsewhere it needs a notification
        quiet: () => this.onScreen() && this.set.at === (f.error ? f.id : to()),
      },
    );
  }

  // One value, saved now. Text that is typed elsewhere in the group stays as it is.
  put(f, x, value) {
    if (f.g.add) {
      f.inputs[x.key].pick = value;
      return;
    } // a new one is saved as a whole
    const s = f.inputs[x.key],
      src = f.g.src,
      old = x.value;
    if (this.busy && this.quick) {
      set_(s, value);
      s.at = s.turn = {};
      this.turns.push([f, x.key]);
      this.late = true;
      return;
    } // the one before it is still being saved: it shows now and is saved next
    if (value === old) {
      set_(s, old);
      return;
    }
    set_(s, value);
    f.error = null;
    f.bad = null;
    f.did = null;
    const free = !this.busy,
      out = this.saves(f, this.body(f, { [x.key]: value }), x.label, {
        ok: (r) => {
          x.value = value;
          for (const o of this.same(f)) o.rev = r.rev;
          f.rev = r.rev;
          f.did = x.key;
          src.page.rev = r.rev;
          if (src.keeps) this.loadForm(src);
          else if (this.beside(f, x)) {
            f.again = true;
            this.loadForm(src);
          }
          return null;
        }, // another model may have other levels
        bad: (why) => {
          // changed elsewhere: the new values come, so that the next click counts
          const moved = !src.keeps && /changed in the meantime/.test(why);
          set_(s, old);
          f.bad = [
            x.key,
            moved ? "Changed somewhere else in the meantime. These are the new values, so choose again" : why,
          ];
          f.again ||= moved;
          if (src.keeps || moved) this.loadForm(src);
        },
        quiet: () => this.onScreen() && this.set.at === f.id,
        always: () => this.nextTurn(f),
      });
    if (out === false) set_(s, old);
    else if (free) this.quick = true; // a second at most: nothing dims and no note flashes
  }
  // Settings that were clicked while another one was saved. At the end the page takes what depends on a saved one, such
  // as the levels of another model.
  nextTurn(done) {
    for (let t; (t = this.turns.shift()); ) {
      const [f, key] = t,
        s = f.inputs[key],
        x = f.g.fields.find((y) => y.key === key);
      if (!x || s.at !== s.turn || !s.at) continue;
      s.at = null;
      if (s.pick === x.value) continue;
      this.put(f, x, s.pick);
      return;
    }
    if (this.late && !(this.late = false) && done.again && this.set.forms[done.id] === done) this.loadForm(done.g.src);
  }
  // ---- a number: typed, or with minus and plus. `pick` is the value, `box` its text, `typed` says that the two
  // differ.
  numberBox(f, x) {
    const s = {
      pick: x.value,
      value() {
        return this.pick;
      },
      name: `${f.id}|${x.key}`,
      box: InputState.new({ value: x.value }),
      typed: false,
      bad: null,
    };
    this.watch(s.name, s.box);
    s.box.on("focus", (_e, cx) => this.enterNumber(f, x, cx));
    s.box.on("change", (_e, cx) => {
      s.typed = s.box.value() !== s.pick;
      s.bad = null;
      f.did = null;
      cx?.notify();
    });
    s.box.on("submit", (_e, cx) => {
      if (this.typedNumber(f, x, cx)) this.leaveNumber();
      cx?.notify();
    });
    s.box.on("blur", (_e, cx) => {
      if (this.numberAt?.[1] === x) this.numberAt = null;
      this.typedNumber(f, x, cx);
      cx?.notify();
    });
    return s;
  }
  // The field gets the keyboard, and its number is selected. Herdr tells a field so only while its window is the active
  // one, so a click says it too.
  enterNumber(f, x, cx) {
    const s = f.inputs[x.key];
    if (this.numberAt?.[0].inputs[this.numberAt[1].key] === s) return;
    if (this.numberAt) this.typedNumber(...this.numberAt, cx);
    this.numberAt = [f, x];
    this.focus_ = s.name;
    this.typing = true;
    const was = s.box.value(),
      all = () => {
        if (this.numberAt?.[1] === x && s.box.value() === was) s.box.set_selected_range({ start: 0, end: was.length });
      };
    all();
    cx.timer.after(30, all);
    cx.timer.after(120, all); // the click itself puts the cursor somewhere after this
  }
  number(t, f, x) {
    const s = f.inputs[x.key],
      [, , , unit, before] = x.range;
    return stepper(t, `c-${f.id}|${x.key}`, s.box, (by, cx) => this.count(f, x, by, cx), {
      off: Boolean(this.frozen),
      unit,
      before,
      focus: this.focus_ === s.name,
      bad: s.bad,
      hold: () => {
        this.held = true;
      },
      enter: (cx) => {
        if (this.focus_ !== s.name) s.box.focus();
        this.enterNumber(f, x, cx);
      },
    });
  }
  // A click anywhere else in the window leaves the number. The keyboard is then where the click put it.
  clicked(cx) {
    if (this.held) this.held = false;
    else if (this.numberAt) {
      const [f, x] = this.numberAt;
      this.numberAt = null;
      if (this.focus_ === f.inputs[x.key].name) {
        this.focus_ = null;
        this.typing = false;
      }
      this.typedNumber(f, x, cx);
      cx.notify();
    }
  }
  leaveNumber() {
    const [f, x] = this.numberAt ?? [];
    this.numberAt = this.focus_ = null;
    this.typing = false;
    f?.inputs[x.key].box.blur();
    this.keys?.focus();
  }
  // Enter, or the field is left. False: it cannot be used, so it stays as it was typed and the field says what is
  // allowed.
  typedNumber(f, x, cx) {
    const s = f.inputs[x.key];
    if (!s.typed) return true;
    const v = numberIn(s.box.value(), x.range);
    if (v === null) {
      s.bad = allowed(x.range);
      return false;
    }
    s.typed = false;
    set_(s, v);
    this.soon(f, x, 0, cx);
    return true;
  }
  // Escape in a number brings the saved one back. False: no number has the keyboard.
  numberBack(cx) {
    const [f, x] = this.numberAt ?? [],
      s = f?.inputs[x.key];
    if (!s || this.focus_ !== s.name) return false;
    s.typed = false;
    s.bad = null;
    set_(s, s.pick);
    this.leaveNumber();
    cx.notify();
    return true;
  }
  // Clicks on minus and plus come fast: saved once, a moment after the last one. They go on from what is typed.
  count(f, x, by, cx) {
    const [low, high, step, , , decimals = 0] = x.range,
      s = f.inputs[x.key],
      now = Number((s.typed && numberIn(s.box.value(), x.range)) || s.pick);
    s.typed = false;
    s.bad = null;
    set_(s, String(Number(Math.max(low, Math.min(high, now + by * step)).toFixed(decimals))));
    f.did = null;
    this.soon(f, x, 800, cx);
    // the arrows: the next digit replaces it
    if (this.focus_ === s.name) s.box.set_selected_range({ start: 0, end: s.box.value().length });
  }
  soon(f, x, wait, cx) {
    const s = f.inputs[x.key],
      at = (s.at = {}),
      save = (cx) => {
        if (s.at !== at) return;
        if (this.busy) return cx.timer.after(300, save);
        s.at = null;
        this.put(f, x, s.pick);
        cx.notify();
      };
    if (wait) cx.timer.after(wait, save);
    else save(cx);
  }
  // The window closes within that moment: what was counted or typed is still saved.
  async flush(cx) {
    for (let n = 0; cx?.sleep && this.quick && n < 100; n++) await cx.sleep(50); // the one that is being saved now
    for (const f of Object.values(this.set.forms)) {
      for (const x of f.g.fields) {
        const s = f.inputs[x.key],
          v = s?.box && s.typed ? numberIn(s.box.value(), x.range) : null;
        if (v !== null) {
          s.typed = false;
          s.pick = v;
          s.at = {};
        }
      }
      const values = Object.fromEntries(
        f.g.fields
          .filter((x) => f.inputs[x.key]?.at && f.inputs[x.key].pick !== x.value)
          .map((x) => [x.key, f.inputs[x.key].pick]),
      );
      if (Object.keys(values).length) {
        const [bin, ...args] = f.g.src.save;
        await exec(bin, [...args, `--text=${this.body(f, values)}`], { timeout: 100000 });
      }
    }
  }

  // ---- one setting. x.ask: [the value that asks once more, what the second click does].
  setting(t, f, x) {
    const s = f.inputs[x.key],
      id = `${f.id}|${x.key}`,
      mono = settings().font_family,
      more = { said: f.did === x.key && "Saved", bad: f.bad?.[0] === x.key && f.bad[1] },
      off = Boolean((this.busy && !this.quick) || this.frozen);
    const ask = x.ask,
      put = (v, cx) => {
        if (ask && v === ask[0] && !f.g.add) this.arm(`c-${id}`, cx, () => this.put(f, x, v));
        else this.put(f, x, v);
      },
      asks = this.asks(`c-${id}`),
      sure = asks ? again(t, `c-${id}`, ask[1], asks) : null;
    if (flag(x))
      return setting(
        t,
        `s-${id}`,
        x.label,
        x.help,
        toggle(t, `c-${id}`, s.pick === "true", (on, cx) => put(String(on), cx), { off, name: x.label, asks }),
        { ...more, below: sure },
      );
    const beside = x.kind === "choice" && this.beside(f, x);
    if (beside) return this.pairOf(t, f, x, beside, off);
    if (x.kind === "choice") {
      const long = x.options.length > 4,
        wide = x.options.map(([, l]) => l).join("").length > 34,
        pick = segmented(t, `c-${id}`, x.options, s.pick, put, off);
      return setting(
        t,
        `s-${id}`,
        x.label,
        x.help,
        long || wide
          ? this.pickOne(t, `c-${id}`, x.options, s.pick, put, { width: this.wide < 1000 ? 200 : 260, off })
          : pick,
        { ...more, below: sure },
      );
    }
    if (x.kind === "list") return this.listOf(t, f, x, id, more, off);
    if (x.range && !f.g.add)
      return setting(
        t,
        `s-${id}`,
        x.label.replace(/ \((minutes|seconds|US dollars)\)$/, ""),
        x.help,
        this.number(t, f, x),
        more,
      );
    const many = MANY.includes(x.kind),
      changed = s.value() !== x.value,
      name = changed
        ? v_flex()
            .w_full()
            .child(div().w_full().child(x.label))
            .child(
              h_flex()
                .gap(6)
                .items_center()
                .child(dot(t, "working"))
                .child(text(t, "Not saved", "meta", "muted")),
            )
        : x.label;
    if (many)
      return setting(t, `s-${id}`, name, x.help, null, {
        ...more,
        below: this.area(t, id, s, Math.min(8, Math.max(2, s.value().split("\n").length)) * 19 + 14).when(
          Boolean(mono),
          (e) => e.font_family(mono),
        ),
      });
    return setting(
      t,
      `s-${id}`,
      name,
      x.help,
      this.input(t, id, s).w(x.kind === "number" ? 90 : this.wide < 1000 ? 180 : 260),
      more,
    );
  }
  // A choice that belongs to another one, such as the effort of a model: both stand in one row, with one name.
  beside(f, x) {
    return f.g.fields.find((y) => y.beside === x.key);
  }
  pairOf(t, f, x, y, off) {
    const small = this.wide < 1000,
      one = (z, width) =>
        this.pickOne(t, `c-${f.id}|${z.key}`, z.options, f.inputs[z.key].pick, (v) => this.put(f, z, v), {
          width,
          off,
        }),
      did = [x.key, y.key];
    const menus = h_flex().gap(8).child(one(x, 210)).child(one(y, 170)); // in a narrow window they stand below the name
    return setting(t, `s-${f.id}|${x.key}`, y.both, [x.help, y.help].filter(Boolean).join(" "), small ? null : menus, {
      below: small && menus,
      said: did.includes(f.did) && "Saved",
      bad: did.includes(f.bad?.[0]) && f.bad[1],
    });
  }
  formView(t, g) {
    const f = this.set.forms[g.key];
    return rows(t, [
      g.add &&
        setting(
          t,
          "s-name",
          "Short name",
          "Lower case letters, digits and hyphens. It cannot be changed later.",
          this.input(t, "new-name", f.name).w(260),
        ),
      ...g.fields.filter((x) => !x.beside).map((x) => this.setting(t, f, x)),
    ]);
  }
  // There only while text is not saved, or when a save failed.
  footer(t, g, x = 28) {
    const f = this.set.forms[g.key],
      n = this.changes(f),
      add = g.add,
      ready = n > 0 && (!add || f.name.value().trim()),
      old = /changed in the meantime/.test(f.error ?? "");
    if (!n && !f.error) return null;
    const said = f.error
      ? old
        ? "Changed somewhere else since you opened this. Your text is not saved."
        : f.error
      : add && !ready
        ? "Write a short name first"
        : cap(count(n));
    return h_flex()
      .w_full()
      .flex_none()
      .px(x)
      .py(12)
      .gap(8)
      .items_center()
      .border_t(1)
      .border_color(t.border)
      .child(
        text(t, said, "small", f.error ? "blocked" : "foreground")
          .flex_1()
          .min_w(0),
      )
      .child(
        this.button(t, `undo-${g.key}`, old ? "Load new values" : "Undo", () => {
          this.form(g);
          this.loadForm(g.src);
        }),
      )
      .child(
        this.button(t, `save-${g.key}`, add ? `Add ${g.title.replace(/^New /, "")}` : "Save", () => this.save(f), {
          kind: "main",
          off: !ready || old || this.busy || this.frozen,
        }),
      );
  }

  // ---- the window: the sections at the left, one of them at the right. Everything that can be set: [key, title, icon,
  // group, [[name, help]], draw].
  sections() {
    const all = this.set.sources,
      words = (g) => g.fields.map((x) => [x.label, x.help ?? ""]),
      plain = (s) =>
        s.page
          ? s.page.groups
              .filter((g) => !g.customer)
              .map((g) => [g.key, g.short ?? g.title, g.icon ?? s.icon, s.title, words(g)])
          : [[`${s.id}:`, `${s.title} settings`, s.icon, s.title, []]];
    return [
      ...this.ownPages(),
      ...all.flatMap(plain),
      ...all.flatMap((s) =>
        (s.page?.groups ?? []).filter((g) => g.customer).map((g) => [g.key, cap(g.title), null, s.page.many, words(g)]),
      ),
      ...this.outPages(),
    ];
  }
  // Drawn like Herdr's own Settings (its size, list, type and spacing), because the two open one over the other. Its
  // colors come with the theme and its background with the window.
  navRow(t, id, title, pic, on, sub, act, { warn, out } = {}) {
    return h_flex()
      .id(`set-${id}`)
      .w_full()
      .flex_none()
      .px(10)
      .py(7)
      .gap(10)
      .items_center()
      .rounded(7)
      .cursor_pointer()
      .when(on, (el) => el.bg(t.raised))
      .hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => {
        act(cx);
        cx.notify();
      })
      .when(title.length > 17, (el) => el.tooltip(title))
      .child(pic ?? letters(t, two(title), hue(t, title), 15))
      .child(
        v_flex()
          .flex_1()
          .min_w(0)
          .child(
            text(t, title, "row", on ? "foreground" : "muted")
              .line_height("22px")
              .w_full()
              .truncate(),
          )
          .when(Boolean(sub), (el) => el.child(text(t, sub, "small", "dim").w_full().truncate())),
      )
      .when(Boolean(warn), (el) => el.child(dot(t, "working").id(`set-w-${id}`).tooltip("Not saved")))
      .when(Boolean(out), (el) => el.child(icon(t, "external-link", 12, "dim")));
  }
  settingsWindow(t) {
    const all = this.sections(),
      here = all.filter((x) => !x[6]),
      forms = this.set.forms,
      src = this.set.sources,
      adds = src.filter((s) => s.page?.blank?.length),
      blank = adds.map((s) => this.blank(s)).find((g) => g.key === this.set.at);
    const at =
        here.find(([id]) => id === this.set.at) ??
        (blank
          ? [blank.key, blank.title, null, blank.src.page.many, []]
          : (here.find(([id]) => id.startsWith(`${String(this.set.at).split(":")[0]}:`)) ?? here[0])),
      id = at?.[0],
      owner = src.find((s) => id?.startsWith(`${s.id}:`));
    const g = owner && this.groups(owner).find((x) => x.key === id && forms[x.key]),
      stuck = g ? owner.page?.stuck : null,
      said = g && (this.set.said[g.key] ?? g.used),
      q = this.search.input.value().trim().toLowerCase();
    const open = (key) => () => {
        this.set.at = key;
        this.armed = null;
        this.menuAt = null;
      },
      go = (x) => x[6] ?? open(x[0]),
      unsaved = (key) => Boolean(forms[key] && this.changes(forms[key])),
      pic = (x, on) => x[2] && icon(t, x[2], 15, on ? "accent" : "dim");
    const found = q
      ? all
          .flatMap((x) => [
            ...(x[1].toLowerCase().includes(q) ? [[x, x[1], x[3]]] : []),
            ...x[4].filter(([a, b]) => `${a} ${b}`.toLowerCase().includes(q)).map(([a]) => [x, a, x[1]]),
          ])
          .slice(0, 40)
      : [];
    const heads = [...new Set([...here.map((x) => x[3]), ...adds.map((s) => s.page.many), ...all.map((x) => x[3])])],
      nav = q
        ? found.length
          ? found.map(([x, a, b], n) =>
              this.navRow(t, `f${n}`, a, pic(x) ?? letters(t, two(x[1]), hue(t, x[1]), 15), false, b, go(x), {
                out: x[6],
              }),
            )
          : [text(t, "No settings found", "row", "muted").px(10).py(7)]
        : heads.flatMap((h, n) => [
            heading(t, h)
              .px(10)
              .pt(n ? 14 : 4)
              .pb(4),
            ...all
              .filter((x) => x[3] === h)
              .map((x) =>
                this.navRow(t, x[0], x[1], pic(x, id === x[0]), id === x[0], null, go(x), {
                  warn: unsaved(x[0]),
                  out: x[6] && x[2] !== "app-window",
                }),
              ),
            ...adds
              .filter((s) => s.page.many === h)
              .map((s) =>
                this.navRow(
                  t,
                  `add-${s.id}`,
                  s.page.blank_title.replace(/^New /, "Add "),
                  icon(t, "plus", 15, "dim"),
                  id === this.newKey(s),
                  null,
                  open(this.newKey(s)),
                ),
              ),
          ]);
    this.frozen = Boolean(stuck);
    try {
      const body = at?.[5]
        ? [at[5](t)]
        : g && !owner.error
          ? [this.formView(t, g)]
          : owner?.error
            ? [
                text(t, "Could not load the settings", "row"),
                text(t, owner.error, "small", "muted").w_full(),
                h_flex().child(
                  this.button(t, "set-again", owner.busy ? "Loading…" : "Try again", () => this.loadForm(owner), {
                    off: owner.busy,
                  }),
                ),
              ]
            : [loading(t, "the settings")];
      const see = globalThis.window?.viewport_size?.(),
        z = this.zoom(),
        tight = see ? see.width / z < 700 : false,
        x = tight ? 14 : 28,
        y = tight ? 16 : 22,
        remove =
          g?.customer &&
          !g.add &&
          this.twice(
            t,
            `rm-${g.key}`,
            "Remove customer",
            `Click again to remove ${cap(g.title)}. Its alerts are not matched any more`,
            () => this.save(forms[g.key], { remove: true }),
            { kind: "danger", small: true, icon: "trash-2" },
          );
      return h_flex()
        .id("settings")
        .on_mouse_down("left", (_e, cx) => this.clicked(cx))
        .w_full()
        .h(see ? Math.max(1, Math.min(620, (see.height * 0.85) / z - 2)) : 620)
        .min_h(0)
        .items_stretch()
        .text_color(t.foreground)
        .overflow_hidden()
        .when(Boolean(this.keys), (el) =>
          el.track_focus(this.keys).on_key_down((e, cx) => {
            if (e.key === "/" && !this.typing) {
              this.search.input.focus();
              cx.stop_propagation();
              cx.notify();
            }
          }),
        )
        .on_size_change((size, cx) => {
          const w = size.width / this.zoom();
          if (w !== this.wide) {
            this.wide = w;
            cx.notify();
          }
        })
        .child(
          v_flex()
            .w(tight ? 148 : 190)
            .flex_none()
            .h_full()
            .border_r(1)
            .border_color(t.border)
            .child(div().w_full().flex_none().px(20).pt(16).pb(12).text_size(16).font_semibold().child("Settings"))
            .child(
              div()
                .w_full()
                .flex_none()
                .px(10)
                .pb(8)
                .child(
                  searchField(t, this.search.input, {
                    focus: this.focus_ === "search",
                    end: q || this.typing ? null : text(t, "/", "small", "dim"),
                  }),
                ),
            )
            .child(
              v_flex()
                .id("set-list")
                .flex_1()
                .min_h(0)
                .w_full()
                .px(10)
                .pb(10)
                .gap(2)
                .overflow_y_scrollbar()
                .children(nav),
            ),
        )
        .child(
          v_flex()
            .flex_1()
            .min_w(0)
            .h_full()
            .when(Boolean(stuck), (el) =>
              el.child(
                text(t, stuck?.[0], "small", stuck?.[1])
                  .w_full()
                  .flex_none()
                  .px(x)
                  .py(10)
                  .border_b(1)
                  .border_color(t.border),
              ),
            )
            .child(
              v_flex()
                .id(`set-page-${id}`)
                .flex_1()
                .min_h(0)
                .w_full()
                .overflow_y_scrollbar()
                .child(
                  v_flex()
                    .w_full()
                    .px(x)
                    .py(y)
                    .child(
                      h_flex()
                        .w_full()
                        .h(20)
                        .flex_none()
                        .mb(8)
                        .pl(2)
                        .gap(8)
                        .items_center()
                        .child(
                          div()
                            .flex_1()
                            .min_w(0)
                            .truncate()
                            .text_size(13)
                            .font_semibold()
                            .child(at?.[1] ?? ""),
                        )
                        .children(remove ? [remove] : [])
                        .child(
                          button(t, "close", "", () => this.leave(), {
                            icon: "close",
                            kind: "quiet",
                            small: true,
                            tip: "Close (Esc)",
                            name: "Close",
                          }),
                        ),
                    )
                    .child(v_flex().w_full().gap(10).children(body))
                    .when(Boolean(said), (el) =>
                      el.child(
                        text(t, said, "small", this.set.said[g?.key] ? "ansi2" : "muted")
                          .w_full()
                          .px(2)
                          .pt(8),
                      ),
                    ),
                ),
            )
            .children([g && this.footer(t, g, x)].filter(Boolean)),
        );
    } finally {
      this.frozen = false;
    }
  }
}
