$ErrorActionPreference = "Stop"

trap {
    Write-Host "`nAn error occurred:`n$_" -ForegroundColor Red
    Read-Host "Press Enter to exit..."
    exit
}

Write-Host "Installing Belabox Windows Port..." -ForegroundColor Cyan

# 1. Check/Install Python
if (!(Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "Python not found. Installing via winget..."
    winget install Python.Python.3.11 --silent --accept-package-agreements --accept-source-agreements
}

# 2. Check/Install FFmpeg
if (!(Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host "FFmpeg not found. Installing via winget..."
    winget install Gyan.FFmpeg --silent --accept-package-agreements --accept-source-agreements
}

# 3. Check/Install GStreamer
if (!(Get-Command gst-launch-1.0 -ErrorAction SilentlyContinue)) {
    Write-Host "GStreamer not found. Downloading and installing..."
    $gstreamerMsi = Join-Path $env:TEMP "gstreamer.msi"
    Write-Host "Downloading..."
    (New-Object System.Net.WebClient).DownloadFile("https://gstreamer.freedesktop.org/data/pkg/windows/1.24.13/msvc/gstreamer-1.0-msvc-x86_64-1.24.13.msi", $gstreamerMsi)
    Write-Host "Installing silently..."
    Start-Process msiexec.exe -Wait -ArgumentList "/i `"$gstreamerMsi`" /qn /norestart ADDLOCAL=ALL"
}

# 4. Download SRTLA Rec
$binDir = Join-Path $PSScriptRoot "bin"
if (!(Test-Path $binDir)) { New-Item -ItemType Directory -Path $binDir | Out-Null }

$srtlaExe = Join-Path $binDir "srtla_rec.exe"
if (!(Test-Path $srtlaExe)) {
    Write-Host "Downloading srtla_rec.exe..."
    Invoke-RestMethod -Uri "https://github.com/manueldev/srtla-windows/releases/download/v-test-1/srtla_rec.exe" -OutFile $srtlaExe
}

# 5. Download MediaMTX
$mediamtxExe = Join-Path $binDir "mediamtx.exe"
if (!(Test-Path $mediamtxExe)) {
    Write-Host "Downloading MediaMTX..."
    $zipPath = Join-Path $binDir "mediamtx.zip"
    Invoke-RestMethod -Uri "https://github.com/bluenviron/mediamtx/releases/download/v1.19.2/mediamtx_v1.19.2_windows_amd64.zip" -OutFile $zipPath
    Expand-Archive -Path $zipPath -DestinationPath $binDir -Force
    Remove-Item $zipPath
}

# 6. Python Requirements
Write-Host "Installing Python requirements..."
python -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")

# 7. Prompt for Port
$port = Read-Host "Enter port for Web Interface (Default 8080)"
if ([string]::IsNullOrWhiteSpace($port)) {
    $port = "8080"
}
Set-Content -Path (Join-Path $PSScriptRoot ".web_port") -Value $port

Write-Host "Installation Complete! Starting Server..." -ForegroundColor Green
Start-Process "http://localhost:$port"
python (Join-Path $PSScriptRoot "app.py")
