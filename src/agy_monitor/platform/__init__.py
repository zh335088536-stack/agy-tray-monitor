"""Cross-platform OS path, autostart, and process detection helpers."""

from __future__ import annotations

from agy_monitor.platform.autostart import (
    is_autostart_enabled,
    is_autostart_supported,
    set_autostart,
)
from agy_monitor.platform.paths import (
    VALID_MODES,
    get_config_dir,
    get_config_path,
    load_config,
    save_config,
)
from agy_monitor.platform.process import is_antigravity_running

__all__ = [
    "VALID_MODES",
    "get_config_dir",
    "get_config_path",
    "is_antigravity_running",
    "is_autostart_enabled",
    "is_autostart_supported",
    "load_config",
    "save_config",
    "set_autostart",
]
