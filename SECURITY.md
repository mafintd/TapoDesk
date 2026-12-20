# Security Policy

## Privacy & Local-Only Guarantee

TapoDesk is designed to operate **100% locally on your LAN**:
- No cloud proxy, analytics, telemetry, or external CDN assets are used.
- TP-Link Tapo/Kasa passwords are stored exclusively in your OS Keyring (`Windows Credential Manager`, `macOS Keychain`, or `Linux Secret Service`) and are **never written to `config.json`**.
- The local web server binds strictly to `127.0.0.1` by default and validates `Host` and `Origin` headers on mutating requests and WebSocket upgrades to protect against localhost CSRF / DNS rebinding attacks.

## Reporting a Vulnerability

If you discover a security vulnerability, please **do not** open a public issue. Instead, report it privately via GitHub Security Advisories on this repository so it can be patched before disclosure.
