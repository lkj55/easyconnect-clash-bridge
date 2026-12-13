# WSL2 + Windows：端口和导入

## 关键事实：WSL 的监听端口在 Windows 上只有 127.0.0.1 可见

mirrored 网络模式下（`.wslconfig` 里 `networkingMode=mirrored`），WSL 里绑 `0.0.0.0`
的监听端口，在 Windows 侧**只能用 127.0.0.1 访问**，用本机的局域网 IP（例如
`192.168.1.x`）连是超时的——Windows 的 `netstat` 里甚至看不到这个监听。

实测：

```
WSL 内   curl 127.0.0.1:8001        -> 200
WSL 内   curl 192.168.1.x:8001      -> 200
Windows  Test-NetConnection 127.0.0.1  -Port 8001 -> True
Windows  Test-NetConnection 192.168.1.x -Port 8001 -> False（超时）
```

后果有两个：

1. Clash Verge 新建远程订阅时填 `http://192.168.1.x:8001/...` 会失败。它的表现很迷惑：
   直连超时后会**回退成"用 Clash 代理创建"**，请求进了本机 Clash，被规则丢给机场节点，
   机场当然访问不到你的内网，于是报 **502 Bad Gateway**。
   解决：填 `http://127.0.0.1:8001/...`，走 loopback 直连。
2. 手机连不上 `192.168.1.x:10800`。需要下面这层端口转发。

## 让局域网能访问（一次性，需要管理员）

`netsh portproxy` 把 Windows 的 10800/8001 转到 WSL 的 127.0.0.1，再加防火墙入站规则。
管理员 PowerShell：

```powershell
netsh interface portproxy add v4tov4 listenport=10800 listenaddress=0.0.0.0 `
    connectport=10800 connectaddress=127.0.0.1
netsh interface portproxy add v4tov4 listenport=8001 listenaddress=0.0.0.0 `
    connectport=8001 connectaddress=127.0.0.1

netsh advfirewall firewall add rule name="EC-10800" dir=in action=allow protocol=TCP localport=10800
netsh advfirewall firewall add rule name="EC-8001"  dir=in action=allow protocol=TCP localport=8001

netsh interface portproxy show all      # 复查
```

依赖 IP Helper 服务（默认自启）：`Get-Service iphlpsvc`。
删掉转发：`netsh interface portproxy delete v4tov4 listenport=10800 listenaddress=0.0.0.0`。

跑完后手机才能用 `http://<电脑IP>:8001/campus-clash.yaml` 和 socks5 `<电脑IP>:10800`。

## Clash Verge Rev 怎么导入

两条路，选一条：

**A. 新建远程配置（推荐，能一键更新）**

配置 → 新建 → 类型 Remote → URL 填 `http://127.0.0.1:8001/campus-clash.yaml`
（手机端把 127.0.0.1 换成电脑的局域网 IP，且要先做上面的 portproxy）。
用户代理留空即可。

注意这份是**独立配置**：激活它以后你原来的机场订阅节点不在里面，校园和翻墙是二选一。

**B. 挂在自己的订阅上（Merge）**

配置页把鼠标移到订阅卡片上，右侧出现三个点（⋮）→ 编辑 Merge → 贴入
`campus-verge-merge.yaml` 的内容 → 保存并应用。
这样机场节点和校园分流共存。

找不到 Merge 入口的话：设置页 → 全局扩展配置（Global Merge），效果相同，但对所有配置生效。

## 节点为什么会显示 timeout

生成的两个节点：

- `CAMPUS-Local` = `127.0.0.1:10800` —— 电脑上通
- `CAMPUS-LAN` = `<电脑IP>:10800` —— 电脑上不通（WSL 的 loopback 限制），手机上通

它们被放在一个 `fallback` 组里，健康检查会自动跳过不可用的那个，所以两边共用同一份
订阅即可。看到其中一个 timeout 是正常的，不代表配置错了。

## 掉线后的重登

容器里的 EasyConnect 会话断开后，`tun0` 会消失，Clash 里的节点还能连但连不到内网
（如果 healthcheck 填的是校内地址，组会回落到 DIRECT）。

重登：`bash scripts/start.sh`（幂等）→ 浏览器打开 `http://127.0.0.1:6080/vnc.html`
→ 输入 VNC 密码 → 点 Log In。勾了 Remember me 的话通常自己会重连。

判断隧道死活：

```bash
docker exec ec ip route | head            # 有没有 tun0 的路由
docker exec ec ip -4 addr show tun0       # 有没有分到隧道 IP
```
