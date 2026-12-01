# Antigravity Monitor (`agy-monitor`)

[![CI](https://github.com/zh335088536-stack/agy-tray-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/zh335088536-stack/agy-tray-monitor/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/zh335088536-stack/agy-tray-monitor)](https://github.com/zh335088536-stack/agy-tray-monitor/releases)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[简体中文](README_CN.md)

A minimalist, **100% local & read-only** floating desktop HUD and system tray monitor for **Antigravity** on **Windows** and **macOS** (built with PySide6).

It monitors your active Antigravity conversation in real time — displaying the current model (including Orchestrator planning/execution phase), context occupancy ratio, latest turn token usage, cache hit rate, and cumulative session tokens.

![Antigravity Monitor Preview](docs/assets/preview.png)

---

## Security & Privacy Guarantee

- **Zero Network Access**: Contains no network imports (`urllib`, `http`, `socket`, `requests`, etc.) and makes zero outbound requests.
- **100% Read-Only**: All SQLite databases under `~/.gemini/antigravity` are opened exclusively with `?mode=ro` URI flags. It never writes to or alters any Antigravity files.
- **Per-User App Config**: UI preferences (display mode, window position, always-on-top) are saved only to your OS standard config directory (`%APPDATA%\agy-monitor` on Windows, `~/Library/Application Support/agy-monitor` on macOS).

---

## Display Modes (Switch Anytime)

Right-click the floating widget or system tray / menu bar icon to switch seamlessly between three modes:

1. **Floating Badge (`icon`, default)**: A compact translucent circular progress ring pinned at the bottom-right above the taskbar/Dock, changing color automatically by context usage (`< 50%` Green · `50–80%` Amber · `>= 80%` Red).
2. **Floating Pill (`pill`)**: A sleek horizontal capsule showing model name, phase tag, context ratio, latest turn delta, and cache hit rate at a glance.
3. **Tray Only (`tray`)**: Hides the floating HUD and keeps only the Windows system tray / macOS menu bar icon.

### Interactions

- **Hover**: Pops up a translucent detail card above the widget.
- **Left Click**: Pin / unpin the detail card.
- **Left Drag**: Move the floating widget anywhere within the usable screen area.
- **Right Click** (or Control-Click on macOS): Switch modes, toggle Always on Top, toggle **Auto-Hide When Antigravity Closed**, toggle Launch at Login, reset position, refresh now, or quit.
- **Auto-Hide Standby (Enabled by Default)**: When Antigravity is not running, both the floating HUD and system tray icon stay hidden in low-overhead standby (checking every 5s with zero SQLite reads) and appear automatically once Antigravity starts. Pass `--always-show` or uncheck the menu option to keep the widget visible at all times.

---

## Installation & Quick Start

### Option 1: Download Prebuilt Binaries (No Python Required)

Download the latest binary for your OS from [GitHub Releases](https://github.com/zh335088536-stack/agy-tray-monitor/releases):

- **Windows**: Download `agy-monitor-windows-x64.exe` and double-click to run.
- **macOS**: Download `agy-monitor-macos.zip`, unzip it, and move `Antigravity Monitor.app` to Applications.
  > **macOS first-launch tip**: Since the app bundle is unsigned, right-click the app and choose **Open**, or run `xattr -cr "Antigravity Monitor.app"` in Terminal.

### Option 2: Install from Source (Python 3.10+)

```bash
git clone https://github.com/zh335088536-stack/agy-tray-monitor.git
cd agy-tray-monitor
python -m pip install -e .
```

#### Run on Windows

- **Silent Launch (No Console Window)**: Double-click [start_monitor.vbs](start_monitor.vbs) or [scripts/start_windows.vbs](scripts/start_windows.vbs).
- **From Terminal**:
  ```powershell
  pythonw -m agy_monitor
  ```

#### Run on macOS

- **Silent Launch**: Double-click [scripts/start_macos.command](scripts/start_macos.command) (run `chmod +x scripts/start_macos.command` once if needed).
- **From Terminal**:
  ```bash
  agy-monitor
  # or: python3 -m agy_monitor
  ```

---

## CLI Reference

```bash
agy-monitor --mode icon        # Start in floating circular badge mode (default)
agy-monitor --mode pill        # Start in floating capsule mode
agy-monitor --mode tray        # Start in system tray / menu bar only mode
agy-monitor --always-show      # Keep HUD/tray visible even when Antigravity is closed
agy-monitor --data-dir PATH    # Override ~/.gemini/antigravity data directory
agy-monitor --once             # Print active session metrics to stdout and exit
agy-monitor --all              # Print metrics for all local sessions and exit
agy-monitor --diagnose         # Print sanitized local storage diagnostics as JSON
agy-monitor --self-test        # Run offscreen painter + data verification checks
```

---

## Project Structure

```text
agy-tray-monitor/
├── pyproject.toml
├── docs/assets/preview.png
├── src/agy_monitor/
│   ├── core/            # Pure-stdlib read-only protobuf & SQLite (?mode=ro) reader
│   ├── platform/        # Windows & macOS config paths and login autostart
│   ├── ui/              # PySide6 QPainter renderers, floating HUD, and tray controller
│   └── cli.py
├── scripts/
│   ├── start_windows.vbs
│   └── start_macos.command
├── tests/               # Synthetic pytest suite (run cross-platform in CI)
└── .github/workflows/   # CI matrix (Windows/macOS/Linux) & Release builds
```

## License

[MIT](LICENSE)
