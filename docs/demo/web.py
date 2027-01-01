"""The on-call web page with invented alerts, wide and on a phone: uv run --no-project --with playwright python3 web.py <address> <folder>. It uses the Chrome of this Mac."""

import sys
from playwright.sync_api import sync_playwright

at, out = sys.argv[1:3]
SIZES = {
    "web": dict(viewport={"width": 1440, "height": 900}, device_scale_factor=2),
    "phone": dict(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True),
}
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    for name, size in SIZES.items():
        for mode in ("dark", "light"):
            g = b.new_context(color_scheme=mode, **size).new_page()
            g.goto(f"{at}/#/alert/demo-4114")
            g.wait_for_timeout(3500)
            g.screenshot(path=f"{out}/on-call-{name}-{mode}.png")
    b.close()
