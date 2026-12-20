<div align="center">
  <img src="assets/icon.png" alt="TapoDesk Logo" width="84" height="84" />
  <h1>TapoDesk</h1>
  <p><strong>A fast, cross-platform, 100% local desktop controller for TP-Link Tapo &amp; Kasa smart home devices.</strong></p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License"></a>
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab.svg" alt="Python 3.10+">
    <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-6c8cff.svg" alt="Cross-Platform">
    <img src="https://img.shields.io/badge/Network-100%25%20Local%20LAN-34d399.svg" alt="100% Local LAN">
  </p>
</div>

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="TapoDesk Dashboard" width="660" />
  &nbsp;
  <img src="docs/screenshots/tray-flyout.png" alt="TapoDesk System Tray Quick Flyout" width="235" />
</p>

---

## Why TapoDesk?

Most smart home apps live on your phone or rely on cloud relays. **TapoDesk** brings instant, native desktop control for your TP-Link Tapo and Kasa ecosystem directly to Windows, macOS, and Linux — communicating **exclusively over your local network** via [`python-kasa`](https://github.com/python-kasa/python-kasa).

- **Zero cloud relay & zero telemetry** — works completely offline on your home LAN (even all icons and charts are bundled offline with zero external CDNs).
- **OS Keyring security** — your TP-Link password is stored in Windows Credential Manager, macOS Keychain, or Linux Secret Service and is *never* written to `config.json`.
- **Universal capability-driven UI** — adapts automatically to bulbs, RGB+Kelvin lights, animated LED strips, energy-monitoring plugs, multi-outlet power strips, switches, dimmers, hubs, and sub-GHz sensors.

---

## Key Features

- **All `python-kasa` Devices Supported** — Lights (L510/L530/L535), LED strips with built-in animations (L900/L920/L930), smart plugs & energy telemetry (P100/P110/P115), multi-outlet power strips (P300/P304M/HS300), wall switches/dimmers, hubs & sensors (H100/T315/T110/T100), plus automatic fallback controls for any other `python-kasa` device. See [Supported Devices](docs/SUPPORTED_DEVICES.md).
- **Custom Scenes & Capture Current State** — Set your lights just how you like them and save the live state as a reusable one-click scene, alongside editable starter presets (All On, All Off, Focus, Warm Evening, Gaming, Cinema).
- **Rooms, Filtering & Drag-and-Drop Reordering** — Organize devices into rooms, toggle whole rooms at once, search instantly, and reorder device cards by dragging.
- **Energy Monitoring Charts** — Live wattage, today/month kWh, local SQLite time-series storage, interactive 24-hour / 7-day / 30-day SVG charts, and estimated electricity cost.
- **Native Desktop Experience** — Frameless native window (`pywebview`), system tray with quick scenes, global hotkeys (change scenes while gaming or working), and optional start-on-login.
- **Schedules & Sleep Timers** — Recurring weekday schedules, startup scene triggers, and per-device countdown sleep timers.
- **CLI & External Trigger Support** — Trigger scenes or toggle devices from Stream Deck, scripts, or Linux Wayland shortcuts via `tapodesk scene gaming` or `tapodesk toggle "Desk Lamp"`.
- **Hardware-Free Demo Mode** — Try the full app or develop new features without physical hardware using `tapodesk --demo`.

---

## Quick Start

### Option 1: One-Click Desktop Releases (Easiest — No Python Required)
Download the latest release for your OS from the [GitHub Releases](../../releases) page:

- **Windows:** Download **`TapoDesk-Setup-Windows-x64.exe`** and run the installer (automatically adds Start Menu & optional Desktop shortcut — no admin rights needed). A portable **`TapoDesk-Portable-Windows-x64.zip`** is also available; extract it and double-click `TapoDesk.exe`.
- **macOS:** Download **`TapoDesk-macOS-arm64.zip`**, unzip, and drag **`TapoDesk.app`** into your **Applications** folder.
- **Linux:** Download **`TapoDesk-Linux-x64.tar.gz`**, extract it, and run `./TapoDesk/TapoDesk` (click **Settings → Create Desktop Shortcut** to add it to your app menu & Desktop).

Verify file integrity anytime using `SHA256SUMS.txt` attached to each release.

> [!NOTE]
> Open-source release builds are not signed with commercial code-signing certificates, so Windows SmartScreen (*More info → Run anyway*) or macOS Gatekeeper may show a first-run notice. Anyone running from source or portable ZIP can also click **Settings → Create Desktop Shortcut** (or run `tapodesk create-shortcut`) to generate a Desktop icon automatically.

### Option 2: Install via `uv` / `pipx` / `pip` (Python 3.10+)

```bash
# Clone the repository
git clone https://github.com/mafintd/TapoDesk.git
cd TapoDesk

# Install with native desktop window, system tray, and global hotkeys
pip install ".[desktop]"

# Launch TapoDesk
tapodesk
```

Or install in isolated tool mode with [`uv`](https://docs.astral.sh/uv/):

```bash
uv tool install ".[desktop]"
tapodesk
```

### Option 3: Try Demo Mode (No Hardware Required)

```bash
# Native desktop window with 6 simulated Tapo devices
tapodesk --demo

# Or run in your web browser
tapodesk --demo --web
```

---

## First-Time Tapo Setup (Required for LAN Access)

TP-Link Tapo devices require **Third-Party Compatibility** to accept local KLAP connections:

1. Open the **Tapo** mobile app on your phone.
2. Navigate to **Me → Third-Party Services → Third-Party Compatibility**.
3. Turn **Third-Party Compatibility** **ON**.
4. Launch **TapoDesk** — the built-in onboarding wizard will save your credentials securely to your OS Keyring and scan your LAN automatically.

---

## CLI, Web Mode & Automation

TapoDesk doubles as a lightweight local web server and scriptable CLI:

```bash
# Run in browser mode (default localhost only)
tapodesk --web --port 8765

# Expose on your local network (e.g., control from phone/tablet on same Wi-Fi)
tapodesk --web --lan --no-browser

# Trigger scenes instantaneously (ideal for Stream Deck & Linux Wayland shortcuts)
tapodesk scene gaming
tapodesk scene all_off

# Toggle an individual device by display name or ID
tapodesk toggle "Main Desk Lamp"

# List configured devices & live status
tapodesk list

# Scan LAN for new devices
tapodesk discover
```

---

## Platform Notes

| Platform | Native Window | System Tray | Global Hotkeys | Start on Login |
| :--- | :---: | :---: | :---: | :---: |
| **Windows 10/11** | Edge WebView2 | Yes | Yes | Registry (`HKCU\...\Run`) |
| **macOS** | WKWebView | Dock lifecycle | Yes *(Accessibility permission)* | LaunchAgent (`.plist`) |
| **Linux (X11)** | WebKitGTK | AppIndicator | Yes | XDG Autostart (`.desktop`) |
| **Linux (Wayland)** | WebKitGTK | AppIndicator | Use `tapodesk scene <name>` via OS shortcuts | XDG Autostart (`.desktop`) |

On Debian/Ubuntu Linux, install WebKitGTK & AppIndicator system libraries if running from source:
```bash
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 libayatana-appindicator3-1
```

---

## Security & Privacy

- **Zero secrets in repo or `config.json`:** Passwords are stored exclusively in the OS Keyring (or via `TAPODESK_PASSWORD` for headless servers).
- **OS-standard data directories:** Config and SQLite energy history live in your OS user config/data folders (`platformdirs`), keeping the application directory clean.
- **Localhost CSRF & Origin guard:** Mutating REST requests and WebSocket upgrades validate `Host` and `Origin` headers to prevent cross-site requests from web pages.

See [SECURITY.md](SECURITY.md) for full details.

---

## Development & Testing

```bash
pip install -e ".[desktop,dev]"
ruff check src tests
pytest -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for architecture notes and contribution guidelines.

---

## License

Released under the [MIT License](LICENSE).

*TapoDesk is an independent open-source project and is not affiliated with or endorsed by TP-Link.*
