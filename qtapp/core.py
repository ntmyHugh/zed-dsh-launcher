#!/usr/bin/env python3
"""业务动作：status / start / release / clean / windows / prune / link。

不依赖 Qt，也不依赖 Node：GUI、API 和调试 CLI 共用这一层。
所有破坏性操作在这里都是“已确认”的语义，确认交互由调用方负责。
"""
from __future__ import annotations

import os
from typing import Any, Iterable

from . import config, link, remote, zeddb
from .proc import CommandError

SETUP_PREFIX = "setup-"


def _short(text: Any, width: int) -> str:
    value = "" if text is None else str(text)
    chars = list(value)
    if len(chars) > width:
        return "".join(chars[: width - 1]) + "…"
    return value + " " * (width - len(chars))


def table(headers: list[str], rows: Iterable[Iterable[Any]]) -> str:
    rows = [list(row) for row in rows]
    widths = []
    for index, header in enumerate(headers):
        width = len(list(header))
        for row in rows:
            width = max(width, len(list("" if row[index] is None else str(row[index]))))
        widths.append(width)
    lines = ["  ".join(_short(h, widths[i]) for i, h in enumerate(headers))]
    lines.append("  ".join("─" * w for w in widths))
    for row in rows:
        lines.append("  ".join(_short(cell, widths[i]) for i, cell in enumerate(row)))
    return "\n".join(lines)


def status() -> dict[str, Any]:
    data = remote.status()
    # 远端 projcache 里的标题可能为空，用本机 Zed 的 sidebar_threads 补一下
    try:
        titles = zeddb.thread_titles([entry.get("session", "") for entry in data.get("locks", [])])
        for entry in data.get("locks", []):
            if not entry.get("title"):
                entry["title"] = titles.get(entry.get("session", ""), "")
    except (CommandError, OSError):
        pass
    return {"localZed": zeddb.zed_running(), **data}


def status_text(data: dict[str, Any]) -> str:
    servers = data.get("servers") or []
    acp = data.get("acp") or []
    locks = data.get("locks") or []
    lines: list[str] = []
    lines.append(f"本地 Zed: {'运行中（建议先退出再操作）' if data.get('localZed') else '未运行'}")
    lines.append("")

    lines.append(f"=== 远端 zed remote server（{len(servers)}）===")
    if not servers:
        lines.append("  （无）")
    else:
        rows = []
        for item in servers:
            ident = str(item.get("identifier", ""))
            if ident.startswith(SETUP_PREFIX):
                ident += "（连接池，Zed 运行时会自动重连）"
            rows.append([ident, item.get("pid"), item.get("etime")])
        lines.append(table(["identifier", "pid", "运行时长"], rows))

    lines.append("")
    lines.append(f"=== 远端 dsh acp 进程（{len(acp)}）===")
    if not acp:
        lines.append("  （无）")
    else:
        lines.append(table(
            ["pid", "ppid", "运行时长", "cwd"],
            [[a.get("pid"), a.get("ppid"), a.get("etime"), a.get("cwd")] for a in acp],
        ))

    lines.append("")
    lines.append(f"=== 会话锁（{len(locks)}）===")
    if not locks:
        lines.append("  （无）")
    else:
        ordered = sorted(locks, key=lambda e: len(e.get("holders") or []), reverse=True)
        rows = []
        for entry in ordered:
            holders = entry.get("holders") or []
            rows.append([
                str(entry.get("session", ""))[:8],
                str(entry.get("title") or "")[:30],
                ",".join(str(p) for p in holders),
                "⚠ 重复" if len(holders) > 1 else "",
            ])
        lines.append(table(["session", "标题", "持有者 pid", "状态"], rows))
        if any(len(e.get("holders") or []) > 1 for e in locks):
            lines.append("")
            lines.append("提示：出现 ⚠ 重复时，用 `release --duplicates` 释放多出来的持有者。")
    return "\n".join(lines)


def _kill_remote(pids: Iterable[int], reason: str) -> list[str]:
    unique = sorted({int(p) for p in pids if isinstance(p, (int, float)) and int(p) > 0})
    if not unique:
        return []
    joined = " ".join(str(p) for p in unique)
    remote.ssh(
        f'for p in {joined}; do kill "$p" 2>/dev/null || true; done; '
        f"sleep 1; "
        f'for p in {joined}; do kill -9 "$p" 2>/dev/null || true; done',
        timeout=30,
    )
    remote.invalidate_cache()
    return [f"已结束 {len(unique)} 个进程（{reason}）: {', '.join(str(p) for p in unique)}"]


def release(target: str) -> list[str]:
    if not target:
        raise CommandError("用法: release <session-id>|--duplicates")
    data = remote.status()
    acp = {int(a["pid"]): a for a in data.get("acp", []) if a.get("pid")}
    log: list[str] = []
    pids: list[int] = []

    if target == "--duplicates":
        for entry in data.get("locks", []):
            holders = entry.get("holders") or []
            if len(holders) <= 1:
                continue
            log.append(
                f"重复持有 {str(entry.get('session', ''))[:8]} "
                f"({entry.get('title') or '无标题'}): {','.join(str(p) for p in holders)}"
            )
            ordered = sorted(
                holders,
                key=lambda pid: str(acp.get(int(pid), {}).get("etime") or "00:00"),
                reverse=True,
            )
            pids.extend(int(p) for p in ordered[1:])
    else:
        match = None
        for entry in data.get("locks", []):
            session = str(entry.get("session", ""))
            if session == target or session.startswith(target):
                match = entry
                break
        if match is None:
            raise CommandError(f"没有找到会话 {target} 的锁")
        holders = match.get("holders") or []
        log.append(
            f"会话 {match.get('session')}（{match.get('title') or '无标题'}）"
            f"持有者: {','.join(str(p) for p in holders)}"
        )
        pids = [int(p) for p in holders]

    if not pids:
        log.append("没有需要释放的持有者。")
        return log
    log.extend(_kill_remote(pids, "释放会话锁"))
    return log


