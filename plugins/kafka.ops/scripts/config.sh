#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

ACTION="describe"
ENTITY_TYPE="topic"
BOOTSTRAP_SERVER=""
COMMAND_CONFIG=""
KAFKA_HOME="${KAFKA_HOME:-}"
KAFKA_BIN="${KAFKA_BIN:-}"
TIMEOUT="30000"
TOPIC=""
BROKER_ID=""
CONFIG_KEY=""
CONFIG_VALUE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --action | --entity-type | --bootstrap-server | --command-config | --kafka-home | --kafka-bin | --timeout | --topic | --broker-id | --config-key | --config-value)
      if [[ $# -lt 2 ]]; then
        kafka_error "参数 $1 缺少取值"
        exit 2
      fi
      case "$1" in
        --action) ACTION="$2" ;;
        --entity-type) ENTITY_TYPE="$2" ;;
        --bootstrap-server) BOOTSTRAP_SERVER="$2" ;;
        --command-config) COMMAND_CONFIG="$2" ;;
        --kafka-home) KAFKA_HOME="$2" ;;
        --kafka-bin) KAFKA_BIN="$2" ;;
        --timeout) TIMEOUT="$2" ;;
        --topic) TOPIC="$2" ;;
        --broker-id) BROKER_ID="$2" ;;
        --config-key) CONFIG_KEY="$2" ;;
        --config-value) CONFIG_VALUE="$2" ;;
      esac
      shift 2
      ;;
    *)
      kafka_error "未知参数: $1"
      exit 2
      ;;
  esac
done

build_common_args
CLI="$(resolve_kafka_cli kafka-configs.sh)"
CMD=("$CLI" "${COMMON_ARGS[@]}")

case "$ACTION" in
  describe)
    case "$ENTITY_TYPE" in
      topic)
        validate_topic "$TOPIC"
        CMD+=(--describe --entity-type topics --entity-name "$TOPIC")
        ;;
      broker)
        validate_broker_id "$BROKER_ID"
        CMD+=(--describe --entity-type brokers --entity-name "$BROKER_ID")
        ;;
      *)
        kafka_error "entity-type 仅支持 topic 或 broker"
        exit 2
        ;;
    esac
    exec "${CMD[@]}"
    ;;
  set)
    if [[ "$ENTITY_TYPE" != "topic" ]]; then
      kafka_error "config set 仅支持 topic 实体"
      exit 2
    fi
    validate_topic "$TOPIC"
    validate_config_key "$CONFIG_KEY"
    validate_config_value "$CONFIG_VALUE"
    CMD+=(--alter --entity-type topics --entity-name "$TOPIC" --add-config "$CONFIG_KEY=$CONFIG_VALUE")
    run_redacted "$CONFIG_VALUE" "${CMD[@]}"
    ;;
  unset)
    if [[ "$ENTITY_TYPE" != "topic" ]]; then
      kafka_error "config unset 仅支持 topic 实体"
      exit 2
    fi
    validate_topic "$TOPIC"
    validate_config_key "$CONFIG_KEY"
    CMD+=(--alter --entity-type topics --entity-name "$TOPIC" --delete-config "$CONFIG_KEY")
    exec "${CMD[@]}"
    ;;
  *)
    kafka_error "config 不支持动作 $ACTION，可选 describe/set/unset"
    exit 2
    ;;
esac
