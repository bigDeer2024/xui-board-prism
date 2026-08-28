# Changelog

## v2.4.1

- Fix README clone URL for the public repository.
- Restore missing `docs/` preview assets and `.github/workflows/ci.yml` in the public package.
- Make `harden-security.sh` and `undo-security.sh` work from the repository's actual clone directory instead of assuming `/opt/xui-board`.
- Add beginner-oriented `QUICKSTART.md`.
- Clarify TLS verification and certificate hostname requirements.

## 2.4.0 — Prism

- Reworked single-page glassmorphism interface.
- Added dark / light / system theme modes.
- Added user detail expansion and personal usage panel.
- Added Windows / Android / iOS client guidance cards.
- Improved server-side polling so browser count does not distort speed samples.
- Added API-token authentication support for 3x-ui.
- Added loopback-only deployment and hardened Nginx helper.

## 2.3.0

- Migrated useful quota/status information into the private dashboard.
- Added client center and privacy-focused UI.

## 2.2.0

- Added reverse-proxy hardening workflow.
- Changed the application default to bind to `127.0.0.1`.
