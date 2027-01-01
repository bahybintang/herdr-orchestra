// The pages of the modules that are on. The recorder finds them (pages() in crew/lib/modules.py) and writes
// view/pages.json; the top bar, which is always there, hands them to every other part.
// They stay in Herdr's shared state, so the icons are there at once when the window opens.
import { setShared, shared } from "herdr";
import { follow } from "./util.js";

export const SETTINGS = "Settings";
export const sources = () => {
  const l = shared("crew.pages");
  return Array.isArray(l) ? l : [];
}; // also the modules that only bring something into the Inbox
export const pages = () => sources().filter((p) => !p.hidden);
export const pageOf = (id) => pages().find((p) => p.id === id)?.title ?? null;
export const followPages = (cx) =>
  follow(cx, ["pages"], (_n, d) => {
    if (d.pages?.length && JSON.stringify(d.pages) !== JSON.stringify(sources())) setShared("crew.pages", d.pages);
  });
