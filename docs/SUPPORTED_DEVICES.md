# Supported Devices

TapoDesk uses a **capability-driven adapter** built on [`python-kasa`](https://github.com/python-kasa/python-kasa) (`>= 0.13.0`). Rather than hardcoding individual models, TapoDesk inspects each device's reported modules, children, and features at runtime.

## First-Class Supported Categories

| Category | Example Models | Supported Controls |
| :--- | :--- | :--- |
| **Smart Bulbs (Color & Tunable White)** | Tapo L530, L535, L630, Kasa KL130 | Power, brightness, RGB color picker + swatches, Kelvin color temperature |
| **Smart Bulbs (Dimmable White)** | Tapo L510, L520, L610, Kasa KL110 | Power, brightness (unsupported color/Kelvin controls are automatically hidden) |
| **Smart LED Light Strips** | Tapo L900, L920, L930, Kasa KL430 | Full bulb controls + built-in animated lighting effects (`LightEffect`) |
| **Smart Plugs (Standard)** | Tapo P100, P105, Kasa EP10, HS103 | Power, status LED toggle, sleep timers, schedules |
| **Smart Plugs (Energy Monitoring)** | Tapo P110, P115, KP115, HS110 | Power, status LED, live wattage (W), today/month kWh, 24h/7d/30d local SQLite charts & cost estimates |
| **Smart Power Strips** | Tapo P300, P304M, Kasa HS300, KP303 | Master toggle + individual outlet child toggles (and per-outlet energy where supported) |
| **Wall Switches & Dimmers** | Tapo S200, S500, S500D, Kasa HS200, HS220 | Power toggle + dimmer brightness slider |
| **Smart Hubs & Sub-GHz Sensors** | Tapo H100, H200 + T310, T315, T100, T110, T300 | Hub chime/alarm trigger + live child sensor cards (temperature, humidity, battery %, door/window contact, motion, water leak) |
| **Other `python-kasa` Devices** | Fans, Thermostats, etc. | Automatic generic controls rendered from `device.features` |

## Prerequisites for TP-Link Tapo Devices

Modern Tapo firmware requires **Third-Party Compatibility** to allow local KLAP authentication:
1. Open the official **Tapo** mobile app.
2. Go to **Me → Third-Party Services → Third-Party Compatibility**.
3. Toggle **Third-Party Compatibility** ON.
4. Use the same Tapo account email and password inside TapoDesk.

> [!NOTE]
> TapoDesk communicates exclusively over your local network (LAN). Your computer and your Tapo/Kasa devices must be on the same local network (or routable via manual IP entry if on separate VLANs).
