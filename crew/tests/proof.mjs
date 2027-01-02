// How proof reads on a task's page. Only the drawing library is a stand-in. Run: node crew/tests/proof.mjs
import { cpSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import assert from "node:assert/strict";

const dir = mkdtempSync(join(tmpdir(), "proof-"));
try {
  cpSync(fileURLToPath(new URL("../../mods/orchestra", import.meta.url)), join(dir, "crew"), { recursive: true });
  writeFileSync(join(dir, "package.json"), '{"type":"module"}');
  const any =
    'const any = new Proxy(function () {}, { get: (_t, k) => (k === Symbol.toPrimitive ? () => "" : any), apply: () => any });';
  for (const [name, names] of [
    ["gpui-kit", "View,div,image,svg"],
    ["gpui-base", "h_flex,v_flex,Input,Popup,Textarea,InputState,TextareaState,TextView,ScrollHandle"],
    ["herdr", "theme,settings"],
  ]) {
    const d = join(dir, "node_modules", name);
    mkdirSync(d, { recursive: true });
    writeFileSync(join(d, "package.json"), '{"type":"module","main":"i.js"}');
    writeFileSync(
      join(d, "i.js"),
      `${any}\n${names
        .split(",")
        .map((n) => `export const ${n} = any;`)
        .join("\n")}`,
    );
  }
  const { proofLines, proofRows, named } = await import(pathToFileURL(join(dir, "crew", "proof.js")));
  const row = (state, more) => ({ what: "A claim", how: "", shows: "", state, ...more });

  assert.deepEqual(proofLines(undefined), [], "a task from before has no such part");
  assert.deepEqual(proofLines(null), []);
  const got = proofLines({
    rows: [
      row("said", { how: "kubectl, 10:02 UTC", shows: "3 of 3 ready" }),
      row("holds", { shows: "merged" }),
      row("fails", { what: "https://github.com/acme/site/pull/7 is merged", shows: "open, checks: 1 failed: build" }),
    ],
    unchecked: ["Load"],
  });
  assert.deepEqual(
    got.map((x) => [x.title, x.sub]),
    [
      ["acme/site #7 is merged", "Does not hold. Open, checks: 1 failed: build"],
      ["A claim", "Read by crew. Merged"],
      ["A claim", "Worker's word. Kubectl, 10:02 UTC: 3 of 3 ready"],
      ["Not checked", "Load"],
    ],
    "what is wrong stands first",
  );
  assert.equal(proofLines({ rows: [], unchecked: [], none: true })[0].title, "No proof was given");
  assert.equal(proofLines({ rows: [row("new state")], unchecked: [] })[0].tone, "muted", "never green by mistake");
  assert.equal(named("https://github.com/acme/site/commit/" + "a".repeat(40)), "acme/site aaaaaaa");
  assert.equal(proofRows({}, { rows: [row("holds")], unchecked: ["x"] }).length, 2);
  console.log("all right");
} finally {
  rmSync(dir, { recursive: true, force: true });
}
