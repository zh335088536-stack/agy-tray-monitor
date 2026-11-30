"""Module entrypoint for ``python -m agy_monitor``."""

from __future__ import annotations

from agy_monitor.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
