# 一键启动：缺索引就建，然后启动服务
# 用法：在项目根目录执行  powershell -ExecutionPolicy Bypass -File scripts\start.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

if (-not (Test-Path "data\index\dense.npy")) {
    Write-Host "[1/2] 未发现向量索引，开始构建（约 30 秒）..." -ForegroundColor Yellow
    python -m ingestion.build_kb --backend local
} else {
    Write-Host "[1/2] 向量索引已存在，跳过构建" -ForegroundColor Green
}

Write-Host "[2/2] 启动服务：http://127.0.0.1:8001" -ForegroundColor Cyan
python app.py
