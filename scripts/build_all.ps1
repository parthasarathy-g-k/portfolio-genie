# Build the full research universe: niche, India fundamentals, startup list.
#
# Run after the Nifty 500 price backfill. Every step is resumable, and DuckDB
# allows one writer, so the steps run one after another.
#
#   powershell -ExecutionPolicy Bypass -File scripts\build_all.ps1

$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Step($text) { Write-Host "`n== $text ==" -ForegroundColor Cyan }

Step "Niche constituents"
uv run sm ingest constituents --index "NIFTY MIDCAP 150"
uv run sm ingest constituents --index "NIFTY SMALLCAP 250"

Step "Niche prices"
uv run python scripts\ingest_universe_prices.py "NIFTY MIDCAP 150" 3y IN
uv run python scripts\ingest_universe_prices.py "NIFTY SMALLCAP 250" 3y IN

Step "Ind-AS fundamentals: Nifty 500"
uv run sm ingest nse-universe --index "NIFTY 500"

Step "Ind-AS fundamentals: Smallcap 250 (niche depth)"
uv run sm ingest nse-universe --index "NIFTY SMALLCAP 250"

Step "Startup list"
uv run sm import startup-list

Step "Score"
uv run sm score --market IN --top 40

Step "Coverage"
uv run sm coverage
