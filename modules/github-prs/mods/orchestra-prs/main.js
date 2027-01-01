// The PRs page: what waits for the user's review and what they opened, each with its conversation and changes. GitHub
// is read and written by prs.py, through `gh`.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { settings } from "herdr";
import { Outside } from "./outside.js";
import { dot, icon, text } from "./ui.js";
import { ago } from "./common.js";

const OLD = 30 * 86400; // seconds
const GATE = {
  CLEAN: ["Ready to merge", "ansi2"],
  HAS_HOOKS: ["Ready to merge", "ansi2"],
  UNSTABLE: ["Can be merged, but not all checks passed", "working"],
  BLOCKED: ["Cannot be merged yet: a required review or check is missing", "working"],
  BEHIND: ["Behind its base branch: update it first", "working"],
  DIRTY: ["Has conflicts with its base branch", "blocked"],
  DRAFT: ["Still a draft", "muted"],
  UNKNOWN: ["GitHub is still working out if it can be merged. Refresh in a moment", "muted"],
};
const METHOD = { squash: "Squash and merge", merge: "Merge commit", rebase: "Rebase and merge" };
const tint = (c, a) => (/^#[0-9a-f]{6}$/i.test(c ?? "") ? `${c}${a}` : undefined);

export default class Prs extends Outside {
  get me() {
    return {
      id: "prs",
      title: "PRs",
      mod: "orchestra-prs",
      store: "github-prs",
      program: "prs.py",
      system: "GitHub",
      thing: "the pull request",
      many: "PRs",
      icon: "git-pull-request",
      none: "No PRs wait for you",
    };
  }
  init(p, cx) {
    this.diffs = {};
    this.shownFiles = {};
    super.init(p, cx);
  }

  rows() {
    const now = Date.now() / 1000,
      { review = [], mine = [] } = this.d,
      old = (p) => now - p.created > OLD;
    return [
      ...review.filter((p) => !old(p)).map((p) => [p, "review", "Waits for your review"]),
      ...mine.map((p) => [p, "mine", "Yours"]),
      ...review.filter(old).map((p) => [p, "old", "Waits for your review, open for more than 30 days"]),
    ].map(([p, tab, group]) => ({
      id: p.url,
      url: p.url,
      p,
      tab,
      group,
      title: p.title,
      num: `#${p.n}`,
      from: `${p.repo} #${p.n} by ${p.who}`,
      sub: `${p.repo}${tab === "mine" ? "" : ` by ${p.who}`}`,
      words: `${p.repo} ${p.who} #${p.n}`,
      tag: p.draft ? "Draft" : old(p) ? `Open ${ago(p.created)}` : null,
      ts: p.updated,
      facts: [
        ["Opened", `${ago(p.created)} ago`],
        ["Last change", `${ago(p.updated)} ago`],
      ],
    }));
  }
  tabs() {
    const l = this.rows(),
      n = (k) => l.filter((r) => r.tab === k).length;
    return [
      ["all", "All", l.length],
      ["review", "To review", n("review")],
      ["mine", "Yours", n("mine")],
      ["old", "Older than 30 days", n("old")],
    ];
  }
  picOf(t, r) {
    return icon(t, r.p.draft ? "git-pull-request-draft" : "git-pull-request", 16, r.p.draft ? "muted" : "ansi2");
  }
  about(r) {
    return `Pull request ${r.p.repo} #${r.p.n}: ${r.p.title}\n${r.p.url}`;
  }
  choices(r) {
    return r.tab === "mine"
      ? [["Check what it still needs", "Check what this pull request still needs before it can be merged. Read only."]]
      : [
          [
            "Start a worker to review it",
            "Start a worker to review this pull request. Read only: do not approve, comment or merge; report the findings to me.",
          ],
        ];
  }

  forItem(r) {
    return r.p.account ? ["--account", r.p.account] : [];
  }
  again(r) {
    if (this.diffs[r.id]?.error) delete this.diffs[r.id];
  }
  forAct(r) {
    const f = this.full[r.id] ?? {};
    return [...(f.head ? ["--head", f.head] : []), ...(f.account ? ["--account", f.account] : [])];
  }
  ready(f) {
    return Boolean(f?.head);
  }

  // Whether it can be merged, or why not.
  gate(t, f) {
    const [said, color] =
      f.state === "MERGED"
        ? ["Merged", "ansi5"]
        : f.state !== "OPEN"
          ? ["Closed without merging", "blocked"]
          : f.conflict
            ? GATE.DIRTY
            : f.draft
              ? GATE.DRAFT
              : (GATE[f.gate] ?? GATE.UNKNOWN);
    return h_flex()
      .flex_1()
      .min_w(0)
      .gap(8)
      .items_center()
      .child(dot(t, color))
      .child(
        text(
          t,
          `${said}${f.state === "OPEN" && !f.write ? ". You can review it, but not merge it" : ""}`,
          "small",
          "muted",
        )
          .min_w(0)
          .truncate(),
      );
  }
  actions(t, r, f) {
    if (!this.ready(f)) return null;
    const go = (...a) => this.go_(t, r, ...a),
      row = (...a) => this.row_(r, ...a),
      doing = this.doing(t),
      n = r.p.n;
    if (f.state !== "OPEN")
      return this.bar(
        t,
        f.state === "CLOSED" && f.write && go("reopen", "Reopen", "Click again to reopen it", "reopen", {}, true),
        this.gate(t, f),
        doing,
      );
    const mine = f.write || f.own,
      ready = !f.draft && !f.conflict && ["CLEAN", "HAS_HOOKS", "UNSTABLE"].includes(f.gate),
      as = f.account ? ` as ${f.account}` : "",
      review = !f.own;
    const merge = (m) => [METHOD[m], `Click again to merge #${n} into ${f.base}`, "merge", { value: m }],
      methods = f.write && ready ? f.methods : [],
      auto = f.write && !ready && f.auto && !f.auto_on && !f.draft && f.methods[0];
    const lead = review
      ? go("ok", "Approve", `Click again to approve #${n}${as}`, "approve", {}, true)
      : f.draft && mine
        ? go("ready", "Ready for review", "Click again to mark it ready", "ready", {}, true)
        : methods[0]
          ? go(`m-${methods[0]}`, ...merge(methods[0]), true)
          : f.write && f.gate === "BEHIND"
            ? go("upd", "Update branch", "Click again to update it from its base", "update", {}, true)
            : null;
    const rare = [
      review && { id: "okc", label: "Approve with a comment…", act: () => this.setMode(r, "approve") },
      f.write && { id: "rev", label: "Add a reviewer…", act: () => this.setMode(r, "reviewer") },
      ...methods.filter((_m, i) => i > 0 || review).map((m) => row(`m-${m}`, ...merge(m))),
      auto &&
        row(
          "auto",
          "Merge when ready",
          `Click again to let it merge into ${f.base} by itself when it is ready`,
          "auto",
          { value: f.methods[0] },
        ),
      f.auto_on && row("autooff", "Cancel automatic merge", "Click again to cancel it", "auto-off"),
      f.write &&
        f.gate === "BEHIND" &&
        review &&
        row("upd", "Update branch", "Click again to update it from its base", "update"),
      mine &&
        (f.draft
          ? review && row("ready", "Ready for review", "Click again to mark it ready", "ready")
          : row("draft", "Back to draft", "Click again to make it a draft", "draft")),
    ].filter(Boolean);
    return this.bar(
      t,
      lead,
      review && this.button(t, `ch-${r.id}`, "Request changes", () => this.setMode(r, "changes")),
      rare.length > 0 &&
        this.menuButton(t, `rare-${r.id}`, "", rare, {
          icon: "more",
          tip: "More actions",
          kind: "quiet",
          width: 260,
          anchor: "bottom_left",
        }),
      doing || this.gate(t, f),
      mine && go("close-pr", "Close PR", "Click again to close it without merging", "close", {}, { kind: "danger" }),
    );
  }
  writes(r, f, said, mode) {
    const as = f.account ? ` as ${f.account}` : "",
      n = r.p.n,
      line = this.compose.line;
    if (mode === "approve")
      return {
        name: "Approve with a comment",
        label: "Approve",
        sure: `Click again to approve #${n}${as}`,
        action: "approve",
        hint: "A comment is optional.",
        empty: true,
      };
    if (mode === "changes")
      return {
        name: "Request changes",
        label: "Request changes",
        sure: `Click again to request changes${as}`,
        action: "changes",
        hint: "Say what should change.",
      };
    if (mode === "reviewer")
      return {
        name: "Add a reviewer",
        label: "Add reviewer",
        sure: "Click again to ask for their review",
        action: "reviewer",
        more: { value: said },
        hint: "Write one GitHub name, or org/team.",
        short: true,
      };
    if (mode === "line")
      return {
        name: `Line ${line?.split(":").pop()}`,
        label: "Post comment",
        sure: `Click again to post it${as}`,
        action: "line",
        more: { value: line },
        hint: line,
      };
    // a comment that makes Atlantis, or a pipeline like it, change real infrastructure
    const apply = /^\s*[/@]apply\b/m.test(said);
    return {
      name: "Comment",
      label: "Post comment",
      sure: apply ? "Click again to post it. This starts a real apply" : `Click again to post it${as}`,
      action: "comment",
      hint: apply ? "This text makes the pipeline apply the change for real." : "",
      warn: apply,
    };
  }

  // ---- the changed files
  tabsFor(r, f) {
    return [...super.tabsFor(r, f), ["files", "Changes"]];
  }
  body(t, r, f, tab) {
    return tab === "files" ? this.files(t, r) : super.body(t, r, f, tab);
  }
  files(t, r) {
    const d = this.diffs[r.id],
      head = this.full[r.id]?.head;
    if (!d || d.head !== head) {
      this.diffs[r.id] = { loading: true, head };
      this.wanted.push(async () => {
        this.diffs[r.id] = { ...(await this.json(["diff", ...this.forItem(r), "--", r.id])), head };
      });
      return this.say(t, "Loading the changes…");
    }
    if (d.loading) return this.say(t, "Loading the changes…");
    if (d.error) return div().text_size(14).text_color(t.blocked).child(`Could not load the changes: ${d.error}`);
    const mono = settings().font_family,
      at = this.mode(r) === "line" ? this.compose.line : null;
    return v_flex()
      .w_full()
      .flex_none()
      .gap(8)
      .child(div().text_size(12).text_color(t.muted).child("Click a line to comment on it."))
      .children(
        d.files.map((x, n) => {
          const key = `${r.id}|${x.path}`,
            open = this.shownFiles[key] ?? n === 0;
          return v_flex()
            .w_full()
            .flex_none()
            .rounded(8)
            .border(1)
            .border_color(t.border)
            .overflow_hidden()
            .child(
              h_flex()
                .id(`file-${n}`)
                .w_full()
                .px(10)
                .py(7)
                .gap(8)
                .items_center()
                .bg(t.surface)
                .cursor_pointer()
                .hover((s) => s.bg(t.hover))
                .on_click((_e, cx) => {
                  this.shownFiles[key] = !open;
                  cx.notify();
                })
                .child(icon(t, open ? "chevron-down" : "chevron-right", 14))
                .child(div().flex_1().min_w(0).truncate().text_size(14).text_color(t.foreground).child(x.path))
                .child(div().flex_none().text_size(12).text_color(t.ansi2).child(`+${x.add}`))
                .child(div().flex_none().text_size(12).text_color(t.ansi1).child(`-${x.del}`)),
            )
            .when(open, (el) =>
              el.child(
                v_flex()
                  .w_full()
                  .py(4)
                  .children(
                    x.rows.map(([k, no, s], i) => {
                      const where = `${x.path}:${k === "-" ? "LEFT" : "RIGHT"}:${no}`,
                        on = at === where,
                        bg = on
                          ? t.selected
                          : k === "+"
                            ? tint(t.ansi2, "1c")
                            : k === "-"
                              ? tint(t.ansi1, "1c")
                              : undefined;
                      return h_flex()
                        .id(`d-${n}-${i}`)
                        .w_full()
                        .flex_none()
                        .px(8)
                        .items_start()
                        .text_size(12)
                        .line_height("17px")
                        .when(Boolean(mono), (e2) => e2.font_family(mono))
                        .when(Boolean(bg), (e2) => e2.bg(bg))
                        .when(k !== "@", (e2) =>
                          e2
                            .cursor_pointer()
                            .hover((s2) => s2.bg(t.hover))
                            .on_click((_e, cx) => {
                              this.setMode(r, "line", where);
                              cx.notify();
                            }),
                        )
                        .child(
                          div()
                            .w(42)
                            .flex_none()
                            .text_color(t.muted)
                            .child(no === null ? "" : String(no)),
                        )
                        .child(
                          div()
                            .w(14)
                            .flex_none()
                            .text_color(k === "+" ? t.ansi2 : k === "-" ? t.ansi1 : t.muted)
                            .child(k === "@" ? "" : k),
                        )
                        .child(
                          div()
                            .flex_1()
                            .min_w(0)
                            .text_color(k === "@" ? t.muted : t.foreground)
                            .child(s || " "),
                        );
                    }),
                  )
                  .when(x.more > 0, (e2) =>
                    e2.child(
                      div()
                        .px(10)
                        .py(4)
                        .text_size(12)
                        .text_color(t.muted)
                        .child(`${x.more} more lines. Open it in GitHub to see them.`),
                    ),
                  ),
              ),
            );
        }),
      );
  }
}
