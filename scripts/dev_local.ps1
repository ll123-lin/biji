# 本地开发启动脚本（Windows / PowerShell）
# 用法： .\scripts\dev_local.ps1
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv")) {
    Write-Host "==> 创建虚拟环境 .venv"
    python -m venv .venv
}

Write-Host "==> 激活虚拟环境"
& ".\.venv\Scripts\Activate.ps1"

Write-Host "==> 安装依赖"
python -m pip install --upgrade pip
pip install -r requirements.txt

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "==> 已从 .env.example 生成 .env（记得填 DEEPSEEK_API_KEY）"
}

if (-not (Test-Path "data")) {
    New-Item -ItemType Directory -Path "data" | Out-Null
}

Write-Host "==> 启动服务： http://127.0.0.1:8000   （Ctrl+C 停止）"
uvicorn main:app --reload --host 127.0.0.1 --port 8000
