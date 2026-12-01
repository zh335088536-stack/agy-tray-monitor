"""Command-line entrypoint for agy-monitor."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from pathlib import Path

from agy_monitor.core.models import (
    SessionMetrics,
    format_menu_lines,
    format_tooltip,
)
from agy_monitor.core.reader import (
    MonitorReader,
    get_antigravity_dir,
    list_all_conversations,
    run_diagnostics,
)
from agy_monitor.platform.paths import VALID_MODES


def _print_metrics(m: SessionMetrics) -> None:
    tip = format_tooltip(m)
    lines = format_menu_lines(m)
    print(f"ID: {m.conversation_id} (source={m.source}, calls={m.call_count})")
    print(f"Tooltip ({len(tip)} chars): {tip}")
    for key in ("model", "context", "round", "cache", "session", "conv"):
        print(f"  {lines[key]}")


def _sample_metrics(base: SessionMetrics | None, pct: float | None) -> SessionMetrics | None:
    if pct is None:
        return None
    if base is not None:
        used = int(base.context_limit * (pct / 100.0))
        return dataclasses.replace(
            base,
            context_used=used,
            context_pct=pct,
            status="running" if pct < 50.0 else "idle",
        )
    return SessionMetrics(
        conversation_id="sample",
        title="Sample Session",
        workspace="sample",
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


def _configure_utf8_stdio() -> None:
    """Ensure stdout/stderr never crash on non-UTF-8 Windows consoles (e.g. cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError):
                pass


def run_self_test(data_dir: str | None = None) -> int:
    """Verify local data reader, tooltip length, and Qt painters offscreen."""
    _configure_utf8_stdio()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtWidgets import QApplication

    from agy_monitor.ui.painter import (
        paint_detail_card,
        paint_floating_icon,
        paint_floating_pill,
        render_tray_pixmap,
    )
    from agy_monitor.ui.widgets import CARD_SIZE, ICON_SIZE, PILL_SIZE

    app = QApplication.instance() or QApplication([])
    assert app is not None

    base = get_antigravity_dir(data_dir)
    metrics = MonitorReader(base).poll(force=True)
    tooltip = format_tooltip(metrics)
    lines = format_menu_lines(metrics)
    assert len(tooltip) <= 100, f"Tooltip exceeds 100 chars: {len(tooltip)}"

    for pct in (None, 12.0, 62.5, 89.0):
        tray_pm = render_tray_pixmap(pct, is_running=(pct == 12.0))
        assert tray_pm.width() == 128 and tray_pm.height() == 128

        sample = _sample_metrics(metrics, pct)
        for size, paint_fn in (
            (ICON_SIZE, lambda p, r, s=sample: paint_floating_icon(p, r, s)),
            (PILL_SIZE, lambda p, r, s=sample: paint_floating_pill(p, r, s)),
            (CARD_SIZE, lambda p, r, s=sample, pin=(pct == 62.5): paint_detail_card(p, r, s, pinned=pin)),
        ):
            pm = QPixmap(size[0], size[1])
            pm.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pm)
            paint_fn(painter, QRectF(0.0, 0.0, float(size[0]), float(size[1])))
            painter.end()
            assert not pm.isNull() and pm.width() == size[0] and pm.height() == size[1]

    print("Self-test PASSED (PySide6 tray + floating icon + pill + detail card)")
    print(f"Tooltip ({len(tooltip)} chars): {tooltip}")
    for key in ("model", "context", "round", "cache", "session", "conv"):
        print(f"  {lines[key]}")
    return 0


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="agy-monitor",
        description="Minimalist local read-only Antigravity floating HUD & tray monitor",
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default=None,
        help="Initial display mode override: icon, pill, or tray",
    )
    parser.add_argument(
        "--always-show",
        action="store_true",
        help="Show HUD/tray even when Antigravity is not running",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Override Antigravity local storage directory (default: ~/.gemini/antigravity)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Print active conversation metrics once to stdout and exit",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Print metrics for all locally stored conversations and exit",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="Print sanitized local storage diagnostics as JSON and exit",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Verify data reading, PySide6 painters, and tooltip limits offscreen",
    )
    parser.add_argument(
        "--test-run",
        type=float,
        default=None,
        metavar="SECONDS",
        help="Launch real PySide6 floating HUD + tray icon for N seconds then exit cleanly",
    )
    args = parser.parse_args(argv)

    base = get_antigravity_dir(args.data_dir)

    if args.diagnose:
        print(json.dumps(run_diagnostics(base), ensure_ascii=False, indent=2))
        return 0

    if args.all:
        items = list_all_conversations(base)
        if not items:
            print("No local Antigravity conversations found.")
            return 0
        for item in items:
            _print_metrics(item)
            print()
        return 0

    if args.once:
        m = MonitorReader(base).poll(force=True)
        if m is None:
            print("No active Antigravity conversation found.")
            return 0
        _print_metrics(m)
        return 0

    if args.self_test:
        return run_self_test(args.data_dir)

    from agy_monitor.ui.app import AgyMonitorApp

    app = AgyMonitorApp(
        initial_mode=args.mode,
        data_dir=Path(args.data_dir) if args.data_dir else None,
        test_run_seconds=args.test_run,
        always_show=args.always_show,
    )
    return app.run()
