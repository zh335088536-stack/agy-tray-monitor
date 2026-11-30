"""Cross-platform OS path and autostart helpers."""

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

__all__ = [
    "VALID_MODES",
    "get_config_dir",
    "get_config_path",
    "is_autostart_enabled",
    "is_autostart_supported",
    "load_config",
    "save_config",
    "set_autostart",
]
