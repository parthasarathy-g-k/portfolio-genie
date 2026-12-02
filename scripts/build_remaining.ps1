# Populate the four thin dimensions.
#
#   powershell -ExecutionPolicy Bypass -File scripts\build_remaining.ps1
#
# Every step is resumable: already-fetched symbols are skipped.

$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Step($text) { Write-Host "`n== $text ==" -ForegroundColor Cyan }

Step "News + sentiment: Nifty 500"
uv run sm ingest news-universe --index "NIFTY 500" --days 7

Step "US congressional trades: S&P 500"
uv run sm ingest congress-universe --index "S&P 500"

Step "US federal awards: S&P 500"
uv run sm ingest awards-universe --years 3

Step "Delivery percentage: 60 sessions"
uv run sm ingest bhavcopy-range --days 60

Step "Summary"
uv run sm status
