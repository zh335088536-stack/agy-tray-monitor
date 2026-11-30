"""Data models and formatting helpers for Antigravity session metrics."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class SessionMetrics:
    """Normalized metrics snapshot for an Antigravity conversation."""

    conversation_id: str
    title: str
    workspace: str
    status: str  # "running" | "idle" | "unknown"
    model_name: str
    model_short: str
    phase_role: str  # "规划" | "执行" | ""
    context_used: int
    context_limit: int
    context_pct: float
    cache_read: int
    cache_hit_rate: float
    round_input: int
    round_output: int
    round_total: int
    session_input: int
    session_output: int
    session_total: int
    session_cache_read: int
    call_count: int
    source: str  # "sqlite" | "transcript"
    error: str | None = None


def clean_model_name(raw_name: str) -> str:
    """Convert raw display/slug name into a clean display name."""
    if not raw_name:
        return "Unknown Model"
    name = raw_name.strip()
    if "(" in name or ")" in name:
        name = re.sub(r"[()]", "", name)
        name = re.sub(r"\s+", " ", name).strip()
        return name
    if "-" in name and " " not in name:
        parts = [p.capitalize() for p in name.split("-") if p]
        return " ".join(parts)
    return name


def shorten_model(name: str) -> str:
    """Shorten display model name for compact tray tooltip and pill."""
    clean = clean_model_name(name)
    for prefix in ("Gemini 4 ", "Gemini 3 ", "Gemini 2.5 ", "Gemini 2 ", "Gemini "):
        if clean.startswith(prefix):
            return clean[len(prefix) :].strip() or clean
    return clean


def fmt_k(n: int, always_k: bool = False) -> str:
    """Format integer token counts compactly (e.g. 512k, 45.2k, 2.4k, 0.8k)."""
    if n < 0:
        n = 0
    if always_k:
        if n < 100:
            return str(n)
        val = n / 1000.0
        if val >= 100:
            return f"{val:.0f}k"
        s = f"{val:.1f}"
        return f"{s[:-2] if s.endswith('.0') else s}k"

    if n < 1000:
        return str(n)
    if n < 100_000:
        s = f"{n / 1000.0:.1f}"
        return f"{s[:-2] if s.endswith('.0') else s}k"
    return f"{n / 1000.0:.0f}k"


def format_tooltip(m: SessionMetrics | None) -> str:
    """Format tray hover tooltip strictly <= 100 characters."""
    if m is None or m.error:
        return "Antigravity 监控 | 等待活跃会话..."

    model_lbl = f"{m.model_short}({m.phase_role})" if m.phase_role else m.model_short
    suffix = (
        f" | 上下文 {fmt_k(m.context_used)}/{fmt_k(m.context_limit)}"
        f" | 本轮 +{fmt_k(m.round_total)}"
        f" | 缓存 {m.cache_hit_rate:.0f}%"
    )
    tip = f"{model_lbl}{suffix}"
    if len(tip) > 100:
        tip = f"{m.model_short}{suffix}"
    if len(tip) > 100:
        max_model = max(4, 100 - len(suffix))
        tip = f"{m.model_short[:max_model]}{suffix}"
    if len(tip) > 100:
        tip = tip[:97] + "..."
    return tip


def format_menu_lines(m: SessionMetrics | None) -> dict[str, str]:
    """Format read-only detail lines for the tray context menu."""
    if m is None or m.error:
        return {
            "model": "模型: 暂无活跃会话",
            "context": "上下文: -- / --",
            "round": "本轮消耗: --",
            "cache": "缓存命中: --",
            "session": "会话累计: --",
            "conv": "会话: 未检测到",
        }

    phase_tag = f" [{m.phase_role}]" if m.phase_role else ""
    short_title = m.title if len(m.title) <= 26 else m.title[:23] + "..."
    status_zh = (
        "运行中"
        if m.status == "running"
        else ("空闲" if m.status == "idle" else "未知")
    )

    return {
        "model": f"模型: {m.model_name}{phase_tag}",
        "context": f"上下文: {m.context_used:,} / {m.context_limit:,} ({m.context_pct:.1f}%)",
        "round": (
            f"本轮消耗: +{m.round_total:,} "
            f"(输入 {fmt_k(m.round_input, always_k=True)} / "
            f"输出 {fmt_k(m.round_output, always_k=True)})"
        ),
        "cache": f"缓存命中: {m.cache_read:,} (命中率 {m.cache_hit_rate:.1f}%)",
        "session": (
            f"会话累计: {m.session_total:,} tokens "
            f"(入 {fmt_k(m.session_input)} / 出 {fmt_k(m.session_output)})"
        ),
        "conv": f"会话: {short_title} ({status_zh})",
    }
