#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

ACTION="versions"
BOOTSTRAP_SERVER=""
COMMAND_CONFIG=""
KAFKA_HOME="${KAFKA_HOME:-}"
KAFKA_BIN="${KAFKA_BIN:-}"
TIMEOUT="30000"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --action | --bootstrap-server | --command-config | --kafka-home | --kafka-bin | --timeout)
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
      esac
      shift 2
      ;;
    *)
      kafka_error "未知参数: $1"
      exit 2
      ;;
  esac
done

if [[ "$ACTION" != "versions" ]]; then
  kafka_error "connection 仅支持 versions 动作"
  exit 2
fi
build_common_args
CLI="$(resolve_kafka_cli kafka-broker-api-versions.sh)"
CMD=("$CLI" "${COMMON_ARGS[@]}")
exec "${CMD[@]}"
