#!/usr/bin/env bash
set -euo pipefail

DATA_DIR="${TGV_DATA_DIR:-/data}"

mkdir -p \
  "${DATA_DIR}/db" \
  "${DATA_DIR}/media/blobs" \
  "${DATA_DIR}/media/thumbs" \
  "${DATA_DIR}/media/stickers" \
  "${DATA_DIR}/media/tmp" \
  "${DATA_DIR}/sessions" \
  "${DATA_DIR}/logs" \
  "${DATA_DIR}/backups" \
  "${DATA_DIR}/bot-api"

# 可选：启动前自动迁移数据库（失败不阻断，交由 supervisord 重试/日志）
if command -v tgvault >/dev/null 2>&1; then
  tgvault db upgrade || echo "[entrypoint] db upgrade skipped/failed (see logs)"
fi

exec "$@"
