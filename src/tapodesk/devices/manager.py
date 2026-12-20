"""Async device connection manager, LAN discovery, and demo delegation."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
import socket
from collections.abc import Awaitable, Callable
from typing import Any

from kasa import (
    Credentials,
    Device,
    DeviceConfig,
    DeviceConnectionParameters,
    DeviceEncryptionType,
    DeviceFamily,
    Discover,
)

from tapodesk.config import ConfigStore
from tapodesk.credentials import CredentialStore
from tapodesk.devices.adapter import classify_error, execute_device_action, extract_device_state
from tapodesk.devices.mock_provider import MockDeviceProvider
from tapodesk.devices.schema import make_offline_state, normalize_device_id

logger = logging.getLogger(__name__)

StateCallback = Callable[[dict[str, Any]], Awaitable[None]]


def _detect_local_ipv4() -> str | None:
    """Detect the primary private LAN IPv4 address (works even without internet)."""
    for probe_target in ("1.1.1.1", "192.168.1.1", "10.0.0.1"):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect((probe_target, 80))
            ip_str = sock.getsockname()[0]
            ip_obj = ipaddress.IPv4Address(ip_str)
            if ip_obj.is_private and not ip_obj.is_loopback and not ip_obj.is_link_local:
                return ip_str
        except OSError:
            pass
        finally:
            sock.close()

    with contextlib.suppress(OSError):
        for ip_str in socket.gethostbyname_ex(socket.gethostname())[2]:
            ip_obj = ipaddress.IPv4Address(ip_str)
            if ip_obj.is_private and not ip_obj.is_loopback and not ip_obj.is_link_local:
                return ip_str
    return None


async def _tcp_port_open(ip: str, port: int, timeout: float = 0.45) -> bool:
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=timeout)
        writer.close()
        with contextlib.suppress(Exception):
            await writer.wait_closed()
        return True
    except Exception:
        return False


async def _sweep_tapo_kasa_candidates(hosts: list[str]) -> list[str]:
    """Quickly find LAN hosts listening on Tapo HTTP (80) or legacy Kasa (9999) ports."""
    sem = asyncio.Semaphore(128)

    async def _probe(ip: str) -> str | None:
        async with sem:
            if await _tcp_port_open(ip, 80, 0.45) or await _tcp_port_open(ip, 9999, 0.35):
                return ip
            return None

    results = await asyncio.gather(*(_probe(ip) for ip in hosts))
    return [ip for ip in results if ip is not None]


class DeviceManager:
    """Manages connections, discovery, actions, and cached states for all devices."""

    def __init__(
        self,
        config: ConfigStore,
        credentials: CredentialStore,
        demo_mode: bool = False,
        on_state_change: StateCallback | None = None,
    ) -> None:
        self.config = config
        self.credentials = credentials
        self.demo_mode = demo_mode
        self.on_state_change = on_state_change
        self.mock = MockDeviceProvider() if demo_mode else None

        self._cache: dict[str, Device] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_states: dict[str, dict[str, Any]] = {}

    def _get_lock(self, dev_id: str) -> asyncio.Lock:
        lock = self._locks.get(dev_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[dev_id] = lock
        return lock

    def _get_kasa_credentials(self) -> Credentials | None:
        email = (self.config.get("account", {}).get("email") or "").strip()
        if not email:
            return None
        password = self.credentials.get_password(email)
        if not password:
            return None
        return Credentials(email, password)

    async def close_device(self, dev_id: str) -> None:
        dev = self._cache.pop(dev_id, None)
        if dev is not None:
            with contextlib.suppress(Exception):
                await dev.disconnect()

    async def close_all(self) -> None:
        for dev_id in list(self._cache.keys()):
            await self.close_device(dev_id)

    async def _connect(self, entry: dict[str, Any]) -> Device:
        dev_id = entry["id"]
        creds = self._get_kasa_credentials()
        if creds is None:
            raise RuntimeError("Tapo/Kasa credentials are not configured.")

        cached = self._cache.get(dev_id)
        if cached is not None:
            try:
                await asyncio.wait_for(cached.update(), timeout=4.0)
                return cached
            except Exception:
                await self.close_device(dev_id)

        ip = entry["ip"]
        dev: Device | None = None
        try:
            dev = await asyncio.wait_for(
                Discover.discover_single(ip, credentials=creds, discovery_timeout=3),
                timeout=5.0,
            )
        except Exception:
            dev = None

        if dev is None:
            # Fallback to direct Tapo KLAP connect across common Tapo families
            last_err: Exception | None = None
            for family in (
                DeviceFamily.SmartTapoPlug,
                DeviceFamily.SmartTapoBulb,
                DeviceFamily.SmartTapoSwitch,
                DeviceFamily.SmartTapoHub,
            ):
                try:
                    dev = await asyncio.wait_for(
                        Device.connect(
                            config=DeviceConfig(
                                host=ip,
                                credentials=creds,
                                connection_type=DeviceConnectionParameters(
                                    family,
                                    DeviceEncryptionType.Klap,
                                ),
                            )
                        ),
                        timeout=4.0,
                    )
                    break
                except Exception as exc:
                    last_err = exc
                    dev = None
            if dev is None and last_err is not None:
                raise last_err

        assert dev is not None
        await asyncio.wait_for(dev.update(), timeout=4.0)
        self._cache[dev_id] = dev
        return dev

    async def fetch_device_state(self, entry: dict[str, Any]) -> dict[str, Any]:
        if self.demo_mode and self.mock is not None:
            state = self.mock.get_state(entry)
            self._last_states[state["id"]] = state
            return state

        async with self._get_lock(entry["id"]):
            try:
                dev = await self._connect(entry)
                state = extract_device_state(entry, dev)
                # Persist discovered metadata (MAC/type/model) without clobbering custom name
                if state["mac"] and not entry.get("mac"):
                    self.config.upsert_device(
                        {
                            "id": entry["id"],
                            "ip": state["ip"],
                            "mac": state["mac"],
                            "cached_type": state["device_type"],
                            "cached_model": state["model"],
                        }
                    )
                self._last_states[state["id"]] = state
                return state
            except Exception as exc:
                code, msg = classify_error(exc)
                state = make_offline_state(entry, error=msg, error_code=code)
                self._last_states[state["id"]] = state
                return state

    async def fetch_all_states(self) -> list[dict[str, Any]]:
        entries = self.config.list_devices()
        if not entries:
            return []
        states = list(await asyncio.gather(*(self.fetch_device_state(e) for e in entries)))
        states.sort(key=lambda s: (s.get("order", 9999), s.get("name", "").lower()))
        return states

    def get_cached_states(self) -> list[dict[str, Any]]:
        entries = self.config.list_devices()
        result = []
        for entry in entries:
            cached = self._last_states.get(entry["id"])
            if cached:
                merged = dict(cached)
                merged["name"] = entry.get("name") or cached["name"]
                merged["room_id"] = entry.get("room_id")
                merged["order"] = entry.get("order", 0)
                result.append(merged)
            else:
                result.append(make_offline_state(entry, error="Connecting...", error_code="pending"))
        return result

    async def discover(
        self,
        target: str = "255.255.255.255",
        timeout: int = 3,
        deep_scan: bool = True,
    ) -> tuple[int, list[dict[str, Any]]]:
        """Hybrid LAN discovery: UDP broadcast + parallel unicast subnet sweep.

        Many home Wi-Fi routers and Tapo bulbs (e.g. L530E, L535E) drop UDP broadcasts
        in power-save mode while responding immediately to unicast discovery.
        """
        if self.demo_mode and self.mock is not None:
            entries = self.mock.discover_entries()
            for e in entries:
                self.config.upsert_device(e)
            states = await self.fetch_all_states()
            return len(entries), states

        creds = self._get_kasa_credentials()
        found: dict[str, Device] = {}

        async def _broadcast_scan() -> dict[str, Device]:
            try:
                return await Discover.discover(target=target, credentials=creds, discovery_timeout=timeout)
            except Exception as exc:
                logger.debug("UDP broadcast discovery error: %s", exc)
                return {}

        async def _subnet_candidates() -> list[str]:
            if not deep_scan:
                return []
            local_ip = _detect_local_ipv4()
            if not local_ip:
                return []
            network = ipaddress.ip_network(f"{local_ip}/24", strict=False)
            hosts = [str(h) for h in network.hosts() if str(h) != local_ip]
            return await _sweep_tapo_kasa_candidates(hosts)

        # Run UDP broadcast and fast TCP port 80/9999 sweep in parallel
        bcast_found, candidate_ips = await asyncio.gather(_broadcast_scan(), _subnet_candidates())
        found.update(bcast_found)

        # Unicast probe every candidate IP missed by UDP broadcast (plus already-known IPs)
        known_ips = [d["ip"] for d in self.config.list_devices() if d.get("ip")]
        missing_candidates = sorted({ip for ip in (*candidate_ips, *known_ips) if ip not in found})

        async def _unicast_probe(ip: str) -> tuple[str, Device] | None:
            try:
                dev = await asyncio.wait_for(
                    Discover.discover_single(ip, credentials=creds, discovery_timeout=2),
                    timeout=3.5,
                )
                return ip, dev
            except Exception:
                return None

        if missing_candidates:
            unicast_results = await asyncio.gather(*(_unicast_probe(ip) for ip in missing_candidates))
            for item in unicast_results:
                if item is not None:
                    ip, dev = item
                    found[ip] = dev

        count = 0
        for ip, dev in found.items():
            with contextlib.suppress(Exception):
                await asyncio.wait_for(dev.update(), timeout=3.5)
            mac = (getattr(dev, "mac", None) or "").upper()
            stable_id = normalize_device_id(mac, getattr(dev, "device_id", None), ip)
            model = dev.model or "Tapo"
            alias = dev.alias or f"Tapo {model}"
            state_preview = extract_device_state(
                {"id": stable_id, "name": alias, "ip": ip, "mac": mac},
                dev,
            )
            self.config.upsert_device(
                {
                    "id": stable_id,
                    "name": alias,
                    "ip": ip,
                    "mac": mac,
                    "cached_type": state_preview["device_type"],
                    "cached_model": model,
                }
            )
            count += 1
            with contextlib.suppress(Exception):
                await dev.disconnect()

        await self.close_all()
        states = await self.fetch_all_states()
        return count, states

    async def add_manual_device(self, ip: str, name: str = "", room_id: str | None = None) -> dict[str, Any]:
        ip = ip.strip()
        if not ip:
            raise ValueError("IP address is required.")

        if self.demo_mode and self.mock is not None:
            dev_id = normalize_device_id(ip=ip)
            entry = self.config.upsert_device(
                {
                    "id": dev_id,
                    "name": name or f"Tapo {ip}",
                    "custom_name": bool(name),
                    "ip": ip,
                    "room_id": room_id,
                }
            )
            state = await self.fetch_device_state(entry)
            if self.on_state_change:
                await self.on_state_change(state)
            return state

        creds = self._get_kasa_credentials()
        mac = ""
        model = "Tapo"
        dev_type = "other"
        alias = name or f"Tapo {ip}"
        stable_id = normalize_device_id(ip=ip)

        if creds is not None:
            try:
                dev = await asyncio.wait_for(
                    Discover.discover_single(ip, credentials=creds, discovery_timeout=3),
                    timeout=5.0,
                )
                await asyncio.wait_for(dev.update(), timeout=4.0)
                mac = (getattr(dev, "mac", None) or "").upper()
                stable_id = normalize_device_id(mac, getattr(dev, "device_id", None), ip)
                preview = extract_device_state({"id": stable_id, "name": name or dev.alias or alias, "ip": ip}, dev)
                model = preview["model"]
                dev_type = preview["device_type"]
                if not name and dev.alias:
                    alias = dev.alias
                await dev.disconnect()
            except Exception:
                pass

        entry = self.config.upsert_device(
            {
                "id": stable_id,
                "name": alias,
                "custom_name": bool(name),
                "ip": ip,
                "mac": mac,
                "room_id": room_id,
                "cached_type": dev_type,
                "cached_model": model,
            }
        )
        state = await self.fetch_device_state(entry)
        if self.on_state_change:
            await self.on_state_change(state)
        return state

    async def test_credentials(self, email: str, password: str) -> dict[str, Any]:
        """Validate credentials against the first known device or via a quick LAN discovery."""
        if self.demo_mode:
            return {"ok": True, "found": len(self.config.list_devices()), "message": "Demo credentials verified."}

        creds = Credentials(email.strip(), password)
        entries = self.config.list_devices()
        if entries:
            ip = entries[0]["ip"]
            try:
                dev = await asyncio.wait_for(
                    Discover.discover_single(ip, credentials=creds, discovery_timeout=3),
                    timeout=5.0,
                )
                await asyncio.wait_for(dev.update(), timeout=4.0)
                await dev.disconnect()
                return {"ok": True, "found": 1, "message": f"Authenticated with {entries[0]['name']}."}
            except Exception as exc:
                code, msg = classify_error(exc)
                return {"ok": False, "error_code": code, "message": msg}

        found = await Discover.discover(credentials=creds, discovery_timeout=3)
        if not found:
            return {
                "ok": True,
                "found": 0,
                "message": "Credentials saved, though no devices responded to broadcast discovery yet.",
            }
        first = next(iter(found.values()))
        try:
            await asyncio.wait_for(first.update(), timeout=4.0)
            return {"ok": True, "found": len(found), "message": f"Authenticated and found {len(found)} device(s)."}
        except Exception as exc:
            code, msg = classify_error(exc)
            return {"ok": False, "error_code": code, "message": msg}
        finally:
            for d in found.values():
                with contextlib.suppress(Exception):
                    await d.disconnect()

    async def perform_action(self, dev_id: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        entry = self.config.get_device(dev_id)
        if entry is None:
            raise KeyError(f"Device '{dev_id}' not found.")

        if self.demo_mode and self.mock is not None:
            if action == "power":
                self.mock.set_power(dev_id, bool(payload.get("on", True)))
            elif action == "child_power":
                self.mock.set_child_power(dev_id, str(payload.get("child_id")), bool(payload.get("on", True)))
            elif action == "brightness":
                self.mock.set_brightness(dev_id, int(payload.get("brightness", 100)))
            elif action == "color":
                self.mock.set_color(
                    dev_id,
                    int(payload.get("hue", 0)),
                    int(payload.get("saturation", 100)),
                    int(payload["brightness"]) if payload.get("brightness") is not None else None,
                )
            elif action == "temp":
                self.mock.set_color_temp(
                    dev_id,
                    int(payload.get("kelvin", 4000)),
                    int(payload["brightness"]) if payload.get("brightness") is not None else None,
                )
            elif action == "effect":
                self.mock.set_effect(dev_id, payload.get("effect"))
            elif action == "status_led":
                self.mock.set_status_led(dev_id, bool(payload.get("enabled", True)))
            elif action == "alarm":
                self.mock.trigger_alarm(dev_id, bool(payload.get("active", True)), payload.get("sound"))
            state = self.mock.get_state(entry)
            self._last_states[dev_id] = state
            if self.on_state_change:
                await self.on_state_change(state)
            return state

        async with self._get_lock(dev_id):
            dev = await self._connect(entry)
            await execute_device_action(dev, action, payload)
            await asyncio.wait_for(dev.update(), timeout=4.0)
            state = extract_device_state(entry, dev)
            self._last_states[dev_id] = state
            if self.on_state_change:
                await self.on_state_change(state)
            return state

    def build_diagnostics(self) -> dict[str, Any]:
        """Produce an anonymized diagnostics report safe to paste into GitHub issues."""
        import platform
        import sys

        import kasa

        from tapodesk import __version__

        sanitized_devices = []
        for idx, state in enumerate(self.get_cached_states(), start=1):
            sanitized_devices.append(
                {
                    "index": idx,
                    "model": state.get("model"),
                    "device_type": state.get("device_type"),
                    "firmware": state.get("firmware"),
                    "online": state.get("online"),
                    "capabilities": state.get("capabilities"),
                    "has_light": state.get("light") is not None,
                    "light_effects_count": len((state.get("light") or {}).get("effects") or []),
                    "has_energy": state.get("energy") is not None,
                    "children_count": len(state.get("children") or []),
                    "sensors_count": len(state.get("sensors") or []),
                    "features": [f["id"] for f in (state.get("features") or [])],
                    "error_code": state.get("error_code"),
                }
            )
        return {
            "tapodesk_version": __version__,
            "python_version": sys.version.split()[0],
            "python_kasa_version": getattr(kasa, "__version__", "unknown"),
            "os": f"{platform.system()} {platform.release()}",
            "demo_mode": self.demo_mode,
            "devices": sanitized_devices,
        }
