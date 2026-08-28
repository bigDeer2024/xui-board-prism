# xui-board Prism

A privacy-first, glassmorphism usage dashboard for 3x-ui.

See the bilingual main documentation in [README.md](README.md).

## Highlights

- Real-time transfer rate and client quota usage
- Daily / monthly / total online duration
- Server-side polling cache
- API-token authentication
- Loopback-first deployment
- Optional Nginx TLS + random path + Basic Auth hardening
- Responsive Prism glass UI

## Security first

Never publish `config.json`, `board.db`, API tokens, UUIDs, Sub IDs, generated credentials, private access URLs or TLS private keys.

Run before publishing:

```bash
./scripts-audit-public.sh
```
