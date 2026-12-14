param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-z0-9_-]+$')]
    [string]$Name,
    [switch]$DeleteData
)

$ErrorActionPreference = "Stop"
$containerName = "lab-$Name"

Write-Host "Stopping and removing container $containerName ..." -ForegroundColor Yellow
docker rm -f $containerName 2>$null | Out-Null

if ($DeleteData) {
    Write-Host "Unmounting and deleting hard-quota ext4 disk for '$Name' ..." -ForegroundColor Red
    $cleanCmd = "if mountpoint -q /var/lib/docker/lab-mounts/$Name 2>/dev/null; then umount /var/lib/docker/lab-mounts/$Name; fi; " +
                "rmdir /var/lib/docker/lab-mounts/$Name 2>/dev/null || true; " +
                "rm -f /var/lib/docker/lab-quotas/$Name.img"
    docker run --rm --privileged --pid=host alpine nsenter -t 1 -m -- sh -c $cleanCmd
    Write-Host "Quota disk deleted." -ForegroundColor Red
} else {
    Write-Host "Quota disk preserved at /var/lib/docker/lab-quotas/$Name.img (re-attached automatically if recreated)." -ForegroundColor Green
}
