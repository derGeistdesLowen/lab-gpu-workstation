# Requires Administrator privileges
$ErrorActionPreference = "Stop"

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Error "Please run this script as Administrator."
    exit 1
}

Write-Host "1. Configuring Windows Power settings (Never sleep/hibernate on AC) ..." -ForegroundColor Cyan
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /change disk-timeout-ac 0

Write-Host "2. Configuring Windows Firewall rules (Allow 2201-2220, 8801-8820, 8080 ONLY from Tailscale 100.64.0.0/10) ..." -ForegroundColor Cyan
$ruleNames = @(
    "Lab-Docker-SSH-Tailscale-Allow",
    "Lab-Docker-Jupyter-Tailscale-Allow",
    "Lab-Dashboard-Tailscale-Allow",
    "Lab-Dashboard-WSL-MOTD-Allow",
    "Lab-Docker-Ports-NonTailscale-Block",
    "Lab-Dashboard-NonTailscale-Block"
)
foreach ($r in $ruleNames) {
    Get-NetFirewallRule -DisplayName $r -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue
}

New-NetFirewallRule -DisplayName "Lab-Docker-SSH-Tailscale-Allow" `
    -Direction Inbound -Action Allow -Protocol TCP `
    -LocalPort 2201-2220 -RemoteAddress 100.64.0.0/10 -Profile Any | Out-Null

New-NetFirewallRule -DisplayName "Lab-Docker-Jupyter-Tailscale-Allow" `
    -Direction Inbound -Action Allow -Protocol TCP `
    -LocalPort 8801-8820 -RemoteAddress 100.64.0.0/10 -Profile Any | Out-Null

New-NetFirewallRule -DisplayName "Lab-Dashboard-Tailscale-Allow" `
    -Direction Inbound -Action Allow -Protocol TCP `
    -LocalPort 8080 -RemoteAddress 100.64.0.0/10 -Profile Any | Out-Null

# Allow local WSL2/Docker containers to fetch /api/motd via host.docker.internal:8080
New-NetFirewallRule -DisplayName "Lab-Dashboard-WSL-MOTD-Allow" `
    -Direction Inbound -Action Allow -Protocol TCP `
    -LocalPort 8080 -RemoteAddress 127.0.0.1,192.168.65.0/24 -Profile Any | Out-Null

# Explicitly block non-Tailscale access to 2201-2220 and 8801-8820
New-NetFirewallRule -DisplayName "Lab-Docker-Ports-NonTailscale-Block" `
    -Direction Inbound -Action Block -Protocol TCP `
    -LocalPort 2201-2220,8801-8820 `
    -RemoteAddress "0.0.0.0-100.63.255.255","100.128.0.0-255.255.255.255" -Profile Any | Out-Null

# Block all non-Tailscale / non-Docker-host access to Dashboard 8080
New-NetFirewallRule -DisplayName "Lab-Dashboard-NonTailscale-Block" `
    -Direction Inbound -Action Block -Protocol TCP `
    -LocalPort 8080 `
    -RemoteAddress "0.0.0.0-100.63.255.255","100.128.0.0-126.255.255.255","128.0.0.0-192.168.64.255","192.168.66.0-255.255.255.255" -Profile Any | Out-Null

Write-Host "3. Configuring WSL2 Hyper-V Firewall rules (required for mirrored networking mode) ..." -ForegroundColor Cyan
$wslVmCreatorId = "{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}"
$hvRules = @("Lab-WSL-SSH-Tailscale-Allow", "Lab-WSL-Jupyter-Tailscale-Allow")
foreach ($hr in $hvRules) {
    Get-NetFirewallHyperVRule -DisplayName $hr -ErrorAction SilentlyContinue | Remove-NetFirewallHyperVRule -ErrorAction SilentlyContinue
}

New-NetFirewallHyperVRule -Name "Lab-WSL-SSH-Tailscale-Allow" `
    -DisplayName "Lab-WSL-SSH-Tailscale-Allow" `
    -Direction Inbound -VMCreatorId $wslVmCreatorId -Protocol TCP `
    -LocalPorts 2201-2220 -RemoteAddresses 100.64.0.0/10 -Action Allow | Out-Null

New-NetFirewallHyperVRule -Name "Lab-WSL-Jupyter-Tailscale-Allow" `
    -DisplayName "Lab-WSL-Jupyter-Tailscale-Allow" `
    -Direction Inbound -VMCreatorId $wslVmCreatorId -Protocol TCP `
    -LocalPorts 8801-8820 -RemoteAddresses 100.64.0.0/10 -Action Allow | Out-Null

Write-Host "4. Configuring Tailscale IP -> 127.0.0.1 portproxy for Docker Desktop ports (2201-2220, 8801-8820) ..." -ForegroundColor Cyan
$tsIp = $null
try {
    $tsIp = (tailscale ip -4 2>$null | Select-Object -First 1)
    if ($tsIp) { $tsIp = $tsIp.Trim() }
} catch {}

if ($tsIp) {
    foreach ($p in (2201..2220) + (8801..8820)) {
        netsh interface portproxy delete v4tov4 listenaddress=$tsIp listenport=$p 2>$null | Out-Null
        netsh interface portproxy add v4tov4 listenaddress=$tsIp listenport=$p connectaddress=127.0.0.1 connectport=$p | Out-Null
    }
    Write-Host "Configured portproxy on Tailscale IP $tsIp for ports 2201-2220 and 8801-8820." -ForegroundColor Green
} else {
    Write-Warning "Tailscale IP not detected yet. Sign in to Tailscale and re-run this script to bind portproxy."
}

Write-Host "5. Registering Dashboard & Quota Auto-Mount on Windows Logon ..." -ForegroundColor Cyan
$taskName = "Lab-Workstation-Dashboard"
$startScript = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "dashboard\start-dashboard.ps1"
if (Test-Path $startScript) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-WindowStyle Hidden -ExecutionPolicy Bypass -File `"$startScript`""
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Seconds 0)
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Description "Starts Lab Workstation Management Dashboard and auto-mounts hard-quota disks" | Out-Null
    Write-Host "Registered startup task: $taskName" -ForegroundColor Green
}

Write-Host "Firewall, power, and autostart settings configured successfully." -ForegroundColor Green
