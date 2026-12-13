#!/usr/bin/env bash
# 一键启动：EasyConnect 容器 + socks5 局域网转发 + 配置下载服务。重复执行安全。
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

CONTAINER="${CONTAINER:-ec}"
RELAY_PORT="${RELAY_PORT:-10800}"
SOCKS_PORT="${SOCKS_PORT:-1080}"
HTTP_PORT="${HTTP_PORT:-8001}"

echo "== 1/3 启动容器 $CONTAINER"
if docker compose version >/dev/null 2>&1; then
  docker compose up -d
elif docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  docker start "$CONTAINER" >/dev/null
else
  docker run -d --name "$CONTAINER" --restart unless-stopped \
    --device /dev/net/tun --cap-add NET_ADMIN \
    -e "PASSWORD=${VNC_PASSWORD:-changeme}" -e URLWIN=1 \
    -v "$PWD/ecdata:/root" \
    -p "127.0.0.1:5901:5901" -p "127.0.0.1:${SOCKS_PORT}:1080" -p "127.0.0.1:8888:8888" \
    "${EC_IMAGE:-hagb/docker-easyconnect:7.6.7}" >/dev/null
fi

echo "== 2/3 socks5 转发 0.0.0.0:${RELAY_PORT} -> 127.0.0.1:${SOCKS_PORT}"
if ! pgrep -f "[$]PWD/scripts/relay.py" >/dev/null 2>&1; then
  nohup python3 scripts/relay.py \
    --listen "0.0.0.0:${RELAY_PORT}" --target "127.0.0.1:${SOCKS_PORT}" \
    > /tmp/ec-relay.log 2>&1 &
fi

echo "== 3/3 配置下载服务 :${HTTP_PORT}"
if ! pgrep -f "[h]ttp.server ${HTTP_PORT}" >/dev/null 2>&1; then
  nohup python3 -m http.server "${HTTP_PORT}" --bind 0.0.0.0 --directory "$PWD" \
    > /tmp/ec-http.log 2>&1 &
fi

sleep 1
IP=$(ip -4 -o addr show dev "$(ip route show default | awk '{print $5; exit}')" | awk '{print $4}' | cut -d/ -f1 | head -1)
cat <<EOF

就绪
  socks5   : 127.0.0.1:${RELAY_PORT}   /  ${IP}:${RELAY_PORT}
  配置     : http://${IP}:${HTTP_PORT}/campus-clash.yaml
  登录界面 : 见 docs/troubleshooting.md 的 noVNC 一节（首次登录必须用图形界面）

下一步：
  1. 登录（第一次）
  2. python3 scripts/gen_config.py --vpn-host "\${VPN_HOST}"
  3. 把生成的 campus-clash.yaml 导入 Clash
EOF
