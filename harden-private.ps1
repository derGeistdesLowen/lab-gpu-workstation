param(
    [string]$TargetPath = "C:\private"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $TargetPath)) {
    Write-Error "Path not found: $TargetPath"
    exit 1
}

$currentUser = "$env:USERDOMAIN\$env:USERNAME"
Write-Host "Hardening NTFS permissions on $TargetPath for $currentUser ..." -ForegroundColor Cyan

# Disable inheritance, copy existing ACEs, then grant only current user, SYSTEM, Administrators and remove Users / Authenticated Users / Everyone
icacls $TargetPath /inheritance:d
icacls $TargetPath /remove:g "Users" "BUILTIN\Users" "Authenticated Users" "Everyone" 2>$null
icacls $TargetPath /grant:r "${currentUser}:(OI)(CI)F" "SYSTEM:(OI)(CI)F" "Administrators:(OI)(CI)F"

Write-Host ""
Write-Host "Updated ACL for ${TargetPath}:" -ForegroundColor Green
icacls $TargetPath
