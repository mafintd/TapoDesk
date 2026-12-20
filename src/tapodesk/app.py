"""Desktop window (pywebview), tray, hotkey, and background web server orchestrator."""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import logging
import socket
import sys
import threading
import time
import webbrowser
from typing import Any

from aiohttp import web

from tapodesk import APP_NAME
from tapodesk.desktop.hotkeys import HotkeyManager
from tapodesk.desktop.single_instance import SingleInstanceGuard
from tapodesk.desktop.tray import TrayManager
from tapodesk.server import TapoDeskRuntime, create_app

logger = logging.getLogger(__name__)


def pick_available_port(preferred: int = 8765, host: str = "127.0.0.1") -> int:
    """Return preferred port if free, otherwise ask the OS for an ephemeral free port."""
    for candidate in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, candidate))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    return preferred


class _BackgroundServerThread:
    """Runs the aiohttp TapoDeskRuntime on a dedicated asyncio thread."""

    def __init__(
        self,
        runtime: TapoDeskRuntime,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        self.runtime = runtime
        self.host = host
        self.port = port
        self.loop: asyncio.AbstractEventLoop | None = None
        self._ready = threading.Event()
        self._stop_event: asyncio.Event | None = None
        self._error: Exception | None = None
        self._thread = threading.Thread(target=self._run, name="tapodesk-server", daemon=True)

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(timeout=10.0)
        if self._error is not None:
            raise self._error

    def _run(self) -> None:
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._serve())
        except Exception as exc:
            self._error = exc
            self._ready.set()
        finally:
            self.loop.close()

    async def _serve(self) -> None:
        app = create_app(self.runtime)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        await site.start()
        self._stop_event = asyncio.Event()
        self._ready.set()
        await self._stop_event.wait()
        await runner.cleanup()

    def submit(self, coro: Any) -> None:
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self.loop)

    def stop(self) -> None:
        if self.loop and self._stop_event is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(self._stop_event.set)
        self._thread.join(timeout=5.0)


def run_web_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    demo_mode: bool = False,
    allow_lan: bool = False,
    open_browser: bool = True,
) -> None:
    """Run TapoDesk in browser/headless web server mode."""
    bind_host = "0.0.0.0" if allow_lan else host
    runtime = TapoDeskRuntime(demo_mode=demo_mode, allow_lan=allow_lan)
    app = create_app(runtime)
    display_host = "127.0.0.1" if bind_host == "0.0.0.0" else bind_host
    url = f"http://{display_host}:{port}"

    async def _on_startup(_: web.Application) -> None:
        print(f"{APP_NAME} web server running at {url}" + (" (Demo Mode)" if demo_mode else ""), flush=True)
        if open_browser:
            webbrowser.open(url)

    app.on_startup.append(_on_startup)
    web.run_app(app, host=bind_host, port=port, print=None)


