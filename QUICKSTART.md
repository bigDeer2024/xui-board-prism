# Beginner Quick Start / 新手快速上手

这份文档只讲最短路径，不要求你熟悉 Python、systemd 或 Nginx。

## 1. 准备

需要一台已经安装并可正常登录 3x-ui 的 Debian/Ubuntu VPS。

先在 3x-ui：

1. 打开 **Settings / Security / API Token**；
2. 创建一个专门给 xui-board 使用的 API Token；
3. 保存并重启面板；
4. 复制 Token，并像管理员密码一样保管。

## 2. 下载

```bash
git clone https://github.com/bigDeer2024/xui-board-prism.git
cd xui-board-prism
cp config.example.json config.json
```

## 3. 配置

编辑：

```bash
nano config.json
```

至少修改：

```json
{
  "panel_url": "https://127.0.0.1:54321/YOUR_WEB_BASE_PATH",
  "api_token": "PASTE_YOUR_TOKEN_HERE"
}
```

`YOUR_WEB_BASE_PATH` 必须和 3x-ui 实际 Web Base Path 完全一致，注意 `I / l / 1` 等字符很容易看错。

## 4. 安装

```bash
sudo ./install.sh
```

检查：

```bash
systemctl status xui-board --no-pager
systemctl status xui-collector.timer --no-pager
sudo -u xui-board python3 collector.py
```

看到类似：

```text
采集成功: 3 个客户端, 1 个在线
```

说明 API 已经连通。

## 5. 不要直接把 8088 暴露公网

推荐：

```bash
sudo PUBLIC_HOST=dashboard.example.com ./harden-security.sh
```

如果你使用 IP 作为 `PUBLIC_HOST`，TLS 证书必须覆盖该 IP，否则浏览器可能提示证书名称不匹配。

## 6. 公开 GitHub 前

永远不要提交：

- `config.json`
- `board.db`
- API Token
- UUID / Sub ID
- TLS 私钥
- 真实随机访问路径
- Basic Auth 密码文件

运行：

```bash
./scripts-audit-public.sh
```

通过后再发布。
