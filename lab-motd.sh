#!/usr/bin/env bash
# Interactive SSH login banner showing live workstation GPU/RAM/status & personal disk quota
case $- in
    *i*) ;;
    *) return 0 2>/dev/null || exit 0 ;;
esac

# Avoid printing twice in nested subshells
[ -n "${_LAB_MOTD_SHOWN:-}" ] && return 0 2>/dev/null || true
export _LAB_MOTD_SHOWN=1

MOTD_OUT=$(curl -fsS --max-time 1.2 http://host.docker.internal:8080/api/motd 2>/dev/null || true)
DISK_LINE=$(df -h /workspace 2>/dev/null | awk 'NR==2 {printf "%s / %s (%s used, %s free)", $3, $2, $5, $4}')

echo ""
echo "================================================================"
if [ -n "$MOTD_OUT" ]; then
    echo "$MOTD_OUT"
else
    echo "  Lab Compute Container ($(hostname))"
    echo "  (Status dashboard unreachable - check with nvidia-smi)"
fi
if [ -n "$DISK_LINE" ]; then
    echo "  My Disk (/workspace): $DISK_LINE"
fi
echo "================================================================"
echo ""
