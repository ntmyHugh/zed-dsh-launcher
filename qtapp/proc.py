#!/usr/bin/env python3
"""子进程封装。

两个硬约束：
1. 任何子进程都必须带 CREATE_NO_WINDOW —— 否则 GUI 应用会闪黑框；
2. tasklist / powershell 这类 Windows 命令输出是 OEM/ANSI 编码，按字节判定更稳。
"""
from __future__ import annotations

import subprocess
import sys
from typing import Sequence

CREATE_NO_WINDOW = 0x08000000
_IS_WINDOWS = sys.platform == "win32"
_FLAGS = CREATE_NO_WINDOW if _IS_WINDOWS else 0


class CommandError(RuntimeError):
    """子进程退出码非 0。"""


def run_bytes(
    cmd: Sequence[str],
    *,
    timeout: float = 60,
    input_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        list(cmd),
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        creationflags=_FLAGS,
    )


def run_text(
    cmd: Sequence[str],
    *,
    timeout: float = 60,
    encoding: str = "utf-8",
    input_text: str | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        list(cmd),
        input=input_text.encode(encoding) if input_text is not None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        creationflags=_FLAGS,
    )
    out = result.stdout.decode(encoding, errors="replace")
    err = result.stderr.decode(encoding, errors="replace")
    completed = subprocess.CompletedProcess(list(cmd), result.returncode, out, err)
    if check and completed.returncode != 0:
        raise CommandError((err or out).strip()[:300])
    return completed
