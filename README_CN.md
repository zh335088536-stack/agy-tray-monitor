# Antigravity 桌面悬浮窗 & 系统托盘监控 (`agy-monitor`)

[![CI](https://github.com/zh335088536-stack/agy-tray-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/zh335088536-stack/agy-tray-monitor/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/zh335088536-stack/agy-tray-monitor)](https://github.com/zh335088536-stack/agy-tray-monitor/releases)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[English](README.md)

一个极简、**100% 本地只读**、同时兼容 **Windows 与 macOS** 的 Antigravity 桌面悬浮监控与系统托盘工具（基于 PySide6）。

实时监控 Antigravity 当前活跃会话的**模型名称（自动区分 Orchestrator 规划与执行阶段）**、**上下文占用与上限**、**本轮 Token 消耗**、**缓存命中率**以及**会话累计用量**。

![Antigravity Monitor 界面预览](docs/assets/preview.png)

---

## 安全与隐私保证

- **零联网**：纯本地运行，代码无任何网络库导入，不发起任何外部请求。
- **100% 本地只读**：所有 `~/.gemini/antigravity` 下的 SQLite 数据库均以 `?mode=ro` 只读模式打开，绝不修改任何 Antigravity 系统文件。
- **配置隔离**：窗口位置、显示模式和置顶状态保存在系统标准用户配置目录（Windows `%APPDATA%\agy-monitor`，macOS `~/Library/Application Support/agy-monitor`）。

---

## 三种显示模式（随时右键切换）

右键点击桌面悬浮窗或右下角托盘 / macOS 顶部状态栏图标，即可随时切换：

1. **悬浮小图标模式（`icon`，默认）**：桌面右下角紧凑半透明进度环徽章，按上下文占比自动变色（`< 50%` 绿色 · `50% ~ 80%` 黄色 · `>= 80%` 红色）。
2. **悬浮胶囊模式（`pill`）**：横向暗色玻璃胶囊，一眼看清模型、规划/执行阶段、上下文、本轮消耗和缓存命中率。
3. **仅系统托盘模式（`tray`）**：隐藏桌面悬浮窗，仅保留系统托盘 / macOS 菜单栏图标。

### 交互说明

- **鼠标悬停**：自动弹出暗色玻璃详情卡片。
- **左键单击**：固定 / 取消固定详情卡片。
- **左键拖动**：自由拖动悬浮窗位置（自动限制在屏幕可用区域内）。
- **右键菜单**（macOS 支持双指点击或 `Control+左键`）：切换三种模式、固定卡片、始终置顶、**跟随 Antigravity 自动显隐**、开机自启（Windows 注册表 / macOS LaunchAgent）、重置位置、立即刷新、退出。
- **自动隐身待机（默认开启）**：检测到 Antigravity 未启动时，自动将桌面悬浮窗与系统托盘图标全部隐藏，进入零磁盘/零渲染待机（每 5 秒检测一次进程）；启动 Antigravity 后自动显现。如需常驻显示，可传入 `--always-show` 或取消勾选菜单项。

---

## 安装与启动

### 方式一：免 Python 安装包下载（推荐小白用户）

前往 [GitHub Releases](https://github.com/zh335088536-stack/agy-tray-monitor/releases) 下载对应系统的成品包：

- **Windows**：下载 `agy-monitor-windows-x64.exe`，双击直接运行。
- **macOS**：下载 `agy-monitor-macos.zip`，解压后将 `Antigravity Monitor.app` 拖入「应用程序」。
  > **macOS 首次打开提示**：由于未进行 Apple 开发者签名，首次打开请右键 App 选择「打开」，或在终端执行 `xattr -cr "Antigravity Monitor.app"`。

### 方式二：源码安装（Python 3.10+）

```bash
git clone https://github.com/zh335088536-stack/agy-tray-monitor.git
cd agy-tray-monitor
python -m pip install -e .
```

#### Windows 启动

- **无黑框双击启动**：双击 [start_monitor.vbs](start_monitor.vbs) 或 [scripts/start_windows.vbs](scripts/start_windows.vbs)。
- **命令行启动**：`pythonw -m agy_monitor`

#### macOS 启动

- **双击启动**：双击 [scripts/start_macos.command](scripts/start_macos.command)（首次可执行 `chmod +x scripts/start_macos.command`）。
- **终端启动**：`agy-monitor` 或 `python3 -m agy_monitor`

---

## 常用命令行参数

```bash
agy-monitor --mode icon        # 以悬浮小图标模式启动（默认）
agy-monitor --mode pill        # 以悬浮胶囊模式启动
agy-monitor --mode tray        # 以仅系统托盘模式启动
agy-monitor --always-show      # Antigravity 未运行时也强制常驻显示
agy-monitor --data-dir PATH    # 自定义 ~/.gemini/antigravity 数据目录
agy-monitor --once             # 在终端打印一次当前会话指标并退出
agy-monitor --all              # 打印本地所有会话指标并退出
agy-monitor --diagnose         # 输出脱敏后的本地数据源诊断信息 (JSON)
agy-monitor --self-test        # 离屏自检数据解析与 PySide6 渲染器
```

---

## 开源协议

[MIT](LICENSE)
