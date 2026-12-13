#!/usr/bin/env python3
"""把只绑在 127.0.0.1 的 socks5 转发到局域网，供手机等其他设备使用。

EasyConnect 只提供 TCP 转发，所以这里也只做 TCP。

    python3 relay.py --listen 0.0.0.0:10800 --target 127.0.0.1:1080
"""
from __future__ import annotations

import argparse
import socket
import threading


def pump(src: socket.socket, dst: socket.socket) -> None:
    try:
        while True:
            chunk = src.recv(65536)
            if not chunk:
                break
            dst.sendall(chunk)
    except OSError:
        pass
    finally:
        for sock in (src, dst):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


def serve(client: socket.socket, target: tuple[str, int]) -> None:
    try:
        upstream = socket.create_connection(target, timeout=10)
    except OSError:
        client.close()
        return
    client.settimeout(None)
    upstream.settimeout(None)
    threading.Thread(target=pump, args=(client, upstream), daemon=True).start()
    threading.Thread(target=pump, args=(upstream, client), daemon=True).start()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", default="0.0.0.0:10800",
                    help="对外监听地址，默认 0.0.0.0:10800；只想本机用就写 127.0.0.1:10800")
    ap.add_argument("--target", default="127.0.0.1:1080", help="容器暴露的 socks5")
    args = ap.parse_args()

    host, port = args.listen.rsplit(":", 1)
    t_host, t_port = args.target.rsplit(":", 1)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, int(port)))
    srv.listen(128)
    print(f"relay {host}:{port} -> {t_host}:{t_port}", flush=True)
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=serve, args=(conn, (t_host, int(t_port))), daemon=True).start()


if __name__ == "__main__":
    main()
