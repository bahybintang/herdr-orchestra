// What the sidebar knows of spaces, their git and the other machines, adapted from Herdr's shipped spaces mod (tree.js
// draws it).

import { spaces, machines, panes, run, exec, hc, shared, setShared, watchFolder, window, checking } from "herdr";

// Where a space is now: its first terminal's live folder, else where it was made.
// `ps`: panes(), read once by the caller (each read copies every pane).
export function place(s, ps) {
  const tabs = new Set((s.tabs ?? []).map((c) => c.id));
  return ps.find((p) => tabs.has(p.tab) && p.cwd)?.cwd || s.folder;
}

function spaceLocations(sp, ps) {
  const spaceByTab = new Map();
  const cwdBySpace = new Map();
  for (const s of sp) for (const tab of s.tabs ?? []) spaceByTab.set(tab.id, s.id);
  // Pane order decides the first live folder, even for a space with multiple tabs.
  for (const pane of ps) {
    const id = spaceByTab.get(pane.tab);
    if (id && pane.cwd && !cwdBySpace.has(id)) cwdBySpace.set(id, pane.cwd);
  }
  const locations = sp.map((s) => {
    const machine = s.machine ?? null;
    const cwd = cwdBySpace.get(s.id) ?? s.folder;
    return { machine, cwd, key: JSON.stringify([machine, cwd]) };
  });
  return { spaceByTab, locations };
}
const base = (path) => path.replace(/\/+$/, "").split("/").pop();
// A repo's name from its git folder: the folder holding .git, a bare repo's own
// name, or the folder holding a hidden bare repo (<project>/.bare).
const repoName = (common) => {
  if (common.endsWith("/.git")) return base(common.slice(0, -5));
  const own = base(common);
  return own === ".bare" ? base(common.slice(0, -own.length - 1)) : own.replace(/\.git$/, "");
};
// Changes made outside Herdr (an editor's save, a commit in another app): looked
// for this often, in repos the list shows, while the window is in front.
const FALLBACK = 60000;
// Places looked at together (two git runs each). All at once, a few hundred spaces
// run out of the app's open files (256 when started from the Dock on macOS) or
// past a machine core's 16 running execs, and those spaces wait for FALLBACK.
const AT_ONCE = 6;

// Both runs, finished: a place isn't done while one of its runs still holds a slot.
async function both(a, b) {
  const done = await Promise.allSettled([a, b]);
  const failed = done.find((d) => d.status === "rejected");
  if (failed) throw failed.reason;
  return done.map((d) => d.value);
}

export const PALETTE = [
  ["ansi6", "Cyan"],
  ["ansi3", "Yellow"],
  ["ansi4", "Blue"],
  ["ansi5", "Magenta"],
  ["ansi2", "Green"],
  ["ansi1", "Red"],
];
export const DEFAULT_COLOR = PALETTE[0][0];
// A space's color: the same in the sidebar, the top bar, the lists and the swatches of its menu.
export const markFill = (t, color) =>
  typeof color === "string" && /^#[0-9a-f]{6}$/i.test(color) ? color : (t[color ?? DEFAULT_COLOR] ?? t[DEFAULT_COLOR]);

export async function coreMachines() {
  const result = await hc(["machine", "ls", "--json"]);
  return result.code === 0 ? (JSON.parse(result.stdout).machines ?? []).filter((m) => !m.temporary) : null;
}

export class SpaceList {
  constructor(cx, persist) {
    this.persist = persist;
    this.git = {}; // location key -> { name, branch, ahead, behind, repo, linked }, null: not a repo
    this.checked = {}; // location key -> when it was last looked at
    this.unsure = new Set(); // locations git couldn't answer for (a machine away)
    this.pending = new Set(); // locations to look at next
    this.busy = {}; // pane -> an agent working or a program in front of its shell
    this.ready = {}; // machine -> its layout was readable at the last look
    this.at = {}; // space -> its location key at the last look
    this.watching = new Map(); // local repos' pending folder watches
    this.machines = [];
    this.machinesLoaded = false;
    try {
      this.reconnecting = JSON.parse(localStorage.getItem("machines.reconnecting") ?? "{}");
      if (!this.reconnecting || typeof this.reconnecting !== "object" || Array.isArray(this.reconnecting))
        this.reconnecting = {};
      for (const state of Object.values(this.reconnecting)) state.busy = false;
    } catch {
      this.reconnecting = {};
    }
    if (checking()) return;
    this.refreshMachines(cx);
    cx.timer.every(15000, (cx) => {
      if (window()?.visible) this.refreshMachines(cx);
    });
    // Refresh only when the refs could have changed (see `due`).
    cx.timer.every(250, (cx) => {
      if (window()?.visible) this.checkNew(cx);
    });
  }

