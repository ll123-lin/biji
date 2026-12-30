#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Personal-KB 备份脚本
#
# 做四件事：
#   1. 用 sqlite3 的 .backup 做一致性快照（在线热备，不影响正在运行的服务）
#   2. 校验快照完整性
#   3. gzip 压缩，保留 kb_latest.db.gz 软链接
#   4. 上传到阿里云 OSS（配置了 OSS_BUCKET 且装了 ossutil 时），并清理过期本地备份
#
# 恢复方法（停服后执行）：
#   docker compose down
#   gunzip -c backup/kb_latest.db.gz > data/kb.db
#   docker compose up -d
#
# crontab 示例（每天 03:30）：
#   30 3 * * * /opt/my-kb/scripts/backup.sh >> /var/log/kb-backup.log 2>&1
# ---------------------------------------------------------------------------
set -euo pipefail

DB_PATH="${DB_PATH:-/opt/my-kb/data/kb.db}"
BACKUP_DIR="${BACKUP_DIR:-/opt/my-kb/backup}"
KEEP_DAYS="${KEEP_DAYS:-30}"
ENV_FILE="${ENV_FILE:-/opt/my-kb/.env}"

log() { printf '%s [backup] %s\n' "$(date '+%F %T')" "$*"; }
die() { log "ERROR: $*"; exit 1; }

# --- 从 .env 兜底读取 OSS 配置（环境变量优先级更高）------------------------
_read_env() {
  local key="$1"
  [[ -f "${ENV_FILE}" ]] || return 0
  # 去掉引号(\042=\047)与回车，再借 xargs 裁掉首尾空白
  sed -n "s/^${key}=//p" "${ENV_FILE}" | tail -n 1 | tr -d '"\047\r' | xargs 2>/dev/null || true
}
OSS_BUCKET="${OSS_BUCKET:-$(_read_env OSS_BUCKET)}"
OSS_PREFIX="${OSS_PREFIX:-$(_read_env OSS_PREFIX)}"
OSS_ENDPOINT="${OSS_ENDPOINT:-$(_read_env OSS_ENDPOINT)}"
OSS_PREFIX="${OSS_PREFIX:-my-kb}"

# --- 0. 前置检查 -----------------------------------------------------------
[[ -f "${DB_PATH}" ]] || die "数据库文件不存在：${DB_PATH}（请通过 DB_PATH 指定正确路径）"
mkdir -p "${BACKUP_DIR}"

STAMP="$(date +%F_%H%M%S)"
TARGET_DB="${BACKUP_DIR}/kb_${STAMP}.db"
TARGET_GZ="${TARGET_DB}.gz"

log "开始备份：${DB_PATH} -> ${TARGET_GZ}"

# --- 1. 一致性快照 + 完整性校验 -------------------------------------------
if command -v sqlite3 >/dev/null 2>&1; then
  sqlite3 "${DB_PATH}" ".backup '${TARGET_DB}'"
  RESULT="$(sqlite3 "${TARGET_DB}" 'PRAGMA integrity_check;')"
  [[ "${RESULT}" == "ok" ]] || die "备份完整性校验失败：${RESULT}"
  log "sqlite3 .backup 完成，integrity_check = ok"
elif command -v python3 >/dev/null 2>&1; then
  python3 - "${DB_PATH}" "${TARGET_DB}" <<'PY'
import sqlite3
import sys

src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
result = dst.execute("PRAGMA integrity_check").fetchone()[0]
dst.close()
src.close()
if result != "ok":
    raise SystemExit(f"integrity_check failed: {result}")
PY
  log "python3 sqlite3.backup 完成，integrity_check = ok"
else
  die "找不到 sqlite3 或 python3，无法备份（apt-get install -y sqlite3）"
fi

# --- 2. 压缩 + 最新备份软链接 ---------------------------------------------
gzip -f "${TARGET_DB}"
ln -sfn "$(basename "${TARGET_GZ}")" "${BACKUP_DIR}/kb_latest.db.gz"
log "已压缩：$(du -h "${TARGET_GZ}" | cut -f1)"

# --- 3. 上传 OSS ----------------------------------------------------------
if [[ -n "${OSS_BUCKET}" ]]; then
  if command -v ossutil >/dev/null 2>&1; then
    OSS_ARGS=()
    [[ -n "${OSS_ENDPOINT}" ]] && OSS_ARGS+=(--endpoint "${OSS_ENDPOINT}")
    ossutil cp "${TARGET_GZ}" "oss://${OSS_BUCKET}/${OSS_PREFIX}/$(basename "${TARGET_GZ}")" \
      ${OSS_ARGS[@]+"${OSS_ARGS[@]}"} -f
    log "已上传：oss://${OSS_BUCKET}/${OSS_PREFIX}/$(basename "${TARGET_GZ}")"
  else
    log "WARN: 未找到 ossutil，跳过上传（安装见 README「M7 备份」一节）"
  fi
else
  log "WARN: OSS_BUCKET 未配置，跳过上传（仅保留本地备份）"
fi

# --- 4. 清理过期本地备份 --------------------------------------------------
DELETED="$(find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'kb_*.db.gz' -mtime "+${KEEP_DAYS}" -print -delete | wc -l)"
log "已清理 ${DELETED} 个超过 ${KEEP_DAYS} 天的本地备份"
log "当前本地备份数量：$(find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'kb_*.db.gz' | wc -l)"
log "备份结束 ✅"
