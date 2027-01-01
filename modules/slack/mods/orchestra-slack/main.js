// This module has no window: its messages show in crew's Inbox. slack.py beside it reads them (mod.json says how).
import { View, div } from "gpui-kit";

export default class Nothing extends View {
  render() {
    return div();
  }
}
