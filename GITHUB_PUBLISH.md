# GitHub 发布建议

## 推荐仓库名

`xui-board-prism`

## 推荐 Description

`Privacy-first glassmorphism usage dashboard for 3x-ui with real-time traffic, uptime tracking, client guidance and hardened Nginx deployment.`

## 推荐 Topics

`3x-ui`, `xray`, `vless`, `dashboard`, `self-hosted`, `python`, `nginx`, `glassmorphism`, `traffic-monitor`, `uptime-monitor`

## 仓库可见性

如果目的是分享给社区，选择 **Public**。

## 创建仓库后上传

### Git CLI

```bash
git init
git add .
git commit -m "Initial public release: xui-board Prism v2.4"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/xui-board-prism.git
git push -u origin main
```

### 发布前必须检查

```bash
./scripts-audit-public.sh
git status --short
```

确认仓库里**没有**：

- `config.json`
- `board.db`
- API Token
- 真实 IP / 域名（如果不想公开）
- 真实 WebBasePath / 随机安全路径
- UUID / Sub ID
- Basic Auth 密码文件
- TLS 私钥
- 真实用户名或个人截图

## 建议首个 Release

Tag: `v2.4.0`

Title: `xui-board Prism v2.4.0`

Release notes:

- Prism glassmorphism dashboard
- Real-time traffic and quota view
- Online duration tracking
- Windows / Android / iOS client guide
- 3x-ui API token support
- Loopback-first security design
- Optional hardened Nginx deployment
