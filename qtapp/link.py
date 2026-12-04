#!/usr/bin/env python3
"""把 Zed 里没有 ACP 会话 id 的 DSH 线程，匹配回 DSH 持久会话并写回 session_id。

这是 link-zed-threads.js 的 Python 版：不再需要 DSH 自带的 Electron/Node。

匹配顺序（与 JS 版一致）：
  1) 标题完全相等（projcache title ↔ Zed thread title）；
  2) cwd 位于线程某个 root 之下（或相等），且 createdAt 相差 ≤ 2 分钟。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from . import config, zeddb
from .proc import CommandError, run_text

TOLERANCE_MS = 120_000
AGENT_ID = "DeepSeek Harness"
LOCAL_CACHE = config.DSH_HOME / "storages" / "session_projcache" / "sessions"

_remote_cache: dict[str, list[dict[str, Any]]] = {}

_REMOTE_SCRIPT = "\n".join([
    "import json,glob,os",
    "out=[]",
    'for f in glob.glob(os.path.expanduser("~/.dsh/storages/session_projcache/sessions/*.json")):',
    "    try:",
    '        d=json.load(open(f)); rec=d.get("record") or {}; i=rec.get("identity") or {}; rows=rec.get("rows") or {}',
    '        wd=(rows.get("workingDirectory") or {}).get("val")',
    '        title=(rows.get("title") or {}).get("val")',
    '        out.append({"id":os.path.basename(f)[:-5],"cwd":i.get("cwd") or wd,"createdAt":i.get("createdAt"),"title":title})',
    "    except Exception: pass",
    "print(json.dumps(out))",
])


def norm_path(value: str | None) -> str:
    if not value:
        return ""
    p = str(value).replace("\\", "/").rstrip("/")
    return p.lower()


def within(cwd: str | None, roots: list[str]) -> bool:
    c = norm_path(cwd)
    if not c:
        return False
    for root in roots:
        r = norm_path(root)
        if r and (c == r or c.startswith(r + "/")):
            return True
    return False


def normalize_title(value: str | None) -> str:
    return " ".join(str(value or "").split())


def _created_ms(value: str | None) -> int | None:
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return int(datetime.fromisoformat(text).timestamp() * 1000)
    except ValueError:
        return None


def local_sessions() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not LOCAL_CACHE.exists():
        return out
    for path in LOCAL_CACHE.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            continue
        record = data.get("record") or {}
        identity = record.get("identity") or {}
        rows = record.get("rows") or {}
        cwd = identity.get("cwd") or ((rows.get("workingDirectory") or {}).get("val"))
        title = (rows.get("title") or {}).get("val")
        if not cwd and not title:
            continue
        created = identity.get("createdAt")
        out.append({
            "id": path.stem,
            "cwd": cwd,
            "title": title.strip() if isinstance(title, str) else None,
            "createdAt": created if isinstance(created, (int, float)) else None,
        })
    return out


def remote_sessions(host: str) -> list[dict[str, Any]]:
    if host in _remote_cache:
        return _remote_cache[host]
    sessions: list[dict[str, Any]] = []
    try:
        result = run_text(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, "python3", "-"],
            timeout=40,
            input_text=_REMOTE_SCRIPT,
        )
        sessions = json.loads((result.stdout or "").strip() or "[]")
    except (CommandError, OSError, json.JSONDecodeError, TimeoutError) as exc:
        raise CommandError(f"读取远端会话失败 ({host}): {exc}") from exc
    _remote_cache[host] = sessions
    return sessions


def ssh_host(remote_connection: str | None) -> str | None:
    try:
        parsed = json.loads(remote_connection or "{}")
        host = (parsed.get("Ssh") or {}).get("host") or {}
        value = host.get("Hostname")
        return value if isinstance(value, str) else None
    except (json.JSONDecodeError, AttributeError):
        return None


def run(dry_run: bool = False) -> tuple[list[str], int]:
    """返回（日志行, 修复数量）。dry_run 时不写库。"""
    log: list[str] = []
    if not config.ZED_DB.exists():
        raise CommandError(f"找不到 Zed 数据库: {config.ZED_DB}")
    if not dry_run and zeddb.zed_running():
        raise CommandError("Zed 正在运行，请先完全退出再执行（避免 WAL 冲突/被覆盖）")

    conn = sqlite3.connect(zeddb._uri(config.ZED_DB, dry_run), uri=True, timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT thread_id, title, title_override, folder_paths, created_at, "
            "remote_connection, session_id FROM sidebar_threads "
            "WHERE agent_id = ? AND (session_id IS NULL OR session_id = '')",
            (AGENT_ID,),
        ).fetchall()
        if not rows:
            return ["没有需要修复的线程。"], 0

        local = local_sessions()
        assigned: set[str] = set()
        fixed = 0
        for row in rows:
            roots = [x.strip() for x in str(row["folder_paths"] or "").split("\n") if x.strip()]
            host = ssh_host(row["remote_connection"])
            sessions = remote_sessions(host) if host else local
            thread_title = normalize_title(row["title_override"] or row["title"])
            if not thread_title:
                log.append("- 跳过 (无标题空线程)")
                continue
            created = _created_ms(row["created_at"])

            enriched = []
            for session in sessions:
                delta = None
                if isinstance(session.get("createdAt"), (int, float)) and created is not None:
                    delta = abs(int(session["createdAt"]) - created)
                enriched.append({**session, "delta": delta})

            by_title = [s for s in enriched if normalize_title(s.get("title")) == thread_title]
            by_path = sorted(
                (s for s in enriched
                 if s["delta"] is not None and s["delta"] <= TOLERANCE_MS
                 and within(s.get("cwd"), roots)),
                key=lambda s: s["delta"],
            )

            best = None
            if by_title:
                best = sorted(by_title, key=lambda s: s["delta"] if s["delta"] is not None else float("inf"))[0]
            elif by_path:
                best = by_path[0]

            if best and best["id"] in assigned:
                log.append(f"- 跳过 {thread_title[:34]}: 会话 {best['id']} 已绑定到其他线程")
                continue

            label = thread_title[:34] or "(无标题)"
            if best is None:
                detail = "没有可用会话" if not enriched else "标题/时间/路径均未匹配"
                roots_text = ", ".join(roots)[:50]
                log.append(f"- 跳过 {label}: {detail}（roots={roots_text}）")
                continue

            how = "title" if by_title else "cwd+time"
            delta_text = "?" if best["delta"] is None else f"{best['delta']}ms"
            log.append(f"- {'会绑定' if dry_run else '绑定'} {label}: {best['id']} (how={how}, Δ={delta_text}, cwd={best.get('cwd')})")
            if not dry_run:
                conn.execute(
                    "UPDATE sidebar_threads SET session_id = ? WHERE thread_id = ?",
                    (best["id"], row["thread_id"]),
                )
            assigned.add(best["id"])
            fixed += 1

        if not dry_run and fixed:
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        log.append("")
        log.append(f"完成：{'可绑定' if dry_run else '已绑定'} {fixed} 条。")
        return log, fixed
    finally:
        conn.close()
