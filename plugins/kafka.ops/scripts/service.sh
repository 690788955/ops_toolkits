#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

ACTION="status"
SERVICE_NAME="kafka"
SERVICE_MANAGER="auto"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --action | --service-name | --service-manager)
      if [[ $# -lt 2 ]]; then
        kafka_error "参数 $1 缺少取值"
        exit 2
      fi
      case "$1" in
        --action) ACTION="$2" ;;
        --service-name) SERVICE_NAME="$2" ;;
        --service-manager) SERVICE_MANAGER="$2" ;;
      esac
      shift 2
      ;;
    *)
      kafka_error "未知参数: $1"
      exit 2
      ;;
  esac
done

case "$ACTION" in
  status | start | stop | restart) ;;
  *)
    kafka_error "service 不支持动作 $ACTION，可选 status/start/stop/restart"
    exit 2
    ;;
esac
case "$SERVICE_MANAGER" in
  auto | systemctl | service) ;;
  *)
    kafka_error "service-manager 仅支持 auto、systemctl 或 service"
    exit 2
    ;;
esac
validate_service_name "$SERVICE_NAME"

if [[ "$SERVICE_MANAGER" == "auto" ]]; then
  if command -v systemctl >/dev/null 2>&1; then
    SERVICE_MANAGER="systemctl"
  elif command -v service >/dev/null 2>&1; then
    SERVICE_MANAGER="service"
  else
    kafka_error "未找到 systemctl 或 service 命令"
    exit 1
  fi
fi

case "$SERVICE_MANAGER" in
  systemctl)
    if ! command -v systemctl >/dev/null 2>&1; then
      kafka_error "未找到 systemctl 命令"
      exit 1
    fi
    if [[ "$ACTION" == "status" ]]; then
      CMD=("$(command -v systemctl)" status "$SERVICE_NAME" --no-pager)
    else
      CMD=("$(command -v systemctl)" "$ACTION" "$SERVICE_NAME")
    fi
    ;;
  service)
    if ! command -v service >/dev/null 2>&1; then
      kafka_error "未找到 service 命令"
      exit 1
    fi
    CMD=("$(command -v service)" "$SERVICE_NAME" "$ACTION")
    ;;
esac

exec "${CMD[@]}"
