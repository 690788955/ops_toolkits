#!/usr/bin/env bash
set -uo pipefail

SCRIPT_DIR="$(cd "${BASH_SOURCE[0]%/*}" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

TOOL_ID="network.nic.inspect"
INTERFACE=""
ROUTE_FAMILY="all"
network_nic_init_summary

usage() {
  cat <<'EOF'
用法: nic-inspect.sh [--interface 接口名] [--route-family all|ipv4|ipv6]
只读展示接口、IPv4/IPv6、MAC、MTU、路由、DNS 与链路错误统计。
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

network_nic_collect "$INTERFACE" "$ROUTE_FAMILY"
network_nic_emit_summary "$TOOL_ID" "$NIC_STATUS"
exit "$NIC_EXIT_CODE"
