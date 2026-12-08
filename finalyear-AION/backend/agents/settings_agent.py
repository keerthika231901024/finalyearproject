"""SettingsAgent: everyday PC settings by voice or text.

* volume: up / down / set to a level / mute / unmute (Windows Core Audio);
* brightness: set or change the screen brightness (laptop screens; WMI);
* dark mode on/off (the user's own Windows theme setting, reversible with undo);
* open a Settings page (Wi-Fi, Bluetooth, display, sound...): from a fixed list;
* take a screenshot into Pictures\\Screenshots (needs permission for that folder).

Every change is to the signed-in user's own settings; nothing needs
administrator rights and nothing is run as a command.
"""

from __future__ import annotations

import ctypes
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from backend.agents.base_agent import BaseAgent

SETTINGS_PAGES = {
    "wifi": "ms-settings:network-wifi", "wi-fi": "ms-settings:network-wifi", "internet": "ms-settings:network-status",
    "network": "ms-settings:network-status", "bluetooth": "ms-settings:bluetooth", "display": "ms-settings:display",
    "screen": "ms-settings:display", "brightness": "ms-settings:display", "sound": "ms-settings:sound",
    "volume": "ms-settings:apps-volume", "battery": "ms-settings:batterysaver", "power": "ms-settings:powersleep",
    "updates": "ms-settings:windowsupdate", "windows update": "ms-settings:windowsupdate",
    "apps": "ms-settings:appsfeatures", "default apps": "ms-settings:defaultapps",
    "notifications": "ms-settings:notifications", "storage": "ms-settings:storagesense",
    "background": "ms-settings:personalization-background", "wallpaper": "ms-settings:personalization-background",
    "theme": "ms-settings:colors", "colors": "ms-settings:colors", "personalization": "ms-settings:personalization",
    "mouse": "ms-settings:mousetouchpad", "touchpad": "ms-settings:devices-touchpad",
    "keyboard": "ms-settings:keyboard", "printers": "ms-settings:printers", "printer": "ms-settings:printers",
    "language": "ms-settings:regionlanguage", "speech": "ms-settings:speech", "time": "ms-settings:dateandtime",
    "date": "ms-settings:dateandtime", "microphone": "ms-settings:privacy-microphone",
    "camera": "ms-settings:privacy-webcam", "privacy": "ms-settings:privacy", "accounts": "ms-settings:yourinfo",
    "night light": "ms-settings:nightlight", "focus": "ms-settings:focus", "accessibility": "ms-settings:easeofaccess",
    "about": "ms-settings:about", "hotspot": "ms-settings:network-mobilehotspot", "vpn": "ms-settings:network-vpn",
    "airplane mode": "ms-settings:network-airplanemode",
}

_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


class _CoInit:
    """COM must be initialised in each worker thread that uses it (kept for the thread's life)."""

    def __enter__(self):
        from backend.services.com import ensure_com

        ensure_com()
        return self

    def __exit__(self, *exc):
        return False


class WindowsAudio:
    """Master volume of the default speakers (0-100)."""

    def _endpoint(self):
        from comtypes import CLSCTX_ALL  # type: ignore
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore

        speakers = AudioUtilities.GetSpeakers()
        interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        # QueryInterface (not ctypes.cast): it takes its own reference, so the
        # object is released exactly once when Python frees it.
        return interface.QueryInterface(IAudioEndpointVolume)

    def get(self) -> tuple[int, bool]:
        with _CoInit():
            ep = self._endpoint()
            return round(ep.GetMasterVolumeLevelScalar() * 100), bool(ep.GetMute())

    def set(self, level: int | None = None, mute: bool | None = None) -> tuple[int, bool]:
        with _CoInit():
            ep = self._endpoint()
            if level is not None:
                ep.SetMasterVolumeLevelScalar(max(0, min(100, level)) / 100, None)
                if level > 0 and mute is None:
                    ep.SetMute(0, None)
            if mute is not None:
                ep.SetMute(1 if mute else 0, None)
            return round(ep.GetMasterVolumeLevelScalar() * 100), bool(ep.GetMute())


class WindowsBrightness:
    """Brightness of built-in laptop screens (external monitors usually do not support this)."""

    def get(self) -> int | None:
        import win32com.client  # type: ignore

        with _CoInit():
            wmi = win32com.client.GetObject(r"winmgmts:\\.\root\WMI")
            for item in wmi.ExecQuery("SELECT CurrentBrightness FROM WmiMonitorBrightness"):
                return int(item.CurrentBrightness)
        return None

    def set(self, level: int) -> int | None:
        import win32com.client  # type: ignore

        with _CoInit():
            wmi = win32com.client.GetObject(r"winmgmts:\\.\root\WMI")
            methods = list(wmi.ExecQuery("SELECT * FROM WmiMonitorBrightnessMethods"))
            if not methods:
                return None
            for m in methods:
                # WMI methods are called with named input parameters.
                params = m.Methods_("WmiSetBrightness").InParameters.SpawnInstance_()
                params.Properties_.Item("Timeout").Value = 1
                params.Properties_.Item("Brightness").Value = max(0, min(100, level))
                m.ExecMethod_("WmiSetBrightness", params)
        return level


