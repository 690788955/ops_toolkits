#!/usr/bin/env bash
set -uo pipefail

# 只读表查询：固定 list/describe/scan 动作，不接受自由 HBase shell 脚本。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

ACTION="list"
TABLE=""
LIMIT="10"
HBASE_HOME_ARG=""
HBASE_BIN_ARG=""
HADOOP_HOME_ARG=""
ZOOKEEPER_HOME_ARG=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --action | --table | --limit | --hbase-home | --hbase-bin | --hadoop-home | --zookeeper-home)
      if [[ $# -lt 2 ]]; then
        hbase_ops_die "参数 $1 缺少取值"
      fi
      case "$1" in
        --action) ACTION="$2" ;;
        --table) TABLE="$2" ;;
        --limit) LIMIT="$2" ;;
        --hbase-home) HBASE_HOME_ARG="$2" ;;
        --hbase-bin) HBASE_BIN_ARG="$2" ;;
        --hadoop-home) HADOOP_HOME_ARG="$2" ;;
        --zookeeper-home) ZOOKEEPER_HOME_ARG="$2" ;;
      esac
      shift 2
      ;;
    *)
      hbase_ops_die "未知参数: $1"
      ;;
  esac
done

case "$ACTION" in
  list)
    if [[ -n "$TABLE" ]]; then
      hbase_ops_die "action=list 不接受 table 参数"
    fi
    ;;
  describe)
    if [[ -z "$TABLE" ]]; then
      hbase_ops_die "action=describe 必须指定 table"
    fi
    ;;
  scan)
    if [[ -z "$TABLE" ]]; then
      hbase_ops_die "action=scan 必须指定 table"
    fi
    if [[ ! "$LIMIT" =~ ^[0-9]+$ ]] || (( LIMIT < 1 || LIMIT > 100 )); then
      hbase_ops_die "scan limit 必须是 1 到 100 的整数（当前值: $LIMIT）"
    fi
    ;;
  *)
    hbase_ops_die "action 仅支持 list、describe、scan"
    ;;
esac

hbase_ops_export_environment "$HBASE_HOME_ARG" "$HADOOP_HOME_ARG" "$ZOOKEEPER_HOME_ARG" "$HBASE_BIN_ARG"
HBASE_BIN="$(hbase_ops_resolve_hbase_bin "$HBASE_BIN_ARG" "$HBASE_HOME_ARG")" || exit 1
SHELL_SCRIPT="$(hbase_ops_shell_script "$ACTION" "$TABLE" "$LIMIT")" || exit 1

printf '%s\n' "$SHELL_SCRIPT" | "$HBASE_BIN" shell -n
STATUS_RC=${PIPESTATUS[1]}
if [[ $STATUS_RC -ne 0 ]]; then
  echo "错误: hbase $ACTION 执行失败（退出码 $STATUS_RC）" >&2
fi
exit "$STATUS_RC"
