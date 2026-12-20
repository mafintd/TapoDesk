# Contributing to TapoDesk

Thank you for your interest in contributing to **TapoDesk**!

## Development Setup

No Node.js or frontend build toolchain is required — TapoDesk uses Python 3.10+ and modular Vanilla ES Modules + CSS.

```bash
git clone https://github.com/mafintd/TapoDesk.git
cd TapoDesk
python -m venv .venv
# Activate your venv, then:
pip install -e ".[desktop,dev]"
```

## Running Without Physical Hardware

TapoDesk ships with a rich `--demo` provider simulating a full Tapo home (L920 LED strip, L530 RGB bulb, L510 dimmable bulb, P115 energy plug, P300 power strip, H100 hub + T315/T110 sensors):

```bash
tapodesk --demo
# Or in a regular browser for DevTools inspection:
tapodesk --demo --web
```

## Quality Checks Before Opening a PR

```bash
ruff check src tests
pytest -v
```

## Reporting Device Compatibility

If you own a TP-Link Tapo or Kasa device that could benefit from richer controls:
1. Open **Settings → Copy Anonymized Diagnostics** inside TapoDesk.
2. Open a **Device Support Request** issue and paste the JSON output.

## Privacy Reminder

Never commit real `config.json`, `history.db`, IP addresses, MAC addresses, or account credentials in pull requests or screenshots. Use `--demo` mode when capturing UI screenshots.
