# Security Policy

## Important deployment rules

This project reads administrative data from 3x-ui. Treat the 3x-ui API token as a secret with administrator-level impact.

Never commit or publish:

- `config.json`
- API tokens, panel passwords, UUIDs or Sub IDs
- `board.db` or runtime snapshots
- Nginx Basic Auth files or generated access credentials
- TLS private keys
- screenshots containing real IP addresses, random private paths or usernames

The repository intentionally ships only `config.example.json`.

## Recommended network layout

```text
Internet
  -> HTTPS reverse proxy
  -> optional random path + authentication
  -> 127.0.0.1:8088 xui-board
  -> 127.0.0.1 / private 3x-ui API
```

Do not expose xui-board directly on `0.0.0.0:8088` unless you fully understand the risk.

## Reporting a vulnerability

Please open a GitHub Security Advisory if the repository owner enables private vulnerability reporting. Avoid posting secrets or working exploit details in a public issue.
