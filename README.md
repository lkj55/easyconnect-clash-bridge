# EasyConnect → Clash Bridge

把深信服（Sangfor）EasyConnect 的 SSL VPN 变成一个 **Clash / mihomo 可以用的 socks5 节点**，
让你用 Clash 的分流规则管理校园网访问，而不是被官方客户端接管整台机器的路由。

> 只用于本人账号访问本人有权访问的资源。不绕过审计，不共享账号。

## 为什么不能"写好配置用 URL 导入 Clash"

Clash / mihomo 认的是标准协议：HTTP、SOCKS5、VMess、Trojan、Shadowsocks、Hysteria……
EasyConnect 是深信服的**私有** SSL VPN（私有登录流程 + 私有 TLS 隧道 + 网关侧下发路由），
没有任何开源内核实现了它。

所以订阅 URL 只能**分发配置**，不可能**产生隧道**。无论 YAML 怎么写，Clash 都连不上校园网关。

可行的做法是：让官方客户端在一个隔离的容器里跑，只把它暴露的 socks5 端口交给 Clash：

```
   Clash / mihomo                Docker 容器                   校园网关
  ┌──────────────┐   socks5   ┌──────────────────┐  私有隧道  ┌────────────┐
  │ 你的分流规则  │ ─────────► │ EasyConnect 客户端 │ ────────► │ SSL VPN    │
  │ 校园流量→节点 │ 127.0.0.1  │  (官方 deb 包)    │  tun0     │  Gateway   │
  └──────────────┘   :1080    └──────────────────┘           └────────────┘
         ▲
         │ 订阅 URL 只负责把这份 YAML 分发到各设备
```

好处：客户端残留、驱动、CA 劫持、系统路由污染全部被隔离在容器里，删掉容器就干净了。

## 前提

- Linux 或 WSL2 上有 Docker，`/dev/net/tun` 存在（`ls /dev/net/tun`）
- 能跑 `--device /dev/net/tun --cap-add NET_ADMIN` 的容器
- 一个能登录的校园 VPN 账号

> 本项目用 [hagb/docker-easyconnect](https://github.com/Hagb/docker-easyconnect) 提供的镜像。
> 如果学校已经换成了 aTrust 零信任客户端，需要用 `hagb/docker-atrust`，本项目的规则生成部分也适用。

## 快速开始

```bash
git clone <this-repo> && cd easyconnect-clash-bridge
cp .env.example .env
$EDITOR .env        # 填 VPN_HOST（你的网关域名）和 VNC_PASSWORD

bash scripts/start.sh          # 起容器 + socks5 转发 + noVNC + 配置下载服务
```

第一次要登录：

1. 浏览器打开 `http://127.0.0.1:6080/vnc.html`，密码是 `.env` 里的 `VNC_PASSWORD`
2. 填网关地址、账号密码，勾 Remember me，登录
3. 登录成功后容器里会出现 `tun0`：`docker exec <container> ip route`

然后生成 Clash 配置：

```bash
python3 scripts/gen_config.py --vpn-host "$VPN_HOST"
# 默认读容器路由表，输出 campus-clash.yaml
```

把它导入 Clash：电脑上用「新建远程配置」指向
`http://127.0.0.1:8001/campus-clash.yaml`，或直接导入本地文件。

## 规则从哪来（关键设计）

登录后网关会把自己的路由白名单压进容器：通常是 `10.0.0.0/8` 全量，加上一堆
`/32`、`/27` 的公网段（学校买的数据库、CDN、专线资源）。**官方客户端转发的就是这些**。

所以生成脚本不是自己猜网段，而是把 `docker exec <c> ip route | grep ' dev tun0 '`
原样翻译成 `IP-CIDR` 规则。这样 Clash 的分流范围和官方客户端完全一致，
也不会误伤你家里的局域网。

另外两个必须处理的坑：

1. **域名优先于 IP 规则。** 很多高校的域名（`*.edu.cn`）在双栈网络下优先解析成 IPv6，
   而 EasyConnect 隧道**只有 IPv4**。只写 IP 规则会导致"域名解析到 v6、隧道里没 v6、直接超时"。
   所以配置里对校园域名用 `DOMAIN-SUFFIX` 强制走节点，让远端解析。
2. **登录网关必须 DIRECT。** 否则 Clash 会把登录流量塞回隧道，形成环路。

## 手机共享

隧道跑在你的电脑上，手机只是"蹭"这台电脑。同一局域网内：

- 手机 Clash 加一个 socks5 节点 `<电脑IP>:10800`
- 学校域名和 `10.0.0.0/8` 走这个节点，其余 DIRECT

生成脚本会同时输出两个节点（`*-Local` = 127.0.0.1，`*-LAN` = 局域网 IP），
放进一个 fallback 组：电脑自动选 Local，手机因 127.0.0.1 不可用自动落到 LAN，
两边共用同一份订阅。

**WSL 用户注意**：mirrored 网络模式下，WSL 的监听端口在 Windows 上只有 `127.0.0.1`
可见，局域网访问不到，需要 `netsh portproxy` 转一层。见
[docs/wsl-windows.md](docs/wsl-windows.md)。

## 已知限制

| 限制 | 说明 |
|---|---|
| 无 UDP | EasyConnect 不提供 UDP 中继，节点必须 `udp: false`，DNS 交给远端解析 |
| 依赖常开设备 | 隧道在容器里，电脑关机/睡眠就断；手机在外网也用不了 |
| 并发终端 | 部分学校限制同账号终端数，容器算一台，多设备登录会被踢 |
| 网关配置会变 | 学校调整资源后路由表会变，重跑 `gen_config.py` 并更新订阅 |
| 无认证 socks5 | 默认只绑 127.0.0.1。暴露到局域网前确认网络可信，**不要映射到公网** |

## 常见问题

见 [docs/troubleshooting.md](docs/troubleshooting.md)：502 拉取订阅失败、
局域网端口不通、登录后 `tun0` 不出现、隧道断了怎么重登。

## License

MIT
