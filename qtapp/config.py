#!/usr/bin/env python3
"""路径与常量。

所有本机路径集中在这里，方便换机器时只改一个文件。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "DSH-Z"
APP_ID = "dsh-z"

# 远端主机（与旧的 dsh-zed.js 保持一致，可在 config.local.py 里覆盖）
HOST = "linuxServer"

HOME = Path(os.environ.get("USERPROFILE") or os.environ.get("HOME") or Path.home())
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA") or (HOME / "AppData" / "Local"))
DSH_HOME = Path(os.environ.get("DSH_HOME") or (HOME / ".dsh"))

ZED_EXE = LOCALAPPDATA / "Programs" / "Zed" / "Zed.exe"
ZED_DB = LOCALAPPDATA / "Zed" / "db" / "0-stable" / "db.sqlite"
ZED_LOG = LOCALAPPDATA / "Zed" / "logs" / "Zed.log"

REPO = Path(__file__).resolve().parent.parent
# PyInstaller --onedir：静态资源在 sys._MEIPASS（_internal/）下，不在源码树里
FROZEN = bool(getattr(sys, "frozen", False))
RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", REPO))
WEB_DIR = RESOURCE_ROOT / "src" / "web"
REMOTE_STATUS = RESOURCE_ROOT / "remote" / "zed-status.sh"

RUN_DIR = DSH_HOME / "run"
LOG_DIR = LOCALAPPDATA / APP_NAME / "logs"

# 可选覆盖：仓库根目录 config.local.py（已在 .gitignore 中）
_LOCAL_OVERRIDE = REPO / "config.local.py"
if _LOCAL_OVERRIDE.exists():  # pragma: no cover - 本地可选文件
    exec(compile(_LOCAL_OVERRIDE.read_text(encoding="utf-8"), str(_LOCAL_OVERRIDE), "exec"), globals())
