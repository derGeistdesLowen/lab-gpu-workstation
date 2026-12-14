param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-z0-9_-]+$')]
    [string]$Name,

    [Parameter(Mandatory = $true)]
    [ValidateRange(2201, 2220)]
    [int]$SshPort,

    [int]$JupyterPort = 0,
    [int]$DiskQuotaGB = 200,
    [string]$Password = "",
    [string]$PublicKey = "",
    [string]$Cpus = "8",
    [string]$Memory = "16g",
    [string]$ShmSize = "8g",
    [string]$Image = "lab-autodl:latest"
)

$ErrorActionPreference = "Stop"

if ($JupyterPort -eq 0) {
    $JupyterPort = 8800 + ($SshPort - 2200)
}

if ([string]::IsNullOrWhiteSpace($Password)) {
    $chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789@#%"
    $Password = -join ((1..14) | ForEach-Object { $chars[(Get-Random -Maximum $chars.Length)] })
}

$sharedDir = "C:\Public\shared_datasets"
$containerName = "lab-$Name"

New-Item -ItemType Directory -Force -Path $sharedDir | Out-Null

# Check if container already exists
$existing = docker ps -a --filter "name=^/${containerName}$" --format "{{.Names}}"
if ($existing -eq $containerName) {
    Write-Error "Container '$containerName' already exists. Remove it first with remove-user.ps1 -Name $Name"
    exit 1
}

# Create & mount sparse ext4 hard-quota volume inside Docker Desktop WSL2 VM (native ext4 speed)
Write-Host "Preparing ${DiskQuotaGB}GB native ext4 hard-quota disk for '$Name' ..." -ForegroundColor Cyan
$quotaCmd = "mkdir -p /var/lib/docker/lab-quotas /var/lib/docker/lab-mounts/$Name; " +
            "if [ ! -f /var/lib/docker/lab-quotas/$Name.img ]; then " +
            "  truncate -s ${DiskQuotaGB}G /var/lib/docker/lab-quotas/$Name.img && " +
            "  mkfs.ext4 -q -F /var/lib/docker/lab-quotas/$Name.img; " +
            "fi; " +
            "if ! mountpoint -q /var/lib/docker/lab-mounts/$Name 2>/dev/null; then " +
            "  mount -o loop /var/lib/docker/lab-quotas/$Name.img /var/lib/docker/lab-mounts/$Name; " +
            "fi"

docker run --rm --privileged --pid=host alpine nsenter -t 1 -m -- sh -c $quotaCmd
if ($LASTEXITCODE -ne 0) {
    Write-Error "Failed to create or mount hard-quota ext4 disk for $Name"
    exit 1
}

$dockerArgs = @(
    "run", "-d",
    "--name", $containerName,
    "--hostname", $containerName,
    "--restart", "unless-stopped",
    "--add-host", "host.docker.internal:host-gateway",
    "--gpus", "all",
    "--cpus", $Cpus,
    "--memory", $Memory,
    "--shm-size", $ShmSize,
    "-p", "${SshPort}:22",
    "-p", "${JupyterPort}:8888",
    "-e", "ROOT_PASSWORD=$Password",
    "-v", "/var/lib/docker/lab-mounts/${Name}:/workspace",
    "-v", "${sharedDir}:/datasets:ro"
)

if (-not [string]::IsNullOrWhiteSpace($PublicKey)) {
    $dockerArgs += @("-e", "SSH_PUBLIC_KEY=$PublicKey")
}

$dockerArgs += $Image

Write-Host "Starting container $containerName ..." -ForegroundColor Cyan
& docker @dockerArgs | Out-Null

$tsIp = "<Tailscale_IP>"
try {
    $ipOut = (tailscale ip -4 2>$null | Select-Object -First 1)
    if ($ipOut) { $tsIp = $ipOut.Trim() }
} catch {}

Write-Host ""
Write-Host "==========================================" -ForegroundColor Green
Write-Host " Container created: $containerName" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Green
Write-Host "SSH Command   : ssh root@$tsIp -p $SshPort"
Write-Host "Root Password : $Password"
Write-Host "Workspace     : /workspace (${DiskQuotaGB}GB hard-quota native ext4 SSD)"
Write-Host "Shared Data   : /datasets (read-only)"
Write-Host "Status Page   : http://${tsIp}:8080/status"
Write-Host "Jupyter Port  : $JupyterPort  (run: jupyter lab --ip=0.0.0.0 --port=8888 --allow-root --no-browser)"
Write-Host "Limits        : CPUs=$Cpus, Memory=$Memory, Shm=$ShmSize, Disk=${DiskQuotaGB}GB"
Write-Host ""
Write-Host "VS Code Remote-SSH (~/.ssh/config):" -ForegroundColor Yellow
Write-Host "Host lab-$Name"
Write-Host "    HostName $tsIp"
Write-Host "    Port $SshPort"
Write-Host "    User root"
Write-Host "==========================================" -ForegroundColor Green
