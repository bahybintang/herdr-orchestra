"""Every test runs as `python3 -m tests.test_<name>`. This file is loaded first and points the agent at an empty folder, so no test can see a real config."""

import os, tempfile

HOME = os.environ["ONCALL_HOME"] = tempfile.mkdtemp(prefix="oncall-test-")
for k in (
    "ONCALL_DB",
    "ONCALL_CONFIG",
    "ONCALL_CUSTOMERS",
    "ONCALL_BIND",
    "ONCALL_SECRETS_DIR",
    "ONCALL_LEAVE_ON_STOP",
):
    os.environ.pop(k, None)
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(REPO, "config", "customers.example.json")
