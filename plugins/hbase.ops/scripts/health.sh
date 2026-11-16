#!/usr/bin/env bash
set -uo pipefail

# 只读健康检查：组件版本、HMaster/RegionServer 进程及 hbase status。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

HBASE_HOME_ARG=""
HBASE_BIN_ARG=""
HADOOP_HOME_ARG=""
ZOOKEEPER_HOME_ARG=""
JAVA_HOME_ARG=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --hbase-home | --hbase-bin | --hadoop-home | --zookeeper-home | --java-home)
      if [[ $# -lt 2 ]]; then
        hbase_ops_die "参数 $1 缺少取值"
      fi
      case "$1" in
        --hbase-home) HBASE_HOME_ARG="$2" ;;
        --hbase-bin) HBASE_BIN_ARG="$2" ;;
        --hadoop-home) HADOOP_HOME_ARG="$2" ;;
        --zookeeper-home) ZOOKEEPER_HOME_ARG="$2" ;;
        --java-home) JAVA_HOME_ARG="$2" ;;
      esac
      shift 2
      ;;
    *)
      hbase_ops_die "未知参数: $1"
      ;;
  esac
done

hbase_ops_export_environment "$HBASE_HOME_ARG" "$HADOOP_HOME_ARG" "$ZOOKEEPER_HOME_ARG" "$HBASE_BIN_ARG"
if [[ -n "$JAVA_HOME_ARG" ]]; then
  export JAVA_HOME="$JAVA_HOME_ARG"
fi

OVERALL=0

run_version() {
  local label="$1"
  shift
  local output rc
  echo "===== $label ====="
  output="$("$@" 2>&1)"
  rc=$?
  printf '%s\n' "$output"
  if [[ $rc -ne 0 ]]; then
    echo "错误: $label 获取失败（退出码 $rc）" >&2
    return "$rc"
  fi
  echo
}

HBASE_BIN="$(hbase_ops_resolve_hbase_bin "$HBASE_BIN_ARG" "$HBASE_HOME_ARG")" || exit 1
run_version "HBase 版本" "$HBASE_BIN" version || OVERALL=$?

if HADOOP_BIN="$(hbase_ops_resolve_hadoop_bin)"; then
  run_version "Hadoop 版本" "$HADOOP_BIN" version || OVERALL=$?
else
  OVERALL=1
fi

if ZOOKEEPER_BIN="$(hbase_ops_resolve_zookeeper_bin)"; then
  run_version "ZooKeeper 版本" "$ZOOKEEPER_BIN" version || OVERALL=$?
else
  OVERALL=1
fi

if JPS_BIN="$(hbase_ops_resolve_jps)"; then
  echo "===== HBase 进程（jps -l） ====="
  JPS_OUTPUT="$("$JPS_BIN" -l 2>&1)"
  JPS_RC=$?
  printf '%s\n' "$JPS_OUTPUT"
  if [[ $JPS_RC -ne 0 ]]; then
    echo "错误: jps -l 执行失败（退出码 $JPS_RC）" >&2
    OVERALL=$JPS_RC
  else
    MASTER_COUNT="$(printf '%s\n' "$JPS_OUTPUT" | awk '$2 ~ /(^|\.)HMaster$/ {count++} END {print count+0}')"
    REGIONSERVER_COUNT="$(printf '%s\n' "$JPS_OUTPUT" | awk '$2 ~ /(^|\.)RegionServer$/ {count++} END {print count+0}')"
    echo "HMaster 进程数: $MASTER_COUNT"
    echo "RegionServer 进程数: $REGIONSERVER_COUNT"
    if [[ "$MASTER_COUNT" -lt 1 ]]; then
      echo "错误: 未发现 HMaster 进程" >&2
      OVERALL=1
    fi
    if [[ "$REGIONSERVER_COUNT" -lt 1 ]]; then
      echo "错误: 未发现 RegionServer 进程" >&2
      OVERALL=1
    fi
  fi
  echo
else
  OVERALL=1
fi

echo "===== hbase status ====="
hbase_ops_shell_script status | "$HBASE_BIN" shell -n
STATUS_RC=${PIPESTATUS[1]}
if [[ $STATUS_RC -ne 0 ]]; then
  echo "错误: hbase status 执行失败（退出码 $STATUS_RC）" >&2
  OVERALL=$STATUS_RC
fi

if [[ $OVERALL -eq 0 ]]; then
  echo "健康检查完成: 未发现检查项失败"
else
  echo "健康检查完成: 存在失败项（退出码 $OVERALL）" >&2
fi
exit "$OVERALL"
