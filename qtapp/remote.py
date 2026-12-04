#!/usr/bin/env python3
"""远端（Linux）状态采集。

复用仓库里的 remote/zed-status.sh（bash 包一层 Python，输出 JSON），
首次运行时 base64 部署到 ~/.dsh/bin，行为与旧的 dsh-zed.js 一致。
"""
from __future__ import annotations

import base64
import json
import threading
import time
from typing import Any

from . import config
from .proc import CommandError, run_text

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]

_cache_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "value": None}
_CACHE_TTL = 2.0


def ssh(command: str, timeout: float = 30.0) -> str:
    result = run_text(["ssh", *SSH_OPTS, config.HOST, command], timeout=timeout)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[:300]
        raise CommandError(f"ssh 命令失败 (exit {result.returncode}): {detail}")
    return result.stdout.strip()


def _remote_script_exists() -> bool:
    result = run_text(
        ["ssh", *SSH_OPTS, config.HOST,
         'test -f "$HOME/.dsh/bin/zed-status.sh" && echo yes || echo no'],
        timeout=20,
    )
    return "yes" in (result.stdout or "")


def deploy_status_script() -> None:
    content = config.REMOTE_STATUS.read_text(encoding="utf-8").replace("\r\n", "\n")
    payload = base64.b64encode(content.encode("utf-8")).decode("ascii")
    ssh(
        'mkdir -p "$HOME/.dsh/bin" && '
        f'printf %s {payload} | tr -d "\\r\\n" | base64 -d > "$HOME/.dsh/bin/zed-status.sh" && '
        'chmod +x "$HOME/.dsh/bin/zed-status.sh"',
        timeout=60,
    )


def status(deploy: bool = True) -> dict[str, Any]:
    """远端 servers / acp / locks；2 秒内重复调用走缓存，避免前端轮询打爆 ssh。"""
    now = time.monotonic()
    with _cache_lock:
        if _cache["value"] is not None and now - _cache["at"] < _CACHE_TTL:
            return _cache["value"]
    if deploy and not _remote_script_exists():
        deploy_status_script()
    raw = ssh('bash "$HOME/.dsh/bin/zed-status.sh"', timeout=45)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CommandError(f"无法解析远端状态输出: {raw[:300]}") from exc
    with _cache_lock:
        _cache["at"] = time.monotonic()
        _cache["value"] = value
    return value


def invalidate_cache() -> None:
    with _cache_lock:
        _cache["at"] = 0.0
        _cache["value"] = None
