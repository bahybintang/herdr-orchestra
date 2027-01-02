// The second click: what was clicked says it itself and stays under the mouse, and its words are never cut off.
// Only Herdr and its drawing library are stand-ins. Run: node crew/tests/again.mjs
import { cpSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url)),
  dir = mkdtempSync(join(tmpdir(), "again-"));
const put = (name, text) => {
  const d = join(dir, "node_modules", name);
  mkdirSync(d, { recursive: true });
  writeFileSync(join(d, "package.json"), '{"type":"module","main":"i.js"}');
  writeFileSync(join(d, "i.js"), text);
};
cpSync(join(root, "mods/orchestra"), join(dir, "crew"), { recursive: true });
writeFileSync(join(dir, "package.json"), '{"type":"module"}');
// An element keeps what was said to it last, its texts and its children.
put(
  "gpui-kit",
  `export class View {}
export const el = (src) => { const o = { at: { src: typeof src === "string" ? src : undefined }, texts: [], kids: [] }, add = (c) => { if (c === null || c === undefined || c === false) return; if (typeof c === "object") o.kids.push(c.node ?? c); else o.texts.push(String(c)); };
  const p = new Proxy({}, { get: (_t, k) => k === "node" ? o : k === "when" ? (c, f) => { if (c) f(p); return p; } : k === "child" || k === "content" ? (c) => { add(c); return p; } : k === "children" ? (l) => { [...l].forEach(add); return p; } : (...a) => { o.at[k] = a[0] ?? true; return p; } }); return p; };
export const div = el, image = el, svg = el;`,
);
put(
  "gpui-base",
  `import { el } from "gpui-kit";
export const h_flex = el, v_flex = el, Input = { new: el }, Popup = { new: el }, Textarea = Input, ScrollHandle = { new: el }, TextView = { markdown: el }, InputState = { new: el }, TextareaState = InputState;`,
);
const names = new Set(
  readdirSync(join(dir, "crew"))
    .filter((f) => f.endsWith(".js"))
    .flatMap((f) =>
      [...readFileSync(join(dir, "crew", f), "utf8").matchAll(/import \{([^}]*)\} from "herdr"/g)].flatMap((m) =>
        m[1].split(",").map((s) => s.trim()),
      ),
    )
    .filter(Boolean),
);
put("herdr", [...names].map((n) => `export const ${n} = () => undefined;`).join("\n"));

let bad = 0;
const is = (what, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) bad++;
  console.log(ok ? "ok  " : "FAIL", what, ok ? "" : `${JSON.stringify(got)}, not ${JSON.stringify(want)}`);
};
const all = (n) => [n, ...n.kids.flatMap(all)],
  text = (n) => [...n.texts, ...n.kids.map(text)].join(" ").trim(),
  pointer = (n) => all(n).filter((x) => String(x.at.src).includes("mouse-pointer-click")),
  t = new Proxy({}, { get: (_t, k) => (k === "working" ? "#ffb000" : k === "blocked" ? "#ff0000" : "#101010") });
try {
  const ui = await import(pathToFileURL(join(dir, "crew/ui.js")));
  const act = () => {};
  // The width of a button besides its text: border, padding, icon and gap.
  const beside = (n) => {
    const pic = all(n).find((x) => x.at.src);
    return (n.at.border ? 2 : 0) + 2 * n.at.px + (pic ? pic.at.size + n.at.gap : 0);
  };
  for (const kind of ["main", "normal", "danger", "quiet"])
    for (const small of [false, true])
      for (const icon of [undefined, "close"]) {
        const look = { kind, small, icon },
          rest = ui.button(t, "b", "Approve", act, look).node,
          asks = ui.button(t, "b", "Approve", act, { ...look, asks: "set" }).node,
          name = `button ${kind}${small ? ", small" : ""}${icon ? ", with icon" : ""}`;
        is(`${name}: same height and text`, [asks.at.h, text(asks)], [rest.at.h, "Approve"]);
        is(`${name}: as wide as before, to 2 px`, Math.abs(beside(asks) - beside(rest)) <= 2, true);
        is(
          `${name}: the pointer, the color and the bar are on it`,
          [
            pointer(asks).length,
            pointer(rest).length,
            asks.at.border_color,
            all(asks).some((n) => n.at.id === "b-fuse"),
          ],
          [1, 0, kind === "danger" ? "#ff0000" : "#ffb000", true],
        );
      }
  const long = "Click again. This chat moves to History",
    row = (asks, more) => ui.menuRow(t, "r", { id: "r", label: "New chat", sure: long, act, ...more }, asks).node;
  is("menu row: it says what the second click does", [text(row("set")), text(row(false))], [long, "New chat"]);
  is(
    "menu row: it can grow, and nothing cuts its words",
    all(row("set")).some((n) => n.at.h === 28 || n.at.truncate),
    false,
  );
  is(
    "menu row: every one that waits has two lines",
    [row("set").at.min_h, row("set", { danger: true }).at.min_h],
    [48, 48],
  );
  is("menu row: pointer", pointer(row("set")).length, 1);
  const pick = (asks) =>
    ui.choice(t, "o", 0, "Keep it until the orders are paid", asks, act, { hint: "Suggested" }).node;
  is(
    "answer: it keeps its words and adds a line",
    [
      text(pick("set")).includes("Keep it until the orders are paid"),
      text(pick("set")).includes("Click again to send"),
      pointer(pick("set")).length,
    ],
    [true, true, 1],
  );
  is(
    "answer: nothing before the click",
    [text(pick(false)).includes("Click again"), pointer(pick(false)).length],
    [false, 0],
  );
  const sw = (asks) => ui.toggle(t, "s", true, act, { name: "On-call", asks }).node;
  is(
    "switch: same size, pointer on its knob",
    [sw("set").at.w, sw("set").at.h, pointer(sw("set")).length],
    [sw().at.w, sw().at.h, 1],
  );

  // A popup with a menu must not say a height: its rows can have two lines.
  const bar = readFileSync(join(root, "mods/orchestra/bar.js"), "utf8");
  is(
    "the menus of the top bar have no fixed height",
    /role: "menu"[^;]*height|height:[^;]*role: "menu"/.test(bar),
    false,
  );
  // Who asks for a second click draws it with the shared parts, and its words fit two lines of a menu.
  const files = ["mods/orchestra", "modules/github-prs/mods/orchestra-prs", "modules/jira/mods/orchestra-jira"].flatMap(
    (d) =>
      readdirSync(join(root, d))
        .filter((f) => f.endsWith(".js"))
        .map((f) => join(root, d, f)),
  );
  for (const f of files) {
    const s = readFileSync(f, "utf8");
    is(`${f.slice(root.length)}: no state of its own`, /\.armed === (?!id\b)/.test(s), false);
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
if (bad) process.exit(1);
