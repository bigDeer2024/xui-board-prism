<div align="center">

# xui-board Prism

**A privacy-first, glassmorphism usage dashboard for 3x-ui.**  
Real-time traffic · online duration · quota balance · client guide · hardened self-hosting

[中文](#中文说明) · [English](#english) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

</div>

![Prism dashboard dark preview](docs/preview-dark.png)

> [!IMPORTANT]
> This is a community project and is **not affiliated with or endorsed by 3x-ui**. Never commit your `config.json`, API token, UUID, Sub ID, database, private key or real private-access URL.

## 中文说明

### 它解决什么问题？

3x-ui 很适合管理代理客户端，但多人共用时，经常还需要一个更直观、独立且不暴露订阅凭据的“用量中心”。xui-board Prism 把这些信息集中到一个轻量页面：

- 实时上下行速度
- 每个客户端的已用 / 剩余流量
- 今日、本月、累计在线时长
- 在线 / 离线状态
- 深色、浅色、跟随系统主题
- Windows / Android / iOS 客户端参考入口
- 服务端统一采样，多个浏览器同时打开不会互相干扰测速
- 可配合 Nginx 把 Python 服务限制在 `127.0.0.1:8088`

### 架构

```mermaid
flowchart LR
    U[Browser] --> N[HTTPS reverse proxy\noptional random path + auth]
    N --> B[xui-board\n127.0.0.1:8088]
    B --> A[3x-ui API]
    C[collector timer\nevery 60s] --> A
    C --> D[(SQLite\nuptime state)]
    B --> D
```

### 截图

| Dark | Light |
| --- | --- |
| ![](docs/preview-dark.png) | ![](docs/preview-light.png) |

> 截图全部使用模拟数据，不包含真实 IP、用户名、Sub ID、UUID 或 Token。

### 快速安装

推荐环境：Debian 12 / Ubuntu、Python 3.11+、已运行的 3x-ui。

```bash
git clone https://github.com/bigDeer2024/xui-board-prism.git
cd xui-board-prism
cp config.example.json config.json
```

编辑 `config.json`，至少确认以下字段，并把你自己的 API Token 填入 `api_token`：

```json
{
  "panel_url": "https://127.0.0.1:54321/YOUR_WEB_BASE_PATH",
  "api_token": ""
}
```

然后：

```bash
sudo ./install.sh
```

检查：

```bash
systemctl status xui-board --no-pager
systemctl status xui-collector.timer --no-pager
curl -s http://127.0.0.1:8088/api/board | python3 -m json.tool
```

### 推荐安全部署

不要把 `8088` 直接暴露公网。先确认 API Token 已经工作，然后：

```bash
sudo PUBLIC_HOST=dashboard.example.com ./harden-security.sh
```

脚本会：

1. 强制 xui-board 监听 `127.0.0.1:8088`；
2. 复用 3x-ui 已配置的 TLS 证书；
3. 生成随机长路径；
4. 生成 Nginx Basic Auth 强密码；
5. 对其他路径返回 `404`；
6. 清除 `config.json` 中不再需要的面板用户名/密码备用字段。

安全细节见 [SECURITY.md](SECURITY.md)。

### 配置说明

| 字段 | 作用 | 建议 |
| --- | --- | --- |
| `panel_url` | 3x-ui 面板 API 基地址 | 优先本机 `127.0.0.1` |
| `api_token` | 3x-ui API Token | 推荐，永远不要提交到 Git |
| `web_host` | 看板监听地址 | 公网部署建议 `127.0.0.1` |
| `web_port` | 看板端口 | 默认 `8088` |
| `poll_interval_seconds` | 后台速度采样间隔 | 默认 `5` 秒 |
| `timezone` | 时区 | 按需要设置，例如 `Asia/Shanghai` |
| `display_names` | 显示名映射 | 可选 |
| `hidden_clients` | 隐藏指定客户端 | 可选 |

### TLS 校验说明

`config.example.json` 默认将 `verify_tls` 设为 `false`，是为了兼容 `panel_url` 指向 `https://127.0.0.1:...` 时证书主机名不匹配的常见场景。  
如果你的 `panel_url` 使用了证书正确覆盖的域名，建议改为 `true`。

`harden-security.sh` 会复用 3x-ui 已配置的 TLS 证书；公开入口的 `PUBLIC_HOST` 应当被该证书的 SAN/CN 覆盖，否则浏览器会报告证书名称不匹配。

### 发布前自检

```bash
./scripts-audit-public.sh
```

它会检查常见的私密运行文件、非空 API Token、数据库和私钥。CI 也会自动执行同一检查。

### 关于客户端页面

页面中的 v2rayN、v2rayNG、Hiddify、Clash Verge Rev、NekoBox、sing-box、Shadowrocket、Stash、Quantumult X 等仅作为客户端生态参考。不同客户端、协议和配置格式并不完全互通，请以各项目官方文档和当前版本为准。

---

## English

xui-board Prism is a small self-hosted dashboard for 3x-ui focused on **usage visibility without exposing subscription credentials**.

### Features

- real-time upload/download rates
- per-client quota usage and remaining traffic
- daily / monthly / total online duration
- online state
- responsive glassmorphism UI
- dark / light / system theme
- desktop and mobile client guide
- server-side polling cache
- SQLite uptime accounting
- API-token authentication
- optional hardened Nginx deployment

### Install

```bash
git clone https://github.com/bigDeer2024/xui-board-prism.git
cd xui-board-prism
cp config.example.json config.json
# edit config.json
sudo ./install.sh
```

For an Internet-facing deployment, keep the app on loopback and put an authenticated HTTPS reverse proxy in front of it:

```bash
sudo PUBLIC_HOST=dashboard.example.com ./harden-security.sh
```

### Privacy

The browser should receive statistics only. Do not expose or commit 3x-ui API tokens, UUIDs, Sub IDs, panel passwords, real private paths, database files or TLS private keys.

## License

MIT. See [LICENSE](LICENSE).
