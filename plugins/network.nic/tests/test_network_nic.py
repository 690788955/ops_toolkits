#!/usr/bin/env python3
"""network.nic 的完全离线契约测试。所有外部网络命令均为临时 fake。"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


PLUGIN_DIR = Path(__file__).resolve().parents[1]
INSPECT = PLUGIN_DIR / "scripts" / "nic-inspect.sh"
CONNECTIVITY = PLUGIN_DIR / "scripts" / "nic-connectivity.sh"


def bash_executable():
    candidates = [
        os.environ.get("BASH_EXE"),
        shutil.which("bash"),
        r"D:\Program Files\Git\bin\bash.exe",
        "/bin/bash",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


BASH = bash_executable()


def bash_path(path):
    """把 Windows 路径转为 Git Bash 可识别的 /c/... 形式。"""
    value = str(Path(path).resolve()).replace("\\", "/")
    if len(value) >= 2 and value[1] == ":":
        value = "/" + value[0].lower() + value[2:]
    return value


FAKE_IP = r'''#!/bin/sh
printf 'ip %s\n' "$*" >> "$FAKE_LOG"
case "$*" in
  "-o link show")
    printf '%s\n' \
      '1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN mode DEFAULT group default qlen 1000 link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00' \
      '2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc fq_codel state UP mode DEFAULT group default qlen 1000 link/ether 02:11:22:33:44:55 brd ff:ff:ff:ff:ff:ff'
    ;;
  "-o -4 addr show")
    printf '%s\n' \
      '1: lo    inet 127.0.0.1/8 scope host lo' \
      '2: eth0    inet 192.0.2.10/24 brd 192.0.2.255 scope global eth0'
    ;;
  "-o -6 addr show")
    printf '%s\n' '2: eth0    inet6 2001:db8::10/64 scope global'
    ;;
  "-4 route show")
    if [ "${FAKE_NO_DEFAULT:-0}" = "1" ]; then
      printf '%s\n' '192.0.2.0/24 dev eth0 proto kernel scope link src 192.0.2.10'
    else
      printf '%s\n' \
        'default via 192.0.2.1 dev eth0 proto static' \
        '192.0.2.0/24 dev eth0 proto kernel scope link src 192.0.2.10'
    fi
    ;;
  "-6 route show")
    if [ "${FAKE_NO_DEFAULT:-0}" = "1" ]; then
      printf '%s\n' '2001:db8::/64 dev eth0 proto kernel metric 256'
    else
      printf '%s\n' '2001:db8::/64 dev eth0 proto kernel metric 256'
    fi
    ;;
  "-statistics link show")
    if [ "${FAKE_STATS_FAIL:-0}" = "1" ]; then
      printf '%s\n' 'fake statistics unsupported' >&2
      exit 2
    fi
    printf '%s\n' \
      '1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN mode DEFAULT group default qlen 1000' \
      '    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00' \
      '    RX:  bytes packets errors dropped missed mcast' \
      '         0      0      0      0      0      0' \
      '    TX:  bytes packets errors dropped carrier collsns' \
      '         0      0      0      0      0      0' \
      '2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc fq_codel state UP mode DEFAULT group default qlen 1000' \
      '    link/ether 02:11:22:33:44:55 brd ff:ff:ff:ff:ff:ff' \
      '    RX:  bytes packets errors dropped missed mcast' \
      '      1000     10      1      4      0      0' \
      '    TX:  bytes packets errors dropped carrier collsns' \
      '      2000     20      2      5      0      0'
    ;;
  *)
    printf 'unexpected fake ip args: %s\n' "$*" >&2
    exit 64
    ;;
esac
'''

FAKE_NC = r'''#!/bin/sh
printf 'nc %s\n' "$*" >> "$FAKE_LOG"
if [ -n "${FAKE_NC_OUTPUT:-}" ]; then
  printf '%s\n' "$FAKE_NC_OUTPUT"
fi
exit "${FAKE_NC_RC:-0}"
'''

FAKE_TIMEOUT = r'''#!/bin/sh
printf 'timeout' >> "$FAKE_LOG"
for arg in "$@"; do
  printf ' %s' "$arg" >> "$FAKE_LOG"
done
printf '\n' >> "$FAKE_LOG"
# 故意不执行传入的 /dev/tcp 命令，保证测试不会触碰真实网络。
exit "${FAKE_TIMEOUT_RC:-0}"
'''


@unittest.skipUnless(BASH, "需要 Bash；可用 BASH_EXE 指定")
class NetworkNicTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="network-nic-tests-")
        self.root = Path(self.temp_dir.name)
        self.fake_bin = self.root / "bin"
        self.fake_bin.mkdir()
        self.log = self.root / "commands.log"
        self.resolv = self.root / "resolv.conf"
        self.resolv.write_text(
            "# offline fixture\nnameserver 192.0.2.53\nnameserver 2001:db8::53\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def install_fake(self, name, content):
        path = self.fake_bin / name
        path.write_text(content, encoding="utf-8", newline="\n")
        path.chmod(0o755)

    def run_tool(self, script, *args, ip=True, nc=False, timeout=False, extra_env=None):
        if ip:
            self.install_fake("ip", FAKE_IP)
        if nc:
            self.install_fake("nc", FAKE_NC)
        if timeout:
            self.install_fake("timeout", FAKE_TIMEOUT)
        env = os.environ.copy()
        # 不追加系统 PATH：真实 ip/nc/timeout 不可见，确保测试离线。
        env["PATH"] = bash_path(self.fake_bin)
        env["FAKE_LOG"] = bash_path(self.log)
        env["NETWORK_NIC_RESOLV_CONF"] = bash_path(self.resolv)
        # 显式指定 fake 路径或空值，避免 Git Bash 发现宿主 nc/timeout。
        env["NETWORK_NIC_NC_PATH"] = bash_path(self.fake_bin / "nc") if nc else ""
        env["NETWORK_NIC_TIMEOUT_PATH"] = bash_path(self.fake_bin / "timeout") if timeout else ""
        if extra_env:
            env.update(extra_env)
        completed = subprocess.run(
            [BASH, bash_path(script), *args],
            cwd=str(PLUGIN_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        self.assertTrue(lines, msg=f"stdout 为空；stderr={completed.stderr}")
        try:
            summary = json.loads(lines[-1])
        except json.JSONDecodeError as error:
            self.fail(f"最后一行不是 JSON: {lines[-1]!r}; error={error}")
        return completed, summary

    def command_log(self):
        if not self.log.exists():
            return ""
        return self.log.read_text(encoding="utf-8")

    def test_inspect_normal_report_and_readonly_commands(self):
        result, summary = self.run_tool(
            INSPECT, "--interface", "", "--route-family", "all"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(summary["tool"], "network.nic.inspect")
        self.assertEqual(summary["status"], "ok")
        self.assertTrue(summary["inspection_ok"])
        self.assertTrue(summary["ip_available"])
        self.assertEqual(summary["interfaces_total"], 2)
        self.assertEqual(summary["interfaces_up"], 2)
        self.assertTrue(summary["default_route_v4"])
        self.assertFalse(summary["default_route_v6"])
        self.assertEqual(summary["dns_servers"], 2)
        self.assertTrue(summary["link_stats_available"])
        self.assertEqual(summary["link_errors"], 3)
        for expected in (
            "网卡配置检查报告（只读）",
            "02:11:22:33:44:55",
            "MTU: 1500",
            "192.0.2.10/24",
            "2001:db8::10/64",
            "default via 192.0.2.1",
            "nameserver 192.0.2.53",
            "RX:  bytes packets errors",
        ):
            self.assertIn(expected, result.stdout)
        commands = self.command_log().splitlines()
        self.assertEqual(
            commands,
            [
                "ip -o link show",
                "ip -o -4 addr show",
                "ip -o -6 addr show",
                "ip -4 route show",
                "ip -6 route show",
                "ip -statistics link show",
            ],
        )

    def test_interface_filter_limits_interfaces_and_statistics(self):
        result, summary = self.run_tool(
            INSPECT, "--interface", "eth0", "--route-family", "ipv4"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(summary["interfaces_total"], 1)
        self.assertEqual(summary["interfaces_up"], 1)
        self.assertEqual(summary["interface"], "eth0")
        self.assertEqual(summary["link_errors"], 3)
        self.assertNotIn("IPv6 路由:", result.stdout)
        self.assertNotIn("接口: lo\n", result.stdout)

    def test_missing_ip_degrades_to_clear_error_and_json(self):
        result, summary = self.run_tool(INSPECT, ip=False)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(summary["status"], "error")
        self.assertFalse(summary["ip_available"])
        self.assertFalse(summary["inspection_ok"])
        self.assertEqual(summary["interfaces_total"], 0)
        self.assertIn("缺少必需命令 ip", result.stdout)

    def test_no_default_route_is_reported_without_failure(self):
        result, summary = self.run_tool(
            INSPECT, extra_env={"FAKE_NO_DEFAULT": "1"}
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(summary["default_route"])
        self.assertFalse(summary["default_route_v4"])
        self.assertFalse(summary["default_route_v6"])
        self.assertIn("未发现 IPv4 默认路由", result.stdout)
        self.assertIn("未发现 IPv6 默认路由", result.stdout)

    def test_statistics_failure_is_explicitly_degraded(self):
        result, summary = self.run_tool(
            INSPECT, extra_env={"FAKE_STATS_FAIL": "1"}
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(summary["status"], "degraded")
        self.assertFalse(summary["link_stats_available"])
        self.assertEqual(summary["link_errors"], 0)
        self.assertIn("链路统计采集失败", result.stdout)

    def test_connectivity_success_with_fake_nc(self):
        result, summary = self.run_tool(
            CONNECTIVITY,
            "--host", "example.com",
            "--port", "443",
            "--connect-timeout", "2",
            "--family", "ipv4",
            nc=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(summary["connectivity_checked"])
        self.assertTrue(summary["connected"])
        self.assertEqual(summary["check_status"], "connected")
        self.assertEqual(summary["connectivity_method"], "nc")
        self.assertEqual(summary["host"], "example.com")
        self.assertEqual(summary["port"], 443)
        nc_line = next(line for line in self.command_log().splitlines() if line.startswith("nc "))
        self.assertIn("-z -w 2 -4 example.com 443", nc_line)
        self.assertIn("TCP 连接成功", result.stdout)

    def test_connectivity_ipv6_literal_uses_safe_argument(self):
        result, summary = self.run_tool(
            CONNECTIVITY,
            "--host", "2001:db8::1",
            "--port", "443",
            "--family", "ipv6",
            nc=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(summary["connected"])
        self.assertIn("nc -z -w 3 -6 2001:db8::1 443", self.command_log())

    def test_connectivity_failure_returns_three_and_keeps_json(self):
        result, summary = self.run_tool(
            CONNECTIVITY,
            "--host", "example.com",
            "--port", "8443",
            nc=True,
            extra_env={"FAKE_NC_RC": "1", "FAKE_NC_OUTPUT": "fake connection refused"},
        )
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(summary["status"], "failed")
        self.assertTrue(summary["connectivity_checked"])
        self.assertFalse(summary["connected"])
        self.assertEqual(summary["check_status"], "failed")
        self.assertIn("fake connection refused", result.stdout)
        self.assertIn("TCP 连接失败或超时", result.stdout)

    def test_missing_nc_uses_fake_timeout_devtcp_fallback(self):
        result, summary = self.run_tool(
            CONNECTIVITY,
            "--host", "example.com",
            "--port", "443",
            timeout=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(summary["connected"])
        self.assertEqual(summary["connectivity_method"], "bash-devtcp")
        self.assertIn("未找到 nc，降级", result.stdout)
        log = self.command_log()
        self.assertIn("timeout 3 ", log)
        self.assertIn("network-nic example.com 443", log)

    def test_missing_all_tcp_clients_never_attempts_network(self):
        result, summary = self.run_tool(
            CONNECTIVITY, "--host", "example.com", "--port", "443"
        )
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertEqual(summary["status"], "unavailable")
        self.assertEqual(summary["check_status"], "unavailable")
        self.assertFalse(summary["connectivity_checked"])
        self.assertFalse(summary["connected"])
        self.assertNotIn("nc ", self.command_log())
        self.assertNotIn("timeout ", self.command_log())
        self.assertIn("不执行无超时", result.stdout)

    def test_empty_host_skips_tcp_and_needs_no_client(self):
        result, summary = self.run_tool(CONNECTIVITY, "--host", "")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(summary["check_status"], "skipped")
        self.assertFalse(summary["connectivity_checked"])
        self.assertFalse(summary["connected"])
        self.assertIn("跳过 TCP 检查", result.stdout)

    def test_invalid_host_is_rejected_before_any_command(self):
        bad_hosts = (
            "example.com;touch BAD",
            "-oProxyCommand=bad",
            "999.1.1.1",
            "bad_host",
            "2001:::1",
            "a..b",
        )
        for host in bad_hosts:
            with self.subTest(host=host):
                self.log.unlink(missing_ok=True)
                result, summary = self.run_tool(
                    CONNECTIVITY, "--host", host, nc=True
                )
                self.assertEqual(result.returncode, 1)
                self.assertEqual(summary["status"], "invalid_arguments")
                self.assertFalse(summary["connectivity_checked"])
                self.assertIn("host 不合法", result.stderr)
                self.assertEqual(self.command_log(), "")

    def test_invalid_port_timeout_interface_and_unknown_option(self):
        cases = (
            (("--port", "0"), "port 必须"),
            (("--port", "65536"), "port 必须"),
            (("--port", "12;id"), "port 必须"),
            (("--connect-timeout", "31"), "connect-timeout 必须"),
            (("--connect-timeout", "abc"), "connect-timeout 必须"),
            (("--interface", "eth0;id"), "接口名不合法"),
            (("--family", "ipx"), "family 必须"),
            (("--unknown", "x"), "未知参数"),
        )
        for args, message in cases:
            with self.subTest(args=args):
                self.log.unlink(missing_ok=True)
                result, summary = self.run_tool(CONNECTIVITY, *args)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(summary["status"], "invalid_arguments")
                self.assertIn(message, result.stderr)
                self.assertEqual(self.command_log(), "")

    def test_unknown_interface_returns_two(self):
        result, summary = self.run_tool(INSPECT, "--interface", "missing0")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(summary["status"], "error")
        self.assertEqual(summary["interfaces_total"], 0)
        self.assertIn("未找到指定接口: missing0", result.stdout)


if __name__ == "__main__":
    unittest.main()
