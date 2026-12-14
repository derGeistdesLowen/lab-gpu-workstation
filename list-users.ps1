Write-Host "=== Active Lab Compute Containers ===" -ForegroundColor Cyan
docker ps -a --filter "name=^/lab-" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
Write-Host ""
Write-Host "=== GPU Status ===" -ForegroundColor Cyan
nvidia-smi --query-gpu=index,name,utilization.gpu,memory.used,memory.total --format=csv