  save(key, value) {
    if (this.persist) localStorage.setItem(key, JSON.stringify(value));
  }

  checkNew(cx) {
    const now = Date.now();
    const sp = spaces(),
      ms = machines();
    const due = this.due(now, sp, panes(), ms);
    if (due.size) this.refreshGit(due, cx);
  }

  // Places whose git could have changed: new ones (a new space, a cd), where a
  // command or an agent's turn just ended (a checkout, a commit, edits), those on
  // a machine that is back, and repos in view whose fallback is due.
  due(now, sp, ps, ms) {
    // Moved there: what it knew of that place may be old.
    const { spaceByTab, locations } = spaceLocations(sp, ps);
    const at = Object.fromEntries(sp.map((s, i) => [s.id, locations[i].key]));
    const placeByKey = new Map();
    for (const loc of locations) if (loc.cwd) placeByKey.set(loc.key, loc.machine);
    const keys = new Set(placeByKey.keys());
    for (const k of Object.keys(this.git))
      if (!keys.has(k)) {
        delete this.git[k];
        delete this.checked[k];
        this.unsure.delete(k);
      }
    const repos = new Set(
      Object.values(this.git)
        .filter(Boolean)
        .map((g) => g.repo),
    );
    for (const [repo, pending] of this.watching)
      if (!repos.has(JSON.stringify([null, repo]))) {
        this.watching.delete(repo);
        pending.cancel();
      }
    const due = new Set([...keys].filter((k) => !(k in this.git)));
    for (const [id, k] of Object.entries(at)) if (this.at[id] && this.at[id] !== k && keys.has(k)) due.add(k);
    this.at = at;
    const busy = {};
    for (const p of ps) {
      const space = spaceByTab.get(p.tab);
      if (!p.terminal || !space) continue;
      busy[p.pane] = p.status === "working" || !(p.program?.shell || p.program?.agent);
      if (this.busy[p.pane] && !busy[p.pane]) this.sameRepo(at[space], keys).forEach((k) => due.add(k));
    }
    this.busy = busy;
    const returned = new Set();
    for (const m of ms) {
      const ready = m.layout === "ready";
      if (ready && this.ready[m.name] === false) returned.add(m.name);
      this.ready[m.name] = ready;
    }
    const active = window()?.active;
    for (const [key, machine] of placeByKey) {
      if (returned.has(machine)) due.add(key);
      if (active && (this.git[key] || this.unsure.has(key)) && now - (this.checked[key] ?? 0) > FALLBACK) due.add(key);
    }
    return due;
  }

  // `key` and the other places in its repo (a commit there moves their ahead/behind).
  sameRepo(key, keys) {
    const repo = this.git[key]?.repo;
    return [key, ...(repo ? [...keys].filter((k) => this.git[k]?.repo === repo) : [])];
  }

  refreshMachines(cx) {
    cx.spawn(async (cx) => {
      try {
        const known = await coreMachines();
        if (known) {
          this.machines = known;
          this.machinesLoaded = true;
          // Another version may have re-paired the machine while this store was inactive.
          let repaired = false;
          for (const machine of known) {
            if (machine.state !== "connected" || !Object.hasOwn(this.reconnecting, machine.name)) continue;
            if (this.reconnecting[machine.name].busy) continue;
            delete this.reconnecting[machine.name];
            repaired = true;
          }
          if (repaired) this.save("machines.reconnecting", this.reconnecting);
        }
      } catch {}
      cx.notify();
    });
  }

  rebuilt(machine) {
    return machine?.state === "unreachable" && /^a different core answers there \("[^"]+"\)$/.test(machine.why ?? "");
  }

  reconnect(machine, cx) {
    const name = machine.name;
    if (this.reconnecting[name]?.busy) return;
    const state = (this.reconnecting[name] ??= { machine, removed: false });
    state.busy = true;
    state.error = null;
    this.save("machines.reconnecting", this.reconnecting);
    cx.notify();
    cx.spawn(async (cx) => {
      try {
        const ask = async (args) => {
          const r = await hc([...args, "--json"]);
          if (r.code !== 0) {
            let error;
            try {
              error = JSON.parse(r.stdout || r.stderr).error?.message;
            } catch {}
            throw new Error(error || r.stderr || r.stdout || "Couldn't connect.");
          }
        };
        if (!state.removed) {
          await ask(["machine", "rm", name]);
          state.removed = true;
          this.save("machines.reconnecting", this.reconnecting);
        }
        const args = ["machine", "add"];
        if (machine.via) args.push("--via", machine.target);
        else args.push(machine.target);
        args.push("--name", name);
        if (machine.session) args.push("--session", machine.session);
        if (machine.temporary) args.push("--temp");
        await ask(args);
        delete this.reconnecting[name];
      } catch (e) {
        state.error = String(e.message ?? e);
        state.busy = false;
      }
      this.save("machines.reconnecting", this.reconnecting);
      this.refreshMachines(cx);
      cx.notify();
    });
  }

