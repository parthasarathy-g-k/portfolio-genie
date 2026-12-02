# Daily job: market data, then holdings refresh.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)

uv run sm daily
uv run sm refresh
