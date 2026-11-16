#!/usr/bin/env bash
set -uo pipefail

SCRIPT_DIR="$(cd "${BASH_SOURCE[0]%/*}" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

TOOL_ID="network.nic.connectivity"
INTERFACE=""
ROUTE_FAMILY="all"
HOST=""
PORT="443"
CONNECT_TIMEOUT="3"
FAMILY="auto"
network_nic_init_summary

usage() {
  cat <<'EOF'
用法: nic-connectivity.sh [--host 主机] [--port 1-65535] [--connect-timeout 1-30]
                          [--family auto|ipv4|ipv6] [--interface 接口名]
                          [--route-family all|ipv4|ipv6]
先输出只读网卡报告；host 非空时执行一次 TCP 连接检查，不发送应用数据。
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --interface)
      [[ $# -ge 2 ]] || network_nic_argument_error "$TOOL_ID" "--interface 缺少值"
      INTERFACE="$2"
      shift 2
      ;;
    --route-family)
      [[ $# -ge 2 ]] || network_nic_argument_error "$TOOL_ID" "--route-family 缺少值"
      ROUTE_FAMILY="$2"
      shift 2
      ;;
    --host)
      [[ $# -ge 2 ]] || network_nic_argument_error "$TOOL_ID" "--host 缺少值"
      HOST="$2"
      shift 2
      ;;
    --port)
      [[ $# -ge 2 ]] || network_nic_argument_error "$TOOL_ID" "--port 缺少值"
      PORT="$2"
      shift 2
      ;;
    --connect-timeout)
      [[ $# -ge 2 ]] || network_nic_argument_error "$TOOL_ID" "--connect-timeout 缺少值"
      CONNECT_TIMEOUT="$2"
      shift 2
      ;;
    --family)
      [[ $# -ge 2 ]] || network_nic_argument_error "$TOOL_ID" "--family 缺少值"
      FAMILY="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      network_nic_argument_error "$TOOL_ID" "未知参数: $1"
      ;;
  esac
done

if [[ -n "$INTERFACE" ]] && ! network_nic_validate_interface "$INTERFACE"; then
  network_nic_argument_error "$TOOL_ID" "接口名不合法；仅允许 1-15 位字母、数字、下划线、点、冒号或连字符"
fi
case "$ROUTE_FAMILY" in
  all|ipv4|ipv6) ;;
  *) network_nic_argument_error "$TOOL_ID" "route-family 必须是 all、ipv4 或 ipv6" ;;
esac
case "$FAMILY" in
  auto|ipv4|ipv6) ;;
  *) network_nic_argument_error "$TOOL_ID" "family 必须是 auto、ipv4 或 ipv6" ;;
esac
[[ "$PORT" =~ ^[0-9]+$ && ${#PORT} -le 5 ]] || network_nic_argument_error "$TOOL_ID" "port 必须是 1-65535 的整数"
(( 10#$PORT >= 1 && 10#$PORT <= 65535 )) || network_nic_argument_error "$TOOL_ID" "port 必须是 1-65535 的整数"
[[ "$CONNECT_TIMEOUT" =~ ^[0-9]+$ && ${#CONNECT_TIMEOUT} -le 2 ]] || network_nic_argument_error "$TOOL_ID" "connect-timeout 必须是 1-30 的整数秒"
(( 10#$CONNECT_TIMEOUT >= 1 && 10#$CONNECT_TIMEOUT <= 30 )) || network_nic_argument_error "$TOOL_ID" "connect-timeout 必须是 1-30 的整数秒"
NIC_PORT=$((10#$PORT))
NIC_HOST="$HOST"
if [[ -n "$HOST" ]] && ! network_nic_validate_host "$HOST"; then
  network_nic_argument_error "$TOOL_ID" "host 不合法；请输入 DNS 主机名、IPv4 或不带方括号的 IPv6，禁止空白与 shell 特殊字符"
fi

network_nic_collect "$INTERFACE" "$ROUTE_FAMILY"

printf '【TCP 连通性】\n'
FINAL_STATUS="$NIC_STATUS"
FINAL_EXIT="$NIC_EXIT_CODE"
if [[ -z "$HOST" ]]; then
  NIC_CHECK_STATUS="skipped"
  printf '  未指定 host，跳过 TCP 检查；仅执行只读网卡信息采集\n'
else
  NC_PATH="$(command -v nc 2>/dev/null || true)"
  TIMEOUT_PATH="$(command -v timeout 2>/dev/null || true)"
  # 离线测试可显式注入路径或空值；生产环境未设置时仍按 PATH 探测。
  if [[ -n "${NETWORK_NIC_NC_PATH+x}" ]]; then
    NC_PATH="$NETWORK_NIC_NC_PATH"
  fi
  if [[ -n "${NETWORK_NIC_TIMEOUT_PATH+x}" ]]; then
    TIMEOUT_PATH="$NETWORK_NIC_TIMEOUT_PATH"
  fi
  TCP_DETAIL=""
  TCP_RC=0

  if [[ -n "$NC_PATH" ]]; then
    NIC_CONNECTIVITY_METHOD="nc"
    NC_CMD=("$NC_PATH" -z -w "$CONNECT_TIMEOUT")
    case "$FAMILY" in
      ipv4) NC_CMD+=(-4) ;;
      ipv6) NC_CMD+=(-6) ;;
    esac
    # host 已通过严格校验并作为独立数组元素传递，不做 shell 拼接。
    NC_CMD+=("$HOST" "$PORT")
    printf '  目标: %s，端口: %s，方式: nc，超时: %s 秒\n' "$HOST" "$PORT" "$CONNECT_TIMEOUT"
    if TCP_DETAIL="$("${NC_CMD[@]}" 2>&1)"; then
      TCP_RC=0
    else
      TCP_RC=$?
    fi
  elif [[ -n "$TIMEOUT_PATH" && "$FAMILY" == "auto" ]]; then
    NIC_CONNECTIVITY_METHOD="bash-devtcp"
    printf '  未找到 nc，降级为 timeout + Bash /dev/tcp\n'
    printf '  目标: %s，端口: %s，超时: %s 秒\n' "$HOST" "$PORT" "$CONNECT_TIMEOUT"
    # 固定脚本只接收位置参数；host/port 不会成为 shell 程序文本。
    TCP_CMD=("$TIMEOUT_PATH" "$CONNECT_TIMEOUT" "${BASH:-bash}" -c 'exec 3<>"/dev/tcp/$1/$2"' network-nic "$HOST" "$PORT")
    if TCP_DETAIL="$("${TCP_CMD[@]}" 2>&1)"; then
      TCP_RC=0
    else
      TCP_RC=$?
    fi
  else
    NIC_CHECK_STATUS="unavailable"
    NIC_CONNECTIVITY_METHOD=""
    FINAL_STATUS="unavailable"
    FINAL_EXIT=4
    if [[ "$FAMILY" != "auto" && -z "$NC_PATH" ]]; then
      printf '  无法检查: 强制 IPv4/IPv6 需要 nc；Bash /dev/tcp 降级不能保证地址族\n'
    else
      printf '  无法检查: 未找到 nc 或 timeout；为避免无限等待，不执行无超时的 /dev/tcp\n'
    fi
    printf '  建议安装 netcat-openbsd（nc）或 coreutils（timeout）后重试\n'
  fi

  if [[ -n "$NIC_CONNECTIVITY_METHOD" ]]; then
    NIC_CONNECTIVITY_CHECKED="true"
    if (( TCP_RC == 0 )); then
      NIC_CONNECTED="true"
      NIC_CHECK_STATUS="connected"
      printf '  结果: TCP 连接成功（未发送应用数据）\n'
    else
      NIC_CONNECTED="false"
      NIC_CHECK_STATUS="failed"
      FINAL_STATUS="failed"
      FINAL_EXIT=3
      printf '  结果: TCP 连接失败或超时（退出码 %d）\n' "$TCP_RC"
    fi
    if [[ -n "$TCP_DETAIL" ]]; then
      printf '  命令输出: %s\n' "$TCP_DETAIL"
    fi
  fi
fi
printf '\n'

network_nic_emit_summary "$TOOL_ID" "$FINAL_STATUS"
exit "$FINAL_EXIT"
