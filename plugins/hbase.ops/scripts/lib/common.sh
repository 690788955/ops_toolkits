#!/usr/bin/env bash
# hbase.ops 公共函数：路径解析、参数校验、固定 HBase shell 动作与 XML 脱敏。

hbase_ops_die() {
  echo "错误: $*" >&2
  exit 1
}

hbase_ops_export_environment() {
  local hbase_home="${1:-}"
  local hadoop_home="${2:-}"
  local zookeeper_home="${3:-}"
  local hbase_bin="${4:-}"

  if [[ -n "$hbase_home" ]]; then
    export HBASE_HOME="$hbase_home"
  fi
  if [[ -n "$hadoop_home" ]]; then
    export HADOOP_HOME="$hadoop_home"
  fi
  if [[ -n "$zookeeper_home" ]]; then
    export ZOOKEEPER_HOME="$zookeeper_home"
  fi
  if [[ -n "$hbase_bin" ]]; then
    export HBASE_BIN="$hbase_bin"
  fi
}

hbase_ops_resolve_hbase_bin() {
  local explicit="${1:-${HBASE_BIN:-}}"
  local home="${2:-${HBASE_HOME:-}}"
  local candidate=""

  if [[ -n "$explicit" ]]; then
    candidate="$explicit"
  elif [[ -n "$home" ]]; then
    candidate="$home/bin/hbase"
  elif command -v hbase >/dev/null 2>&1; then
    command -v hbase
    return 0
  else
    echo "错误: 未找到 hbase，请设置 hbase_home/HBASE_HOME 或 hbase_bin" >&2
    return 1
  fi

  if [[ ! -x "$candidate" ]]; then
    echo "错误: hbase 命令不存在或不可执行: $candidate" >&2
    return 1
  fi
  printf '%s\n' "$candidate"
}

hbase_ops_resolve_hadoop_bin() {
  local candidate=""
  if [[ -n "${HADOOP_HOME:-}" ]]; then
    candidate="$HADOOP_HOME/bin/hadoop"
    if [[ ! -x "$candidate" ]]; then
      echo "错误: hadoop 命令不存在或不可执行: $candidate" >&2
      return 1
    fi
    printf '%s\n' "$candidate"
  elif command -v hadoop >/dev/null 2>&1; then
    command -v hadoop
  else
    echo "错误: 未找到 hadoop，请设置 hadoop_home/HADOOP_HOME 或加入 PATH" >&2
    return 1
  fi
}

hbase_ops_resolve_zookeeper_bin() {
  local candidate=""
  if [[ -n "${ZOOKEEPER_HOME:-}" ]]; then
    candidate="$ZOOKEEPER_HOME/bin/zkServer.sh"
    if [[ ! -x "$candidate" ]]; then
      echo "错误: zkServer.sh 不存在或不可执行: $candidate" >&2
      return 1
    fi
    printf '%s\n' "$candidate"
  elif command -v zkServer.sh >/dev/null 2>&1; then
    command -v zkServer.sh
  else
    echo "错误: 未找到 zkServer.sh，请设置 zookeeper_home/ZOOKEEPER_HOME 或加入 PATH" >&2
    return 1
  fi
}

hbase_ops_resolve_jps() {
  if [[ -n "${JAVA_HOME:-}" && -x "${JAVA_HOME}/bin/jps" ]]; then
    printf '%s\n' "${JAVA_HOME}/bin/jps"
  elif command -v jps >/dev/null 2>&1; then
    command -v jps
  else
    echo "错误: 未找到 jps，请设置 java_home/JAVA_HOME 或加入 PATH" >&2
    return 1
  fi
}

hbase_ops_validate_table() {
  local table="$1"
  if [[ ! "$table" =~ ^[A-Za-z0-9_.:-]+$ ]]; then
    echo "错误: 表名仅允许字母、数字、点、下划线、冒号和连字符" >&2
    return 1
  fi
}

hbase_ops_validate_service_name() {
  local service="$1"
  if [[ ${#service} -gt 128 || ! "$service" =~ ^[A-Za-z0-9][A-Za-z0-9_.@-]*$ ]]; then
    echo "错误: systemd 服务名不合法: $service" >&2
    return 1
  fi
}

# 仅生成白名单动作对应的脚本，调用方不能传入任意 HBase shell 内容。
hbase_ops_shell_script() {
  local action="$1"
  local table="${2:-}"
  local limit="${3:-}"

  case "$action" in
    status)
      printf 'status\nexit\n'
      ;;
    list)
      printf 'list\nexit\n'
      ;;
    describe)
      hbase_ops_validate_table "$table" || return 1
      printf "describe '%s'\nexit\n" "$table"
      ;;
    scan)
      hbase_ops_validate_table "$table" || return 1
      if [[ ! "$limit" =~ ^[0-9]+$ ]] || (( limit < 1 || limit > 100 )); then
        echo "错误: scan limit 必须是 1 到 100 的整数" >&2
        return 1
      fi
      printf "scan '%s', {LIMIT => %s}\nexit\n" "$table" "$limit"
      ;;
    *)
      echo "错误: 不支持的 HBase shell 动作: $action" >&2
      return 1
      ;;
  esac
}

# 按 property 的 name 判断敏感性；支持 name/value 跨行，保留其余 XML 原文。
hbase_ops_mask_xml() {
  awk '
    function is_sensitive(value) {
      return tolower(value) ~ /(password|secret|token|keytab)/
    }
    function mask_values(text,    result, piece, opening) {
      result = ""
      while (match(text, /<value([[:space:]][^>]*)?>[^<]*<\/value>/)) {
        result = result substr(text, 1, RSTART - 1)
        piece = substr(text, RSTART, RLENGTH)
        opening = piece
        sub(/>.*/, ">", opening)
        result = result opening "******</value>"
        text = substr(text, RSTART + RLENGTH)
      }
      return result text
    }
    {
      line = $0
      if (line ~ /<property([[:space:]][^>]*)?>/) {
        sensitive = 0
        collecting_name = 0
        property_name = ""
      }

      if (collecting_name) {
        part = line
        if (part ~ /<\/name>/) {
          sub(/<\/name>.*/, "", part)
          property_name = property_name part
          sensitive = is_sensitive(property_name)
          collecting_name = 0
        } else {
          property_name = property_name part
        }
      }

      if (line ~ /<name([[:space:]][^>]*)?>/) {
        part = line
        sub(/^.*<name([[:space:]][^>]*)?>/, "", part)
        if (part ~ /<\/name>/) {
          sub(/<\/name>.*/, "", part)
          property_name = part
          sensitive = is_sensitive(property_name)
        } else {
          property_name = part
          collecting_name = 1
        }
      }

      if (sensitive) {
        line = mask_values(line)
      }
      print line

      if (line ~ /<\/property>/) {
        sensitive = 0
        collecting_name = 0
        property_name = ""
      }
    }
  ' "$1"
}
