#!/usr/bin/env bash
set -uo pipefail

# 通过 systemctl 查询或控制 HMaster / RegionServer；变更动作由 opsctl 二次确认。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

ACTION="status"
ROLE="master"
MASTER_SERVICE="hbase-master"
REGIONSERVER_SERVICE="hbase-regionserver"
HBASE_HOME_ARG=""
HBASE_BIN_ARG=""
HADOOP_HOME_ARG=""
ZOOKEEPER_HOME_ARG=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --action | --role | --master-service | --regionserver-service | --hbase-home | --hbase-bin | --hadoop-home | --zookeeper-home)
      if [[ $# -lt 2 ]]; then
        hbase_ops_die "参数 $1 缺少取值"
      fi
      case "$1" in
        --action) ACTION="$2" ;;
        --role) ROLE="$2" ;;
        --master-service) MASTER_SERVICE="$2" ;;
        --regionserver-service) REGIONSERVER_SERVICE="$2" ;;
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
  status | start | stop | restart) ;;
  *) hbase_ops_die "action 仅支持 status、start、stop、restart" ;;
esac
case "$ROLE" in
  master) SERVICE="$MASTER_SERVICE" ;;
  regionserver) SERVICE="$REGIONSERVER_SERVICE" ;;
  *) hbase_ops_die "role 仅支持 master、regionserver" ;;
esac
hbase_ops_validate_service_name "$MASTER_SERVICE" || exit 1
hbase_ops_validate_service_name "$REGIONSERVER_SERVICE" || exit 1

if ! command -v systemctl >/dev/null 2>&1; then
  hbase_ops_die "未找到 systemctl，本工具要求目标节点使用 systemd"
fi

# 便于包装单元或诊断日志识别目标安装；不会改写现有 systemd unit 配置。
hbase_ops_export_environment "$HBASE_HOME_ARG" "$HADOOP_HOME_ARG" "$ZOOKEEPER_HOME_ARG" "$HBASE_BIN_ARG"

echo "服务角色: $ROLE"
echo "systemd 服务: $SERVICE"
echo "操作: $ACTION"
if [[ "$ACTION" != "status" ]]; then
  echo "风险: start/stop/restart 会改变 HBase 服务状态；stop/restart 可能造成读写中断或控制面不可用。"
fi

if [[ "$ACTION" == "status" ]]; then
  systemctl status "$SERVICE" --no-pager -l
else
  systemctl "$ACTION" "$SERVICE"
fi
STATUS_RC=$?
if [[ $STATUS_RC -ne 0 ]]; then
  echo "错误: systemctl $ACTION $SERVICE 执行失败（退出码 $STATUS_RC）" >&2
fi
exit "$STATUS_RC"
