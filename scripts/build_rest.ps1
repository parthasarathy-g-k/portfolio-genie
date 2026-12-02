# Finish the universe: recover skipped filings, then US and funds.
#
# Run after build_all.ps1. Resumable and safe to rerun.
#
#   powershell -ExecutionPolicy Bypass -File scripts\build_rest.ps1

$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Step($text) { Write-Host "`n== $text ==" -ForegroundColor Cyan }

Step "Retry skipped Nifty 500 filings (NBFC taxonomy fix)"
uv run sm ingest nse-universe --index "NIFTY 500" --retry-failed

Step "Retry skipped Smallcap 250 filings"
uv run sm ingest nse-universe --index "NIFTY SMALLCAP 250" --retry-failed

Step "Score India"
uv run sm score --market IN --top 40

Step "US universe: S&P 500 prices + EDGAR"
uv run sm ingest us-universe --period 3y

Step "Score US"
uv run sm score --market US --top 40

Step "Fund universe"
uv run sm ingest mf-universe --limit 400
uv run sm mf-score --top 40

Step "Coverage"
uv run sm coverage
