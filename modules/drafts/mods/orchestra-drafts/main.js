// This module has no window: crew asks drafts.py beside it which drafts were sent (mod.json says how).
import { View, div } from "gpui-kit";

export default class Nothing extends View {
  render() {
    return div();
  }
}
