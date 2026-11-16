#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

ACTION="list"
BOOTSTRAP_SERVER=""
COMMAND_CONFIG=""
KAFKA_HOME="${KAFKA_HOME:-}"
KAFKA_BIN="${KAFKA_BIN:-}"
TIMEOUT="30000"
TOPIC=""
PARTITIONS="1"
REPLICATION_FACTOR="1"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --action | --bootstrap-server | --command-config | --kafka-home | --kafka-bin | --timeout | --topic | --partitions | --replication-factor)
      if [[ $# -lt 2 ]]; then
        kafka_error "参数 $1 缺少取值"
        exit 2
      fi
      case "$1" in
        --action) ACTION="$2" ;;
        --bootstrap-server) BOOTSTRAP_SERVER="$2" ;;
        --command-config) COMMAND_CONFIG="$2" ;;
        --kafka-home) KAFKA_HOME="$2" ;;
        --kafka-bin) KAFKA_BIN="$2" ;;
        --timeout) TIMEOUT="$2" ;;
        --topic) TOPIC="$2" ;;
        --partitions) PARTITIONS="$2" ;;
        --replication-factor) REPLICATION_FACTOR="$2" ;;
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
CLI="$(resolve_kafka_cli kafka-topics.sh)"
CMD=("$CLI" "${COMMON_ARGS[@]}")

case "$ACTION" in
  list)
    CMD+=(--list)
    ;;
  describe)
    validate_topic "$TOPIC"
    CMD+=(--describe --topic "$TOPIC")
    ;;
  create)
    validate_topic "$TOPIC"
    validate_partitions "$PARTITIONS"
    validate_replication_factor "$REPLICATION_FACTOR"
    CMD+=(--create --topic "$TOPIC" --partitions "$PARTITIONS" --replication-factor "$REPLICATION_FACTOR")
    ;;
  delete)
    validate_topic "$TOPIC"
    CMD+=(--delete --topic "$TOPIC")
    ;;
  partitions)
    validate_topic "$TOPIC"
    validate_partitions "$PARTITIONS"
    CMD+=(--alter --topic "$TOPIC" --partitions "$PARTITIONS")
    ;;
  *)
    kafka_error "topic 不支持动作 $ACTION，可选 list/describe/create/delete/partitions"
    exit 2
    ;;
esac

exec "${CMD[@]}"
