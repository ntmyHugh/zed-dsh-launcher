#!/usr/bin/env python3
"""Qt 外壳：一个原生窗口 + 内嵌 WebEngine，复用 src/web 前端。

设计要点：
- 业务全部跑在 API 服务的线程里，Qt 主线程只负责窗口 —— 永不“未响应”；
- 单实例（QLocalServer），再次启动只把已有窗口提到前面；
- 关闭按钮最小化到托盘，真正退出走托盘菜单；
- 无控制台：入口是 main.pyw（pythonw.exe）。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QSettings, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QLinearGradient, QPainter, QPixmap
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon
from PyQt6.QtWebEngineWidgets import QWebEngineView

from . import config, server

INSTANCE_NAME = "DSH-Z.Qt.Instance"
SELFTEST = "--selftest" in sys.argv


def make_icon() -> QIcon:
    pixmap = QPixmap(QSize(64, 64))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, 64, 64)
    gradient.setColorAt(0.0, QColor("#2d6cdf"))
    gradient.setColorAt(1.0, QColor("#12a5a5"))
    painter.setBrush(gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(2, 2, 60, 60, 16, 16)
    painter.setPen(QColor("#ffffff"))
    font = QFont("Segoe UI", 30, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "Z")
    painter.end()
    return QIcon(pixmap)


class MainWindow(QMainWindow):
    def __init__(self, api: server.ApiServer) -> None:
        super().__init__()
        self.api = api
        self.settings = QSettings(config.APP_NAME, config.APP_ID)
        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip(config.APP_NAME)

        self.setWindowTitle(f"{config.APP_NAME} — DSH + Zed 运维")
        self.setWindowIcon(make_icon())
        self.resize(1180, 820)

        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setCentralWidget(self.view)

        self._build_tray()
        self._restore_geometry()
        self.view.load(QUrl(api.url + "/"))

    # ---- UI ------------------------------------------------------
    def _build_tray(self) -> None:
        menu = QMenu(self)
        show_action = QAction("显示窗口", self)
        show_action.triggered.connect(self.show_window)
        reload_action = QAction("刷新页面", self)
        reload_action.triggered.connect(self.view.reload)
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit)
        menu.addAction(show_action)
        menu.addAction(reload_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def _restore_geometry(self) -> None:
        geometry = self.settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

    def show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---- events --------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802
        if self.tray.isVisible() and not self.settings.value("window/quitOnClose", False, bool):
            self.settings.setValue("window/geometry", self.saveGeometry())
            event.ignore()
            self.hide()
            self.tray.showMessage(config.APP_NAME, "已最小化到托盘，右键图标可退出。", QSystemTrayIcon.MessageIcon.Information, 2500)
            return
        self.quit()
        event.accept()

    def quit(self) -> None:
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.tray.hide()
        self.api.stop()
        QApplication.quit()


def _single_instance_or_focus() -> bool:
    """返回 True 表示本进程应继续启动；False 表示已有实例（已通知它前置）。"""
    socket = QLocalSocket()
    socket.connectToServer(INSTANCE_NAME)
    if socket.waitForConnected(300):
        socket.write(b"raise")
        socket.flush()
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        return False
    QLocalServer.removeServer(INSTANCE_NAME)
    return True


def _start_guard(app: QApplication, window_holder: dict) -> None:
    holder: dict[str, QLocalServer | None] = {"server": None}

    def on_new_connection() -> None:
        conn = holder["server"].nextPendingConnection() if holder["server"] else None
        if conn is None:
            return
        conn.readyRead.connect(lambda: (conn.readAll(), window_holder["window"].show_window()))
        conn.disconnected.connect(conn.deleteLater)

    holder["server"] = QLocalServer(app)
    holder["server"].newConnection.connect(on_new_connection)
    holder["server"].listen(INSTANCE_NAME)


def _run_selftest(app: QApplication, window: MainWindow) -> None:
    """离屏自检：页面加载后读表格行数，验证“前端 + API”真的通了。"""
    result: dict[str, object] = {}

    def finish(code: int = 0) -> None:
        payload = json.dumps({"selftest": result, "ok": code == 0}, ensure_ascii=False)
        if sys.stdout is not None:
            print(payload)
        # 打包成 --windowed 的 exe 时没有 stdout，用环境变量指定结果文件
        target = os.environ.get("DSHZ_SELFTEST_OUT")
        if target:
            try:
                Path(target).write_text(payload, encoding="utf-8")
            except OSError:
                pass
        window.api.stop()
        app.exit(code)

    def after_load(ok: bool) -> None:
        if not ok:
            result["load"] = False
            finish(2)
            return
        result["load"] = True
        QTimer.singleShot(2500, exercise)

    def exercise() -> None:
        """点一次危险按钮 → 页内确认条出现 → 取消 → 不应发出任何请求。"""
        js = """
        const sleep = (ms) => new Promise(r => setTimeout(r, ms));
        (async () => {
          const out = {
            title: document.title,
            badges: document.querySelectorAll('.badge').length,
            tableRows: document.querySelectorAll('tbody tr').length,
          };
          const bar = document.getElementById('confirm');
          document.getElementById('btn-clean-servers').click();
          await sleep(400);
          out.confirmVisible = !bar.hidden;
          out.confirmText = (document.getElementById('confirm-text').textContent || '').slice(0, 24);
          document.getElementById('confirm-cancel').click();
          await sleep(300);
          out.confirmClosed = bar.hidden;
          out.logEmpty = !(document.getElementById('log').textContent || '').trim();

          const w = await (await fetch('/api/windows')).json();
          out.windowApiRows = (w.rows || []).length;
          out.windowApiFirst = (w.rows || [])[0] || null;
          out.windowApiHasOutput = typeof w.output === 'string' && w.output.length > 0;

          document.getElementById('btn-windows').click();
          await sleep(1500);
          out.windowTableRows = document.querySelectorAll('#windows tbody tr').length;
          window.__selftest = JSON.stringify(out);
        })().catch(e => { window.__selftest = 'ERR ' + e; });
        """
        window.view.page().runJavaScript(js)
        QTimer.singleShot(6000, read_back)

    def read_back() -> None:
        window.view.page().runJavaScript(
            "window.__selftest || ''", 0, lambda value: (result.update({"page": value}), finish(0))
        )

    window.view.loadFinished.connect(after_load)
    QTimer.singleShot(20000, lambda: (result.update({"timeout": True}), finish(3)))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setApplicationName(config.APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    if SELFTEST:
        app.setQuitOnLastWindowClosed(True)
    elif not _single_instance_or_focus():
        return 0

    api = server.ApiServer().start()
    window = MainWindow(api)
    holder = {"window": window}
    if not SELFTEST:
        _start_guard(app, holder)

    if SELFTEST:
        window.show()
        _run_selftest(app, window)
    else:
        window.show()
    return int(app.exec())
