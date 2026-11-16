import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path


PLUGIN_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = PLUGIN_DIR / "scripts"


def find_bash():
    override = os.environ.get("BASH")
    if override:
        return override
    discovered = shutil.which("bash")
    if discovered:
        return discovered
    git = shutil.which("git")
    if git:
        candidate = Path(git).resolve().parents[1] / "bin" / "bash.exe"
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("测试需要 Bash；请设置 BASH 或将 bash 加入 PATH")


BASH = find_bash()


def bash_path(value):
    path = str(Path(value).resolve()).replace("\\", "/")
    match = re.match(r"^([A-Za-z]):/(.*)$", path)
    if match:
        return "/{}/{}".format(match.group(1).lower(), match.group(2))
    return path


HBASE_FAKE = r'''#!/usr/bin/env bash
{
  printf 'hbase'
  printf ' <%s>' "$@"
  printf '\n'
} >> "$FAKE_LOG"
if [[ "${1:-}" == "version" ]]; then
  echo 'HBase 1.2.6.1'
  exit "${FAKE_HBASE_VERSION_FAIL:-0}"
fi
if [[ "${1:-}" == "shell" ]]; then
  while IFS= read -r line; do
    printf 'stdin:%s\n' "$line" >> "$FAKE_LOG"
  done
  printf 'hbase-env:HBASE_HOME=%s:HADOOP_HOME=%s:ZOOKEEPER_HOME=%s\n' \
    "${HBASE_HOME:-}" "${HADOOP_HOME:-}" "${ZOOKEEPER_HOME:-}" >> "$FAKE_LOG"
  if [[ "${FAKE_HBASE_SHELL_FAIL:-0}" -ne 0 ]]; then
    echo 'fake hbase shell failure' >&2
    exit "$FAKE_HBASE_SHELL_FAIL"
  fi
  echo 'fake hbase shell success'
  exit 0
fi
echo 'unexpected fake hbase arguments' >&2
exit 64
'''

HADOOP_FAKE = r'''#!/usr/bin/env bash
printf 'hadoop <%s>\n' "$*" >> "$FAKE_LOG"
if [[ "${FAKE_HADOOP_FAIL:-0}" -ne 0 ]]; then
  echo 'fake hadoop failure' >&2
  exit "$FAKE_HADOOP_FAIL"
fi
echo 'Hadoop 3.3.6'
'''

ZOOKEEPER_FAKE = r'''#!/usr/bin/env bash
printf 'zkServer.sh <%s>\n' "$*" >> "$FAKE_LOG"
if [[ "${FAKE_ZOOKEEPER_FAIL:-0}" -ne 0 ]]; then
  echo 'fake zookeeper failure' >&2
  exit "$FAKE_ZOOKEEPER_FAIL"
fi
echo 'ZooKeeper 3.9.3'
'''

JPS_FAKE = r'''#!/usr/bin/env bash
printf 'jps <%s>\n' "$*" >> "$FAKE_LOG"
if [[ "${FAKE_JPS_FAIL:-0}" -ne 0 ]]; then
  echo 'fake jps failure' >&2
  exit "$FAKE_JPS_FAIL"
fi
if [[ "${FAKE_JPS_EMPTY:-0}" != "1" ]]; then
  echo '101 org.apache.hadoop.hbase.master.HMaster'
  echo '202 org.apache.hadoop.hbase.regionserver.RegionServer'
  echo '303 org.apache.zookeeper.server.quorum.QuorumPeerMain'
fi
'''

SYSTEMCTL_FAKE = r'''#!/usr/bin/env bash
{
  printf 'systemctl'
  printf ' <%s>' "$@"
  printf '\n'
  printf 'service-env:HBASE_HOME=%s:HBASE_BIN=%s:HADOOP_HOME=%s:ZOOKEEPER_HOME=%s\n' \
    "${HBASE_HOME:-}" "${HBASE_BIN:-}" "${HADOOP_HOME:-}" "${ZOOKEEPER_HOME:-}"
} >> "$FAKE_LOG"
if [[ "${FAKE_SYSTEMCTL_FAIL:-0}" -ne 0 ]]; then
  echo 'fake systemctl failure' >&2
  exit "$FAKE_SYSTEMCTL_FAIL"
fi
echo "fake systemctl $*"
'''


class HBaseOpsTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="hbase-ops-test-")
        self.root = Path(self.temp_dir.name)
        self.fake_bin = self.root / "fake-bin"
        self.fake_bin.mkdir()
        self.log = self.root / "commands.log"
        self.log.write_text("", encoding="utf-8")

        self.hbase_home = self.root / "hbase-home"
        self.hadoop_home = self.root / "hadoop-home"
        self.zookeeper_home = self.root / "zookeeper-home"
        self.java_home = self.root / "java-home"
        self.hbase_bin = self.hbase_home / "bin" / "hbase"
        self.hadoop_bin = self.hadoop_home / "bin" / "hadoop"
        self.zookeeper_bin = self.zookeeper_home / "bin" / "zkServer.sh"
        self.jps_bin = self.java_home / "bin" / "jps"

        self.make_fake(self.hbase_bin, HBASE_FAKE)
        self.make_fake(self.hadoop_bin, HADOOP_FAKE)
        self.make_fake(self.zookeeper_bin, ZOOKEEPER_FAKE)
        self.make_fake(self.jps_bin, JPS_FAKE)
        self.make_fake(self.fake_bin / "systemctl", SYSTEMCTL_FAKE)

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_fake(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def run_script(self, name, *args, extra_env=None):
        env = os.environ.copy()
        for variable in (
            "HBASE_HOME",
            "HBASE_BIN",
            "HADOOP_HOME",
            "ZOOKEEPER_HOME",
            "JAVA_HOME",
            "HBASE_CONF_DIR",
        ):
            env.pop(variable, None)
        env["FAKE_LOG"] = bash_path(self.log)
        env["PATH"] = bash_path(self.fake_bin) + os.pathsep + env.get("PATH", "")
        if extra_env:
            env.update(extra_env)
        command = [BASH, bash_path(SCRIPTS_DIR / name)]
        command.extend(bash_path(arg) if isinstance(arg, Path) else str(arg) for arg in args)
        return subprocess.run(
            command,
            cwd=str(PLUGIN_DIR),
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=15,
        )

    def health_args(self):
        return (
            "--hbase-home",
            self.hbase_home,
            "--hadoop-home",
            self.hadoop_home,
            "--zookeeper-home",
            self.zookeeper_home,
            "--java-home",
            self.java_home,
        )

    def table_args(self, action, table="", limit="10"):
        return (
            "--action",
            action,
            "--table",
            table,
            "--limit",
            limit,
            "--hbase-home",
            self.hbase_home,
            "--hadoop-home",
            self.hadoop_home,
            "--zookeeper-home",
            self.zookeeper_home,
        )

    def read_log(self):
        return self.log.read_text(encoding="utf-8")

    def clear_log(self):
        self.log.write_text("", encoding="utf-8")

    def assert_failure_without_hbase(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("hbase <", self.read_log())

    def test_health_reports_target_versions_processes_and_status(self):
        result = self.run_script("health.sh", *self.health_args())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("HBase 1.2.6.1", result.stdout)
        self.assertIn("Hadoop 3.3.6", result.stdout)
        self.assertIn("ZooKeeper 3.9.3", result.stdout)
        self.assertIn("HMaster 进程数: 1", result.stdout)
        self.assertIn("RegionServer 进程数: 1", result.stdout)
        log = self.read_log()
        self.assertIn("hbase <version>", log)
        self.assertIn("hadoop <version>", log)
        self.assertIn("zkServer.sh <version>", log)
        self.assertIn("jps <-l>", log)
        self.assertIn("hbase <shell> <-n>", log)
        self.assertIn("stdin:status", log)
        self.assertIn("stdin:exit", log)

    def test_health_uses_environment_homes_and_explicit_hbase_bin(self):
        env = {
            "HBASE_HOME": bash_path(self.root / "missing-home"),
            "HBASE_BIN": bash_path(self.hbase_bin),
            "HADOOP_HOME": bash_path(self.hadoop_home),
            "ZOOKEEPER_HOME": bash_path(self.zookeeper_home),
            "JAVA_HOME": bash_path(self.java_home),
        }
        result = self.run_script("health.sh", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("hbase <version>", self.read_log())

    def test_health_propagates_hbase_status_failure(self):
        result = self.run_script(
            "health.sh", *self.health_args(), extra_env={"FAKE_HBASE_SHELL_FAIL": "23"}
        )
        self.assertEqual(result.returncode, 23, result.stdout + result.stderr)
        self.assertIn("hbase status 执行失败", result.stderr)

    def test_health_fails_when_hbase_processes_are_absent(self):
        result = self.run_script(
            "health.sh", *self.health_args(), extra_env={"FAKE_JPS_EMPTY": "1"}
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("未发现 HMaster", result.stderr)
        self.assertIn("未发现 RegionServer", result.stderr)

    def test_health_propagates_component_version_failure(self):
        result = self.run_script(
            "health.sh", *self.health_args(), extra_env={"FAKE_HADOOP_FAIL": "17"}
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Hadoop 版本 获取失败", result.stderr)
        self.assertIn("hbase <shell> <-n>", self.read_log())

    def test_table_builds_only_fixed_list_describe_and_scan_commands(self):
        cases = (
            (("list", "", "10"), "stdin:list"),
            (("describe", "default:events", "10"), "stdin:describe 'default:events'"),
            (("scan", "default:events", "7"), "stdin:scan 'default:events', {LIMIT => 7}"),
        )
        for arguments, expected in cases:
            with self.subTest(action=arguments[0]):
                self.clear_log()
                result = self.run_script("table.sh", *self.table_args(*arguments))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(expected, self.read_log())
                self.assertIn("hbase <shell> <-n>", self.read_log())

    def test_table_scan_enforces_lower_and_upper_limits(self):
        for limit in ("0", "101", "abc", "-1", "1.5"):
            with self.subTest(limit=limit):
                self.clear_log()
                result = self.run_script(
                    "table.sh", *self.table_args("scan", "events", limit)
                )
                self.assert_failure_without_hbase(result)
                self.assertIn("1 到 100", result.stderr)

        self.clear_log()
        result = self.run_script("table.sh", *self.table_args("scan", "events", "100"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("{LIMIT => 100}", self.read_log())

    def test_table_rejects_free_actions_and_shell_injection(self):
        for action, table in (
            ("shell", ""),
            ("scan", "events'; put 'other', 'row', 'f:c', 'value"),
            ("describe", "events\nlist"),
            ("list", "unexpected"),
        ):
            with self.subTest(action=action, table=table):
                self.clear_log()
                result = self.run_script("table.sh", *self.table_args(action, table))
                self.assert_failure_without_hbase(result)

    def test_table_preserves_hbase_shell_exit_code(self):
        result = self.run_script(
            "table.sh",
            *self.table_args("scan", "events", "5"),
            extra_env={"FAKE_HBASE_SHELL_FAIL": "19"},
        )
        self.assertEqual(result.returncode, 19, result.stdout + result.stderr)
        self.assertIn("hbase scan 执行失败", result.stderr)

    def test_config_masks_password_secret_token_and_keytab_values(self):
        config = self.hbase_home / "conf" / "hbase-site.xml"
        config.parent.mkdir(parents=True)
        config.write_text(
            """<configuration>
  <property><name>hbase.zookeeper.property.clientPort</name><value>2181</value></property>
  <property>
    <name>hbase.master.password</name>
    <value>private-password</value>
  </property>
  <property><name>custom.Secret.value</name><value>private-secret</value></property>
  <property><name>custom.auth.TOKEN</name><value>private-token</value></property>
  <property><name>hbase.master.keytab.file</name><value>/private/hbase.keytab</value></property>
  <property>
    <name>hbase.regionserver.
      keytab.file</name>
    <value>/private/multiline.keytab</value>
  </property>
</configuration>
""",
            encoding="utf-8",
        )
        result = self.run_script("config.sh", "--hbase-home", self.hbase_home)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("<value>2181</value>", result.stdout)
        for private_value in (
            "private-password",
            "private-secret",
            "private-token",
            "/private/hbase.keytab",
            "/private/multiline.keytab",
        ):
            self.assertNotIn(private_value, result.stdout)
        self.assertEqual(result.stdout.count("<value>******</value>"), 5)

    def test_config_honors_explicit_file_and_hbase_conf_dir(self):
        explicit = self.root / "explicit-site.xml"
        explicit.write_text(
            "<configuration><property><name>service.password</name>"
            "<value>do-not-print</value></property></configuration>",
            encoding="utf-8",
        )
        result = self.run_script("config.sh", "--config-file", explicit)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("do-not-print", result.stdout)
        self.assertIn("<value>******</value>", result.stdout)

        conf_dir = self.root / "conf-from-env"
        conf_dir.mkdir()
        (conf_dir / "hbase-site.xml").write_text(
            "<configuration><property><name>normal</name><value>visible</value>"
            "</property></configuration>",
            encoding="utf-8",
        )
        result = self.run_script(
            "config.sh", extra_env={"HBASE_CONF_DIR": bash_path(conf_dir)}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("visible", result.stdout)

    def test_config_missing_file_and_arguments_fail(self):
        missing = self.run_script("config.sh", "--config-file", self.root / "missing.xml")
        self.assertNotEqual(missing.returncode, 0)
        unknown = self.run_script("config.sh", "--unexpected", "value")
        self.assertNotEqual(unknown.returncode, 0)
        missing_value = self.run_script("health.sh", "--hbase-home")
        self.assertNotEqual(missing_value.returncode, 0)

    def test_service_builds_parameterized_systemctl_commands(self):
        cases = (
            ("status", "master", "custom-master.service"),
            ("start", "regionserver", "custom-regionserver.service"),
            ("stop", "master", "custom-master.service"),
            ("restart", "regionserver", "custom-regionserver.service"),
        )
        for action, role, service in cases:
            with self.subTest(action=action, role=role):
                self.clear_log()
                result = self.run_script(
                    "service.sh",
                    "--action",
                    action,
                    "--role",
                    role,
                    "--master-service",
                    "custom-master.service",
                    "--regionserver-service",
                    "custom-regionserver.service",
                    "--hbase-home",
                    self.hbase_home,
                    "--hbase-bin",
                    self.hbase_bin,
                    "--hadoop-home",
                    self.hadoop_home,
                    "--zookeeper-home",
                    self.zookeeper_home,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                if action == "status":
                    expected = "systemctl <status> <{}> <--no-pager> <-l>".format(service)
                else:
                    expected = "systemctl <{}> <{}>".format(action, service)
                self.assertIn(expected, self.read_log())
                self.assertIn("HBASE_HOME={}".format(bash_path(self.hbase_home)), self.read_log())
                if action != "status":
                    self.assertIn("风险:", result.stdout)

    def test_service_preserves_systemctl_failure_exit_code(self):
        result = self.run_script(
            "service.sh",
            "--action",
            "restart",
            extra_env={"FAKE_SYSTEMCTL_FAIL": "27"},
        )
        self.assertEqual(result.returncode, 27, result.stdout + result.stderr)
        self.assertIn("systemctl restart hbase-master 执行失败", result.stderr)

    def test_service_rejects_invalid_action_role_and_service_names(self):
        invalid_cases = (
            ("status", "master", "bad;restart"),
            ("restart", "master", "../hbase-master"),
            ("start", "master", "bad name"),
            ("stop", "master", "bad$(id)"),
            ("restart", "regionserver", "-leading-dash"),
        )
        for action, role, service in invalid_cases:
            with self.subTest(service=service):
                self.clear_log()
                result = self.run_script(
                    "service.sh",
                    "--action",
                    action,
                    "--role",
                    role,
                    "--master-service",
                    service,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("systemctl <", self.read_log())

        for action, role in (("delete", "master"), ("status", "backup")):
            with self.subTest(action=action, role=role):
                self.clear_log()
                result = self.run_script("service.sh", "--action", action, "--role", role)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("systemctl <", self.read_log())


if __name__ == "__main__":
    unittest.main()
