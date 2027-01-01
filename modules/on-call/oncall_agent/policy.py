"""Read-only command policy for investigation agents. Commands run as argv, never through a shell."""

import os
import re
from .customers import CUSTOMERS

HOME = os.path.expanduser("~")
KUBE_ROOT = os.path.join(HOME, ".kube", "configs")

AWS_SERVICES = {
    "acm",
    "amplify",
    "apigateway",
    "apigatewayv2",
    "autoscaling",
    "cloudfront",
    "cloudtrail",
    "cloudwatch",
    "directconnect",
    "dms",
    "docdb",
    "ec2",
    "ecs",
    "efs",
    "eks",
    "elasticache",
    "elb",
    "elbv2",
    "health",
    "kafka",
    "logs",
    "rds",
    "route53",
    "sns",
    "sqs",
    "sts",
    "wafv2",
    "workspaces",
}
AWS_OP = re.compile(r"^(describe|list|get|filter|lookup)-[a-z0-9-]+$")
AWS_EXTRA = {("logs", "start-query"), ("logs", "stop-query")}
# Read verbs that return credentials, user data or message bodies, or write a local file.
AWS_DENY = {
    ("ec2", "get-password-data"),
    ("ec2", "get-launch-template-data"),
    ("ec2", "describe-launch-template-versions"),
    ("ec2", "describe-instance-attribute"),
    ("apigateway", "get-api-key"),
    ("apigateway", "get-api-keys"),
    ("apigateway", "get-export"),
    ("apigateway", "get-sdk"),
    ("apigatewayv2", "export-api"),
    ("cloudfront", "get-function"),
    ("eks", "get-token"),
    ("ecs", "describe-task-definition"),
    ("autoscaling", "describe-launch-configurations"),
}
AWS_BAD_FLAGS = ("--endpoint-url", "--cli-input", "--debug", "--no-verify-ssl", "--ca-bundle", "--no-sign-request")

KUBE_VERBS = {"get", "describe", "logs", "top", "events", "version", "api-resources"}
KUBE_BAD_FLAGS = (
    "--token",
    "--as",
    "--server",
    "-s",
    "--user",
    "--username",
    "--password",
    "--insecure",
    "--client-",
    "--certificate-authority",
    "--tls-server-name",
    "--proxy-url",
    "--cluster",
    "--watch",
    "-w",
    "--follow",
    "-f",
    "--filename",
    "-k",
    "--kustomize",
    "--cache-dir",
    "--profile",
)
KUBE_RAW = re.compile(
    r"^/api/v1/namespaces/[a-z0-9-]+/services/[a-z0-9:.-]+/proxy/"
    r"(api/v1/(query|query_range|series|labels|label/[A-Za-z_][A-Za-z0-9_]*/values|alerts|rules)(\?.*)?|metrics)$"
)

SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "[REDACTED KEY]"),
    (re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"), "[REDACTED AWS KEY]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(\.[A-Za-z0-9_-]*)?"), "[REDACTED JWT]"),
    (re.compile(r"\b(xox[a-z]-|sk-|ghp_|gho_|glpat-)[A-Za-z0-9_-]{10,}"), "[REDACTED TOKEN]"),
    (re.compile(r"(?i)\b(bearer|basic|geniekey|apitoken)\s+[A-Za-z0-9._~+/=-]{12,}"), r"\1 [REDACTED]"),
    (re.compile(r"(://[^/\s:@\"']+:)[^@\s\"']+@"), r"\1[REDACTED]@"),
    # {"name": "DB_PASSWORD", "value": "x"} and the YAML form
    (
        re.compile(
            r"(?i)(name\"?:\s*\"?[\w.-]*(?:passw|secret|token|api_?key|credential|private_?key)[\w.-]*\"?,?\s*\"?value\"?:\s*)(\"[^\"]*\"|[^\s,}]+)"
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            r"(?i)([\w.-]*(?:passw(?:or)?d|secret|token|api_?key|private_?key)[\w.-]*\"?\s*[:=]\s*)(\"[^\"]{4,}\"|'[^']{4,}'|[^\s,;}&\"']{4,})"
        ),
        r"\1[REDACTED]",
    ),
]


