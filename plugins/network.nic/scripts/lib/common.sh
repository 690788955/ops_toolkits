#!/usr/bin/env bash
# network.nic 公共函数：仅采集和展示，不执行任何网络配置变更。

network_nic_init_summary() {
  NIC_STATUS="ok"
  NIC_EXIT_CODE=0
  NIC_INSPECTION_OK="false"
  NIC_IP_AVAILABLE="false"
  NIC_INTERFACES_TOTAL=0
  NIC_INTERFACES_UP=0
  NIC_DEFAULT_ROUTE="false"
  NIC_DEFAULT_ROUTE_V4="false"
  NIC_DEFAULT_ROUTE_V6="false"
  NIC_DNS_SERVERS=0
  NIC_LINK_STATS_AVAILABLE="false"
  NIC_LINK_ERRORS=0
  NIC_SELECTED_INTERFACE=""
  NIC_HOST=""
  NIC_PORT=0
  NIC_CONNECTIVITY_CHECKED="false"
  NIC_CONNECTED="false"
  NIC_CONNECTIVITY_METHOD=""
  NIC_CHECK_STATUS="skipped"

  NIC_LINK_RECORDS=()
  NIC_DNS_SERVER_LIST=()
  NIC_LINK_LINES=""
  NIC_ADDR4_LINES=""
  NIC_ADDR6_LINES=""
  NIC_ROUTE4_LINES=""
  NIC_ROUTE6_LINES=""
  NIC_STATS_REPORT=""
  NIC_COLLECTION_DEGRADED="false"
  NIC_WARNINGS=()
}

network_nic_json_escape() {
  local raw="$1"
  raw="${raw//\\/\\\\}"
  raw="${raw//\"/\\\"}"
  raw="${raw//$'\n'/\\n}"
  raw="${raw//$'\r'/\\r}"
  raw="${raw//$'\t'/\\t}"
  printf '%s' "$raw"
}

network_nic_emit_summary() {
  local tool="$1"
  local status="${2:-$NIC_STATUS}"
  printf '{"tool":"%s","status":"%s","inspection_ok":%s,"ip_available":%s,"interface":"%s","interfaces_total":%d,"interfaces_up":%d,"default_route":%s,"default_route_v4":%s,"default_route_v6":%s,"dns_servers":%d,"link_stats_available":%s,"link_errors":%d' \
    "$tool" \
    "$(network_nic_json_escape "$status")" \
    "$NIC_INSPECTION_OK" \
    "$NIC_IP_AVAILABLE" \
    "$(network_nic_json_escape "$NIC_SELECTED_INTERFACE")" \
    "$NIC_INTERFACES_TOTAL" \
    "$NIC_INTERFACES_UP" \
    "$NIC_DEFAULT_ROUTE" \
    "$NIC_DEFAULT_ROUTE_V4" \
    "$NIC_DEFAULT_ROUTE_V6" \
    "$NIC_DNS_SERVERS" \
    "$NIC_LINK_STATS_AVAILABLE" \
    "$NIC_LINK_ERRORS"
  if [[ "$tool" == "network.nic.connectivity" ]]; then
    printf ',"host":"%s","port":%d,"connectivity_checked":%s,"connected":%s,"connectivity_method":"%s","check_status":"%s"' \
      "$(network_nic_json_escape "$NIC_HOST")" \
      "$NIC_PORT" \
      "$NIC_CONNECTIVITY_CHECKED" \
      "$NIC_CONNECTED" \
      "$(network_nic_json_escape "$NIC_CONNECTIVITY_METHOD")" \
      "$(network_nic_json_escape "$NIC_CHECK_STATUS")"
  fi
  printf '}\n'
}

network_nic_argument_error() {
  local tool="$1"
  local message="$2"
  printf '错误: %s\n' "$message" >&2
  network_nic_emit_summary "$tool" "invalid_arguments"
  exit 1
}

