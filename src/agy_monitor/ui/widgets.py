"""Frameless, translucent Qt widgets for the floating HUD and hover detail card."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QContextMenuEvent,
    QEnterEvent,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QWidget

from agy_monitor.core.models import SessionMetrics
from agy_monitor.ui.painter import (
    paint_detail_card,
    paint_floating_icon,
    paint_floating_pill,
)

ICON_SIZE = (56, 56)
PILL_SIZE = (228, 48)
CARD_SIZE = (332, 228)


def _apply_tool_flags(widget: QWidget, topmost: bool) -> None:
    flags = (
        Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.Tool
        | Qt.WindowType.NoDropShadowWindowHint
    )
    if topmost:
        flags |= Qt.WindowType.WindowStaysOnTopHint
    widget.setWindowFlags(flags)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    widget.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)


def available_screen_rect(point: QPoint | None = None) -> QRect:
    """Return usable screen geometry excluding taskbar/Dock/menu bar."""
    screen = None
    if point is not None:
        screen = QGuiApplication.screenAt(point)
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    if screen is not None:
        return screen.availableGeometry()
    return QRect(0, 0, 1280, 720)


def clamp_to_rect(x: int, y: int, w: int, h: int, bounds: QRect) -> tuple[int, int]:
    max_x = max(bounds.left(), bounds.right() - w + 1)
    max_y = max(bounds.top(), bounds.bottom() - h + 1)
    return (max(bounds.left(), min(x, max_x)), max(bounds.top(), min(y, max_y)))


class DetailCardPopup(QWidget):
    """Floating hover/pinned detail card."""

    entered = Signal()
    left = Signal()
    clicked = Signal()
    context_menu_requested = Signal(QPoint)

    def __init__(self, topmost: bool = True) -> None:
        super().__init__(None)
        self._metrics: SessionMetrics | None = None
        self._pinned = False
        self.setFixedSize(*CARD_SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        _apply_tool_flags(self, topmost)

    def set_topmost(self, topmost: bool) -> None:
        was_visible = self.isVisible()
        _apply_tool_flags(self, topmost)
        if was_visible:
            self.show()

    def update_state(self, metrics: SessionMetrics | None, pinned: bool) -> None:
        self._metrics = metrics
        self._pinned = pinned
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        paint_detail_card(painter, QRectF(self.rect()), self._metrics, pinned=self._pinned)
        painter.end()

    def enterEvent(self, event: QEnterEvent) -> None:
        self.entered.emit()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.left.emit()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.context_menu_requested.emit(event.globalPos())
        event.accept()


class FloatingWidget(QWidget):
    """Draggable floating badge/capsule widget."""

    entered = Signal()
    left = Signal()
    clicked = Signal()
    drag_started = Signal()
    moved = Signal(int, int)
    context_menu_requested = Signal(QPoint)

    def __init__(self, mode: str = "icon", topmost: bool = True, alpha: float = 0.94) -> None:
        super().__init__(None)
        self._mode = mode if mode in ("icon", "pill") else "icon"
        self._metrics: SessionMetrics | None = None
        self._dragging = False
        self._press_global = QPoint()
        self._win_start = QPoint()

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setWindowOpacity(alpha)
        _apply_tool_flags(self, topmost)
        self._sync_size()

    def _sync_size(self) -> None:
        w, h = PILL_SIZE if self._mode == "pill" else ICON_SIZE
        self.setFixedSize(w, h)

    def set_mode(self, mode: str) -> None:
        if mode in ("icon", "pill") and mode != self._mode:
            self._mode = mode
            self._sync_size()
            self.update()

    def set_topmost(self, topmost: bool) -> None:
        was_visible = self.isVisible()
        _apply_tool_flags(self, topmost)
        if was_visible:
            self.show()

    def update_metrics(self, metrics: SessionMetrics | None) -> None:
        self._metrics = metrics
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        r = QRectF(self.rect())
        if self._mode == "pill":
            paint_floating_pill(painter, r, self._metrics)
        else:
            paint_floating_icon(painter, r, self._metrics)
        painter.end()

    def enterEvent(self, event: QEnterEvent) -> None:
        self.entered.emit()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.left.emit()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._press_global = event.globalPosition().toPoint()
            self._win_start = self.pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            cur = event.globalPosition().toPoint()
            delta = cur - self._press_global
            if not self._dragging and (abs(delta.x()) > 5 or abs(delta.y()) > 5):
                self._dragging = True
                self.drag_started.emit()
            if self._dragging:
                bounds = available_screen_rect(cur)
                nx, ny = clamp_to_rect(
                    self._win_start.x() + delta.x(),
                    self._win_start.y() + delta.y(),
                    self.width(),
                    self.height(),
                    bounds,
                )
                self.move(nx, ny)
                self.moved.emit(nx, ny)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                self._dragging = False
                self.moved.emit(self.x(), self.y())
            else:
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.context_menu_requested.emit(event.globalPos())
        event.accept()
