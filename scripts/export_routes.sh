#!/usr/bin/env bash
# 从容器里导出 EasyConnect 实际转发的路由（默认网卡 tun0）
set -euo pipefail
CONTAINER="${CONTAINER:-ec}"
DEVICE="${DEVICE:-tun0}"
OUT="${1:-routes.txt}"

docker exec "$CONTAINER" ip route | grep " dev $DEVICE " | awk '{print $1}' | sort -u > "$OUT"
echo "$(wc -l < "$OUT") routes -> $OUT"
echo "提示：这个文件含你所在学校的内网/资源网段，已在 .gitignore 里，不要提交。"
