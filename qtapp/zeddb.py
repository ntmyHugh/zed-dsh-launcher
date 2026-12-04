#!/usr/bin/env python3
"""本机 Zed 状态与 SQLite 数据库访问。

Zed 的 db 是 WAL 模式：读用 mode=ro URI；写之前必须退出 Zed，并先做一次备份。
"""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import config
from .proc import CommandError, run_bytes


def zed_running() -> bool:
    result = run_bytes(["tasklist", "/FI", "IMAGENAME eq Zed.exe", "/NH"], timeout=20)
    return b"zed.exe" in (result.stdout or b"").lower()


def _uri(path: Path, readonly: bool) -> str:
    suffix = "?mode=ro" if readonly else ""
    return "file:" + path.as_posix() + suffix


def connect(readonly: bool = True) -> sqlite3.Connection:
    if not config.ZED_DB.exists():
        raise CommandError(f"找不到 Zed 数据库: {config.ZED_DB}")
    try:
        conn = sqlite3.connect(
            _uri(config.ZED_DB, readonly), uri=True, timeout=5.0
        )
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1")
        return conn
    except sqlite3.Error as exc:
        raise CommandError(f"无法打开 Zed 数据库（是否被 Zed 独占？）: {exc}") from exc


def workspaces() -> list[dict[str, Any]]:
    conn = connect(readonly=True)
    try:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT workspace_id, paths, remote_connection_id, timestamp, window_state "
            "FROM workspaces ORDER BY timestamp DESC"
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def thread_titles(session_ids: Iterable[str]) -> dict[str, str]:
    ids = [s for s in session_ids if s]
    if not ids:
        return {}
    conn = connect(readonly=True)
    try:
        titles: dict[str, str] = {}
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT session_id, title FROM sidebar_threads WHERE session_id IN ({marks})",
                chunk,
            ).fetchall()
            for session_id, title in rows:
                titles[session_id] = title or ""
        return titles
    finally:
        conn.close()


def backup() -> Path:
    """用 SQLite 在线备份 API（比直接复制文件安全，能正确处理 WAL）。"""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    target = config.ZED_DB.with_name(f"{config.ZED_DB.name}.bak-{stamp}")
    src = sqlite3.connect(_uri(config.ZED_DB, True), uri=True, timeout=5.0)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def prune_workspaces(ids: list[int]) -> Path:
    if not ids:
        raise CommandError("缺少要删除的 workspace id")
    if zed_running():
        raise CommandError("清理工作区记录需要先完全退出 Zed")
    backup_path = backup()
    conn = connect(readonly=False)
    try:
        marks = ",".join("?" * len(ids))
        conn.execute(f"DELETE FROM workspaces WHERE workspace_id IN ({marks})", ids)
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    finally:
        conn.close()
    return backup_path


def tail_log(lines: int = 200) -> str:
    if not config.ZED_LOG.exists():
        return f"找不到日志: {config.ZED_LOG}"
    count = max(1, min(int(lines or 200), 2000))
    try:
        text = config.ZED_LOG.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"读取日志失败: {exc}"
    return "\n".join(text.splitlines()[-count:])


def now_seconds() -> float:
    return time.monotonic()
