"""Unit tests for pure-stdlib local Antigravity reader and protobuf parser."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from agy_monitor.core.models import (
    SessionMetrics,
    clean_model_name,
    fmt_k,
    format_menu_lines,
    format_tooltip,
    shorten_model,
)
from agy_monitor.core.protobuf import parse_pb
from agy_monitor.core.reader import (
    MonitorReader,
    find_active_conversation,
    read_conversation_metrics,
    run_diagnostics,
)


def _varint(val: int) -> bytes:
    buf = bytearray()
    while True:
        b = val & 0x7F
        val >>= 7
        if val:
            buf.append(b | 0x80)
        else:
            buf.append(b)
            break
    return bytes(buf)


def _pb_varint(fn: int, val: int) -> bytes:
    return _varint((fn << 3) | 0) + _varint(val)


def _pb_bytes(fn: int, payload: bytes) -> bytes:
    return _varint((fn << 3) | 2) + _varint(len(payload)) + payload


def _pb_str(fn: int, text: str) -> bytes:
    return _pb_bytes(fn, text.encode("utf-8"))


def _make_gen_metadata_blob(
    *,
    model_display: str,
    model_slug: str,
    uncached_in: int,
    output_tokens: int,
    cache_read: int,
    ctx_est: int,
    ctx_limit: int,
    request_id: str,
    prompt_text: str = "",
) -> bytes:
    usage = (
        _pb_varint(1, 1532)
        + _pb_varint(2, uncached_in)
        + _pb_varint(3, output_tokens)
        + (_pb_varint(5, cache_read) if cache_read > 0 else b"")
    )
    ctx_inner = _pb_varint(1, ctx_est) + _pb_varint(4, ctx_limit)
    ctx_outer = _pb_bytes(10, ctx_inner)
    kv_req = _pb_str(1, "request_id") + _pb_str(2, request_id)
    f1 = (
        (_pb_str(1, prompt_text) if prompt_text else b"")
        + _pb_bytes(4, usage)
        + _pb_bytes(9, ctx_outer)
        + _pb_bytes(20, kv_req)
        + _pb_str(21, model_display)
    )
    f3 = _pb_str(28, model_slug)
    return _pb_bytes(1, f1) + _pb_bytes(3, f3)


def _create_summaries_db(base: Path, rows: list[tuple]) -> None:
    db_path = base / "conversation_summaries.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE conversation_summaries (
            conversation_id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT "",
            preview TEXT NOT NULL DEFAULT "",
            status TEXT NOT NULL DEFAULT "",
            last_modified_time TEXT NOT NULL DEFAULT "",
            workspace_uris TEXT NOT NULL DEFAULT "[]",
            nesting_depth INTEGER NOT NULL DEFAULT 0,
            not_fully_idle INTEGER NOT NULL DEFAULT 0,
            killed INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.executemany(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()


def _create_conv_db(base: Path, cid: str, blobs: list[bytes]) -> None:
    conv_dir = base / "conversations"
    conv_dir.mkdir(parents=True, exist_ok=True)
    db_path = conv_dir / f"{cid}.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE gen_metadata (idx INTEGER PRIMARY KEY, data BLOB, size INTEGER DEFAULT 0)")
    conn.execute("CREATE TABLE executor_metadata (idx INTEGER PRIMARY KEY, data BLOB)")
    for i, blob in enumerate(blobs):
        conn.execute("INSERT INTO gen_metadata (idx, data, size) VALUES (?, ?, 0)", (i, blob))
    conn.commit()
    conn.close()


def test_protobuf_truncation_safety() -> None:
    raw = _pb_varint(1, 42) + _pb_str(2, "hello")
    parsed = parse_pb(raw)
    assert parsed == [(1, 0, 42), (2, 2, b"hello")]

    # Truncated buffer must not raise
    truncated = raw[:-2]
    assert parse_pb(truncated) == [(1, 0, 42)]


def test_model_formatting_and_tooltip_limit() -> None:
    assert clean_model_name("Gemini 4 Neon (High)") == "Gemini 4 Neon High"
    assert shorten_model("Gemini 4 Neon (High)") == "Neon High"
    assert fmt_k(512000) == "512k"
    assert fmt_k(3200) == "3.2k"
    assert fmt_k(800, always_k=True) == "0.8k"

    m = SessionMetrics(
        conversation_id="cid-1",
        title="Test",
        workspace="proj",
        status="running",
        model_name="Very Long Experimental Model Name For Overflow Checking Ultra High Max",
        model_short="Very Long Experimental Model Name For Overflow Checking Ultra High Max",
        phase_role="执行",
        context_used=45200,
        context_limit=512000,
        context_pct=8.8,
        cache_read=39800,
        cache_hit_rate=88.1,
        round_input=2400,
        round_output=800,
        round_total=3200,
        session_input=100000,
        session_output=28500,
        session_total=128500,
        session_cache_read=90000,
        call_count=5,
        source="sqlite",
    )
    tip = format_tooltip(m)
    assert len(tip) <= 100
    lines = format_menu_lines(m)
    assert "45,200 / 512,000" in lines["context"]
    assert "88.1%" in lines["cache"]


def test_sqlite_reader_dedup_and_phase(tmp_path: Path) -> None:
    base = tmp_path / ".gemini" / "antigravity"
    base.mkdir(parents=True)
    (base / "annotations").mkdir()

    cid_idle = "11111111-1111-1111-1111-111111111111"
    cid_run = "22222222-2222-2222-2222-222222222222"

    _create_summaries_db(
        base,
        [
            (
                cid_idle,
                "Idle Convo",
                "preview",
                "CASCADE_RUN_STATUS_IDLE",
                "2026-11-30T10:00:00Z",
                '["file:///workspace/idle"]',
                0,
                0,
                0,
            ),
            (
                cid_run,
                "Active Convo",
                "preview",
                "CASCADE_RUN_STATUS_RUNNING",
                "2026-11-30T09:59:00Z",
                '["file:///workspace/active-proj"]',
                0,
                1,
                0,
            ),
        ],
    )
    (base / "annotations" / f"{cid_run}.pbtxt").write_text(
        'last_user_view_time:{seconds:1796000000} plan_execute:true',
        encoding="utf-8",
    )

    b0 = _make_gen_metadata_blob(
        model_display="Gemini 4 Neon (High)",
        model_slug="gemini-4-neon-high",
        uncached_in=10000,
        output_tokens=500,
        cache_read=0,
        ctx_est=10500,
        ctx_limit=512000,
        request_id="req-1",
    )
    # Duplicate request_id should be ignored in cumulative sums
    b0_dup = _make_gen_metadata_blob(
        model_display="Gemini 4 Neon (High)",
        model_slug="gemini-4-neon-high",
        uncached_in=10000,
        output_tokens=500,
        cache_read=0,
        ctx_est=10500,
        ctx_limit=512000,
        request_id="req-1",
    )
    b1 = _make_gen_metadata_blob(
        model_display="Gemini 4 Hydrogen (High)",
        model_slug="gemini-4-hydrogen-high",
        uncached_in=2400,
        output_tokens=800,
        cache_read=39800,
        ctx_est=42200,
        ctx_limit=512000,
        request_id="req-2",
        prompt_text="This turn is an execution turn. Carry out the plan.",
    )
    _create_conv_db(base, cid_run, [b0, b0_dup, b1])

    active_cid, _ = find_active_conversation(base)
    assert active_cid == cid_run

    reader = MonitorReader(base)
    m = reader.poll(force=True)
    assert m is not None
    assert m.source == "sqlite"
    assert m.model_name == "Gemini 4 Hydrogen High"
    assert m.phase_role == "执行"
    assert m.context_used == 42200
    assert m.context_limit == 512000
    assert m.round_input == 2400
    assert m.round_output == 800
    assert m.round_total == 3200
    assert m.session_input == 12400
    assert m.session_output == 1300
    assert m.session_total == 13700
    assert m.call_count == 2

    diag = run_diagnostics(base)
    assert diag["data_dir_exists"] is True
    assert diag["summaries_db_readable"] is True
    assert diag["active_model"] == "Gemini 4 Hydrogen High"


def test_transcript_fallback(tmp_path: Path) -> None:
    base = tmp_path / ".gemini" / "antigravity"
    cid = "33333333-3333-3333-3333-333333333333"
    log_dir = base / "brain" / cid / ".system_generated" / "logs"
    log_dir.mkdir(parents=True)
    (base / "annotations").mkdir(parents=True)
    (base / "annotations" / f"{cid}.pbtxt").write_text(
        'title:"Fallback Test" plan_execute:true', encoding="utf-8"
    )
    rows = [
        {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-high",
            "input_tokens": 15000,
            "cache_read_tokens": 0,
            "output_tokens": 300,
        },
        {
            "step_index": 3,
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-high",
            "input_tokens": 2000,
            "cache_read_tokens": 18000,
            "output_tokens": 500,
        },
    ]
    (log_dir / "transcript.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows), encoding="utf-8"
    )

    m = read_conversation_metrics(base, cid)
    assert m is not None
    assert m.source == "transcript"
    assert m.context_used == 20000
    assert round(m.cache_hit_rate, 1) == 90.0
    assert m.session_total == 17800
