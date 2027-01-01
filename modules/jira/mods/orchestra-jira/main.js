// The Jira page: the open tickets assigned to the user, each with its conversation. Jira is read and written by
// jira.py, through `acli`.
import { h_flex, v_flex } from "gpui-base";
import { Outside } from "./outside.js";
import { R, button, icon, segmented, text } from "./ui.js";

const plain = (s) => (s === s.toUpperCase() ? s[0] + s.slice(1).toLowerCase() : s); // "IN PROGRESS"

export default class Jira extends Outside {
  get me() {
    return {
      id: "jira",
      title: "Jira",
      mod: "orchestra-jira",
      store: "jira",
      program: "jira.py",
      system: "Jira",
      thing: "the ticket",
      many: "tickets",
      icon: "ticket",
      none: "No tickets assigned to you",
      placeholder: "Email of a colleague",
      settings: true,
    };
  }

  rows() {
    return (this.d.rows ?? []).map((j) => ({
      id: j.key,
      url: j.url,
      j,
      tab: j.group,
      group: plain(j.status),
      title: j.title,
      num: j.key,
      from: `${j.key}, ${j.status}`,
      sub: j.priority ? `Priority ${j.priority.toLowerCase()}` : "",
      words: `${j.key} ${j.status}`,
    }));
  }
  tabs() {
    const l = this.rows();
    return [
      ["all", "All", l.length],
      ...[...new Set(l.map((r) => r.tab).filter(Boolean))].map((g) => [g, g, l.filter((r) => r.tab === g).length]),
    ];
  }
  picOf(t) {
    return icon(t, "ticket", 16, "ansi4");
  }
  about(r) {
    return `Jira ${r.j.key}: ${r.j.title}\nStatus: ${r.j.status}\n${r.j.url}`;
  }
  choices() {
    return [
      [
        "Start a worker: investigate only",
        "Start a worker on this ticket: investigate only, change nothing and do not write to Jira.",
      ],
      [
        "Start a worker: up to a pull request",
        "Start a worker on this ticket: up to an open pull request. Do not merge, deploy or write to Jira.",
      ],
    ];
  }
  ready(f) {
    return Boolean(f?.statuses);
  }

  actions(t, r, f) {
    if (!this.ready(f)) return null;
    const id = (k) => `${k}-${r.id}`,
      row = (...a) => this.row_(r, ...a);
    const mail = {
      id: "mail",
      el: v_flex()
        .w_full()
        .p(6)
        .gap(6)
        .child(this.input(t, "who", this.who).w_full())
        .child(
          h_flex()
            .w_full()
            .justify_end()
            .child(
              this.twice(
                t,
                id("as"),
                "Assign",
                "Click again to assign it",
                () => {
                  const v = this.who.value().trim();
                  if (v) {
                    this.menuAt = null;
                    this.act(r, "assign", { value: v, label: `Assign to ${v}` });
                    this.who.set_value("");
                  }
                },
                { small: true, off: !this.who.value().trim() },
              ),
            ),
        ),
    };
    return this.bar(
      t,
      this.menuButton(
        t,
        id("move"),
        "Move to…",
        f.statuses.map((s, n) =>
          row(`st-${n}`, s, `Click again to move it to ${s}`, "status", { value: s, label: `Move to ${s}` }),
        ),
        { kind: "main", off: !f.statuses.length, anchor: "bottom_left" },
      ),
      this.menuButton(
        t,
        id("give"),
        "Assign to…",
        [
          row("me", "Me", "Click again to assign it to you", "assign", { value: "@me", label: "Assign to me" }),
          row("none", "Nobody", "Click again to remove the assignee", "assign", {
            value: "none",
            label: "Remove the assignee",
          }),
          null,
          mail,
        ],
        { anchor: "bottom_left" },
      ),
      this.button(t, id("name"), "Rename", () => {
        this.setMode(r, "title");
        this.box.set_value(r.j.title);
      }),
      this.doing(t),
    );
  }
  writes(_r, f, _said, mode) {
    if (mode === "title")
      return { name: "Rename", label: "Rename ticket", sure: "Click again to rename it", action: "title", short: true };
    return {
      name: f.desk ? "Comment to the customer" : "Comment",
      label: "Post comment",
      sure: f.desk ? "Click again to post it. The customer sees it" : "Click again to post it in Jira",
      action: "comment",
      hint: f.desk
        ? "This is a service desk ticket: comments here are public. For an internal note, use Open in Jira."
        : "",
      warn: f.desk,
    };
  }

  // ---- a new ticket: the first line is the title
  add() {
    this.wanted.push(async () => this.box.set_value(""));
    this.compose = { id: null, mode: "main", line: null };
    this.making = { project: null, type: "Task" };
  }
  addButton(t, tight) {
    return button(
      t,
      "mk",
      tight ? "" : "New ticket",
      () => {
        if (this.making) this.making = null;
        else this.add();
      },
      { icon: "plus", on: Boolean(this.making), tip: "New ticket", name: "New ticket" },
    );
  }
  maker(t) {
    const m = this.making,
      said = this.box.value().trim(),
      all = this.d.projects ?? [],
      label = (name, el) =>
        h_flex()
          .gap(8)
          .items_center()
          .child(text(t, name, "small", "muted"))
          .child(el);
    const select = this.pickOne(
      t,
      "mk-project",
      all.map((p) => [p, p]),
      m.project,
      (v) => {
        m.project = v;
        this.armed = null;
      },
      { width: 160 },
    );
    return v_flex()
      .flex_none()
      .w_full()
      .p(14)
      .gap(12)
      .rounded(R.card)
      .border(1)
      .border_color(t.border)
      .bg(t.surface)
      .child(
        h_flex()
          .w_full()
          .flex_wrap()
          .gap(16)
          .items_center()
          .child(label("Project", select))
          .child(
            label(
              "Type",
              segmented(
                t,
                "mk-type",
                ["Task", "Bug", "Story"].map((v) => [v, v]),
                m.type,
                (v) => {
                  m.type = v;
                  this.armed = null;
                },
              ),
            ),
          ),
      )
      .child(this.area(t, "box", this.box, 96))
      .child(
        h_flex()
          .w_full()
          .gap(8)
          .items_center()
          .child(
            text(
              t,
              "The first line is the title, the rest the description. It is assigned to you. Service desk tickets are made in Jira itself.",
              "small",
              "muted",
            )
              .flex_1()
              .min_w(0),
          )
          .child(
            this.button(t, "mk-no", "Cancel", () => {
              this.making = null;
            }),
          )
          .child(
            this.twice(
              t,
              "mk-go",
              "Create ticket",
              `Click again to create it in ${m.project}`,
              () => this.act(null, "create", { create: m.project, value: m.type, text: said, label: "Create ticket" }),
              { kind: "main", off: !said || !m.project },
            ),
          ),
      );
  }
}
