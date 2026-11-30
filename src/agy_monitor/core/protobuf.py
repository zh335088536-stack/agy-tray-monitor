"""Minimal dependency-free protobuf wire-format decoder."""

from __future__ import annotations

from typing import Any


def parse_pb(data: bytes) -> list[tuple[int, int, Any]]:
    """Decode raw protobuf wire bytes into (field_number, wire_type, value) tuples.

    Stops safely on malformed or truncated bytes without raising exceptions.
    """
    out: list[tuple[int, int, Any]] = []
    i = 0
    n = len(data)
    while i < n:
        shift = 0
        key = 0
        ok = False
        while i < n:
            b = data[i]
            i += 1
            key |= (b & 0x7F) << shift
            if not (b & 0x80):
                ok = True
                break
            shift += 7
            if shift > 63:
                return out
        if not ok or key == 0:
            return out

        fn = key >> 3
        wire = key & 7
        if fn == 0:
            return out

        if wire == 0:
            shift = 0
            val = 0
            ok = False
            while i < n:
                b = data[i]
                i += 1
                val |= (b & 0x7F) << shift
                if not (b & 0x80):
                    ok = True
                    break
                shift += 7
                if shift > 70:
                    return out
            if not ok:
                return out
            out.append((fn, wire, val))
        elif wire == 1:
            if i + 8 > n:
                return out
            out.append((fn, wire, data[i : i + 8]))
            i += 8
        elif wire == 2:
            shift = 0
            length = 0
            ok = False
            while i < n:
                b = data[i]
                i += 1
                length |= (b & 0x7F) << shift
                if not (b & 0x80):
                    ok = True
                    break
                shift += 7
                if shift > 35:
                    return out
            if not ok or length < 0 or i + length > n:
                return out
            out.append((fn, wire, data[i : i + length]))
            i += length
        elif wire == 5:
            if i + 4 > n:
                return out
            out.append((fn, wire, data[i : i + 4]))
            i += 4
        else:
            return out
    return out


def pb_first(fields: list[tuple[int, int, Any]], fn: int) -> Any:
    """Return the first value matching field number ``fn``, or None."""
    for f, _, v in fields:
        if f == fn:
            return v
    return None


def pb_all(fields: list[tuple[int, int, Any]], fn: int) -> list[Any]:
    """Return all values matching field number ``fn``."""
    return [v for f, _, v in fields if f == fn]


def decode_str(raw: Any) -> str:
    """Decode bytes/str safely as UTF-8."""
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        return raw
    return ""
