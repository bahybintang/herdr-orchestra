// What opens where: the one place that decides it.
import { closeOverlay, openOverlay, setShared, shared } from "herdr";
import { pages } from "./pages.js";
import { HOLDER, openPage } from "./util.js";

export const INBOX = "Inbox";
// Settings, and a module's page that says `window`, open over the window: one at a time, and the same one again closes
// it. Settings is as large as Herdr's own (880, its height is in forms.js). Everything else is a page in the main area.
export const OPEN = []; // crew's own windows that are open. While there is one, Escape is for it
const OVER = { Search: "search", Settings: "settings" },
  HELD = "crew.window"; // HELD: the module's window that is open, { page, id }. It empties this when it closes
export const openSheet = (page, more = {}) => {
  const top = OPEN.at(-1),
    held = shared(HELD);
  if (top) {
    top.leave();
    if (top.page === page) return;
  }
  if (held) {
    setShared(HELD, null);
    try {
      closeOverlay(held.id);
    } catch (_e) {
      /* gone already */
    }
    if (held.page === page) return;
  }
  const own = pages().find((p) => p.title === page && p.window);
  if (own)
    setShared(HELD, {
      page,
      id: openOverlay({
        mod: own.mod,
        kind: "dialog",
        width: 0.88,
        height: 0.9,
        props: { held: HELD, after: HOLDER, ...more },
      }),
    });
  else if (OVER[page])
    openOverlay({
      mod: "orchestra",
      kind: "dialog",
      ...(page === "Search" ? { width: 620, height: 480 } : { width: 880 }),
      props: { role: OVER[page], ...more },
    });
  else openPage(page, more);
};
