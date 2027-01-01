// Only for the pictures: opens what driver.json asks for, such as one pull request, and closes itself. { shared: { key:
// value }, overlay: {…}, run: [[command, args]] }
import { View, div } from "gpui-kit";
import { appHome, closeOverlay, openOverlay, props, readTextFile, run, setShared } from "herdr";
export default class Driver extends View {
  init(_p, cx) {
    cx.spawn(async (cx) => {
      const d = JSON.parse(await readTextFile(`${appHome()}/mods/demo-driver/driver.json`));
      for (const [k, v] of Object.entries(d.shared ?? {}))
        setShared(k, v && typeof v === "object" ? { ...v, at: Date.now() } : v);
      for (const [c, a] of d.run ?? []) run(c, a);
      if (d.overlay) openOverlay(d.overlay);
      closeOverlay(props()?.overlay); // last: it ends this task
    });
  }
  render() {
    return div();
  }
}
