import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


PLUGIN_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = PLUGIN_DIR / "tests"
BASH = os.environ.get("BASH") or shutil.which("bash")
if not BASH and Path(r"D:\Program Files\Git\bin\bash.exe").is_file():
    BASH = r"D:\Program Files\Git\bin\bash.exe"


def bash_path(path):
    value = str(path)
    if os.name == "nt":
        drive, tail = os.path.splitdrive(value)
        if drive:
            return "/" + drive[0].lower() + "/" + tail.replace("\\", "/").lstrip("/")
    return value


@unittest.skipUnless(BASH, "需要 Bash 才能执行插件脚本")
class KafkaOpsTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="kafka-ops-test-")
        self.root = Path(self.temp_dir.name)
        self.fake_bin = self.root / "fake bin"
        self.fake_bin.mkdir()
        for name in (
            "kafka-broker-api-versions.sh",
            "kafka-topics.sh",
            "kafka-configs.sh",
            "kafka-consumer-groups.sh",
            "systemctl",
            "service",
        ):
            target = self.fake_bin / name
            shutil.copyfile(TESTS_DIR / "fake_cli.sh", target)
            target.chmod(0o755)
        self.command_config = self.root / "protected client.properties"
        self.command_config.write_text("security.protocol=SASL_SSL\n", encoding="utf-8")
        self.log_path = self.root / "argv.log"

    def tearDown(self):
        self.temp_dir.cleanup()

    def invoke(self, script, args, fake_exit=0, fake_output="fake-ok", fake_error=""):
        if self.log_path.exists():
            self.log_path.unlink()
        env = os.environ.copy()
        env.update(
            {
                "PATH": bash_path(self.fake_bin) + ":/usr/bin:/bin",
                "FAKE_CLI_LOG": bash_path(self.log_path),
                "FAKE_CLI_EXIT": str(fake_exit),
                "FAKE_CLI_OUTPUT": fake_output,
                "FAKE_CLI_ERROR": fake_error,
            }
        )
        result = subprocess.run(
            [BASH, "scripts/" + script] + list(args),
            cwd=PLUGIN_DIR,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
        argv = None
        if self.log_path.exists():
            raw = self.log_path.read_bytes()
            argv = [part.decode("utf-8") for part in raw.split(b"\0")[:-1]]
        return result, argv

    def common_args(self, *extra, timeout="30000", command_config=True):
        args = [
            "--bootstrap-server",
            "broker1:9092,broker2:9092",
            "--kafka-bin",
            bash_path(self.fake_bin),
            "--timeout",
            timeout,
        ]
        if command_config:
            args.extend(["--command-config", bash_path(self.command_config)])
        args.extend(extra)
        return args

    def common_expected(self, cli, *extra, timeout="30000"):
        return [
            cli,
            "--bootstrap-server",
            "broker1:9092,broker2:9092",
            "--command-config",
            bash_path(self.command_config),
            "--timeout",
            timeout,
            *extra,
        ]

    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_connection_uses_broker_api_versions_and_command_config(self):
        result, argv = self.invoke(
            "connection.sh",
            self.common_args("--action", "versions", timeout="45000"),
        )
        self.assert_success(result)
        self.assertEqual(argv, self.common_expected("kafka-broker-api-versions.sh", timeout="45000"))
        self.assertNotIn("versions", argv)

    def test_kafka_home_resolves_bin_directory(self):
        home = self.root / "Kafka Home"
        (home / "bin").mkdir(parents=True)
        target = home / "bin" / "kafka-broker-api-versions.sh"
        shutil.copyfile(TESTS_DIR / "fake_cli.sh", target)
        target.chmod(0o755)
        args = [
            "--bootstrap-server",
            "broker1:9092",
            "--kafka-home",
            bash_path(home),
            "--timeout",
            "30000",
        ]
        result, argv = self.invoke("connection.sh", args)
        self.assert_success(result)
        self.assertEqual(argv[0], "kafka-broker-api-versions.sh")

    def test_topic_actions(self):
        cases = {
            "list": ("--list",),
            "describe": ("--describe", "--topic", "orders.v1"),
            "create": (
                "--create",
                "--topic",
                "orders.v1",
                "--partitions",
                "3",
                "--replication-factor",
                "2",
            ),
            "delete": ("--delete", "--topic", "orders.v1"),
            "partitions": ("--alter", "--topic", "orders.v1", "--partitions", "6"),
        }
        for action, expected_tail in cases.items():
            with self.subTest(action=action):
                partitions = "6" if action == "partitions" else "3"
                result, argv = self.invoke(
                    "topic.sh",
                    self.common_args(
                        "--action",
                        action,
                        "--topic",
                        "orders.v1",
                        "--partitions",
                        partitions,
                        "--replication-factor",
                        "2",
                    ),
                )
                self.assert_success(result)
                self.assertEqual(argv, self.common_expected("kafka-topics.sh", *expected_tail))

    def test_config_describe_topic_and_broker(self):
        cases = (
            ("topic", ["--topic", "orders.v1"], ("topics", "orders.v1")),
            ("broker", ["--broker-id", "0"], ("brokers", "0")),
        )
        for entity_type, extra, entity in cases:
            with self.subTest(entity_type=entity_type):
                result, argv = self.invoke(
                    "config.sh",
                    self.common_args("--action", "describe", "--entity-type", entity_type, *extra),
                )
                self.assert_success(result)
                self.assertEqual(
                    argv,
                    self.common_expected(
                        "kafka-configs.sh",
                        "--describe",
                        "--entity-type",
                        entity[0],
                        "--entity-name",
                        entity[1],
                    ),
                )

    def test_config_set_preserves_argv_and_redacts_secret(self):
        secret = "p@ss *[?]$HOME"
        result, argv = self.invoke(
            "config.sh",
            self.common_args(
                "--action",
                "set",
                "--entity-type",
                "topic",
                "--topic",
                "orders.v1",
                "--config-key",
                "retention.ms",
                "--config-value",
                secret,
            ),
            fake_output="CLI received " + secret,
        )
        self.assert_success(result)
        self.assertEqual(
            argv,
            self.common_expected(
                "kafka-configs.sh",
                "--alter",
                "--entity-type",
                "topics",
                "--entity-name",
                "orders.v1",
                "--add-config",
                "retention.ms=" + secret,
            ),
        )
        self.assertNotIn(secret, result.stdout + result.stderr)
        self.assertIn("******", result.stdout)

    def test_config_unset(self):
        result, argv = self.invoke(
            "config.sh",
            self.common_args(
                "--action",
                "unset",
                "--entity-type",
                "topic",
                "--topic",
                "orders.v1",
                "--config-key",
                "retention.ms",
            ),
        )
        self.assert_success(result)
        self.assertEqual(
            argv,
            self.common_expected(
                "kafka-configs.sh",
                "--alter",
                "--entity-type",
                "topics",
                "--entity-name",
                "orders.v1",
                "--delete-config",
                "retention.ms",
            ),
        )

    def test_group_actions(self):
        cases = {
            "list": ("--list",),
            "describe": ("--describe", "--group", "orders-workers"),
        }
        for action, expected_tail in cases.items():
            with self.subTest(action=action):
                result, argv = self.invoke(
                    "group.sh",
                    self.common_args("--action", action, "--group", "orders-workers"),
                )
                self.assert_success(result)
                self.assertEqual(argv, self.common_expected("kafka-consumer-groups.sh", *expected_tail))

    def test_systemctl_service_actions(self):
        for action in ("status", "start", "stop", "restart"):
            with self.subTest(action=action):
                result, argv = self.invoke(
                    "service.sh",
                    ["--action", action, "--service-name", "kafka-prod", "--service-manager", "systemctl"],
                )
                self.assert_success(result)
                expected = ["systemctl", action, "kafka-prod"]
                if action == "status":
                    expected.append("--no-pager")
                self.assertEqual(argv, expected)

    def test_sysv_service_action(self):
        result, argv = self.invoke(
            "service.sh",
            ["--action", "restart", "--service-name", "kafka", "--service-manager", "service"],
        )
        self.assert_success(result)
        self.assertEqual(argv, ["service", "kafka", "restart"])

    def test_cli_failure_exit_code_is_preserved(self):
        result, argv = self.invoke("connection.sh", self.common_args(), fake_exit=17)
        self.assertEqual(result.returncode, 17)
        self.assertIsNotNone(argv)

    def test_config_set_failure_is_redacted_and_exit_code_preserved(self):
        secret = "do-not-print-this"
        result, argv = self.invoke(
            "config.sh",
            self.common_args(
                "--action",
                "set",
                "--topic",
                "orders.v1",
                "--config-key",
                "retention.ms",
                "--config-value",
                secret,
            ),
            fake_exit=23,
            fake_error="failed while applying " + secret,
        )
        self.assertEqual(result.returncode, 23)
        self.assertIsNotNone(argv)
        self.assertNotIn(secret, result.stdout + result.stderr)
        self.assertIn("******", result.stderr)

    def test_invalid_inputs_never_invoke_cli(self):
        cases = (
            ("connection.sh", self.common_args("--timeout", "0")),
            ("connection.sh", self.common_args("--timeout", "999999999999999999999999")),
            ("connection.sh", self.common_args("--bootstrap-server", "-bad")),
            ("connection.sh", self.common_args("--action", "unknown")),
            ("connection.sh", self.common_args("--unknown", "value")),
            ("connection.sh", self.common_args("--command-config", bash_path(self.root / "missing"))),
            ("topic.sh", self.common_args("--action", "describe", "--topic", "bad/topic")),
            ("topic.sh", self.common_args("--action", "create", "--topic", "orders", "--partitions", "0")),
            ("topic.sh", self.common_args("--action", "create", "--topic", "orders", "--partitions", "999999999999999999999999")),
            ("topic.sh", self.common_args("--action", "create", "--topic", "orders", "--replication-factor", "0")),
            ("config.sh", self.common_args("--action", "describe", "--entity-type", "broker", "--broker-id", "abc")),
            ("config.sh", self.common_args("--action", "describe", "--entity-type", "broker", "--broker-id", "999999999999999999999999")),
            ("config.sh", self.common_args("--action", "set", "--topic", "orders", "--config-key", "bad,key", "--config-value", "x")),
            ("config.sh", self.common_args("--action", "set", "--topic", "orders", "--config-key", "retention.ms", "--config-value", "")),
            ("config.sh", self.common_args("--action", "set", "--topic", "orders", "--config-key", "retention.ms", "--config-value", "a,b")),
            ("config.sh", self.common_args("--action", "set", "--entity-type", "broker", "--broker-id", "0", "--config-key", "retention.ms", "--config-value", "x")),
            ("group.sh", self.common_args("--action", "describe", "--group", "bad group")),
            ("service.sh", ["--action", "reload"]),
            ("service.sh", ["--action", "status", "--service-name", "-kafka"]),
            ("service.sh", ["--action", "status", "--service-manager", "custom"]),
        )
        for script, args in cases:
            with self.subTest(script=script, args=args):
                result, argv = self.invoke(script, args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(argv)

    def test_manifest_splits_readonly_and_confirmed_changes(self):
        manifest = (PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8")
        blocks = re.split(r"(?m)^    - id: ", manifest)[1:]
        confirmations = {}
        for block in blocks:
            tool_id = block.splitlines()[0].strip()
            if not tool_id.startswith("kafka.ops."):
                continue
            match = re.search(r"(?m)^      confirm:\n        required: (true|false)$", block)
            self.assertIsNotNone(match, tool_id)
            confirmations[tool_id] = match.group(1) == "true"
        self.assertEqual(
            set(confirmations),
            {
                "kafka.ops.connection",
                "kafka.ops.topic",
                "kafka.ops.topic_write",
                "kafka.ops.config",
                "kafka.ops.config_write",
                "kafka.ops.group",
                "kafka.ops.service",
                "kafka.ops.service_write",
            },
        )
        for tool_id in ("kafka.ops.topic_write", "kafka.ops.config_write", "kafka.ops.service_write"):
            self.assertTrue(confirmations[tool_id], tool_id)
        for tool_id in ("kafka.ops.connection", "kafka.ops.topic", "kafka.ops.config", "kafka.ops.group", "kafka.ops.service"):
            self.assertFalse(confirmations[tool_id], tool_id)
        value_param = re.search(r"(?ms)^        - name: config_value\n(.*?)(?=^        - name:|^      confirm:)", manifest)
        self.assertIsNotNone(value_param)
        self.assertIn("          sensitive: true", value_param.group(1))


if __name__ == "__main__":
    unittest.main()
