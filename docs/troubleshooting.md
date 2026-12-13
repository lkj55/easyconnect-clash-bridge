# 排错

## 拉订阅报 502 Bad Gateway

Clash Verge 拉配置时走了本机 Clash 代理，请求被分流到机场节点，机场访问不到你的
内网地址。两种解法：

- URL 换成 `http://127.0.0.1:...`（WSL/同机场景，走 loopback 直连）
- 或者先临时关掉系统代理/TUN，导入完再打开（手机端同样适用）

如果换了 127.0.0.1 仍失败，看 [wsl-windows.md](wsl-windows.md)：WSL 的端口在 Windows
上只有 loopback 可见，填局域网 IP 一定超时。

## 登录了但 `tun0` 不出现 / 没有路由

```bash
docker exec ec ip route          # 没有 tun0 说明隧道没建起来
docker logs ec | tail -30        # 看是不是认证失败、需要短信/二次验证
```

需要二次验证的场景，只能在图形界面里过。`cli` 版镜像只支持"用户名+密码"，
遇到短信/扫码就得用带 VNC 的镜像。

## 域名打不开，但 IP 能通

校园域名常解析成 IPv6（`2001:da8::/32` 之类），而 EasyConnect 隧道只有 IPv4。
确认配置里有 `DOMAIN-SUFFIX,<你的域名>,CAMPUS`，让域名交给远端解析。
如果 Clash 开了 IPv6，也可能优先走 v6 直连而失败——把 `dns.ipv6` 关掉。

## socks5 能连但访问校内资源超时

- 学校可能只放行白名单资源：路由表里没有的地址不会进隧道（`export_routes.sh` 看范围）
- 会话可能已经掉线（容器里 `tun0` 没了）
- 目标资源本身可能挂了：容器内直接验 `docker exec ec curl -m 8 -sI <url>`

## 手机连不上电脑的端口

见 [wsl-windows.md](wsl-windows.md) 的 portproxy 一节。手机和电脑要在同一局域网，
且别用公共 WiFi 的客户端隔离（AP isolation）。

## 多设备登录被踢

部分学校限制同一账号的终端数。容器算一台终端，手机如果还想再连官方客户端，
两边会互相踢。这种情况就把所有设备都走同一个容器。

## 想换 EasyConnect 版本

镜像 tag 跟着容器版本走：`hagb/docker-easyconnect:7.6.3`、`:7.6.7`、`:cli`。
版本不匹配时登录会卡住或者报协议错误，按学校门户页面上标注的版本试。
