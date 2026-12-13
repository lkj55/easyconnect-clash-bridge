#!/usr/bin/env bash
# 装一个网页版 VNC，用来在浏览器里登录 EasyConnect（第一次登录/掉线重登都需要图形界面）
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m venv venv
./venv/bin/pip -q install websockify
[ -d novnc ] || git clone --depth 1 -q https://github.com/novnc/noVNC.git novnc

nohup ./venv/bin/websockify --web novnc 127.0.0.1:6080 127.0.0.1:5901 \
  > /tmp/ec-novnc.log 2>&1 &

sleep 1
echo "打开 http://127.0.0.1:6080/vnc.html ，密码是 .env 里的 VNC_PASSWORD"
