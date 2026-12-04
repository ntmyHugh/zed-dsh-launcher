#!/usr/bin/env pythonw
"""DSH-Z 图形入口（用 pythonw.exe 运行，不出现控制台窗口）。

pythonw 下 sys.stdout 是 None，所以这里先把输出重定向到日志文件，
否则任何 print / QtWebEngine 的告警都会直接抛 AttributeError。
"""
from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _log_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    folder = base / "DSH-Z" / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "app.log"


def _redirect_streams() -> None:
    try:
        handle = open(_log_path(), "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    except OSError:
        return
    handle.write(f"\n===== {datetime.now().isoformat(timespec='seconds')} start =====\n")
    sys.stdout = handle
    sys.stderr = handle


def main() -> int:
    if "--selftest" in sys.argv:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
    # pythonw.exe 下没有标准输出；自检时需要把结果打到控制台，故跳过重定向
    if sys.stdout is None or os.environ.get("DSHZ_LOG") == "1":
        _redirect_streams()
    try:
        from qtapp.ui import main as run
        return run()
    except Exception:  # noqa: BLE001 - 顶层兜底，写日志后以非 0 退出
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