def clean(servers: str = "stale", acp_orphans: bool = False, state: bool = False) -> list[str]:
    data = remote.status()
    running = zeddb.zed_running()
    log: list[str] = []

    stale = [s for s in data.get("servers", []) if str(s.get("identifier", "")).startswith(SETUP_PREFIX)]
    if running and stale:
        log.append("本地 Zed 正在运行：setup-* 是 Zed 的连接池连接，结束会自动重连（跳过）。")
        log.append("如需强行结束，先退出 Zed。")
        stale = []

    if servers == "all":
        targets = list(data.get("servers", []))
    elif servers == "stale":
        targets = stale
    else:
        targets = []

    lock_holders: set[int] = set()
    for entry in data.get("locks", []):
        lock_holders.update(int(p) for p in entry.get("holders") or [])
    orphans = [a for a in data.get("acp", []) if int(a.get("pid", 0)) not in lock_holders]

    if not targets and not (acp_orphans and orphans) and not state:
        log.append("没有需要清理的项。")
        return log

    if targets:
        log.append("将结束这些 zed remote server:")
        log.append(table(
            ["identifier", "pid", "运行时长"],
            [[s.get("identifier"), s.get("pid"), s.get("etime")] for s in targets],
        ))
    if acp_orphans and orphans:
        log.append("将结束这些未持有任何会话锁的 acp 进程:")
        log.append(table(
            ["pid", "运行时长", "cwd"],
            [[a.get("pid"), a.get("etime"), a.get("cwd")] for a in orphans],
        ))
    if state:
        log.append("将清理远端未被使用的 server_state 目录（保留 workspace-* 正在用的）")

    if targets:
        log.extend(_kill_remote([int(s["pid"]) for s in targets], "zed remote server"))
    if acp_orphans and orphans:
        log.extend(_kill_remote([int(a["pid"]) for a in orphans], "无锁 acp"))
    if state:
        out = remote.ssh(
            'for d in "$HOME/.local/share/zed/server_state"/*; do '
            '[ -d "$d" ] || continue; n=$(basename "$d"); case "$n" in workspace-*) continue;; esac; '
            'rm -rf "$d" && echo "removed $n"; done',
            timeout=30,
        )
        if out:
            log.extend(out.splitlines())
    remote.invalidate_cache()
    return log


def windows() -> list[dict[str, Any]]:
    return zeddb.workspaces()


def windows_text(rows: list[dict[str, Any]] | None = None) -> str:
    rows = windows() if rows is None else rows
    body = []
    for row in rows:
        first = str(row.get("paths") or "").split("\n")[0] or "(空)"
        body.append([row.get("workspace_id"), first, row.get("timestamp")])
    return table(["id", "恢复窗口路径", "最后使用"], body)


def prune(ids: list[int]) -> list[str]:
    log = [f"将删除 workspace {', '.join(str(i) for i in ids)}"]
    backup_path = zeddb.prune_workspaces([int(i) for i in ids])
    log.append(f"已备份: {backup_path}")
    log.append(f"已删除 workspace: {', '.join(str(i) for i in ids)}")
    return log


def start() -> list[str]:
    if zeddb.zed_running():
        raise CommandError("本地 Zed 正在运行。请先完全退出 Zed（任务管理器确认无 Zed.exe）再启动。")
    data = remote.status()
    log: list[str] = []

    if data.get("servers"):
        log.append(f"远端还有 {len(data['servers'])} 个 zed remote server：")
        log.append(table(
            ["identifier", "pid", "运行时长"],
            [[s.get("identifier"), s.get("pid"), s.get("etime")] for s in data["servers"]],
        ))
        log.extend(_kill_remote([int(s["pid"]) for s in data["servers"]], "zed remote server"))

    locked = [e for e in data.get("locks", []) if e.get("holders")]
    if locked:
        log.append(f"远端仍有 {len(locked)} 个会话被 acp 进程持有：")
        log.append(table(
            ["session", "标题", "持有者"],
            [[str(e.get("session", ""))[:8], str(e.get("title") or "")[:30],
              ",".join(str(p) for p in e["holders"])] for e in locked],
        ))
        log.extend(_kill_remote(
            [int(p) for e in locked for p in e["holders"]], "释放会话锁"
        ))

    log.append("更新 Zed 线程链接…")
    link_log, _ = link.run(dry_run=False)
    log.extend(link_log)

    if not config.ZED_EXE.exists():
        raise CommandError(f"找不到 Zed: {config.ZED_EXE}")
    os.startfile(str(config.ZED_EXE))  # noqa: S606 - 有意启动外部程序
    remote.invalidate_cache()
    log.append("已启动 Zed。")
    return log


def link_run(dry_run: bool = True) -> list[str]:
    log, _ = link.run(dry_run=dry_run)
    return log


def logs(lines: int = 200) -> str:
    return zeddb.tail_log(lines)
