# Rebuild the Indian equity universe end to end.
#
# Order matters: DuckDB allows one writer, so these run sequentially.
# Every step is resumable — rerun the file and it picks up what is missing.
#
#   powershell -ExecutionPolicy Bypass -File scripts\build_universe.ps1

$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "== 1. Nifty 500 price history ==" -ForegroundColor Cyan
uv run python scripts\ingest_universe_prices.py "NIFTY 500" 3y IN

Write-Host "== 2. Ind-AS fundamentals (resumable) ==" -ForegroundColor Cyan
uv run sm ingest nse-universe --index "NIFTY 500"

Write-Host "== 3. Score the universe ==" -ForegroundColor Cyan
uv run sm score --market IN --top 40

Write-Host "== 4. Coverage ==" -ForegroundColor Cyan
uv run sm coverage

Write-Host "== 5. Research note ==" -ForegroundColor Cyan
uv run sm brief
