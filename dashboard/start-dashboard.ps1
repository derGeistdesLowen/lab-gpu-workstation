# Start the Lab Workstation Management Dashboard silently in background
$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$serverPy = Join-Path $scriptDir "server.py"

# Locate Python 3.12+ executable (skip WindowsApps Store stub)
$candidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python312\pythonw.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python313\pythonw.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
    "C:\Program Files\Python312\pythonw.exe",
    "C:\Program Files\Python312\python.exe"
)
$pyExe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $pyExe) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { $pyExe = $cmd.Source }
}
if (-not $pyExe) {
    Write-Error "Python 3 not found. Install via: winget install -e --id Python.Python.312"
    exit 1
}

# Stop existing dashboard instance if running
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*dashboard\server.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Start-Process -FilePath $pyExe -ArgumentList "`"$serverPy`"" -WindowStyle Hidden
Write-Host "Lab Workstation Dashboard started using $pyExe" -ForegroundColor Green
Write-Host "  Admin UI (local only) : http://127.0.0.1:8080" -ForegroundColor Cyan
Write-Host "  Status Page (Tailscale): http://$(tailscale ip -4 2>$null | Select-Object -First 1):8080/status" -ForegroundColor Cyan
