#!/usr/bin/env bash
# 测试专用：记录 argv（NUL 分隔），绝不访问 Kafka 或系统服务。
set -u

if [[ -n "${FAKE_CLI_LOG:-}" ]]; then
  printf '%s\0' "$(basename "$0")" "$@" > "$FAKE_CLI_LOG"
fi
if [[ -n "${FAKE_CLI_OUTPUT:-}" ]]; then
  printf '%s\n' "$FAKE_CLI_OUTPUT"
fi
if [[ -n "${FAKE_CLI_ERROR:-}" ]]; then
  printf '%s\n' "$FAKE_CLI_ERROR" >&2
fi
exit "${FAKE_CLI_EXIT:-0}"
