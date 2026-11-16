#!/usr/bin/env bash
set -euo pipefail

# 只读输出 hbase-site.xml，并隐藏敏感属性值。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

HBASE_HOME_ARG=""
CONFIG_FILE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --hbase-home | --config-file)
      if [[ $# -lt 2 ]]; then
        hbase_ops_die "参数 $1 缺少取值"
      fi
      case "$1" in
        --hbase-home) HBASE_HOME_ARG="$2" ;;
        --config-file) CONFIG_FILE="$2" ;;
      esac
      shift 2
      ;;
    *)
      hbase_ops_die "未知参数: $1"
      ;;
  esac
done

HBASE_HOME_EFFECTIVE="${HBASE_HOME_ARG:-${HBASE_HOME:-}}"
if [[ -z "$CONFIG_FILE" ]]; then
  if [[ -n "${HBASE_CONF_DIR:-}" ]]; then
    CONFIG_FILE="$HBASE_CONF_DIR/hbase-site.xml"
  elif [[ -n "$HBASE_HOME_EFFECTIVE" ]]; then
    CONFIG_FILE="$HBASE_HOME_EFFECTIVE/conf/hbase-site.xml"
  else
    hbase_ops_die "请设置 config_file、hbase_home/HBASE_HOME 或 HBASE_CONF_DIR"
  fi
fi

if [[ ! -f "$CONFIG_FILE" || ! -r "$CONFIG_FILE" ]]; then
  hbase_ops_die "配置文件不存在或不可读: $CONFIG_FILE"
fi

echo "配置文件: $CONFIG_FILE"
echo "脱敏规则: 属性名包含 password、secret、token 或 keytab 时，value 显示为 ******"
hbase_ops_mask_xml "$CONFIG_FILE"
