#!/usr/bin/env python3
"""根据 EasyConnect 容器里的路由表生成 Clash / mihomo 配置。

设计要点：
  1. 规则不靠猜，直接把容器里 `ip route` 中走 tun 的网段翻译成 IP-CIDR，
     这样 Clash 的分流范围和官方客户端完全一致。
  2. 校园域名用 DOMAIN-SUFFIX 强制走节点。双栈网络下这些域名常解析成 IPv6，
     而 EasyConnect 隧道只有 IPv4，靠 IP 规则会漏。
  3. 登录网关必须 DIRECT，否则登录流量被塞回隧道形成环路。

用法：
    python3 gen_config.py --vpn-host vpn.example.edu.cn
    python3 gen_config.py --vpn-host vpn.example.edu.cn --routes-file routes.txt \\
        --healthcheck http://10.1.2.3/
"""
from __future__ import annotations

import argparse
import ipaddress
import pathlib
import subprocess
import sys

GROUP = "CAMPUS"
DEFAULT_CIDR = "10.0.0.0/8"


def sh(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    except FileNotFoundError:
        sys.exit(f"找不到命令: {cmd[0]}")
    except subprocess.CalledProcessError as exc:
        sys.exit(f"命令失败: {' '.join(cmd)}\n{exc.stderr}")


def detect_lan_ip() -> str:
    """取默认路由出口网卡的 IP。直接扫所有 global 地址会拿到 WSL 的 lo 地址或 docker 网桥。"""
    dev = None
    for line in sh(["ip", "route", "show", "default"]).splitlines():
        parts = line.split()
        if "dev" in parts:
            dev = parts[parts.index("dev") + 1]
            break
    if dev:
        for line in sh(["ip", "-4", "-o", "addr", "show", "dev", dev]).splitlines():
            parts = line.split()
            if "inet" in parts:
                return parts[parts.index("inet") + 1].split("/")[0]
    return "127.0.0.1"


def read_routes(container: str, routes_file: str | None, device: str):
    text = pathlib.Path(routes_file).read_text() if routes_file else \
        sh(["docker", "exec", container, "ip", "route"])

    nets = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "dev" and parts[2] == device and parts[0] != "default":
            try:
                nets.append(ipaddress.ip_network(parts[0], strict=False))
            except ValueError:
                continue
    if not nets:
        sys.exit(f"没读到任何走 {device} 的路由。确认 EasyConnect 已经登录成功"
                 f"（docker exec {container} ip route）")
    return nets


def derive_suffix(host: str) -> str:
    parts = host.split(".")
    if parts[-2:] == ["edu", "cn"] and len(parts) >= 3:
        return ".".join(parts[-3:])
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


def build_rules(vpn_host: str, suffix: str, nets) -> list[str]:
    rules = [
        f"DOMAIN,{vpn_host},DIRECT",
        f"DOMAIN-SUFFIX,{suffix},{GROUP}",
    ]

    whole = ipaddress.ip_network(DEFAULT_CIDR)
    inside = [n for n in nets if n.subnet_of(whole)]
    covered = sum(n.num_addresses for n in inside) >= whole.num_addresses - 2
    rest = [n for n in nets if not n.subnet_of(whole)]

    if covered:
        rules.append(f"IP-CIDR,{DEFAULT_CIDR},{GROUP},no-resolve")
    rules += [f"IP-CIDR,{n},{GROUP},no-resolve" for n in ipaddress.collapse_addresses(rest)]
    rules.append("MATCH,DIRECT")
    return rules


def yaml_dump(obj, indent: int = 0) -> str:
    """够用就好的 YAML 输出，避免额外依赖。"""
    pad = "  " * indent
    out: list[str] = []

    def scalar(value) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (int, float)):
            return str(value)
        text = str(value)
        plain = (
            text in {"DIRECT", "REJECT"}
            or text.replace(".", "").replace("/", "").replace("-", "").isdigit()
            or all(c.isalnum() or c in "-_.:@" for c in text)
        )
        return text if plain else '"' + text.replace('"', '\\"') + '"'

    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, (dict, list)):
                out.append(f"{pad}{key}:")
                out.append(yaml_dump(value, indent + 1))
            else:
                out.append(f"{pad}{key}: {scalar(value)}")
    else:
        for item in obj:
            if isinstance(item, dict):
                rows = list(item.items())
                first_key, first_val = rows[0]
                out.append(f"{pad}- {first_key}: {scalar(first_val)}")
                for key, value in rows[1:]:
                    if isinstance(value, list):
                        rendered = ", ".join(scalar(v) for v in value)
                        out.append(f"{pad}  {key}: [{rendered}]")
                    else:
                        out.append(f"{pad}  {key}: {scalar(value)}")
            else:
                out.append(f"{pad}- {scalar(item)}")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vpn-host", required=True, help="VPN 网关域名，如 vpn.example.edu.cn")
    ap.add_argument("--domain-suffix", help="强制走隧道的域名后缀，默认从 --vpn-host 推导")
    ap.add_argument("--container", default="ec")
    ap.add_argument("--routes-file", help="不读容器，改读这个文件（export_routes.sh 的输出）")
    ap.add_argument("--device", default="tun0", help="EasyConnect 建立的网卡名")
    ap.add_argument("--lan-ip", help="局域网 IP，默认自动探测")
    ap.add_argument("--relay-port", type=int, default=10800)
    ap.add_argument("--mixed-port", type=int, default=7892)
    ap.add_argument("--healthcheck", default="https://www.baidu.com/favicon.ico",
                    help="健康检查 URL。想看隧道是否真的活着，就填一个只有隧道能访问的校内地址")
    ap.add_argument("--out", default="campus-clash.yaml")
    ap.add_argument("--merge-out", default="campus-verge-merge.yaml")
    args = ap.parse_args()

    suffix = args.domain_suffix or derive_suffix(args.vpn_host)
    lan_ip = args.lan_ip or detect_lan_ip()
    nets = read_routes(args.container, args.routes_file, args.device)
    rules = build_rules(args.vpn_host, suffix, nets)

    proxies = [
        {"name": f"{GROUP}-LAN", "type": "socks5", "server": lan_ip,
         "port": args.relay_port, "udp": False},
        {"name": f"{GROUP}-Local", "type": "socks5", "server": "127.0.0.1",
         "port": args.relay_port, "udp": False},
    ]
    group = {
        "name": GROUP,
        "type": "fallback",
        # 电脑上 Local 通、LAN 不通；手机上反过来。fallback 会自动跳过探测失败的，
        # 所以同一份订阅两边都能用。
        "proxies": [f"{GROUP}-Local", f"{GROUP}-LAN", "DIRECT"],
        "url": args.healthcheck,
        "interval": 300,
    }

    full = {
        "mixed-port": args.mixed_port,
        "allow-lan": True,
        "mode": "rule",
        "log-level": "info",
        "external-controller": "127.0.0.1:9092",
        "dns": {
            "enable": True,
            "ipv6": False,
            "enhanced-mode": "fake-ip",
            "fake-ip-range": "198.18.0.1/16",
            "nameserver": ["223.5.5.5", "119.29.29.29"],
        },
        "proxies": proxies,
        "proxy-groups": [group],
        "rules": rules,
    }

    header = (
        "# 由 gen_config.py 自动生成，请勿手工维护。\n"
        f"# 网关: {args.vpn_host}   域名后缀: {suffix}\n"
        f"# socks5: {lan_ip}:{args.relay_port} / 127.0.0.1:{args.relay_port}\n"
        f"# 规则数: {len(rules)}（隧道内网段 {len(nets)} 条，合并后见下）\n\n"
    )
    pathlib.Path(args.out).write_text(header + yaml_dump(full) + "\n")

    merge = {
        "prepend-proxies": proxies,
        "prepend-proxy-groups": [group],
        "prepend-rules": rules[:-1],
    }
    pathlib.Path(args.merge_out).write_text(
        "# Clash Verge Rev 的 Merge / 全局扩展配置片段：挂在自己的订阅上，更新不会被冲掉\n\n"
        + yaml_dump(merge) + "\n"
    )

    print(f"网关 {args.vpn_host}  域名后缀 {suffix}")
    print(f"路由 {len(nets)} 条 -> 规则 {len(rules)} 条")
    print(f"输出 {args.out} / {args.merge_out}")


if __name__ == "__main__":
    main()
