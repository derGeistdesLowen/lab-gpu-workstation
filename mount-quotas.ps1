# Auto-mount all sparse ext4 hard-quota disks inside Docker Desktop WSL2 VM
# Safe and idempotent to run on boot or anytime
$ErrorActionPreference = "Stop"

$script = @'
mkdir -p /var/lib/docker/lab-quotas /var/lib/docker/lab-mounts
for img in /var/lib/docker/lab-quotas/*.img; do
  [ -f "$img" ] || continue
  name=$(basename "$img" .img)
  mnt="/var/lib/docker/lab-mounts/$name"
  mkdir -p "$mnt"
  if ! mountpoint -q "$mnt" 2>/dev/null; then
    mount -o loop "$img" "$mnt"
    echo "NEW_MOUNT:$name"
  else
    echo "ALREADY_MOUNTED:$name"
  fi
done
'@

$script = $script -replace "`r`n", "`n"
$out = docker run --rm --privileged --pid=host alpine nsenter -t 1 -m -- sh -c $script

foreach ($line in $out) {
    if ($line -match '^NEW_MOUNT:(.+)$') {
        $u = $Matches[1].Trim()
        $cname = "lab-$u"
        $exists = docker ps -a --filter "name=^/${cname}$" --format "{{.Names}}"
        if ($exists -eq $cname) {
            Write-Host "Restarting container $cname to bind newly mounted quota disk..." -ForegroundColor Cyan
            docker restart $cname | Out-Null
        }
    }
}
Write-Output $out
