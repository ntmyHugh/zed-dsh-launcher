#!/usr/bin/env python3
"""调试用 CLI：和旧 dsh-zed.js 的文本输出对齐，方便做对等性比对。

GUI 不经过这里；它只是给开发/排障用的“看得见的手”。
"""
from __future__ import annotations

import argparse
import json
import sys

from . import core
from .proc import CommandError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dshz", description="DSH-Z 调试 CLI")
    sub = parser.add_subparsers(dest="command")

    status = sub.add_parser("status", help="查看状态")
    status.add_argument("--json", action="store_true", help="输出 JSON")

    release = sub.add_parser("release", help="释放会话锁")
    release.add_argument("target", help="会话 id 前缀，或 --duplicates")

    clean = sub.add_parser("clean", help="清理旧 server / 无锁 acp / server_state")
    clean.add_argument("--servers", choices=["none", "stale", "all"], default="stale")
    clean.add_argument("--acp-orphans", action="store_true")
    clean.add_argument("--state", action="store_true")

    link = sub.add_parser("link", help="绑定线程 session_id")
    link.add_argument("--dry-run", action="store_true")

    sub.add_parser("start", help="安全启动 Zed")

    windows = sub.add_parser("windows", help="列出/删除恢复窗口")
    windows.add_argument("--prune", default="", help="逗号分隔的 workspace id")

    logs = sub.add_parser("logs", help="Zed 日志尾部")
    logs.add_argument("--lines", type=int, default=100)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    command = args.command or "status"
    try:
        if command == "status":
            data = core.status()
            print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else core.status_text(data))
        elif command == "release":
            print("\n".join(core.release(args.target)))
        elif command == "clean":
            print("\n".join(core.clean(args.servers, args.acp_orphans, args.state)))
        elif command == "link":
            print("\n".join(core.link_run(args.dry_run)))
        elif command == "start":
            print("\n".join(core.start()))
        elif command == "windows":
            print(core.windows_text())
            ids = [int(x) for x in args.prune.split(",") if x.strip().isdigit()]
            if ids:
                print("\n".join(core.prune(ids)))
        elif command == "logs":
            print(core.logs(args.lines))
        else:  # pragma: no cover
            print(f"未知命令: {command}", file=sys.stderr)
            return 2
    except CommandError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
