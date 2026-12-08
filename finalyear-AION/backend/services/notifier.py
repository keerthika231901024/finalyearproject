"""Windows notifications for reminders and timers.

Shows a notification from a small AION tray icon (Shell_NotifyIcon balloon,
displayed as a toast on Windows 10/11) and plays the system notification
sound. Runs on its own thread with its own hidden window, so it works whether
AION is the desktop app or the backend alone.
"""

from __future__ import annotations

import logging
import queue
import threading

log = logging.getLogger("aion.notifier")


class WindowsNotifier:
    def __init__(self) -> None:
        self._queue: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self._thread: threading.Thread | None = None

    def notify(self, title: str, message: str) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, daemon=True, name="aion-notifier")
            self._thread.start()
        self._queue.put((title[:63], message[:255]))

    def _run(self) -> None:
        try:
            import win32api  # type: ignore
            import win32con  # type: ignore
            import win32gui  # type: ignore
        except ImportError:
            log.warning("pywin32 is not available; notifications are shown in the app only")
            return
        import winsound

        wc = win32gui.WNDCLASS()
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpszClassName = "AIONNotifier"
        wc.lpfnWndProc = {win32con.WM_DESTROY: lambda *a: 0}
        try:
            win32gui.RegisterClass(wc)
        except Exception:  # noqa: BLE001 - already registered in this process
            pass
        hwnd = win32gui.CreateWindow("AIONNotifier", "AION", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None)
        icon = win32gui.LoadIcon(0, win32con.IDI_INFORMATION)
        nid = (hwnd, 0, win32gui.NIF_ICON | win32gui.NIF_TIP, win32con.WM_USER + 20, icon, "AION reminders")
        win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)
        try:
            while True:
                title, message = self._queue.get()
                try:
                    winsound.MessageBeep(winsound.MB_ICONASTERISK)
                except RuntimeError:
                    pass
                win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, (
                    hwnd, 0, win32gui.NIF_INFO, win32con.WM_USER + 20, icon, "AION reminders",
                    message, 200, title, 0x01))  # NIIF_INFO
                win32gui.PumpWaitingMessages()
        finally:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (hwnd, 0))