def redact(text):
    for pattern, repl in SECRET_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def _flag(argv, name):
    """Return every value given for --name, in both the '--name v' and '--name=v' forms."""
    out = []
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            out.append(argv[i + 1])
        elif a.startswith(name + "="):
            out.append(a.split("=", 1)[1])
    return out


def _bad_flag(argv, bad):
    for a in argv:
        if not a.startswith("-"):
            continue
        name = a.split("=", 1)[0]
        for b in bad:
            if name == b or (b.startswith("--") and name.startswith(b)):
                return a
            if len(b) == 2 and not a.startswith("--") and a.startswith(b):
                return a
    return None


def check(argv, customer):
    """Return (allowed, reason)."""
    if customer not in CUSTOMERS:
        return False, f"unknown customer {customer!r}"
    if not argv or not all(isinstance(a, str) and "\x00" not in a for a in argv):
        return False, "argv must be a non-empty list of strings"
    if argv[0] == "aws":
        return _check_aws(argv, CUSTOMERS[customer])
    if argv[0] == "kubectl":
        return _check_kubectl(argv, CUSTOMERS[customer])
    return False, f"{argv[0]!r} is not allowed; only aws and kubectl"


def _check_aws(argv, cust):
    if len(argv) < 3 or argv[1].startswith("-") or argv[2].startswith("-"):
        return False, "write it as: aws <service> <operation> --profile <p> --region <r> ..."
    svc, op = argv[1], argv[2]
    if svc not in AWS_SERVICES:
        return False, f"aws service {svc!r} is not on the read-only list"
    if (svc, op) in AWS_DENY or (svc == "sts" and op != "get-caller-identity"):
        return False, f"aws {svc} {op} can return secrets or write files"
    if not AWS_OP.match(op) and (svc, op) not in AWS_EXTRA:
        return False, f"aws {svc} {op} is not a read operation"
    # The AWS CLI accepts any unambiguous flag prefix, so shortened flags must be refused as well.
    for a in argv[3:]:
        name = a.split("=", 1)[0]
        if name.startswith("--") and (
            any(name.startswith(b) for b in AWS_BAD_FLAGS)
            or any(len(name) > 3 and b.startswith(name) for b in AWS_BAD_FLAGS)
        ):
            return False, f"flag {name} is not allowed"
        if name.startswith("--prof") and name != "--profile":
            return False, "write --profile in full"
        if re.search(r"(^|=)(file|fileb|http|https)://", a):
            return False, "file and URL parameters are not allowed"
    profiles = _flag(argv, "--profile")
    if len(profiles) != 1:
        return False, "exactly one --profile is required"
    if not cust["aws"] or not profiles[0].startswith(cust["aws"]):
        return False, f"profile {profiles[0]!r} does not belong to this customer"
    return True, "ok"


def _check_kubectl(argv, cust):
    if not cust["kube"]:
        return False, "this customer has no cluster access from here"
    if len(argv) < 2 or argv[1] not in KUBE_VERBS:
        return False, f"kubectl verb must come first and be one of {sorted(KUBE_VERBS)}"
    bad = _bad_flag(argv[2:], KUBE_BAD_FLAGS)
    if bad:
        return False, f"flag {bad} is not allowed"
    configs, contexts = _flag(argv, "--kubeconfig"), _flag(argv, "--context")
    if len(configs) != 1 or len(contexts) != 1:
        return False, "exactly one --kubeconfig and one --context are required"
    real = os.path.realpath(os.path.expanduser(configs[0]))
    root = os.path.realpath(os.path.join(KUBE_ROOT, cust["kube"]))
    if os.path.dirname(real) != root:
        return False, f"kubeconfig must be a file in {root}"
    raws = _flag(argv, "--raw")
    if any(a == "--raw" or a.startswith("--raw=") for a in argv):
        if (
            argv[1] != "get"
            or len(raws) != 1
            or ".." in raws[0]
            or "%" in raws[0].split("?")[0]
            or not KUBE_RAW.match(raws[0])
        ):
            return False, "--raw is only for a Prometheus query or /metrics through a service proxy"
        return True, "ok"
    skip = {configs[0], contexts[0]}
    for a in argv[2:]:
        if a not in skip and re.search(r"secret", a, re.I) and argv[1] in ("get", "describe"):
            return False, "secrets cannot be read"
        if re.search(r"(go-template|jsonpath|custom-columns)-file", a):
            return False, "template files are not allowed"
    return True, "ok"
