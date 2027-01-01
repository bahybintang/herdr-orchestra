"""Customer mapping, read from a local file that is never committed: ~/.oncall-agent/customers.json (see config/customers.example.json)."""
import json, os
from .system import ROOT

PATH = os.environ.get("ONCALL_CUSTOMERS") or os.path.join(ROOT, "customers.json")


def load(path=PATH):
    """A missing file means no customer is known, so agents get no customer access at all."""
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        d = json.load(f)
    for c in d.values():
        c["aws"] = tuple(c.get("aws") or ())
        for k in ("title", "integration", "pagerduty", "vpn"):
            c[k] = c.get(k) or []
        for k in ("kube", "instana"):
            c.setdefault(k, None)
    return d


CUSTOMERS = load()
VPN_GROUPS = {p: k for k, c in CUSTOMERS.items() for p in c["vpn"]}
