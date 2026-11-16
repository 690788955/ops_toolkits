#!/usr/bin/env bash
# kafka.ops 公共校验与 Kafka CLI 解析函数。

kafka_error() {
  printf '错误: %s\n' "$1" >&2
}

validate_bootstrap_server() {
  if [[ -z "$BOOTSTRAP_SERVER" || "$BOOTSTRAP_SERVER" == -* || "$BOOTSTRAP_SERVER" =~ [[:space:]] ]]; then
    kafka_error "bootstrap-server 必填，且不能包含空白字符或以连字符开头"
    return 1
  fi
  if [[ ${#BOOTSTRAP_SERVER} -gt 4096 ]]; then
    kafka_error "bootstrap-server 过长"
    return 1
  fi
}

validate_timeout() {
  if ! [[ "$TIMEOUT" =~ ^[0-9]+$ ]] || [[ ${#TIMEOUT} -gt 7 ]] || (( 10#$TIMEOUT < 1000 || 10#$TIMEOUT > 3600000 )); then
    kafka_error "timeout 必须是 1000 到 3600000 之间的整数（毫秒）"
    return 1
  fi
}

validate_topic() {
  local topic="$1"
  if [[ -z "$topic" || "$topic" == "." || "$topic" == ".." || ! "$topic" =~ ^[A-Za-z0-9._-]{1,249}$ ]]; then
    kafka_error "topic 必须是 1-249 位字母、数字、点、下划线或连字符，且不能是 . 或 .."
    return 1
  fi
}

validate_group() {
  local group="$1"
  if [[ -z "$group" || ! "$group" =~ ^[A-Za-z0-9._-]{1,255}$ ]]; then
    kafka_error "group 必须是 1-255 位字母、数字、点、下划线或连字符"
    return 1
  fi
}

validate_broker_id() {
  local broker_id="$1"
  if ! [[ "$broker_id" =~ ^[0-9]+$ ]] || [[ ${#broker_id} -gt 10 ]] || (( 10#$broker_id > 2147483647 )); then
    kafka_error "broker-id 必须是 0 到 2147483647 之间的整数"
    return 1
  fi
}

validate_partitions() {
  local partitions="$1"
  if ! [[ "$partitions" =~ ^[0-9]+$ ]] || [[ ${#partitions} -gt 6 ]] || (( 10#$partitions < 1 || 10#$partitions > 100000 )); then
    kafka_error "partitions 必须是 1 到 100000 之间的整数"
    return 1
  fi
}

validate_replication_factor() {
  local replication_factor="$1"
  if ! [[ "$replication_factor" =~ ^[0-9]+$ ]] || [[ ${#replication_factor} -gt 5 ]] || (( 10#$replication_factor < 1 || 10#$replication_factor > 32767 )); then
    kafka_error "replication-factor 必须是 1 到 32767 之间的整数"
    return 1
  fi
}

validate_config_key() {
  local key="$1"
  if [[ -z "$key" || ! "$key" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]]; then
    kafka_error "config-key 必须以字母或数字开头，且只能包含字母、数字、点、下划线和连字符（最长 128 位）"
    return 1
  fi
}

validate_config_value() {
  local value="$1"
  if [[ -z "$value" || ${#value} -gt 4096 || "$value" == *$'\n'* || "$value" == *$'\r'* || "$value" == *,* ]]; then
    kafka_error "config-value 不能为空，最长 4096 字符，且不能包含换行或逗号"
    return 1
  fi
}

validate_service_name() {
  local service_name="$1"
  if [[ -z "$service_name" || ! "$service_name" =~ ^[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}$ ]]; then
    kafka_error "service-name 必须以字母或数字开头，且只能包含字母、数字、点、下划线、@ 和连字符（最长 128 位）"
    return 1
  fi
}

build_common_args() {
  validate_bootstrap_server || return 1
  validate_timeout || return 1
  if [[ -n "$COMMAND_CONFIG" && ( ! -f "$COMMAND_CONFIG" || ! -r "$COMMAND_CONFIG" ) ]]; then
    kafka_error "command-config 必须是存在且可读的文件"
    return 1
  fi

  COMMON_ARGS=(--bootstrap-server "$BOOTSTRAP_SERVER")
  if [[ -n "$COMMAND_CONFIG" ]]; then
    COMMON_ARGS+=(--command-config "$COMMAND_CONFIG")
  fi
  COMMON_ARGS+=(--timeout "$TIMEOUT")
}

resolve_kafka_cli() {
  local name="$1"
  local candidate
  if [[ -n "$KAFKA_BIN" ]]; then
    candidate="${KAFKA_BIN%/}/$name"
    if [[ -f "$candidate" && -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
    kafka_error "kafka-bin 中未找到可执行文件: $name"
    return 1
  fi
  if [[ -n "$KAFKA_HOME" ]]; then
    candidate="${KAFKA_HOME%/}/bin/$name"
    if [[ -f "$candidate" && -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
    kafka_error "kafka-home/bin 中未找到可执行文件: $name"
    return 1
  fi
  if command -v "$name" >/dev/null 2>&1; then
    command -v "$name"
    return 0
  fi
  kafka_error "未找到 $name，请配置 kafka-home、kafka-bin，或将 Kafka CLI 加入 PATH"
  return 1
}

# 仅用于可能把敏感配置值写入输出的命令；合并输出后替换秘密，再保留原退出码。
run_redacted() {
  local secret="$1"
  shift
  local output status
  if output="$("$@" 2>&1)"; then
    status=0
  else
    status=$?
  fi
  if [[ -n "$secret" ]]; then
    output="${output//"$secret"/******}"
  fi
  if [[ -n "$output" ]]; then
    if [[ "$status" -eq 0 ]]; then
      printf '%s\n' "$output"
    else
      printf '%s\n' "$output" >&2
    fi
  fi
  return "$status"
}
