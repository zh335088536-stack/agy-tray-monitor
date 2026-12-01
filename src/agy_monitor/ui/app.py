"""Main PySide6 application controller uniting floating HUD and system tray."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QLockFile, QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from agy_monitor.core.models import SessionMetrics, format_menu_lines, format_tooltip
from agy_monitor.core.reader import MonitorReader
from agy_monitor.platform.autostart import (
    is_autostart_enabled,
    is_autostart_supported,
    set_autostart,
)
from agy_monitor.platform.paths import VALID_MODES, get_config_dir, load_config, save_config
from agy_monitor.platform.process import is_antigravity_running
from agy_monitor.ui.painter import format_badge_text, render_tray_icon, status_colors
from agy_monitor.ui.widgets import (
    DetailCardPopup,
    FloatingWidget,
    available_screen_rect,
    clamp_to_rect,
)

POLL_INTERVAL_SECONDS = 3.0
STANDBY_POLL_SECONDS = 5.0
WORK_AREA_MARGIN = 18

_MENU_QSS = """
QMenu {
    background-color: #161B22;
    color: #F1F5F9;
    border: 1px solid #30363D;
    border-radius: 8px;
    padding: 5px;
    font-size: 12px;
}
QMenu::item {
    padding: 6px 24px 6px 14px;
    border-radius: 5px;
}
QMenu::item:selected {
    background-color: #2563EB;
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #CBD5E1;
    background-color: transparent;
}
QMenu::separator {
    height: 1px;
    background: #262C36;
    margin: 4px 8px;
}
"""


class PollBridge(QObject):
    """Thread-safe signal bridge from background reader thread to Qt main thread."""

    state_ready = Signal(bool, object, bool)


class AgyMonitorApp:
    """Unified Qt application managing floating HUD, detail card, and system tray."""

    def __init__(
        self,
        initial_mode: str | None = None,
        data_dir: str | Path | None = None,
        test_run_seconds: float | None = None,
        always_show: bool = False,
    ) -> None:
        self.reader = MonitorReader(
            Path(data_dir).expanduser() if data_dir is not None else None
        )
        self.config = load_config()
        self._cli_mode_override = initial_mode in VALID_MODES
        self.mode: str = (
            initial_mode if (self._cli_mode_override and initial_mode is not None) else self.config["mode"]
        )
        self.topmost: bool = bool(self.config.get("topmost", True))
        self.alpha: float = float(self.config.get("alpha", 0.94))
        self.test_run_seconds = test_run_seconds
        self._cli_always_show = always_show
        self.follow_antigravity: bool = (
            False if always_show else bool(self.config.get("follow_antigravity", True))
        )

        self._metrics: SessionMetrics | None = None
        self._pinned = False
        self._last_visual_sig: tuple[Any, ...] | None = None
        self._ui_standby_hidden = False
        self._last_agy_running = True
        self._shutting_down = False

        self._stop_event = threading.Event()
        self._refresh_event = threading.Event()
        self._lock_file: QLockFile | None = None

        self._qt_app: QApplication | None = None
        self._bridge: PollBridge | None = None
        self._floating: FloatingWidget | None = None
        self._card: DetailCardPopup | None = None
        self._tray: QSystemTrayIcon | None = None
        self._tray_menu: QMenu | None = None
        self._hud_menu: QMenu | None = None

        self._tray_info_actions: dict[str, QAction] = {}
        self._mode_actions: list[tuple[str, QAction]] = []
        self._pin_action: QAction | None = None
        self._topmost_actions: list[QAction] = []
        self._follow_actions: list[QAction] = []
        self._autostart_actions: list[QAction] = []

        self._hover_show_timer: QTimer | None = None
        self._hover_hide_timer: QTimer | None = None

    def _acquire_lock(self) -> bool:
        if self.test_run_seconds is not None:
            return True
        cfg_dir = get_config_dir()
        cfg_dir.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(cfg_dir / "agy-monitor.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(50):
            return False
        self._lock_file = lock
        return True

    def _persist_config(self, save_mode: bool = True) -> None:
        if save_mode:
            self.config["mode"] = self.mode
        self.config["topmost"] = self.topmost
        self.config["alpha"] = self.alpha
        if not self._cli_always_show:
            self.config["follow_antigravity"] = self.follow_antigravity
        save_config(self.config)

    def _position_floating(self) -> None:
        if self._floating is None or self.mode == "tray":
            return
        w, h = self._floating.width(), self._floating.height()
        sx = self.config.get("x")
        sy = self.config.get("y")
        if isinstance(sx, int) and isinstance(sy, int):
            bounds = available_screen_rect(QPoint(sx, sy))
            x, y = clamp_to_rect(sx, sy, w, h, bounds)
        else:
            bounds = available_screen_rect()
            x = bounds.right() - w - WORK_AREA_MARGIN + 1
            y = bounds.bottom() - h - WORK_AREA_MARGIN + 1
            x, y = clamp_to_rect(x, y, w, h, bounds)
        self._floating.move(x, y)

    def _position_card(self) -> None:
        if self._floating is None or self._card is None:
            return
        fw, fh = self._floating.width(), self._floating.height()
        fx, fy = self._floating.x(), self._floating.y()
        cw, ch = self._card.width(), self._card.height()
        bounds = available_screen_rect(QPoint(fx + fw // 2, fy + fh // 2))

        cx = fx + fw - cw
        cx = max(bounds.left() + 6, min(cx, bounds.right() - cw - 5))
        cy = fy - ch - 10
        if cy < bounds.top() + 6:
            cy = min(bounds.bottom() - ch - 5, fy + fh + 10)
        self._card.move(cx, cy)

    def _show_card(self) -> None:
        if self._card is None or self.mode == "tray":
            return
        self._card.update_state(self._metrics, self._pinned)
        self._position_card()
        self._card.show()
        self._card.raise_()

    def _hide_card(self, force: bool = False) -> None:
        if self._pinned and not force:
            return
        if self._card is not None:
            self._card.hide()

    def _on_hover_enter(self) -> None:
        if self.mode == "tray":
            return
        if self._hover_hide_timer is not None:
            self._hover_hide_timer.stop()
        if (
            self._card is not None
            and not self._card.isVisible()
            and self._hover_show_timer is not None
            and not self._hover_show_timer.isActive()
        ):
            self._hover_show_timer.start(160)

    def _on_hover_leave(self) -> None:
        if self._hover_show_timer is not None:
            self._hover_show_timer.stop()
        if (
            not self._pinned
            and self._card is not None
            and self._card.isVisible()
            and self._hover_hide_timer is not None
        ):
            self._hover_hide_timer.start(350)

    def _on_drag_started(self) -> None:
        if self._hover_show_timer is not None:
            self._hover_show_timer.stop()
        if self._hover_hide_timer is not None:
            self._hover_hide_timer.stop()
        if not self._pinned:
            self._hide_card(force=True)

    def _on_floating_moved(self, x: int, y: int) -> None:
        self.config["x"] = x
        self.config["y"] = y
        self._persist_config(save_mode=not self._cli_mode_override)
        if self._card is not None and self._card.isVisible():
            self._position_card()

    def _on_toggle_pin(self) -> None:
        self._pinned = not self._pinned
        if self._pin_action is not None:
            self._pin_action.setChecked(self._pinned)
        if self._pinned:
            self._show_card()
        else:
            self._hide_card(force=True)

    def _set_mode(self, new_mode: str, user_initiated: bool = True) -> None:
        if new_mode not in VALID_MODES:
            return
        self.mode = new_mode
        if user_initiated:
            self._cli_mode_override = False
        for m_key, act in self._mode_actions:
            act.setChecked(m_key == new_mode)

        if self._floating is not None:
            if new_mode == "tray":
                self._pinned = False
                if self._pin_action is not None:
                    self._pin_action.setChecked(False)
                self._hide_card(force=True)
                self._floating.hide()
            else:
                self._floating.set_mode(new_mode)
                self._position_floating()
                self._floating.show()
                self._floating.raise_()
                if self._card is not None and self._card.isVisible():
                    self._position_card()

        if user_initiated:
            self._persist_config(save_mode=True)

    def _toggle_topmost(self) -> None:
        self.topmost = not self.topmost
        for act in self._topmost_actions:
            act.setChecked(self.topmost)
        if self._floating is not None:
            self._floating.set_topmost(self.topmost)
        if self._card is not None:
            self._card.set_topmost(self.topmost)
        self._persist_config(save_mode=not self._cli_mode_override)

    def _toggle_follow_antigravity(self, checked: bool) -> None:
        self.follow_antigravity = checked
        self._cli_always_show = False
        for act in self._follow_actions:
            act.setChecked(self.follow_antigravity)
        self._persist_config(save_mode=not self._cli_mode_override)
        self._refresh_event.set()

    def _toggle_autostart(self, checked: bool) -> None:
        ok = set_autostart(checked)
        actual = is_autostart_enabled() if ok else not checked
        for act in self._autostart_actions:
            act.setChecked(actual)

    def _reset_position(self) -> None:
        self.config["x"] = None
        self.config["y"] = None
        self._persist_config(save_mode=not self._cli_mode_override)
        self._position_floating()
        if self._card is not None and self._card.isVisible():
            self._position_card()

    def _apply_metrics(self, metrics: SessionMetrics | None, force: bool = False) -> None:
        self._metrics = metrics
        tooltip = format_tooltip(metrics)
        lines = format_menu_lines(metrics)
        pct = metrics.context_pct if (metrics and not metrics.error) else None
        is_running = bool(metrics and metrics.status == "running")

        bucket, _, _ = status_colors(pct)
        sig = (
            bucket,
            format_badge_text(pct),
            is_running,
            tooltip,
            tuple(lines.items()),
            self._pinned,
        )
        if not force and sig == self._last_visual_sig:
            return
        self._last_visual_sig = sig

        if self._floating is not None:
            self._floating.update_metrics(metrics)
        if self._card is not None and self._card.isVisible():
            self._card.update_state(metrics, self._pinned)

        for key, act in self._tray_info_actions.items():
            act.setText(lines.get(key, "--"))

        if self._tray is not None:
            self._tray.setIcon(render_tray_icon(pct, is_running=is_running))
            self._tray.setToolTip(tooltip)

    def _apply_state(
        self, agy_running: bool, metrics: SessionMetrics | None, force: bool = False
    ) -> None:
        should_show = (
            (not self.follow_antigravity)
            or agy_running
            or (self.test_run_seconds is not None)
        )
        if not should_show:
            self._pinned = False
            if self._pin_action is not None:
                self._pin_action.setChecked(False)
            self._hide_card(force=True)
            if self._floating is not None:
                self._floating.hide()
            if self._tray is not None:
                self._tray.hide()
            self._ui_standby_hidden = True
            return

        was_hidden = self._ui_standby_hidden
        self._ui_standby_hidden = False
        self._apply_metrics(metrics, force=force or was_hidden)
        if was_hidden:
            if self._tray is not None:
                self._tray.show()
            if self._floating is not None and self.mode != "tray":
                self._position_floating()
                self._floating.show()
                self._floating.raise_()

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            wait_sec = (
                STANDBY_POLL_SECONDS
                if (self.follow_antigravity and not self._last_agy_running)
                else POLL_INTERVAL_SECONDS
            )
            triggered = self._refresh_event.wait(timeout=wait_sec)
            if self._stop_event.is_set():
                break
            force = False
            if triggered:
                self._refresh_event.clear()
                force = True

            if self.follow_antigravity:
                agy_running = is_antigravity_running()
                if not agy_running:
                    self._last_agy_running = False
                    if not self._stop_event.is_set() and self._bridge is not None:
                        self._bridge.state_ready.emit(False, None, force)
                    continue
                woke_up = not self._last_agy_running
                self._last_agy_running = True
                force = force or woke_up
            else:
                agy_running = True
                self._last_agy_running = True

            try:
                metrics = self.reader.poll(force=force)
            except Exception:
                metrics = None
            if not self._stop_event.is_set() and self._bridge is not None:
                self._bridge.state_ready.emit(agy_running, metrics, force)

    def _add_shared_controls(self, menu: QMenu, include_pin: bool) -> None:
        mode_group = QActionGroup(menu)
        mode_group.setExclusive(True)
        for m_key, m_lbl in (
            ("icon", "悬浮小图标"),
            ("pill", "悬浮胶囊"),
            ("tray", "仅系统托盘"),
        ):
            act = QAction(m_lbl, menu, checkable=True)
            act.setChecked(self.mode == m_key)
            act.triggered.connect(lambda _chk=False, mk=m_key: self._set_mode(mk, True))
            mode_group.addAction(act)
            menu.addAction(act)
            self._mode_actions.append((m_key, act))

        menu.addSeparator()
        if include_pin:
            pin_act = QAction("固定详情卡片", menu, checkable=True)
            pin_act.setChecked(self._pinned)
            pin_act.triggered.connect(self._on_toggle_pin)
            menu.addAction(pin_act)
            self._pin_action = pin_act

        top_act = QAction("始终置顶", menu, checkable=True)
        top_act.setChecked(self.topmost)
        top_act.triggered.connect(self._toggle_topmost)
        menu.addAction(top_act)
        self._topmost_actions.append(top_act)

        follow_act = QAction("跟随 Antigravity 自动显隐", menu, checkable=True)
        follow_act.setChecked(self.follow_antigravity)
        follow_act.triggered.connect(self._toggle_follow_antigravity)
        menu.addAction(follow_act)
        self._follow_actions.append(follow_act)

        if is_autostart_supported():
            auto_act = QAction("开机自启", menu, checkable=True)
            auto_act.setChecked(is_autostart_enabled())
            auto_act.triggered.connect(self._toggle_autostart)
            menu.addAction(auto_act)
            self._autostart_actions.append(auto_act)

        reset_act = QAction("重置到右下角", menu)
        reset_act.triggered.connect(self._reset_position)
        menu.addAction(reset_act)

        menu.addSeparator()
        refresh_act = QAction("立即刷新", menu)
        refresh_act.triggered.connect(lambda: self._refresh_event.set())
        menu.addAction(refresh_act)

        exit_act = QAction("退出", menu)
        exit_act.triggered.connect(self.shutdown)
        menu.addAction(exit_act)

    def _build_menus(self) -> None:
        tray_menu = QMenu()
        tray_menu.setStyleSheet(_MENU_QSS)
        for key in ("model", "context", "round", "cache", "session", "conv"):
            act = QAction("--", tray_menu)
            act.setEnabled(False)
            tray_menu.addAction(act)
            self._tray_info_actions[key] = act
        tray_menu.addSeparator()
        self._add_shared_controls(tray_menu, include_pin=False)
        self._tray_menu = tray_menu

        hud_menu = QMenu()
        hud_menu.setStyleSheet(_MENU_QSS)
        self._add_shared_controls(hud_menu, include_pin=True)
        self._hud_menu = hud_menu

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.mode == "tray":
                self._set_mode("icon", user_initiated=True)
            else:
                self._on_toggle_pin()

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        self._stop_event.set()
        self._refresh_event.set()
        if not self._cli_mode_override:
            self._persist_config(save_mode=True)
        if self._tray is not None:
            self._tray.hide()
        if self._card is not None:
            self._card.close()
        if self._floating is not None:
            self._floating.close()
        if self._lock_file is not None:
            self._lock_file.unlock()
            self._lock_file = None
        if self._qt_app is not None:
            self._qt_app.quit()

    def run(self) -> int:
        app = QApplication.instance() or QApplication([])
        assert isinstance(app, QApplication)
        app.setQuitOnLastWindowClosed(False)
        app.setApplicationName("Antigravity Monitor")
        self._qt_app = app

        if not self._acquire_lock():
            return 0

        self._hover_show_timer = QTimer(app)
        self._hover_show_timer.setSingleShot(True)
        self._hover_show_timer.timeout.connect(self._show_card)

        self._hover_hide_timer = QTimer(app)
        self._hover_hide_timer.setSingleShot(True)
        self._hover_hide_timer.timeout.connect(lambda: self._hide_card(force=False))

        bridge = PollBridge()
        bridge.state_ready.connect(self._apply_state)
        self._bridge = bridge

        self._floating = FloatingWidget(
            mode=self.mode if self.mode != "tray" else "icon",
            topmost=self.topmost,
            alpha=self.alpha,
        )
        self._card = DetailCardPopup(topmost=self.topmost)
        self._build_menus()

        self._floating.entered.connect(self._on_hover_enter)
        self._floating.left.connect(self._on_hover_leave)
        self._floating.clicked.connect(self._on_toggle_pin)
        self._floating.drag_started.connect(self._on_drag_started)
        self._floating.moved.connect(self._on_floating_moved)
        self._floating.context_menu_requested.connect(
            lambda pos: self._hud_menu.exec(pos) if self._hud_menu else None
        )

        self._card.entered.connect(self._on_hover_enter)
        self._card.left.connect(self._on_hover_leave)
        self._card.clicked.connect(self._on_toggle_pin)
        self._card.context_menu_requested.connect(
            lambda pos: self._hud_menu.exec(pos) if self._hud_menu else None
        )

        initial_running = (
            True
            if (not self.follow_antigravity or self.test_run_seconds is not None)
            else is_antigravity_running()
        )
        self._last_agy_running = initial_running

        initial_metrics = None
        if initial_running:
            try:
                initial_metrics = self.reader.poll(force=True)
            except Exception:
                initial_metrics = None

        if QSystemTrayIcon.isSystemTrayAvailable():
            tray = QSystemTrayIcon(app)
            tray.setContextMenu(self._tray_menu)
            tray.activated.connect(self._on_tray_activated)
            self._tray = tray

        if initial_running:
            self._ui_standby_hidden = False
            self._apply_metrics(initial_metrics, force=True)
            if self._tray is not None:
                self._tray.show()
            if self.mode != "tray":
                self._position_floating()
                self._floating.show()
        else:
            self._ui_standby_hidden = True

        threading.Thread(
            target=self._poll_loop, name="AgyPollThread", daemon=True
        ).start()

        if self.test_run_seconds is not None:
            delay_ms = max(200, int(self.test_run_seconds * 1000))
            if self.mode != "tray":
                QTimer.singleShot(min(600, delay_ms // 2), self._show_card)
            QTimer.singleShot(delay_ms, self.shutdown)

        return app.exec()