def run_desktop_app(
    port: int | None = None,
    demo_mode: bool = False,
    start_minimized: bool = False,
) -> None:
    """Run TapoDesk as a single-instance cross-platform desktop app with tray & global hotkeys."""
    guard = SingleInstanceGuard(demo_mode=demo_mode)
    if not guard.acquire():
        # Another TapoDesk instance is already running -> focus/open its window and exit
        guard.wake_existing_instance()
        return

    chosen_port = pick_available_port(port or 8765)
    url = f"http://127.0.0.1:{chosen_port}"

    server_thread: _BackgroundServerThread | None = None
    tray_ref: list[TrayManager] = []
    window_ref: list[Any] = []
    flyout_ref: list[Any] = []
    hidden_in_tray = [False]
    flyout_visible = [False]
    flyout_loaded = [False]
    flyout_last_hide = [0.0]
    flyout_last_show = [0.0]
    quitting = threading.Event()
    cleaned_up = threading.Event()

    def _hide_flyout() -> None:
        if not flyout_ref:
            return
        flyout_visible[0] = False
        flyout_last_hide[0] = time.monotonic()
        with contextlib.suppress(Exception):
            flyout_ref[0].hide()

    def _compute_flyout_height() -> int:
        devs = [d for d in runtime.devices.get_cached_states() if d.get("has_power") or d.get("children")]
        dev_count = max(1, min(len(devs), 4))
        return max(340, min(610, dev_count * 84 + 258))

    def _configure_flyout_form(fly: Any) -> None:
        if sys.platform != "win32":
            return
        for _ in range(60):
            if getattr(fly, "native", None) is not None:
                break
            time.sleep(0.05)
        form = getattr(fly, "native", None)
        if form is None:
            return
        with contextlib.suppress(Exception):
            import System

            def _setup_winforms() -> None:
                hwnd = form.Handle.ToInt32()
                # Hide from taskbar via Win32 WS_EX_TOOLWINDOW without calling
                # form.ShowInTaskbar = False (which recreates HWND and kills WebView2!)
                with contextlib.suppress(Exception):
                    user32 = ctypes.windll.user32
                    gwl_exstyle = -20
                    ws_ex_toolwindow = 0x00000080
                    ws_ex_appwindow = 0x00040000
                    style = user32.GetWindowLongW(hwnd, gwl_exstyle)
                    user32.SetWindowLongW(hwnd, gwl_exstyle, (style | ws_ex_toolwindow) & ~ws_ex_appwindow)
                    dwmapi = ctypes.windll.dwmapi
                    dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
                    dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)

                def _on_deactivate(_sender: Any, _args: Any) -> None:
                    # Grace window prevents Windows 11 ^ tray overflow dismissal from hiding our flyout
                    if flyout_visible[0] and (time.monotonic() - flyout_last_show[0] > 0.45):
                        _hide_flyout()

                form.Deactivate += _on_deactivate

            form.Invoke(System.Action(_setup_winforms))

    def _position_and_show_flyout(click_pos: tuple[int, int] | None = None) -> None:
        import webview

        logical_w = 340
        logical_h = _compute_flyout_height()
        flyout_url = f"{url}/tray"

        if not flyout_ref:
            fly = webview.create_window(
                title=f"{APP_NAME} Quick Control",
                url=flyout_url,
                width=logical_w,
                height=logical_h,
                min_size=(300, 260),
                resizable=False,
                frameless=True,
                easy_drag=False,
                shadow=True,
                on_top=True,
                hidden=False,
                background_color="#13161f",
            )
            flyout_ref.append(fly)
            flyout_loaded[0] = True

            def _on_flyout_closing() -> bool:
                if quitting.is_set():
                    return True
                _hide_flyout()
                return False

            fly.events.closing += _on_flyout_closing
            _configure_flyout_form(fly)

        fly = flyout_ref[0]
        if sys.platform == "win32" and getattr(fly, "native", None) is not None:
            with contextlib.suppress(Exception):
                import System
                import System.Drawing as Drawing
                import System.Windows.Forms as WinForms

                form = fly.native

                def _ui_show() -> None:
                    scale = float(getattr(form, "_scale", 1.0) or 1.0)
                    phys_w = int(logical_w * scale)
                    phys_h = int(logical_h * scale)
                    if click_pos is not None:
                        pt = Drawing.Point(click_pos[0], click_pos[1])
                    else:
                        pt = WinForms.Cursor.Position
                    wa = WinForms.Screen.FromPoint(pt).WorkingArea
                    margin = int(10 * scale)
                    x = max(wa.Left + margin, min(pt.X - phys_w // 2, wa.Right - phys_w - margin))
                    y = max(wa.Top + margin, wa.Bottom - phys_h - margin)
                    form.Size = Drawing.Size(phys_w, phys_h)
                    form.Location = Drawing.Point(int(x), int(y))
                    form.TopMost = True
                    form.Show()
                    form.Activate()
                    with contextlib.suppress(Exception):
                        ctypes.windll.user32.SetForegroundWindow(form.Handle.ToInt32())

                flyout_last_show[0] = time.monotonic()
                flyout_visible[0] = True
                form.Invoke(System.Action(_ui_show))
                return

        with contextlib.suppress(Exception):
            flyout_last_show[0] = time.monotonic()
            flyout_visible[0] = True
            fly.resize(logical_w, logical_h)
            fly.show()

    def _toggle_flyout() -> None:
        if flyout_visible[0]:
            _hide_flyout()
            return
        if time.monotonic() - flyout_last_hide[0] < 0.28:
            return
        click_pos: tuple[int, int] | None = None
        if sys.platform == "win32":
            with contextlib.suppress(Exception):
                from ctypes import wintypes

                pt = wintypes.POINT()
                if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                    click_pos = (int(pt.x), int(pt.y))
        threading.Thread(target=_position_and_show_flyout, args=(click_pos,), daemon=True).start()

    def _show_window(view: str | None = None) -> None:
        _hide_flyout()
        if not window_ref:
            webbrowser.open(url)
            return
        win = window_ref[0]
        if hidden_in_tray[0]:
            with contextlib.suppress(Exception):
                win.load_url(url)
                hidden_in_tray[0] = False

        if sys.platform == "win32" and getattr(win, "native", None) is not None:
            with contextlib.suppress(Exception):
                import System
                import System.Windows.Forms as WinForms

                form = win.native

                def _bring_to_front() -> None:
                    form.Show()
                    form.WindowState = WinForms.FormWindowState.Normal
                    form.TopMost = True
                    form.TopMost = False
                    form.Activate()
                    with contextlib.suppress(Exception):
                        ctypes.windll.user32.SetForegroundWindow(form.Handle.ToInt32())

                form.Invoke(System.Action(_bring_to_front))
                return

        with contextlib.suppress(Exception):
            win.show()
            win.restore()
            win.on_top = True
            win.on_top = False

    def _dispatch_scene(scene_id: str, source: str = "tray") -> None:
        if server_thread is None:
            return

        async def _apply() -> None:
            try:
                res = await runtime.scenes.apply_scene(scene_id, source=source)
                await runtime.broadcast("scene_applied", {"scene": res["scene"], "devices": res["devices"]})
                runtime.notify_tray()
            except Exception as exc:
                logger.warning("Failed to apply scene %s: %s", scene_id, exc)

        server_thread.submit(_apply())

    def _dispatch_device_toggle(device_id: str, target_on: bool) -> None:
        if server_thread is None:
            return

        async def _toggle() -> None:
            try:
                await runtime.devices.perform_action(device_id, "power", {"on": target_on})
                runtime.notify_tray()
            except Exception as exc:
                logger.warning("Failed to toggle device %s from tray: %s", device_id, exc)

        server_thread.submit(_toggle())

    def _on_hotkey_trigger(hk: dict[str, Any]) -> None:
        action_type = hk.get("action_type")
        target_id = str(hk.get("target_id") or "")
        if action_type == "scene" and target_id:
            _dispatch_scene(target_id, source="hotkey")

    hotkeys = HotkeyManager(on_trigger=_on_hotkey_trigger)

    def _cleanup_resources() -> None:
        if cleaned_up.is_set():
            return
        cleaned_up.set()
        hotkeys.stop()
        if tray_ref:
            tray_ref[0].stop()
        server_thread.stop()
        guard.release()

    def _request_quit() -> None:
        """Clean GUI-thread shutdown triggered from tray/flyout Quit button."""
        if quitting.is_set():
            return
        quitting.set()
        if flyout_ref:
            with contextlib.suppress(Exception):
                flyout_ref[0].destroy()
            flyout_ref.clear()
        if window_ref:
            with contextlib.suppress(Exception):
                window_ref[0].destroy()

    runtime = TapoDeskRuntime(
        demo_mode=demo_mode,
        allow_lan=False,
        hotkey_status_provider=hotkeys.status,
        on_hotkeys_changed=hotkeys.reload,
        on_tray_refresh=lambda: tray_ref[0].refresh() if tray_ref else None,
        on_show_window=_show_window,
        on_hide_flyout=_hide_flyout,
        on_quit_app=_request_quit,
        instance_token=guard.token,
    )

    server_thread = _BackgroundServerThread(runtime, host="127.0.0.1", port=chosen_port)
    server_thread.start()
    guard.publish_running_info(chosen_port)
    hotkeys.reload(runtime.config.list_hotkeys())

    tray = TrayManager(
        get_devices=runtime.devices.get_cached_states,
        get_scenes=runtime.config.list_scenes,
        on_toggle_device=_dispatch_device_toggle,
        on_toggle_flyout=_toggle_flyout,
        on_open=lambda: _show_window("dashboard"),
        on_apply_scene=lambda sid: _dispatch_scene(sid, source="tray"),
        on_quit=_request_quit,
    )
    tray_ref.append(tray)
    tray_started = tray.start()

    try:
        import webview
    except ImportError:
        logger.warning("pywebview is not installed; falling back to default web browser.")
        webbrowser.open(url)
        try:
            quitting.wait()
        except KeyboardInterrupt:
            pass
        finally:
            _cleanup_resources()
        return

    start_hidden = bool(start_minimized and tray_started)
    hidden_in_tray[0] = start_hidden

    window = webview.create_window(
        title=f"{APP_NAME} (Demo)" if demo_mode else APP_NAME,
        url="about:blank" if start_hidden else url,
        width=1180,
        height=760,
        min_size=(840, 560),
        background_color="#07090f",
        hidden=start_hidden,
    )
    window_ref.append(window)

    def _on_closing() -> bool:
        if quitting.is_set():
            return True
        minimize_pref = bool(runtime.config.get("preferences", {}).get("minimize_to_tray", False))
        if minimize_pref and tray_started:
            with contextlib.suppress(Exception):
                window.hide()
                window.load_url("about:blank")
                hidden_in_tray[0] = True
            return False  # Cancel close -> stay alive in system tray
        # Clean full exit: destroy secondary flyout (if created) and let WinForms close
        # the main window natively on its own UI thread -> zero disposal error popups!
        quitting.set()
        if flyout_ref:
            with contextlib.suppress(Exception):
                flyout_ref[0].destroy()
            flyout_ref.clear()
        return True

    window.events.closing += _on_closing

    try:
        webview.start(debug=False)
    finally:
        _cleanup_resources()
