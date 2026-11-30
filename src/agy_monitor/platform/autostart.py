"""Cross-platform login autostart helpers (Windows Registry / macOS LaunchAgent)."""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path

WIN_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WIN_VALUE_NAME = "AgyMonitor"
MAC_LABEL = "com.agymonitor.app"


def is_autostart_supported() -> bool:
    return sys.platform in ("win32", "darwin")


def _mac_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"


def _win_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else exe
    return f'"{runner}" -m agy_monitor'


def _mac_program_args() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "agy_monitor"]


def is_autostart_enabled() -> bool:
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, WIN_VALUE_NAME)
                return bool(val)
        except OSError:
            return False
    if sys.platform == "darwin":
        return _mac_plist_path().is_file()
    return False


def set_autostart(enabled: bool) -> bool:
    """Enable or disable login autostart on Windows or macOS."""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                if enabled:
                    winreg.SetValueEx(key, WIN_VALUE_NAME, 0, winreg.REG_SZ, _win_command())
                else:
                    try:
                        winreg.DeleteValue(key, WIN_VALUE_NAME)
                    except FileNotFoundError:
                        pass
            return True
        except OSError:
            return False

    if sys.platform == "darwin":
        plist_path = _mac_plist_path()
        try:
            if enabled:
                plist_path.parent.mkdir(parents=True, exist_ok=True)
                payload = {
                    "Label": MAC_LABEL,
                    "ProgramArguments": _mac_program_args(),
                    "RunAtLoad": True,
                    "KeepAlive": False,
                }
                with plist_path.open("wb") as f:
                    plistlib.dump(payload, f)
            else:
                plist_path.unlink(missing_ok=True)
            return True
        except OSError:
            return False

    return False