network_nic_validate_interface() {
  local value="$1"
  [[ ${#value} -le 15 && "$value" =~ ^[A-Za-z0-9][A-Za-z0-9_.:-]{0,14}$ ]]
}

network_nic_validate_ipv4() {
  local value="$1"
  local -a octets=()
  local octet
  [[ "$value" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || return 1
  IFS='.' read -r -a octets <<< "$value"
  [[ ${#octets[@]} -eq 4 ]] || return 1
  for octet in "${octets[@]}"; do
    [[ ${#octet} -le 3 ]] || return 1
    (( 10#$octet <= 255 )) || return 1
  done
}

network_nic_validate_ipv6() {
  local address="$1"
  local left right remainder part
  local compressed=0 count=0 index
  local -a left_parts=() right_parts=() parts=()

  [[ "$address" == *:* ]] || return 1
  [[ "$address" =~ ^[0-9A-Fa-f:.]+$ ]] || return 1
  [[ "$address" != *:::* ]] || return 1

  if [[ "$address" == *::* ]]; then
    compressed=1
    left="${address%%::*}"
    remainder="${address#*::}"
    [[ "$remainder" != *::* ]] || return 1
    right="$remainder"
  else
    left="$address"
    right=""
    [[ "$address" != :* && "$address" != *: ]] || return 1
  fi

  if [[ -n "$left" ]]; then
    IFS=':' read -r -a left_parts <<< "$left"
  fi
  if [[ -n "$right" ]]; then
    IFS=':' read -r -a right_parts <<< "$right"
  fi
  parts=("${left_parts[@]}" "${right_parts[@]}")

  for ((index = 0; index < ${#parts[@]}; index++)); do
    part="${parts[$index]}"
    if (( index == ${#parts[@]} - 1 )) && [[ "$part" == *.* ]]; then
      network_nic_validate_ipv4 "$part" || return 1
      ((count += 2))
    else
      [[ "$part" =~ ^[0-9A-Fa-f]{1,4}$ ]] || return 1
      ((count += 1))
    fi
  done

  if (( compressed == 1 )); then
    (( count < 8 ))
  else
    (( count == 8 ))
  fi
}

network_nic_validate_host() {
  local host="$1"
  local label
  local -a labels=()

  [[ ${#host} -ge 1 && ${#host} -le 253 ]] || return 1
  if [[ "$host" == *:* ]]; then
    network_nic_validate_ipv6 "$host"
    return
  fi
  if [[ "$host" =~ ^[0-9.]+$ ]]; then
    network_nic_validate_ipv4 "$host"
    return
  fi

  [[ "$host" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || return 1
  [[ "$host" != *..* ]] || return 1
  IFS='.' read -r -a labels <<< "$host"
  for label in "${labels[@]}"; do
    [[ ${#label} -ge 1 && ${#label} -le 63 ]] || return 1
    [[ "$label" =~ ^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?$ ]] || return 1
  done
}

network_nic_warn() {
  NIC_WARNINGS+=("$1")
  NIC_COLLECTION_DEGRADED="true"
}

network_nic_parse_links() {
  local line remainder name attrs flags state mtu mac
  NIC_LINK_RECORDS=()
  NIC_INTERFACES_TOTAL=0
  NIC_INTERFACES_UP=0

  while IFS= read -r line; do
    [[ "$line" =~ ^[0-9]+: ]] || continue
    remainder="${line#*: }"
    name="${remainder%%:*}"
    name="${name%%@*}"
    attrs="${remainder#*: }"
    [[ -z "$NIC_SELECTED_INTERFACE" || "$name" == "$NIC_SELECTED_INTERFACE" ]] || continue

    flags=""
    state="UNKNOWN"
    mtu="未知"
    mac="未知"
    [[ "$attrs" =~ \<([^\>]*)\> ]] && flags="${BASH_REMATCH[1]}"
    [[ "$attrs" =~ state[[:space:]]+([^[:space:]]+) ]] && state="${BASH_REMATCH[1]}"
    [[ "$attrs" =~ mtu[[:space:]]+([0-9]+) ]] && mtu="${BASH_REMATCH[1]}"
    [[ "$attrs" =~ link/[^[:space:]]+[[:space:]]+([^[:space:]]+) ]] && mac="${BASH_REMATCH[1]}"

    NIC_LINK_RECORDS+=("$name|$state|$mtu|$mac|$flags")
    ((NIC_INTERFACES_TOTAL += 1))
    if [[ ",${flags}," == *",UP,"* ]]; then
      ((NIC_INTERFACES_UP += 1))
    fi
  done <<< "$NIC_LINK_LINES"
}

network_nic_addresses_for() {
  local interface="$1"
  local family="$2"
  local lines="$3"
  local line index device actual_family cidr rest
  local result=""

  while IFS= read -r line; do
    [[ -n "$line" ]] || continue
    read -r index device actual_family cidr rest <<< "$line"
    device="${device%%@*}"
    [[ "$device" == "$interface" && "$actual_family" == "$family" && -n "${cidr:-}" ]] || continue
    if [[ -n "$result" ]]; then
      result+=", "
    fi
    result+="$cidr"
  done <<< "$lines"
  printf '%s' "${result:-无}"
}

network_nic_has_default_route() {
  local lines="$1"
  local line keyword rest
  while IFS= read -r line; do
    read -r keyword rest <<< "$line"
    if [[ "$keyword" == "default" ]]; then
      return 0
    fi
  done <<< "$lines"
  return 1
}

network_nic_parse_statistics() {
  local line remainder name trimmed expect_numeric=0 current_match=1
  local -a fields=()
  local errors
  NIC_STATS_REPORT=""
  NIC_LINK_ERRORS=0

  while IFS= read -r line; do
    if [[ "$line" =~ ^[0-9]+: ]]; then
      remainder="${line#*: }"
      name="${remainder%%:*}"
      name="${name%%@*}"
      if [[ -z "$NIC_SELECTED_INTERFACE" || "$name" == "$NIC_SELECTED_INTERFACE" ]]; then
        current_match=1
      else
        current_match=0
      fi
      expect_numeric=0
    fi
    (( current_match == 1 )) || continue
    NIC_STATS_REPORT+="$line"$'\n'

    read -r -a fields <<< "$line"
    if [[ "${fields[0]:-}" == "RX:" || "${fields[0]:-}" == "TX:" ]]; then
      expect_numeric=1
      continue
    fi
    if (( expect_numeric == 1 )) && [[ "${fields[0]:-}" =~ ^[0-9]+$ ]]; then
      errors="${fields[2]:-0}"
      if [[ "$errors" =~ ^[0-9]+$ ]]; then
        ((NIC_LINK_ERRORS += errors))
      fi
      expect_numeric=0
    fi
  done
}

network_nic_print_routes() {
  local lines="$1"
  local line found=0
  while IFS= read -r line; do
    [[ -n "$line" ]] || continue
    printf '  %s\n' "$line"
    found=1
  done <<< "$lines"
  (( found == 1 )) || printf '  （无）\n'
}

network_nic_print_report() {
  local record name state mtu mac flags warning server
  printf '=========================================\n'
  printf '网卡配置检查报告（只读）\n'
  printf '不会修改 IP、路由、DNS 或网卡状态\n'
  printf '=========================================\n\n'

  printf '【接口状态 / 地址】\n'
  if (( NIC_INTERFACES_TOTAL == 0 )); then
    printf '  未采集到接口信息\n'
  fi
  for record in "${NIC_LINK_RECORDS[@]}"; do
    IFS='|' read -r name state mtu mac flags <<< "$record"
    printf '接口: %s\n' "$name"
    printf '  状态: %s；标志: %s\n' "$state" "${flags:-未知}"
    printf '  MAC: %s；MTU: %s\n' "$mac" "$mtu"
    printf '  IPv4: %s\n' "$(network_nic_addresses_for "$name" "inet" "$NIC_ADDR4_LINES")"
    printf '  IPv6: %s\n' "$(network_nic_addresses_for "$name" "inet6" "$NIC_ADDR6_LINES")"
  done
  printf '\n【路由】\n'
  if [[ "$NIC_ROUTE_FAMILY" != "ipv6" ]]; then
    printf 'IPv4 路由:\n'
    network_nic_print_routes "$NIC_ROUTE4_LINES"
    [[ "$NIC_DEFAULT_ROUTE_V4" == "true" ]] || printf '  提示: 未发现 IPv4 默认路由\n'
  fi
  if [[ "$NIC_ROUTE_FAMILY" != "ipv4" ]]; then
    printf 'IPv6 路由:\n'
    network_nic_print_routes "$NIC_ROUTE6_LINES"
    [[ "$NIC_DEFAULT_ROUTE_V6" == "true" ]] || printf '  提示: 未发现 IPv6 默认路由\n'
  fi

  printf '\n【DNS（/etc/resolv.conf）】\n'
  if (( NIC_DNS_SERVERS == 0 )); then
    printf '  未发现 nameserver 配置或文件不可读\n'
  else
    for server in "${NIC_DNS_SERVER_LIST[@]}"; do
      printf '  nameserver %s\n' "$server"
    done
  fi

  printf '\n【链路 / 错误统计】\n'
  if [[ "$NIC_LINK_STATS_AVAILABLE" == "true" ]]; then
    if [[ -n "$NIC_STATS_REPORT" ]]; then
      printf '%s' "$NIC_STATS_REPORT"
    else
      printf '  （无匹配接口的统计数据）\n'
    fi
  else
    printf '  无法获取；请确认 ip 支持 -statistics link show\n'
  fi

  if (( ${#NIC_WARNINGS[@]} > 0 )); then
    printf '\n【降级与警告】\n'
    for warning in "${NIC_WARNINGS[@]}"; do
      printf '  - %s\n' "$warning"
    done
  fi
  printf '\n'
}

network_nic_collect() {
  local selected_interface="$1"
  local route_family="$2"
  local ip_path output resolv_conf keyword value rest

  NIC_SELECTED_INTERFACE="$selected_interface"
  NIC_ROUTE_FAMILY="$route_family"

  if ! ip_path="$(command -v ip 2>/dev/null)"; then
    NIC_STATUS="error"
    NIC_EXIT_CODE=2
    network_nic_warn "缺少必需命令 ip（通常由 iproute2 提供），无法采集本机网卡信息"
    network_nic_print_report
    return
  fi
  NIC_IP_AVAILABLE="true"

  if output="$("$ip_path" -o link show 2>&1)"; then
    NIC_LINK_LINES="$output"
  else
    network_nic_warn "ip -o link show 执行失败: $output"
  fi
  if output="$("$ip_path" -o -4 addr show 2>&1)"; then
    NIC_ADDR4_LINES="$output"
  else
    network_nic_warn "IPv4 地址采集失败: $output"
  fi
  if output="$("$ip_path" -o -6 addr show 2>&1)"; then
    NIC_ADDR6_LINES="$output"
  else
    network_nic_warn "IPv6 地址采集失败: $output"
  fi
  if output="$("$ip_path" -4 route show 2>&1)"; then
    NIC_ROUTE4_LINES="$output"
  else
    network_nic_warn "IPv4 路由采集失败: $output"
  fi
  if output="$("$ip_path" -6 route show 2>&1)"; then
    NIC_ROUTE6_LINES="$output"
  else
    network_nic_warn "IPv6 路由采集失败: $output"
  fi
  if output="$("$ip_path" -statistics link show 2>&1)"; then
    NIC_LINK_STATS_AVAILABLE="true"
    network_nic_parse_statistics <<< "$output"
  else
    network_nic_warn "链路统计采集失败: $output"
  fi

  network_nic_parse_links
  if network_nic_has_default_route "$NIC_ROUTE4_LINES"; then
    NIC_DEFAULT_ROUTE_V4="true"
  fi
  if network_nic_has_default_route "$NIC_ROUTE6_LINES"; then
    NIC_DEFAULT_ROUTE_V6="true"
  fi
  if [[ "$NIC_DEFAULT_ROUTE_V4" == "true" || "$NIC_DEFAULT_ROUTE_V6" == "true" ]]; then
    NIC_DEFAULT_ROUTE="true"
  fi

  resolv_conf="${NETWORK_NIC_RESOLV_CONF:-/etc/resolv.conf}"
  if [[ -r "$resolv_conf" ]]; then
    while IFS= read -r line || [[ -n "$line" ]]; do
      read -r keyword value rest <<< "$line"
      if [[ "$keyword" == "nameserver" && -n "${value:-}" ]]; then
        NIC_DNS_SERVER_LIST+=("$value")
      fi
    done < "$resolv_conf"
    NIC_DNS_SERVERS=${#NIC_DNS_SERVER_LIST[@]}
  else
    network_nic_warn "DNS 配置文件不可读: $resolv_conf"
  fi

  if (( NIC_INTERFACES_TOTAL == 0 )); then
    NIC_STATUS="error"
    NIC_EXIT_CODE=2
    if [[ -n "$NIC_SELECTED_INTERFACE" ]]; then
      network_nic_warn "未找到指定接口: $NIC_SELECTED_INTERFACE"
    else
      network_nic_warn "ip 未返回任何可用接口"
    fi
  elif [[ -z "$NIC_ADDR4_LINES" && -z "$NIC_ADDR6_LINES" ]]; then
    NIC_STATUS="degraded"
    network_nic_warn "接口存在，但未采集到 IPv4/IPv6 地址；可能命令失败或接口未配置地址"
  elif [[ "$NIC_COLLECTION_DEGRADED" == "true" ]]; then
    NIC_STATUS="degraded"
  else
    NIC_STATUS="ok"
  fi

  if [[ -n "$NIC_LINK_LINES" && ( -n "$NIC_ADDR4_LINES" || -n "$NIC_ADDR6_LINES" ) ]]; then
    NIC_INSPECTION_OK="true"
  fi
  network_nic_print_report
}
