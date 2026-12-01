"""Cross-platform user configuration directory and persistence."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

VALID_MODES = ("icon", "pill", "tray")
APP_DIR_NAME = "agy-monitor"


def get_config_dir() -> Path:
    """Return standard per-user configuration directory for Windows/macOS/Linux."""
    env_override = os.environ.get("AGY_MONITOR_CONFIG_DIR")
    if env_override:
        return Path(env_override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(xdg) / APP_DIR_NAME


def get_config_path(config_dir: Path | None = None) -> Path:
    return (config_dir or get_config_dir()) / "config.json"


def load_config(config_dir: Path | None = None) -> dict[str, Any]:
    """Load persisted widget settings from user config directory."""
    default: dict[str, Any] = {
        "mode": "icon",
        "x": None,
        "y": None,
        "topmost": True,
        "alpha": 0.94,
        "follow_antigravity": True,
    }
    path = get_config_path(config_dir)
    if not path.is_file():
        return default
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return default
        if raw.get("mode") in VALID_MODES:
            default["mode"] = raw["mode"]
        if isinstance(raw.get("x"), int) and isinstance(raw.get("y"), int):
            default["x"] = raw["x"]
            default["y"] = raw["y"]
        if isinstance(raw.get("topmost"), bool):
            default["topmost"] = raw["topmost"]
        if isinstance(raw.get("alpha"), (int, float)):
            default["alpha"] = max(0.4, min(1.0, float(raw["alpha"])))
        if isinstance(raw.get("follow_antigravity"), bool):
            default["follow_antigravity"] = raw["follow_antigravity"]
    except Exception:
        pass
    return default


def save_config(cfg: dict[str, Any], config_dir: Path | None = None) -> None:
    """Persist widget settings to user config directory."""
    path = get_config_path(config_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "mode": cfg.get("mode", "icon") if cfg.get("mode") in VALID_MODES else "icon",
            "x": cfg.get("x") if isinstance(cfg.get("x"), int) else None,
            "y": cfg.get("y") if isinstance(cfg.get("y"), int) else None,
            "topmost": bool(cfg.get("topmost", True)),
            "alpha": float(cfg.get("alpha", 0.94)),
            "follow_antigravity": bool(cfg.get("follow_antigravity", True)),
        }
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass
