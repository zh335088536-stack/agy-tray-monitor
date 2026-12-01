"""Strictly local, read-only reader for Antigravity SQLite & log stores.

Zero network imports. All SQLite connections use ``?mode=ro`` URI mode.
"""

from __future__ import annotations

import json
import os
import platform
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agy_monitor.core.models import (
    SessionMetrics,
    clean_model_name,
    shorten_model,
)
from agy_monitor.core.protobuf import decode_str, parse_pb, pb_all, pb_first

DEFAULT_CONTEXT_LIMIT = 512_000
_ANN_VIEW_RE = re.compile(r"last_user_view_time:\s*\{\s*seconds:\s*(\d+)")
_ANN_PLAN_RE = re.compile(r"plan_execute:\s*(true|false)")
_ANN_TITLE_RE = re.compile(r'title:\s*"((?:\\.|[^"\\])*)"')


def get_antigravity_dir(override: str | Path | None = None) -> Path:
    """Resolve Antigravity local storage directory across Windows and macOS."""
    if override is not None:
        return Path(override).expanduser()
    env_dir = os.environ.get("AGY_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    return Path.home() / ".gemini" / "antigravity"


def _ro_sqlite_uri(path: Path) -> str:
    return f"{path.resolve().as_uri()}?mode=ro"


def _connect_ro(path: Path, timeout: float = 1.0) -> sqlite3.Connection:
    return sqlite3.connect(_ro_sqlite_uri(path), uri=True, timeout=timeout)


def _parse_iso_epoch(ts: str) -> float:
    if not ts:
        return 0.0
    s = ts.strip().replace("Z", "+00:00")
    m = re.match(r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(\.(\d+))?(.*)$", s)
    if m:
        base, _, frac, tz = m.groups()
        frac_norm = f".{frac[:6]}" if frac else ""
        s = f"{base}{frac_norm}{tz}"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def _workspace_basename(workspace_uris: str) -> str:
    if not workspace_uris:
        return ""
    try:
        items = json.loads(workspace_uris)
        if isinstance(items, list) and items:
            first = str(items[0]).rstrip("/")
            return first.rsplit("/", 1)[-1]
    except Exception:
        pass
    return ""


def _read_annotations(base_dir: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    ann_dir = base_dir / "annotations"
    if not ann_dir.is_dir():
        return result
    try:
        entries = list(ann_dir.iterdir())
    except OSError:
        return result

    for p in entries:
        if p.suffix != ".pbtxt":
            continue
        cid = p.stem
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        view_m = _ANN_VIEW_RE.search(text)
        plan_m = _ANN_PLAN_RE.search(text)
        title_m = _ANN_TITLE_RE.search(text)
        title = title_m.group(1).replace('\\"', '"') if title_m else ""
        result[cid] = {
            "view_epoch": int(view_m.group(1)) if view_m else 0,
            "plan_execute": (plan_m.group(1) == "true") if plan_m else False,
            "title": title,
        }
    return result


def _detect_phase_from_prompt(prompt_text: str) -> str:
    if not prompt_text:
        return ""
    lower = prompt_text.lower()
    if "this turn is a planning turn" in lower or "plan mode is on" in lower:
        return "规划"
    if (
        "execution turn" in lower
        or "execution model" in lower
        or "carry out the plan" in lower
    ):
        return "执行"
    return ""


def _detect_phase_from_transcript(base_dir: Path, cid: str) -> str:
    tp = base_dir / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
    if not tp.is_file():
        return ""
    phase = ""
    try:
        with tp.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                t = obj.get("type")
                if t == "SYSTEM_MESSAGE":
                    content = str(obj.get("content", ""))
                    if "Plan mode is off" in content or "execution turn" in content.lower():
                        phase = "执行"
                    elif "[plan review" in content.lower() or "plan mode is on" in content.lower():
                        phase = "规划"
                elif t == "PLANNER_RESPONSE":
                    for tc in obj.get("tool_calls") or []:
                        tc_name = tc.get("name")
                        if tc_name == "exit_plan_mode":
                            phase = "执行"
                        elif tc_name == "enter_plan_mode":
                            phase = "规划"
    except OSError:
        return ""
    return phase


def _infer_context_limit(model_name: str) -> int:
    lower = model_name.lower()
    if "claude" in lower:
        return 200_000
    return DEFAULT_CONTEXT_LIMIT


def _stat_key(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return (0, 0)


def find_active_conversation(
    base_dir: Path | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Select the active Antigravity conversation ID and metadata."""
    base = base_dir or get_antigravity_dir()
    annotations = _read_annotations(base)
    summaries_db = base / "conversation_summaries.db"

    candidates: list[dict[str, Any]] = []
    if summaries_db.is_file():
        try:
            conn = _connect_ro(summaries_db, timeout=1.0)
            try:
                cur = conn.cursor()
                rows = cur.execute(
                    """
                    SELECT conversation_id, title, preview, status,
                           last_modified_time, workspace_uris,
                           nesting_depth, not_fully_idle, killed
                    FROM conversation_summaries
                    WHERE killed = 0
                    """
                ).fetchall()
            finally:
                conn.close()

            top_level = [r for r in rows if (r[6] or 0) == 0]
            pool = top_level if top_level else rows
            for r in pool:
                cid = r[0]
                ann = annotations.get(cid, {})
                mod_epoch = _parse_iso_epoch(r[4] or "")
                view_epoch = float(ann.get("view_epoch", 0))
                status_raw = r[3] or ""
                is_running = (
                    status_raw == "CASCADE_RUN_STATUS_RUNNING" or bool(r[7])
                )
                title = (r[1] or "").strip() or (ann.get("title") or "").strip()
                ws = _workspace_basename(r[5] or "")
                if not title:
                    title = ws or (r[2] or "").strip() or cid[:8]
                candidates.append(
                    {
                        "conversation_id": cid,
                        "title": title,
                        "workspace": ws,
                        "status": "running" if is_running else "idle",
                        "is_running": is_running,
                        "mod_epoch": mod_epoch,
                        "view_epoch": view_epoch,
                        "plan_execute": bool(ann.get("plan_execute", False)),
                    }
                )
        except sqlite3.Error:
            candidates = []

    if candidates:
        running = [c for c in candidates if c["is_running"]]
        if running:
            chosen = max(running, key=lambda c: c["mod_epoch"])
        else:
            chosen = max(
                candidates, key=lambda c: max(c["mod_epoch"], c["view_epoch"])
            )
        return chosen["conversation_id"], chosen

    conv_dir = base / "conversations"
    if conv_dir.is_dir():
        best_cid = None
        best_mtime = -1
        try:
            for p in conv_dir.iterdir():
                if p.suffix != ".db":
                    continue
                cid = p.stem
                wal = conv_dir / f"{cid}.db-wal"
                m_ns = max(_stat_key(p)[0], _stat_key(wal)[0])
                if m_ns > best_mtime:
                    best_mtime = m_ns
                    best_cid = cid
        except OSError:
            pass
        if best_cid:
            ann = annotations.get(best_cid, {})
            return best_cid, {
                "conversation_id": best_cid,
                "title": ann.get("title") or best_cid[:8],
                "workspace": "",
                "status": "unknown",
                "is_running": False,
                "plan_execute": bool(ann.get("plan_execute", False)),
            }

    return None, {}


def _read_from_sqlite(
    base: Path, cid: str, meta: dict[str, Any]
) -> SessionMetrics | None:
    db_path = base / "conversations" / f"{cid}.db"
    if not db_path.is_file():
        return None

    try:
        conn = _connect_ro(db_path, timeout=1.0)
    except sqlite3.Error:
        return None

    try:
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT idx, data FROM gen_metadata ORDER BY idx ASC"
        ).fetchall()
        exec_row = None
        try:
            exec_row = cur.execute(
                "SELECT data FROM executor_metadata ORDER BY idx DESC LIMIT 1"
            ).fetchone()
        except sqlite3.Error:
            exec_row = None
    except sqlite3.Error:
        return None
    finally:
        conn.close()

    if not rows:
        return None

    seen_req_ids: set[str] = set()
    sum_in = 0
    sum_out = 0
    sum_cache = 0
    call_count = 0

    latest_model_raw = ""
    latest_slug = ""
    latest_in = 0
    latest_out = 0
    latest_cache = 0
    latest_ctx_est = 0
    latest_ctx_limit = 0
    latest_prompt = ""

    for _, data in rows:
        if not data:
            continue
        top = parse_pb(data)
        f1 = pb_first(top, 1)
        f3 = pb_first(top, 3)

        if f3:
            f3p = parse_pb(f3)
            m28 = decode_str(pb_first(f3p, 28))
            if m28:
                latest_slug = m28

        if not f1:
            continue
        f1p = parse_pb(f1)

        prompt_txt = decode_str(pb_first(f1p, 1))
        if prompt_txt:
            latest_prompt = prompt_txt

        f21 = decode_str(pb_first(f1p, 21))
        f19 = decode_str(pb_first(f1p, 19))
        if f21:
            latest_model_raw = f21
        elif f19 and not latest_model_raw:
            latest_model_raw = f19

        f9 = pb_first(f1p, 9)
        if f9:
            f9_10 = pb_first(parse_pb(f9), 10)
            if f9_10:
                f9_10p = parse_pb(f9_10)
                est = pb_first(f9_10p, 1)
                lim = pb_first(f9_10p, 4)
                if isinstance(est, int) and est > 0:
                    latest_ctx_est = est
                if isinstance(lim, int) and lim > 0:
                    latest_ctx_limit = lim

        req_id = ""
        for item in pb_all(f1p, 20):
            ip = parse_pb(item)
            if decode_str(pb_first(ip, 1)) == "request_id":
                req_id = decode_str(pb_first(ip, 2))
                break

        f4 = pb_first(f1p, 4)
        if f4:
            f4p = parse_pb(f4)
            inp = pb_first(f4p, 2) or 0
            outp = pb_first(f4p, 3) or 0
            cache = pb_first(f4p, 5) or 0

            latest_in = int(inp)
            latest_out = int(outp)
            latest_cache = int(cache)

            if not req_id or req_id not in seen_req_ids:
                if req_id:
                    seen_req_ids.add(req_id)
                sum_in += latest_in
                sum_out += latest_out
                sum_cache += latest_cache
                call_count += 1

    if call_count == 0:
        return None

    if latest_ctx_limit <= 0 and exec_row and exec_row[0]:
        ep = parse_pb(exec_row[0])
        f10 = pb_first(ep, 10)
        if f10:
            f10_2 = pb_first(parse_pb(f10), 2)
            if f10_2:
                lim = pb_first(parse_pb(f10_2), 5)
                if isinstance(lim, int) and lim > 0:
                    latest_ctx_limit = lim

    model_name = clean_model_name(latest_model_raw or latest_slug)
    if latest_ctx_limit <= 0:
        latest_ctx_limit = _infer_context_limit(model_name)

    total_latest_in = latest_in + latest_cache
    ctx_used = total_latest_in if total_latest_in > 0 else latest_ctx_est
    ctx_pct = (ctx_used / latest_ctx_limit * 100.0) if latest_ctx_limit > 0 else 0.0
    cache_rate = (latest_cache / total_latest_in * 100.0) if total_latest_in > 0 else 0.0

    phase_role = ""
    if meta.get("plan_execute"):
        phase_role = _detect_phase_from_prompt(latest_prompt)
        if not phase_role:
            phase_role = _detect_phase_from_transcript(base, cid)

    return SessionMetrics(
        conversation_id=cid,
        title=str(meta.get("title") or cid[:8]),
        workspace=str(meta.get("workspace") or ""),
        status=str(meta.get("status") or "unknown"),
        model_name=model_name,
        model_short=shorten_model(model_name),
        phase_role=phase_role,
        context_used=ctx_used,
        context_limit=latest_ctx_limit,
        context_pct=ctx_pct,
        cache_read=latest_cache,
        cache_hit_rate=cache_rate,
        round_input=latest_in,
        round_output=latest_out,
        round_total=latest_in + latest_out,
        session_input=sum_in,
        session_output=sum_out,
        session_total=sum_in + sum_out,
        session_cache_read=sum_cache,
        call_count=call_count,
        source="sqlite",
    )


def _read_from_transcript(
    base: Path, cid: str, meta: dict[str, Any]
) -> SessionMetrics | None:
    tp = base / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
    if not tp.is_file():
        return None

    dedup: dict[Any, dict[str, Any]] = {}
    order: list[Any] = []
    phase = ""

    try:
        with tp.open("r", encoding="utf-8", errors="replace") as f:
            for idx, line in enumerate(f):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                t = obj.get("type")
                if t == "SYSTEM_MESSAGE":
                    content = str(obj.get("content", ""))
                    if "Plan mode is off" in content or "execution turn" in content.lower():
                        phase = "执行"
                    elif "[plan review" in content.lower() or "plan mode is on" in content.lower():
                        phase = "规划"
                elif t == "PLANNER_RESPONSE":
                    for tc in obj.get("tool_calls") or []:
                        tc_name = tc.get("name")
                        if tc_name == "exit_plan_mode":
                            phase = "执行"
                        elif tc_name == "enter_plan_mode":
                            phase = "规划"
                    if "input_tokens" in obj or "output_tokens" in obj:
                        key = (
                            obj.get("step_index")
                            if obj.get("step_index") is not None
                            else idx
                        )
                        if key not in dedup:
                            order.append(key)
                        dedup[key] = obj
    except OSError:
        return None

    if not order:
        return None

    sum_in = 0
    sum_out = 0
    sum_cache = 0
    latest_obj: dict[str, Any] = {}
    for k in order:
        obj = dedup[k]
        inp = int(obj.get("input_tokens") or 0)
        outp = int(obj.get("output_tokens") or 0)
        cache = int(obj.get("cache_read_tokens") or 0)
        sum_in += inp
        sum_out += outp
        sum_cache += cache
        latest_obj = obj

    latest_in = int(latest_obj.get("input_tokens") or 0)
    latest_out = int(latest_obj.get("output_tokens") or 0)
    latest_cache = int(latest_obj.get("cache_read_tokens") or 0)
    model_name = clean_model_name(str(latest_obj.get("model") or ""))
    ctx_limit = _infer_context_limit(model_name)

    total_latest_in = latest_in + latest_cache
    ctx_pct = (total_latest_in / ctx_limit * 100.0) if ctx_limit > 0 else 0.0
    cache_rate = (latest_cache / total_latest_in * 100.0) if total_latest_in > 0 else 0.0

    return SessionMetrics(
        conversation_id=cid,
        title=str(meta.get("title") or cid[:8]),
        workspace=str(meta.get("workspace") or ""),
        status=str(meta.get("status") or "unknown"),
        model_name=model_name,
        model_short=shorten_model(model_name),
        phase_role=phase if meta.get("plan_execute") else "",
        context_used=total_latest_in,
        context_limit=ctx_limit,
        context_pct=ctx_pct,
        cache_read=latest_cache,
        cache_hit_rate=cache_rate,
        round_input=latest_in,
        round_output=latest_out,
        round_total=latest_in + latest_out,
        session_input=sum_in,
        session_output=sum_out,
        session_total=sum_in + sum_out,
        session_cache_read=sum_cache,
        call_count=len(order),
        source="transcript",
    )


def read_conversation_metrics(
    base_dir: Path | None = None,
    cid: str | None = None,
    meta_info: dict[str, Any] | None = None,
) -> SessionMetrics | None:
    """Read metrics for a specific or active conversation."""
    base = base_dir or get_antigravity_dir()
    if cid is None:
        cid, auto_meta = find_active_conversation(base)
        if not cid:
            return None
        meta = meta_info or auto_meta
    else:
        meta = meta_info or {}
        if "plan_execute" not in meta:
            ann = _read_annotations(base).get(cid, {})
            meta = {
                "title": ann.get("title") or cid[:8],
                "workspace": "",
                "status": "unknown",
                "plan_execute": bool(ann.get("plan_execute", False)),
                **meta,
            }

    metrics = _read_from_sqlite(base, cid, meta)
    if metrics is not None:
        return metrics
    return _read_from_transcript(base, cid, meta)


def list_all_conversations(base_dir: Path | None = None) -> list[SessionMetrics]:
    """Read metrics for all locally stored conversations sorted by newest mtime."""
    base = base_dir or get_antigravity_dir()
    conv_dir = base / "conversations"
    anns = _read_annotations(base)
    if not conv_dir.is_dir():
        return []
    cids = sorted(
        [p.stem for p in conv_dir.iterdir() if p.suffix == ".db"],
        key=lambda c: _stat_key(conv_dir / f"{c}.db")[0],
        reverse=True,
    )
    items: list[SessionMetrics] = []
    for cid in cids:
        ann = anns.get(cid, {})
        m = read_conversation_metrics(
            base,
            cid,
            {
                "title": ann.get("title") or cid[:8],
                "workspace": "",
                "status": "idle",
                "plan_execute": bool(ann.get("plan_execute", False)),
            },
        )
        if m is not None:
            items.append(m)
    return items


class MonitorReader:
    """Cached polling reader to minimize disk/SQLite reads every 3 seconds."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or get_antigravity_dir()
        self._last_key: tuple[Any, ...] | None = None
        self._last_metrics: SessionMetrics | None = None

    def _build_cache_key(self, cid: str, meta: dict[str, Any]) -> tuple[Any, ...]:
        db_p = self.base_dir / "conversations" / f"{cid}.db"
        wal_p = self.base_dir / "conversations" / f"{cid}.db-wal"
        ann_p = self.base_dir / "annotations" / f"{cid}.pbtxt"
        tp_p = (
            self.base_dir
            / "brain"
            / cid
            / ".system_generated"
            / "logs"
            / "transcript.jsonl"
        )
        return (
            cid,
            meta.get("status"),
            meta.get("plan_execute"),
            _stat_key(db_p),
            _stat_key(wal_p),
            _stat_key(ann_p),
            _stat_key(tp_p),
        )

    def poll(self, force: bool = False) -> SessionMetrics | None:
        cid, meta = find_active_conversation(self.base_dir)
        if not cid:
            self._last_key = None
            self._last_metrics = None
            return None

        key = self._build_cache_key(cid, meta)
        if not force and key == self._last_key and self._last_metrics is not None:
            return self._last_metrics

        metrics = read_conversation_metrics(self.base_dir, cid, meta)
        self._last_key = key
        self._last_metrics = metrics
        return metrics


def run_diagnostics(base_dir: Path | None = None) -> dict[str, Any]:
    """Return sanitized local diagnostics without prompts or workspace paths."""
    base = base_dir or get_antigravity_dir()
    summaries_db = base / "conversation_summaries.db"
    conv_dir = base / "conversations"

    summaries_ok = False
    if summaries_db.is_file():
        try:
            conn = _connect_ro(summaries_db, timeout=1.0)
            try:
                conn.cursor().execute("SELECT COUNT(*) FROM conversation_summaries").fetchone()
                summaries_ok = True
            finally:
                conn.close()
        except sqlite3.Error:
            summaries_ok = False

    conv_count = 0
    if conv_dir.is_dir():
        try:
            conv_count = sum(1 for p in conv_dir.iterdir() if p.suffix == ".db")
        except OSError:
            conv_count = 0

    from agy_monitor.platform.process import is_antigravity_running

    active = read_conversation_metrics(base)
    return {
        "os": platform.system(),
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "antigravity_process_running": is_antigravity_running(),
        "data_dir_exists": base.is_dir(),
        "summaries_db_readable": summaries_ok,
        "conversation_db_count": conv_count,
        "active_detected": active is not None,
        "active_source": active.source if active else None,
        "active_model": active.model_name if active else None,
        "active_phase": active.phase_role if active else None,
        "active_context_limit": active.context_limit if active else None,
        "active_cache_hit_rate": round(active.cache_hit_rate, 1) if active else None,
    }
