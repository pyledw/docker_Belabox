$ErrorActionPreference = "Stop"
Write-Host "Uninstalling Belabox Windows Port..." -ForegroundColor Cyan

# Stop Processes
Write-Host "Stopping any running servers..."
Stop-Process -Name "python" -ErrorAction SilentlyContinue
Stop-Process -Name "mediamtx" -ErrorAction SilentlyContinue
Stop-Process -Name "srtla_rec" -ErrorAction SilentlyContinue

# Remove bin folder
$binDir = Join-Path $PSScriptRoot "bin"
if (Test-Path $binDir) {
    Write-Host "Removing downloaded binaries..."
    Remove-Item -Recurse -Force $binDir
}

# Remove logs
$logsDir = Join-Path $PSScriptRoot "logs"
if (Test-Path $logsDir) {
    Write-Host "Removing logs..."
    Remove-Item -Recurse -Force $logsDir
    New-Item -ItemType Directory -Path $logsDir | Out-Null
}

# Remove config
$portFile = Join-Path $PSScriptRoot ".web_port"
if (Test-Path $portFile) { Remove-Item $portFile }

Write-Host "Uninstallation Complete!" -ForegroundColor Green