class WindowsTheme:
    def get_dark(self) -> bool:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0

    def set_dark(self, dark: bool) -> None:
        import winreg

        light = 0 if dark else 1
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, light)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, light)
        # Tell open windows that the theme changed (same message the Settings app sends).
        hwnd_broadcast, wm_settingchange, smto_abortifhung = 0xFFFF, 0x001A, 0x0002
        result = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(hwnd_broadcast, wm_settingchange, 0, "ImmersiveColorSet",
                                                 smto_abortifhung, 2000, ctypes.byref(result))


def _grab_screen(path: Path) -> None:
    from PIL import ImageGrab

    ImageGrab.grab(all_screens=True).save(path, "PNG")


class SettingsAgent(BaseAgent):
    """Volume, brightness, dark mode, Settings pages and screenshots."""

    name = "SettingsAgent"
    EXECUTABLE_ACTIONS = frozenset({"set_volume", "set_brightness", "set_dark_mode", "open_settings_page",
                                    "take_screenshot"})

    def __init__(self, audio: Any = None, brightness: Any = None, theme: Any = None,
                 opener: Callable[[str], None] | None = None, grabber: Callable[[Path], None] | None = None) -> None:
        self.audio = audio or WindowsAudio()
        self.brightness = brightness or WindowsBrightness()
        self.theme = theme or WindowsTheme()
        self._open = opener or os.startfile  # type: ignore[attr-defined]
        self._grab = grabber or _grab_screen

    # ---------------------------------------------------------------- volume
    def set_volume(self, level: int | None = None, change: int | None = None, mute: bool | None = None) -> dict[str, Any]:
        before, was_muted = self.audio.get()
        target = None
        if level is not None:
            target = int(level)
        elif change is not None:
            target = before + int(change)
        if target is not None:
            target = max(0, min(100, target))
        after, muted = self.audio.set(target, mute)
        if mute is True:
            message = "Sound muted."
        elif mute is False and target is None:
            message = f"Sound unmuted (volume {after}%)."
        else:
            message = f"Volume set to {after}%." + (" Sound is muted." if muted else "")
        return {"action": "set_volume", "status": "COMPLETED", "message": message, "volume": after,
                "muted": muted, "previous": {"volume": before, "muted": was_muted}}

    # ------------------------------------------------------------ brightness
    def set_brightness(self, level: int | None = None, change: int | None = None) -> dict[str, Any]:
        try:
            before = self.brightness.get()
        except Exception:  # noqa: BLE001
            before = None
        if before is None:
            return {"action": "set_brightness", "status": "FAILED", "error": "Not supported",
                    "message": "This screen's brightness can't be changed from Windows (usually an external monitor). "
                               "Use the monitor's buttons instead."}
        target = int(level) if level is not None else before + int(change or 0)
        target = max(5, min(100, target))  # never 0: a black screen looks broken
        try:
            done = self.brightness.set(target)
        except Exception:  # noqa: BLE001
            done = None
        if done is None:
            return {"action": "set_brightness", "status": "FAILED", "error": "Brightness change refused",
                    "message": "Windows did not accept the brightness change for this screen. "
                               "Use the brightness keys or the monitor's buttons instead."}
        return {"action": "set_brightness", "status": "COMPLETED", "brightness": target,
                "previous": {"brightness": before}, "message": f"Brightness set to {target}%."}

    # ------------------------------------------------------------- dark mode
    def set_dark_mode(self, enabled: bool) -> dict[str, Any]:
        enabled = bool(enabled)
        before = self.theme.get_dark()
        if before != enabled:
            self.theme.set_dark(enabled)
        return {"action": "set_dark_mode", "status": "COMPLETED", "dark_mode": enabled,
                "previous": {"dark_mode": before},
                "message": ("Dark mode is on." if enabled else "Light mode is on.")
                           + ("" if before != enabled else " (It was already set.)")}

    # --------------------------------------------------------- settings page
    def open_settings_page(self, page: str) -> dict[str, Any]:
        key = page.lower().strip()
        uri = SETTINGS_PAGES.get(key)
        if uri is None:
            raise ValueError(f"I don't know a Settings page called '{page}'.")
        self._open(uri)
        return {"action": "open_settings_page", "status": "COMPLETED", "page": key,
                "message": f"Opened {key} settings."}

    # ------------------------------------------------------------ screenshot
    def take_screenshot(self, folder: str, delay_seconds: int | None = None) -> dict[str, Any]:
        target = Path(folder)
        target.mkdir(parents=True, exist_ok=True)
        if delay_seconds:
            time.sleep(max(0, min(10, int(delay_seconds))))
        path = target / f"Screenshot {datetime.now():%Y-%m-%d %H-%M-%S}.png"
        n = 1
        while path.exists():
            path = target / f"Screenshot {datetime.now():%Y-%m-%d %H-%M-%S} ({n}).png"
            n += 1
        self._grab(path)
        return {"action": "take_screenshot", "status": "COMPLETED", "path": str(path),
                "message": f"Screenshot saved as {path.name} in {target.name}."}

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
