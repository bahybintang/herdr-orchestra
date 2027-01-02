// The proof behind "done", on a task's page: what crew read back itself first, then the worker's word, then what was
// not checked.
import { h_flex, v_flex } from "gpui-base";
import { icon, text } from "./ui.js";

const LOOK = {
  fails: ["circle-alert", "blocked", "Does not hold"],
  wait: ["clock", "working", "Not settled yet"],
  holds: ["circle-check", "done", "Read by crew"],
  said: ["circle-user", "muted", "Worker's word"],
  unread: ["circle-user", "muted", "Worker's word, crew cannot read it"],
};
const ORDER = Object.keys(LOOK);

// A link as people say it: acme/site #7.
export const named = (s) =>
  s
    .replace(/https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/pull\/(\d+)\S*/g, "$1 #$2")
    .replace(/https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/commit\/([0-9a-f]{7})[0-9a-f]*/g, "$1 $2")
    .replace(/https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/actions\/runs\/(\d+)\S*/g, "$1 run $2")
    .replace(/https:\/\/[\w-]+\.slack\.com\/archives\/\S+/g, "Slack message")
    .replace(/https?:\/\//g, "");

const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);

// [{pic, tone, title, sub}], and nothing for a task from before there was proof.
export function proofLines(p) {
  if (!p) return [];
  const rows = [...(p.rows ?? [])]
    .sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state))
    .map((r) => {
      const [pic, tone, word] = LOOK[r.state] ?? LOOK.unread;
      return {
        pic,
        tone,
        title: named(r.what),
        sub: [word, capital([r.how, r.shows].filter(Boolean).join(": "))].filter(Boolean).join(". "),
      };
    });
  if (p.none) rows.push({ pic: "circle-alert", tone: "blocked", title: "No proof was given", sub: "" });
  if (p.why) rows.push({ pic: "circle-dot", tone: "muted", title: "Closed all the same", sub: p.why });
  for (const x of p.unchecked ?? []) rows.push({ pic: "circle-dashed", tone: "muted", title: "Not checked", sub: x });
  return rows;
}

export const proofRows = (t, p) =>
  proofLines(p).map((r, n) =>
    h_flex()
      .id(`proof-${n}`)
      .w_full()
      .gap(8)
      .items_start()
      .child(icon(t, r.pic, 14, r.tone).mt(2).flex_none())
      .child(
        v_flex()
          .flex_1()
          .min_w(0)
          .gap(1)
          .child(text(t, r.title, "small").w_full())
          .when(Boolean(r.sub), (el) =>
            el.child(text(t, r.sub, "small", r.tone === "blocked" ? "blocked" : "muted").w_full()),
          ),
      ),
  );
