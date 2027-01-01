import os, unittest
from tests import EXAMPLE

os.environ["ONCALL_CUSTOMERS"] = EXAMPLE
from oncall_agent.policy import check, redact

K = os.path.expanduser("~/.kube/configs/acme/acme-platform-devops.yaml")
KT = ["--kubeconfig", K, "--context", "acme-platform-devops/prod-eks@eu-west-1"]
A = ["--profile", "acme-platform-devops", "--region", "eu-west-1"]


class T(unittest.TestCase):
    def ok(self, argv, c="acme"):
        r = check(argv, c)
        self.assertTrue(r[0], (argv, r))

    def no(self, argv, c="acme"):
        r = check(argv, c)
        self.assertFalse(r[0], argv)

    def test_aws_reads(self):
        self.ok(["aws", "cloudwatch", "get-metric-data", *A])
        self.ok(["aws", "logs", "start-query", *A])
        self.ok(["aws", "sts", "get-caller-identity", *A])
        self.ok(["aws", "ec2", "describe-vpn-connections", *A])

    def test_aws_refused(self):
        for a in (
            ["ec2", "terminate-instances"],
            ["secretsmanager", "get-secret-value"],
            ["ssm", "get-parameter"],
            ["ec2", "get-password-data"],
            ["eks", "get-token"],
            ["sts", "get-session-token"],
            ["s3", "rm"],
            ["cloudwatch", "set-alarm-state"],
            ["eks", "update-kubeconfig"],
            ["logs", "delete-log-group"],
        ):
            self.no(["aws", *a, *A])
        self.no(["aws", "--profile", "acme-x", "ec2", "describe-instances"])
        self.no(["aws", "ec2", "describe-instances", "--filters", "file:///etc/passwd", *A])
        for f in ("--endpoint-url=https://evil", "--endpoint", "--cli-input-json", "--debug"):
            self.no(["aws", "ec2", "describe-instances", f, *A])
        self.no(["aws", "ec2", "describe-instances", "--profil", "globex-root-devops", *A])

    def test_customer_isolation(self):
        self.no(["aws", "ec2", "describe-instances", "--profile", "globex-root-devops"])
        self.no(["aws", "ec2", "describe-instances"])
        self.no(["aws", "ec2", "describe-instances", *A, "--profile", "acme-x"])
        self.no(["kubectl", "get", "pods", *KT], "globex")
        self.no(["kubectl", "get", "pods", *KT], "initech")
        self.no(
            [
                "kubectl",
                "get",
                "pods",
                "--kubeconfig",
                os.path.dirname(K) + "/../globex/globex-prod.yaml",
                "--context",
                "x",
            ]
        )

    def test_kubectl(self):
        self.ok(["kubectl", "get", "pods", "-A", "-o", "wide", *KT])
        self.ok(["kubectl", "logs", "-n", "a", "b", "--previous", "--since=1h", *KT])
        self.ok(
            [
                "kubectl",
                "get",
                "--raw",
                "/api/v1/namespaces/cattle-monitoring-system/services/http:rancher-monitoring-prometheus:9090/proxy/api/v1/query?query=up",
                *KT,
            ]
        )
        for a in (
            ["delete", "pod", "x"],
            ["exec", "x"],
            ["rollout", "undo"],
            ["get", "secrets"],
            ["get", "pods,Secret"],
            ["get", "secret/x"],
            ["apply", "-f", "x"],
            ["get", "-f", "x"],
            ["get", "pods", "-w"],
            ["logs", "-f", "x"],
            ["port-forward", "x"],
            ["get", "pods", "--as=root"],
            ["get", "--raw", "/api/v1/secrets"],
            ["get", "--raw=/api/v1/namespaces/a/secrets"],
            ["get", "pods", "--server=https://evil"],
            ["get", "--raw", "/api/v1/namespaces/a/services/b/proxy/api/v1/../../../../secrets"],
            ["get", "--raw", "/api/v1/namespaces/a/services/b/proxy/admin/tsdb/delete"],
        ):
            self.no(["kubectl", *a, *KT])
        self.no(["kubectl", "get", "pods"])

    def test_other_binaries(self):
        for b in ("bash", "sh", "curl", "/usr/bin/env", "security", "python3"):
            self.no([b, "-c", "x"])
        self.no([])
        self.no(["kubectl", "get", "pods", *KT], "nope")

    def test_redact(self):
        for s in (
            '"DB_PASSWORD": "hunter2hunter2"',
            "password=hunter2hunter2",
            "Authorization: Bearer hunter2hunter2xx",
            "postgres://u:hunter2hunter2@db/x",
            '{"name": "API_TOKEN", "value": "hunter2hunter2"}',
            "- name: DB_PASS_PASSWORD\n  value: hunter2hunter2",
        ):
            self.assertNotIn("hunter2", redact(s), s)
        self.assertEqual(redact("pod x restarted 3 times"), "pod x restarted 3 times")


if __name__ == "__main__":
    unittest.main()
