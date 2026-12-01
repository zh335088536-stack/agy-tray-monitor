"""Cross-platform Antigravity process detection (zero external dependencies)."""

from __future__ import annotations

import ctypes
import subprocess
import sys
from pathlib import Path

TARGET_WIN_EXES = frozenset({"antigravity.exe", "agy.exe"})
TARGET_POSIX_NAMES = frozenset({"antigravity", "agy"})


def _is_running_windows() -> bool:
    import ctypes.wintypes as wt

    TH32CS_SNAPPROCESS = 0x00000002
    MAX_PATH = 260

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wt.DWORD),
            ("cntUsage", wt.DWORD),
            ("th32ProcessID", wt.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wt.DWORD),
            ("cntThreads", wt.DWORD),
            ("th32ParentProcessID", wt.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wt.DWORD),
            ("szExeFile", ctypes.c_wchar * MAX_PATH),
        ]

    kernel32 = ctypes.windll.kernel32
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    if not snap or snap == INVALID_HANDLE_VALUE:
        return False

    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            return False
        while True:
            if entry.szExeFile.lower() in TARGET_WIN_EXES:
                return True
            if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                break
        return False
    finally:
        kernel32.CloseHandle(snap)


def _is_running_macos() -> bool:
    for name in ("Antigravity", "agy"):
        try:
            res = subprocess.run(
                ["pgrep", "-ix", name],
                capture_output=True,
                timeout=2.0,
                check=False,
            )
            if res.returncode == 0:
                return True
        except Exception:
            continue
    return False


def _is_running_linux() -> bool:
    proc = Path("/proc")
    if not proc.is_dir():
        return False
    try:
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip().lower()
                if comm in TARGET_POSIX_NAMES:
                    return True
            except OSError:
                continue
    except OSError:
        return False
    return False


def is_antigravity_running() -> bool:
    """Return True if an Antigravity app/CLI process is currently running."""
    try:
        if sys.platform == "win32":
            return _is_running_windows()
        if sys.platform == "darwin":
            return _is_running_macos()
        return _is_running_linux()
    except Exception:
        return False
