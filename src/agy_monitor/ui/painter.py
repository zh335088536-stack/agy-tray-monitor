"""Cross-platform Qt QPainter renderers for tray icon, floating HUD, and detail card."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
)

from agy_monitor.core.models import SessionMetrics, fmt_k

_TRAY_ICON_CACHE: dict[tuple[str, str, bool], QIcon] = {}


def make_ui_font(px: int, bold: bool = False) -> QFont:
    """Create a cross-platform UI font supporting Windows & macOS CJK/Latin."""
    font = QFont()
    font.setFamilies(
        [
            "Microsoft YaHei UI",
            "PingFang SC",
            "Segoe UI",
            "SF Pro Text",
            "Helvetica Neue",
            "sans-serif",
        ]
    )
    font.setPixelSize(px)
    font.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    return font


def status_colors(pct: float | None) -> tuple[str, QColor, QColor]:
    """Return (bucket, accent_color, badge_bg_color) for context occupancy."""
    if pct is None:
        c = QColor("#64748B")
        return ("none", c, c)
    if pct < 50.0:
        return ("green", QColor("#22C55E"), QColor("#16A34A"))
    if pct < 80.0:
        return ("yellow", QColor("#F59E0B"), QColor("#D97706"))
    return ("red", QColor("#EF4444"), QColor("#DC2626"))


def format_badge_text(pct: float | None) -> str:
    if pct is None:
        return "--"
    val = int(round(pct))
    if val >= 100:
        return "99+"
    if val < 0:
        return "0"
    return str(val)


def render_tray_pixmap(pct: float | None, is_running: bool = False) -> QPixmap:
    """Render a HiDPI 64x64 logical (128x128 physical) rounded-badge pixmap."""
    _, _, bg_color = status_colors(pct)
    text = format_badge_text(pct)

    pixmap = QPixmap(128, 128)
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    # Rounded square badge (64x64 logical coordinates)
    badge_rect = QRectF(3.0, 3.0, 58.0, 58.0)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(bg_color)
    painter.drawRoundedRect(badge_rect, 14.0, 14.0)

    # Subtle bottom progress bar
    bar_x = 10.0
    bar_w = 44.0
    bar_y = 51.0
    bar_h = 4.5
    painter.setBrush(QColor(0, 0, 0, 80))
    painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 2.2, 2.2)

    if pct is not None and pct > 0:
        clamped = min(max(pct, 0.0), 100.0)
        fill_w = max(4.5, bar_w * clamped / 100.0)
        painter.setBrush(QColor(255, 255, 255, 235))
        painter.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, bar_h), 2.2, 2.2)

    if is_running:
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QPointF(53.0, 11.0), 3.8, 3.8)

    font_px = 26 if len(text) >= 3 else 31
    painter.setFont(make_ui_font(font_px, bold=True))
    painter.setPen(QColor("#FFFFFF"))
    painter.drawText(
        QRectF(3.0, 3.0, 58.0, 47.0),
        Qt.AlignmentFlag.AlignCenter,
        text,
    )

    painter.end()
    return pixmap


def render_tray_icon(pct: float | None, is_running: bool = False) -> QIcon:
    """Return cached QIcon for system tray / macOS menu bar."""
    bucket, _, _ = status_colors(pct)
    text = format_badge_text(pct)
    key = (bucket, text, is_running)
    if key in _TRAY_ICON_CACHE:
        return _TRAY_ICON_CACHE[key]
    icon = QIcon(render_tray_pixmap(pct, is_running=is_running))
    _TRAY_ICON_CACHE[key] = icon
    return icon


def paint_floating_icon(
    painter: QPainter, rect: QRectF, metrics: SessionMetrics | None
) -> None:
    """Paint compact 56x56 circular floating HUD badge."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    pct = metrics.context_pct if (metrics and not metrics.error) else None
    is_running = bool(metrics and metrics.status == "running")
    _, accent, _ = status_colors(pct)

    circle_rect = rect.adjusted(1.5, 1.5, -1.5, -1.5)
    painter.setBrush(QColor(22, 27, 34, 240))
    painter.setPen(QPen(QColor(48, 54, 61, 240), 1.2))
    painter.drawEllipse(circle_rect)

    ring_rect = rect.adjusted(6.0, 6.0, -6.0, -6.0)
    track_pen = QPen(QColor("#262C36"), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(track_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(ring_rect)

    if pct is not None and pct > 0:
        span_deg = max(12.0, min(360.0, pct * 3.6))
        arc_pen = QPen(accent, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(ring_rect, 90 * 16, -int(round(span_deg * 16)))

    if pct is None:
        label = "--"
    elif pct >= 99.5:
        label = "99+"
    else:
        label = f"{int(round(pct))}%"

    painter.setFont(make_ui_font(12 if len(label) <= 3 else 10, bold=True))
    painter.setPen(QColor("#F8FAFC"))
    text_rect = rect.adjusted(0.0, 0.0, 0.0, -4.0 if is_running else 0.0)
    painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, label)

    if is_running:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(rect.center().x(), rect.bottom() - 10.5), 2.5, 2.5)

    painter.restore()


def paint_floating_pill(
    painter: QPainter, rect: QRectF, metrics: SessionMetrics | None
) -> None:
    """Paint compact 228x48 horizontal floating capsule."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    pct = metrics.context_pct if (metrics and not metrics.error) else None
    is_running = bool(metrics and metrics.status == "running")
    _, accent, _ = status_colors(pct)

    pill_rect = rect.adjusted(1.0, 1.0, -1.0, -1.0)
    radius = pill_rect.height() / 2.0
    painter.setBrush(QColor(22, 27, 34, 240))
    painter.setPen(QPen(QColor(48, 54, 61, 240), 1.2))
    painter.drawRoundedRect(pill_rect, radius, radius)

    # Left mini circular progress ring
    ring_d = 30.0
    rx0 = 9.0
    ry0 = (rect.height() - ring_d) / 2.0
    ring_rect = QRectF(rx0, ry0, ring_d, ring_d)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#262C36"), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawEllipse(ring_rect)

    if pct is not None and pct > 0:
        span_deg = max(12.0, min(360.0, pct * 3.6))
        painter.setPen(QPen(accent, 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(ring_rect, 90 * 16, -int(round(span_deg * 16)))

    painter.setFont(make_ui_font(10, bold=True))
    painter.setPen(QColor("#F8FAFC"))
    painter.drawText(ring_rect, Qt.AlignmentFlag.AlignCenter, format_badge_text(pct))

    # Right 2 lines of text
    tx = rx0 + ring_d + 10.0
    right_pad = 16.0 if is_running else 12.0
    max_w = max(40.0, rect.width() - tx - right_pad)

    if metrics is None or metrics.error:
        line1 = "等待活跃会话..."
        line2 = "Antigravity 本地监控"
    else:
        phase = f" [{metrics.phase_role}]" if metrics.phase_role else ""
        line1 = f"{metrics.model_short}{phase}"
        line2 = (
            f"{fmt_k(metrics.context_used)}/{fmt_k(metrics.context_limit)}"
            f" · +{fmt_k(metrics.round_total)}"
            f" · 缓存{metrics.cache_hit_rate:.0f}%"
        )

    f_title = make_ui_font(12, bold=True)
    f_sub = make_ui_font(10, bold=False)
    elided1 = QFontMetrics(f_title).elidedText(line1, Qt.TextElideMode.ElideRight, int(max_w))
    elided2 = QFontMetrics(f_sub).elidedText(line2, Qt.TextElideMode.ElideRight, int(max_w))

    painter.setFont(f_title)
    painter.setPen(QColor("#F8FAFC"))
    painter.drawText(
        QRectF(tx, 6.0, max_w, 18.0),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        elided1,
    )

    painter.setFont(f_sub)
    painter.setPen(QColor("#94A3B8"))
    painter.drawText(
        QRectF(tx, 25.0, max_w, 16.0),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        elided2,
    )

    if is_running:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(rect.width() - 12.0, 15.0), 2.5, 2.5)

    painter.restore()


def paint_detail_card(
    painter: QPainter,
    rect: QRectF,
    metrics: SessionMetrics | None,
    pinned: bool = False,
) -> None:
    """Paint 332x228 dark translucent hover/pinned detail card."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    pct = metrics.context_pct if (metrics and not metrics.error) else None
    is_running = bool(metrics and metrics.status == "running")
    _, accent, _ = status_colors(pct)

    card_rect = rect.adjusted(1.0, 1.0, -1.0, -1.0)
    painter.setBrush(QColor(20, 25, 32, 245))
    painter.setPen(QPen(QColor(48, 54, 61, 245), 1.2))
    painter.drawRoundedRect(card_rect, 14.0, 14.0)

    pad_x = 15.0
    f_hdr = make_ui_font(13, bold=True)
    f_badge = make_ui_font(10, bold=True)
    f_lbl = make_ui_font(11, bold=False)
    f_val = make_ui_font(11, bold=True)
    f_foot = make_ui_font(10, bold=False)

    # Header row: Model name + optional phase & pin pills
    hy = 12.0
    hh = 20.0
    right_edge = rect.width() - pad_x

    if pinned:
        pin_txt = "固定"
        fm_b = QFontMetrics(f_badge)
        pw = float(fm_b.horizontalAdvance(pin_txt) + 12)
        px0 = right_edge - pw
        painter.setBrush(QColor("#262C36"))
        painter.setPen(QPen(QColor("#475569"), 1.0))
        painter.drawRoundedRect(QRectF(px0, hy + 1.0, pw, hh - 2.0), 5.0, 5.0)
        painter.setFont(f_badge)
        painter.setPen(QColor("#E2E8F0"))
        painter.drawText(QRectF(px0, hy + 1.0, pw, hh - 2.0), Qt.AlignmentFlag.AlignCenter, pin_txt)
        right_edge = px0 - 6.0

    if metrics and metrics.phase_role:
        ptxt = metrics.phase_role
        pbg = QColor("#6366F1") if ptxt == "规划" else QColor("#0EA5E9")
        fm_b = QFontMetrics(f_badge)
        bw = float(fm_b.horizontalAdvance(ptxt) + 14)
        bx0 = right_edge - bw
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pbg)
        painter.drawRoundedRect(QRectF(bx0, hy + 1.0, bw, hh - 2.0), 5.0, 5.0)
        painter.setFont(f_badge)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(QRectF(bx0, hy + 1.0, bw, hh - 2.0), Qt.AlignmentFlag.AlignCenter, ptxt)
        right_edge = bx0 - 8.0

    model_str = metrics.model_name if (metrics and not metrics.error) else "暂无活跃会话"
    max_hdr_w = max(60, int(right_edge - pad_x))
    elided_model = QFontMetrics(f_hdr).elidedText(model_str, Qt.TextElideMode.ElideRight, max_hdr_w)
    painter.setFont(f_hdr)
    painter.setPen(QColor("#F8FAFC"))
    painter.drawText(
        QRectF(pad_x, hy, max_hdr_w, hh),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        elided_model,
    )

    # Divider
    painter.setPen(QPen(QColor("#262C36"), 1.0))
    painter.drawLine(QPointF(pad_x, 38.0), QPointF(rect.width() - pad_x, 38.0))

    # Context row + progress bar
    cy = 46.0
    painter.setFont(f_lbl)
    painter.setPen(QColor("#94A3B8"))
    painter.drawText(
        QRectF(pad_x, cy, 80.0, 18.0),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        "上下文",
    )

    if metrics and not metrics.error:
        ctx_val = (
            f"{metrics.context_used:,} / {metrics.context_limit:,}"
            f" ({metrics.context_pct:.1f}%)"
        )
    else:
        ctx_val = "-- / --"
    painter.setFont(f_val)
    painter.setPen(accent)
    painter.drawText(
        QRectF(pad_x + 60.0, cy, rect.width() - 2 * pad_x - 60.0, 18.0),
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        ctx_val,
    )

    bar_y = 68.0
    bar_h = 6.0
    bar_w = rect.width() - 2 * pad_x
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#262C36"))
    painter.drawRoundedRect(QRectF(pad_x, bar_y, bar_w, bar_h), 3.0, 3.0)

    if pct is not None and pct > 0:
        clamped = min(max(pct, 0.0), 100.0)
        fill_w = max(bar_h, bar_w * clamped / 100.0)
        painter.setBrush(accent)
        painter.drawRoundedRect(QRectF(pad_x, bar_y, fill_w, bar_h), 3.0, 3.0)

    # Metric rows
    if metrics and not metrics.error:
        rows = [
            (
                "本轮消耗",
                f"+{metrics.round_total:,}  (入 {fmt_k(metrics.round_input, True)} / 出 {fmt_k(metrics.round_output, True)})",
            ),
            (
                "缓存命中",
                f"{metrics.cache_read:,}  ({metrics.cache_hit_rate:.1f}%)",
            ),
            (
                "会话累计",
                f"{metrics.session_total:,}  (入 {fmt_k(metrics.session_input)} / 出 {fmt_k(metrics.session_output)})",
            ),
        ]
    else:
        rows = [
            ("本轮消耗", "--"),
            ("缓存命中", "--"),
            ("会话累计", "--"),
        ]

    ry = 86.0
    for lbl, val in rows:
        painter.setFont(f_lbl)
        painter.setPen(QColor("#94A3B8"))
        painter.drawText(
            QRectF(pad_x, ry, 80.0, 20.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            lbl,
        )
        painter.setFont(f_val)
        painter.setPen(QColor("#F1F5F9"))
        painter.drawText(
            QRectF(pad_x + 70.0, ry, rect.width() - 2 * pad_x - 70.0, 20.0),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            val,
        )
        ry += 25.0

    # Footer divider + status
    painter.setPen(QPen(QColor("#262C36"), 1.0))
    painter.drawLine(QPointF(pad_x, 184.0), QPointF(rect.width() - pad_x, 184.0))

    fy = 193.0
    hint = "单击取消固定 · 右键切换" if pinned else "单击固定 · 右键切换模式"
    fm_foot = QFontMetrics(f_foot)
    hint_w = float(fm_foot.horizontalAdvance(hint))
    painter.setFont(f_foot)
    painter.setPen(QColor("#64748B"))
    painter.drawText(
        QRectF(rect.width() - pad_x - hint_w - 4.0, fy, hint_w + 4.0, 18.0),
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        hint,
    )

    if metrics and not metrics.error:
        status_zh = (
            "运行中"
            if metrics.status == "running"
            else ("空闲" if metrics.status == "idle" else "未知")
        )
        dot_color = QColor("#22C55E") if is_running else QColor("#64748B")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(dot_color)
        painter.drawEllipse(QPointF(pad_x + 4.0, fy + 9.0), 3.2, 3.2)

        sess_x = pad_x + 12.0
        max_sess_w = max(40, int(rect.width() - pad_x - hint_w - 12.0 - sess_x))
        sess_txt = fm_foot.elidedText(
            f"{metrics.title} ({status_zh})", Qt.TextElideMode.ElideRight, max_sess_w
        )
        painter.setPen(QColor("#94A3B8"))
        painter.drawText(
            QRectF(sess_x, fy, max_sess_w, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            sess_txt,
        )
    else:
        painter.setPen(QColor("#64748B"))
        painter.drawText(
            QRectF(pad_x, fy, 160.0, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "等待 Antigravity 会话...",
        )

    painter.restore()