  // One look at a time, each place once however often it was asked for meanwhile.
  refreshGit(keys, cx) {
    for (const k of keys) this.pending.add(k);
    if (this.refreshing) return;
    this.refreshing = true;
    cx.spawn(async (cx) => {
      while (this.pending.size) {
        const keys = [...this.pending];
        this.pending.clear();
        let next = 0;
        await Promise.all(
          Array.from({ length: Math.min(AT_ONCE, keys.length) }, async () => {
            while (next < keys.length) await this.check(keys[next++], cx);
          }),
        );
      }
      this.refreshing = false;
      cx.notify();
    });
  }

  // One place's git: branch, ahead/behind, its repo.
  async check(key, cx) {
    const [on, cwd] = JSON.parse(key);
    this.checked[key] = Date.now();
    this.unsure.delete(key);
    try {
      // Ref-only reads avoid scanning the worktree or waking its index watch.
      // Two reads: a folder name may itself contain a newline.
      const [r, common] = await both(
        exec("git", ["rev-parse", "--path-format=absolute", "--show-toplevel"], { cwd, on }),
        exec("git", ["rev-parse", "--path-format=absolute", "--git-common-dir"], { cwd, on }),
      );
      if (r.code !== 0 || common.code !== 0) {
        // Only git's own "no" is remembered as no repo; anything else is asked again.
        if (!/not a git repository/i.test(r.code !== 0 ? r.stderr : common.stderr)) {
          this.unsure.add(key);
          this.git[key] ??= null;
        } else this.git[key] = null;
        return;
      }
      // The repo's own .git folder names it; a worktree's top differs from it.
      const top = r.stdout.replace(/\n$/, ""),
        repo = common.stdout.replace(/\n$/, "");
      const [branch, counts] = await both(
        exec("git", ["symbolic-ref", "-q", "HEAD"], { cwd, on }),
        exec("git", ["rev-list", "--left-right", "--count", "HEAD...@{upstream}"], { cwd, on }),
      );
      const name = repoName(repo);
      const [ahead, behind] = counts.code === 0 ? counts.stdout.trim().split(/\s+/).map(Number) : [0, 0];
      const info = {
        name,
        branch: branch.code === 0 ? branch.stdout.trim().replace(/^refs\/heads\//, "") : "(detached)",
        ahead,
        behind,
        repo: JSON.stringify([on, repo]),
        linked: repo !== `${top}/.git`,
      };
      this.git[key] = info;
      if (!on) this.watch(repo, cx);
    } catch {
      // Couldn't ask (the machine is away): keep what it showed, look again later.
      this.git[key] ??= null;
      this.unsure.add(key);
    }
  }

  watch(repo, cx) {
    if (this.watching.has(repo)) return;
    const pending = watchFolder(repo);
    this.watching.set(repo, pending);
    cx.spawn(async (cx) => {
      let current = pending;
      try {
        for (;;) {
          await current;
          if (this.watching.get(repo) !== current) return;
          const mine = JSON.stringify([null, repo]);
          const keys = Object.keys(this.git).filter((k) => this.git[k]?.repo === mine);
          if (!keys.length) break;
          this.refreshGit(keys, cx);
          current = watchFolder(repo);
          this.watching.set(repo, current);
        }
      } catch {}
      if (this.watching.get(repo) === current) this.watching.delete(repo);
    });
  }

  // Every space gets a color of its own, the least used one.
  colors(sp) {
    const ms = machines();
    const colors = { ...(shared("space.colors") ?? {}) };
    let changed = false;
    // Absent spaces can be on a machine whose layout has not loaded yet.
    if (
      sp.length &&
      this.machinesLoaded &&
      ms.length &&
      ms.every((m) => m.layout === "ready") &&
      this.machines.every((m) => m.state === "connected" && ms.some((slot) => slot.name === m.name))
    ) {
      const ids = new Set(sp.map((p) => p.id));
      for (const id of Object.keys(colors)) {
        if (ids.has(id)) continue;
        delete colors[id];
        changed = true;
      }
    }
    const counts = new Map(PALETTE.map(([token]) => [token, 0]));
    for (const color of Object.values(colors)) if (counts.has(color)) counts.set(color, counts.get(color) + 1);
    for (const p of sp) {
      if (colors[p.id] || p.name === "~") continue;
      let color = DEFAULT_COLOR;
      for (const [token, count] of counts) if (count < counts.get(color)) color = token;
      colors[p.id] = color;
      counts.set(color, counts.get(color) + 1);
      changed = true;
    }
    if (changed) setShared("space.colors", colors);
    return colors;
  }
}
