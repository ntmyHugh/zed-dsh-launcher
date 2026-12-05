# zed-dsh-launcher

**DSH-Z** —— 管理 **Zed + DeepSeek Harness (DSH)** 远程开发环境的桌面小工具。
一个 Python 进程 + 一个 Qt 原生窗口：没有终端窗口，也不打开浏览器。

解决长期使用中反复出现的几类问题：

- 同一个 DSH 会话被多个 Zed 窗口/进程同时加载，报
  `session "..." is already owned by an active write handle`；
- 远端残留的 `zed-remote-server` 与无主 `dsh --profile acp` 进程
  （`setup-*` 是 Zed 的连接池连接，Zed 运行时会自动重连，不属于残留）；
- Zed 启动时恢复过多个工作区窗口，导致重复加载；
- 线程 `session_id` 丢失/为空，历史会话打不开。

## 功能

| 操作 | 作用 |
|---|---|
| 状态总览 | 本地 Zed、远端 zed server、acp 进程、会话锁（标出重复持有） |
| 启动 Zed | 安全启动：检查 → 清理远端 server → 释放锁 → 链接线程 → 启动 Zed |
| 释放 | 按会话释放锁，或只处理重复持有（保留运行最久的） |
| 清理 | `setup-*` 旧 server、无锁 acp 进程、失效 `server_state` |
| 恢复窗口 | 列出 Zed 会恢复的工作区窗口，可勾选删除（自动备份 `db.sqlite`） |
| Zed 日志 | 查看 `Zed.log` 尾部 |
| 托盘常驻 | 关闭窗口最小化到托盘；单实例，重复启动只前置已有窗口 |

危险操作一律先弹出**页内确认条**，确认后才执行。

## 技术栈

- **界面**：Python 3.11 + PyQt6 + QtWebEngine，加载 `src/web` 的原生 HTML/JS；
- **业务**：纯标准库（`sqlite3` / `http.server` / `subprocess` / `json` / `base64`）；
- **不再依赖 Node**：线程绑定、Zed 数据库读写都是 Python 直连 SQLite。

进程内起一个只监听 `127.0.0.1` 的随机端口 API 服务，窗口内页面通过同源 `fetch` 调它，
所以前端与后端是解耦的，页面也可以单独在浏览器里调试。

## 安装

依赖：

- Windows + Python 3.11+（本机 `C:\Software\Python`；PyQt6 6.11 + WebEngine 已装）
- Zed；到远端主机的 ssh 免密（默认主机名 `linuxServer`，可在 `qtapp/config.py` 或仓库根 `config.local.py` 覆盖）
- 远端 `python3`（`remote/zed-status.sh` 首次运行 `status` 时自动部署到 `~/.dsh/bin`）

```powershell
cd <仓库目录>
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

安装脚本会：创建 `.venv`（`--system-site-packages`，复用系统 PyQt6）→ 检查依赖 →
跑一次离屏自检。不写桌面快捷方式，按下面「使用」里的命令启动。

## 打包（可选，脱离 Python 环境）

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

产物是 `dist\DSH-Z\`：`DSH-Z.exe`（无控制台）+ 同目录运行时，整个目录约 370 MB，可直接拷到
其他 Windows 机器（PyQt6/QtWebEngine 已内置，不需要装 Python）。脚本会裁掉 devtools 资源和
Qt 翻译，最后自动跑一次打包后的离屏自检。

## 使用

```powershell
.\dist\DSH-Z\DSH-Z.exe          # 打包版（无控制台）
.\.venv\Scripts\pythonw.exe .\main.pyw   # 源码版（改代码立即生效）
```

关闭窗口 = 最小化到托盘；退出走托盘右键菜单。两者共用单实例，只能同时跑一个。

## 开发

```powershell
cd <仓库目录>
.\.venv\Scripts\python.exe main.pyw                 # 带控制台调试启动
.\.venv\Scripts\python.exe main.pyw --selftest      # 离屏自检（确认条 + 窗口 API + 渲染）
.\.venv\Scripts\python.exe -m qtapp.cli status      # 业务层直连（调试 CLI）
.\.venv\Scripts\python.exe -m qtapp.cli windows
.\.venv\Scripts\python.exe -m qtapp.cli link --dry-run
```

日志：`%LOCALAPPDATA%\DSH-Z\logs\app.log`。

## 目录结构

```
main.pyw                图形入口（pythonw，无控制台）
qtapp/config.py         路径、主机名等常量
qtapp/proc.py           子进程封装（强制 CREATE_NO_WINDOW）
qtapp/remote.py         ssh + 远端状态采集
qtapp/zeddb.py          Zed 数据库（WAL）读写、备份、清理
qtapp/link.py           线程 session_id 绑定
qtapp/core.py           status/start/release/clean/windows/link
qtapp/server.py         本地 API（同源 fetch）
qtapp/ui.py             Qt 窗口 + 托盘 + 单实例
qtapp/cli.py            调试 CLI
src/web/                前端（index.html / app.js / style.css）
remote/zed-status.sh    远端状态采集脚本（输出 JSON）
install.ps1             安装脚本
docs/QT.md              开发笔记与对等性记录
```

## 已知限制

- 「删除选中」恢复窗口需要先完全退出 Zed（会自动备份 `db.sqlite`）；
- 远端主机名、路径在 `qtapp/config.py` 顶部常量中配置；
- 页面轮询间隔 4 秒，远端状态有 2 秒缓存，避免频繁 ssh。
