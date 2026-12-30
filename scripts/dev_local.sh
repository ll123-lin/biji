#!/usr/bin/env bash
# 本地开发启动脚本（Linux / macOS / WSL）
# 用法： bash scripts/dev_local.sh
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -d .venv ]]; then
  echo "==> 创建虚拟环境 .venv"
  python3 -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate

echo "==> 安装依赖"
python -m pip install --upgrade pip -q
pip install -q -r requirements.txt

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "==> 已从 .env.example 生成 .env（记得填 DEEPSEEK_API_KEY）"
fi

mkdir -p data

echo "==> 启动服务： http://127.0.0.1:8000   （Ctrl+C 停止）"
exec uvicorn main:app --reload --host 127.0.0.1 --port 8000
