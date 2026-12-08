"""AION desktop app: one local process with its own window, tray icon and hotkey.

    python -m backend.desktop.app          (or run_desktop.bat)

* starts the AION backend on 127.0.0.1 (if it is not already running);
* serves the built interface (frontend/dist) from the backend, so no
  development server is needed - run ``npm run build`` in frontend/ once;
* opens AION in its own app window: pywebview if installed, otherwise
  Microsoft Edge / Chrome in "app" mode (no tabs or address bar), otherwise
  the default browser;
* puts an AION icon in the system tray (Open / Quit);
* registers the global hotkey **Ctrl+Shift+Space** to bring AION to the front.

No shell commands are run: browsers are started with a fixed argument list.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
PORT = int(os.getenv("AION_PORT", "8000"))
URL = f"http://{HOST}:{PORT}/"
WINDOW_TITLE = "AION"
HOTKEY_ID = 0xA10
MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0002, 0x0004, 0x4000
VK_SPACE, WM_HOTKEY = 0x20, 0x0312


def _port_open() -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, PORT)) == 0


def start_backend() -> threading.Thread | None:
    if _port_open():
        return None
    import uvicorn

    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    config = uvicorn.Config("backend.main:app", host=HOST, port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="aion-backend")
    thread.start()
    for _ in range(120):
        if _port_open():
            break
        time.sleep(0.25)
    return thread


def _browser_exe() -> str | None:
    candidates = [
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return shutil.which("msedge") or shutil.which("chrome")


class Window:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None

    def open(self) -> None:
        if self.focus():
            return
        exe = _browser_exe()
        if exe:
            profile = ROOT / "database" / ".desktop-profile"
            profile.mkdir(parents=True, exist_ok=True)
            self.process = subprocess.Popen([exe, f"--app={URL}", f"--user-data-dir={profile}",
                                             "--window-size=1280,860", "--no-first-run"])
        else:
            webbrowser.open(URL)

    @staticmethod
    def focus() -> bool:
        """Bring an existing AION window to the front."""
        try:
            import win32con  # type: ignore
            import win32gui  # type: ignore
        except ImportError:
            return False
        found: list[int] = []

        def visit(hwnd, _):
            # Exact title only: other windows (an editor showing this project, a browser tab)
            # can also have titles that start with "AION".
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == WINDOW_TITLE:
                found.append(hwnd)

        win32gui.EnumWindows(visit, None)
        if not found:
            return False
        hwnd = found[0]
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:  # noqa: BLE001 - Windows may refuse focus stealing
            pass
        return True


PROFILE_DIR = ROOT / "database" / ".desktop-profile"


def close_orphan_webviews(profile: Path = PROFILE_DIR) -> int:
    """Ends WebView2 processes left behind by an AION window that was not closed cleanly.

    They keep AION's browser profile folder locked, and a new AION window then fails
    to start ("The requested resource is in use") and closes. Only processes started
    with AION's own profile folder are touched; Edge and other apps are never affected.
    """
    try:
        import psutil
    except ImportError:
        return 0
    marker = str(profile).lower()
    found = []
    for proc in psutil.process_iter(["name", "cmdline"]):
        try:
            if (proc.info["name"] or "").lower() != "msedgewebview2.exe":
                continue
            if marker in " ".join(proc.info["cmdline"] or []).lower():
                found.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    for proc in found:
        try:
            proc.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    if found:
        psutil.wait_procs(found, timeout=5)
    return len(found)


def hotkey_loop(on_press) -> None:
    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_SPACE):
        print("AION: Ctrl+Shift+Space is already used by another program; hotkey disabled.")
        return
    msg = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                on_press()
    finally:
        user32.UnregisterHotKey(None, HOTKEY_ID)


def tray(window, stop: threading.Event, on_quit=None) -> None:
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        return
    icon_file = Path(__file__).with_name("aion.ico")  # made by scripts/create_shortcut.py
    if icon_file.exists():
        image = Image.open(icon_file)
    else:
        image = Image.new("RGB", (64, 64), color=(12, 14, 18))
        draw = ImageDraw.Draw(image)
        draw.ellipse((8, 8, 56, 56), fill=(77, 201, 255), outline=(180, 240, 255), width=2)
        draw.ellipse((24, 24, 40, 40), fill=(12, 14, 18))

    def quit_app(icon, _item):
        icon.stop()
        stop.set()
        if on_quit is not None:
            on_quit()

    icon = pystray.Icon("AION", image, "AION (Ctrl+Shift+Space)", menu=pystray.Menu(
        pystray.MenuItem("Open AION", lambda icon, item: window.open(), default=True),
        pystray.MenuItem("Quit", quit_app),
    ))
    icon.run()


def _log_when_windowless() -> None:
    """Started from the desktop icon (pythonw.exe) there is no console: write messages to a log file."""
    if sys.stdout is None or sys.stderr is None:
        log = open(ROOT / "database" / "desktop.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
        print(f"--- AION started {time.strftime('%Y-%m-%d %H:%M:%S')}")


def main() -> None:
    _log_when_windowless()
    # Only one AION window: a second launch brings the open one to the front.
    if Window.focus():
        print("AION is already open.")
        return
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        print("AION: the interface has not been built yet. Run 'npm run build' in the frontend folder.")
    start_backend()
    if not _port_open():
        print("AION: the backend did not start.")
        return

    try:
        import webview  # type: ignore  # optional: pip install pywebview
    except ImportError:
        webview = None

    stop = threading.Event()
    window = Window()

    if webview is not None:
        if close_orphan_webviews():
            print("AION: closed WebView2 processes left over from an earlier AION window.")
        # Native Windows window (WebView2), not a browser tab.
        win = webview.create_window(WINDOW_TITLE, URL, width=1280, height=860, min_size=(900, 600),
                                    background_color="#0b1118")

        class NativeWindow:
            @staticmethod
            def open() -> None:
                win.show()
                win.restore()

        threading.Thread(target=hotkey_loop, args=(NativeWindow.open,), daemon=True).start()
        threading.Thread(target=tray, args=(NativeWindow, stop, win.destroy), daemon=True).start()
        print("AION is open in its own window (tray icon; Ctrl+Shift+Space brings it to the front).")
        webview.start(private_mode=False, storage_path=str(PROFILE_DIR))
        return

    threading.Thread(target=hotkey_loop, args=(window.open,), daemon=True).start()
    threading.Thread(target=tray, args=(window, stop), daemon=True).start()
    window.open()
    print(f"AION is running at {URL}  (tray icon; Ctrl+Shift+Space opens it; Quit from the tray menu)")
    try:
        while not stop.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
