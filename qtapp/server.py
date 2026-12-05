#!/usr/bin/env python3
"""本地 API 服务：保持与旧 ui.js 完全相同的 HTTP 契约。

这样 src/web 前端一行都不用改，直接嵌进 QtWebEngine 即可。
只监听 127.0.0.1，端口随机。
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import config, core
from .proc import CommandError

MAX_BODY = 1_000_000


class _Handler(BaseHTTPRequestHandler):
    server_version = "DSH-Z/0.1"

    # 静默：日志由调用方自己管
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        return

    # ---- helpers -------------------------------------------------
    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise ValueError("body too large")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _static(self, path: str) -> None:
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (config.WEB_DIR / rel).resolve()
        if config.WEB_DIR.resolve() not in target.parents and target != config.WEB_DIR.resolve():
            self._not_found()
            return
        if not target.is_file():
            self._not_found()
            return
        ctype = {
            ".html": "text/html",
            ".js": "text/javascript",
            ".css": "text/css",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".ico": "image/x-icon",
        }.get(target.suffix.lower(), "application/octet-stream")
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _not_found(self) -> None:
        body = b"not found"
        self.send_response(404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---- routes --------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/status":
            try:
                self._send_json(200, {"ok": True, "data": core.status()})
            except (CommandError, OSError, ValueError) as exc:
                self._send_json(500, {"ok": False, "output": str(exc)})
            return
        if path == "/api/windows":
            try:
                rows = core.windows()
                items = [
                    {
                        "id": row.get("workspace_id"),
                        "path": (str(row.get("paths") or "").split("\n")[0] or "(空)"),
                        "timestamp": row.get("timestamp"),
                    }
                    for row in rows
                ]
                self._send_json(200, {"ok": True, "rows": items, "output": core.windows_text(rows)})
            except (CommandError, OSError) as exc:
                self._send_json(500, {"ok": False, "rows": [], "output": str(exc)})
            return
        if path == "/api/logs":
            query = parse_qs(parsed.query)
            try:
                lines = int((query.get("lines") or ["200"])[0])
            except ValueError:
                lines = 200
            self._send_json(200, {"ok": True, "output": core.logs(lines)})
            return
        if path.startswith("/api/"):
            self._send_json(404, {"ok": False, "output": "not found"})
            return
        self._static(path)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            body = self._read_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(400, {"ok": False, "output": f"请求体无效: {exc}"})
            return

        try:
            if parsed.path == "/api/action":
                self._send_json(200, self._action(body))
                return
            if parsed.path == "/api/windows/prune":
                ids = [int(i) for i in (body.get("ids") or [])]
                if not ids:
                    self._send_json(400, {"ok": False, "output": "缺少 ids"})
                    return
                self._send_json(200, {"ok": True, "output": "\n".join(core.prune(ids))})
                return
        except (CommandError, OSError, ValueError) as exc:
            self._send_json(200, {"ok": False, "output": str(exc)})
            return
        self._send_json(404, {"ok": False, "output": "not found"})

    def _action(self, body: dict[str, Any]) -> dict[str, Any]:
        action = body.get("action")
        if action == "release":
            log = core.release(str(body.get("session") or ""))
        elif action == "clean":
            log = core.clean(
                servers=str(body.get("servers") or "stale"),
                acp_orphans=bool(body.get("acpOrphans")),
                state=bool(body.get("state")),
            )
        elif action == "start":
            log = core.start()
        elif action == "link":
            log = core.link_run(dry_run=body.get("dryRun", True) is not False)
        else:
            return {"ok": False, "output": f"未知 action: {action}"}
        return {"ok": True, "output": "\n".join(log)}

    def handle_one_request(self) -> None:  # 断开的连接不打印 traceback
        try:
            super().handle_one_request()
        except (ConnectionResetError, BrokenPipeError):
            self.close_connection = True


class ApiServer:
    def __init__(self) -> None:
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="dshz-api", daemon=True)

    @property
    def port(self) -> int:
        return int(self._httpd.server_address[1])

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> "ApiServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


def main() -> None:  # 调试用：独立起一个 API 服务
    server = ApiServer().start()
    print(f"DSH-Z API: {server.url}")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
