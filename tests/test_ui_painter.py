"""Offscreen Qt UI painter and cross-platform config tests."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from agy_monitor.core.models import SessionMetrics
from agy_monitor.platform.paths import load_config, save_config
from agy_monitor.platform.process import is_antigravity_running
from agy_monitor.ui.painter import (
    paint_detail_card,
    paint_floating_icon,
    paint_floating_pill,
    render_tray_pixmap,
)
from agy_monitor.ui.widgets import CARD_SIZE, ICON_SIZE, PILL_SIZE


def _qt_app() -> QApplication:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    return app


def _make_sample(pct: float) -> SessionMetrics:
    return SessionMetrics(
        conversation_id="test-cid",
        title="Test Project",
        workspace="test-project",
        status="running" if pct < 50.0 else "idle",
        model_name="Gemini 4 Neon High",
        model_short="Neon High",
        phase_role="执行",
        context_used=int(512_000 * pct / 100.0),
        context_limit=512_000,
        context_pct=pct,
        cache_read=39_800,
        cache_hit_rate=88.1,
        round_input=2400,
        round_output=800,
        round_total=3200,
        session_input=100_000,
        session_output=28_500,
        session_total=128_500,
        session_cache_read=90_000,
        call_count=5,
        source="sqlite",
    )


def test_painters_render_all_states() -> None:
    _qt_app()
    for pct in (None, 12.0, 62.5, 89.0):
        tray_pm = render_tray_pixmap(pct, is_running=(pct == 12.0))
        assert not tray_pm.isNull()
        assert tray_pm.width() == 128 and tray_pm.height() == 128

        sample = None if pct is None else _make_sample(pct)
        for size, fn in (
            (ICON_SIZE, lambda p, r: paint_floating_icon(p, r, sample)),
            (PILL_SIZE, lambda p, r: paint_floating_pill(p, r, sample)),
            (CARD_SIZE, lambda p, r: paint_detail_card(p, r, sample, pinned=(pct == 62.5))),
        ):
            pm = QPixmap(size[0], size[1])
            pm.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pm)
            fn(painter, QRectF(0.0, 0.0, float(size[0]), float(size[1])))
            painter.end()
            assert not pm.isNull()
            assert pm.width() == size[0] and pm.height() == size[1]


def test_config_roundtrip(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "cfg"
    loaded_default = load_config(cfg_dir)
    assert loaded_default["mode"] == "icon"
    assert loaded_default["topmost"] is True
    assert loaded_default["follow_antigravity"] is True

    save_config(
        {
            "mode": "pill",
            "x": 120,
            "y": 340,
            "topmost": False,
            "alpha": 0.9,
            "follow_antigravity": False,
        },
        cfg_dir,
    )
    loaded = load_config(cfg_dir)
    assert loaded["mode"] == "pill"
    assert loaded["x"] == 120 and loaded["y"] == 340
    assert loaded["topmost"] is False
    assert loaded["alpha"] == 0.9
    assert loaded["follow_antigravity"] is False


def test_process_detector_returns_bool() -> None:
    assert isinstance(is_antigravity_running(), bool)
