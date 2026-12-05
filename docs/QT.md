# DSH-Z Qt 版 —— 开发笔记

把原来的 Node CLI + 浏览器页面，换成 **一个 Python 进程 + 一个 Qt 原生窗口**。
不再需要终端窗口，也不再打开浏览器；`src/web` 前端复用，只换了外壳。

## 结构

```
main.pyw              图形入口（pythonw 运行，无控制台）
qtapp/config.py       路径、主机名等常量（可用仓库根 config.local.py 覆盖）
qtapp/proc.py         子进程封装（强制 CREATE_NO_WINDOW）
qtapp/remote.py       ssh + 远端状态采集（复用 remote/zed-status.sh）
qtapp/zeddb.py        Zed db（WAL）读写、备份、工作区清理
qtapp/link.py         线程 session_id 绑定
qtapp/core.py         status/start/release/clean/windows/link 业务逻辑
qtapp/server.py       本地 API（同源 fetch，只监听 127.0.0.1）
qtapp/ui.py           Qt 窗口 + 托盘 + 单实例 + WebEngine
qtapp/cli.py          调试 CLI
install.ps1           venv + 依赖检查（不写桌面快捷方式）
```

## 跑起来

```powershell
cd <仓库目录>
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

安装后直接启动：`.\dist\DSH-Z\DSH-Z.exe`（打包版，需先 `build.ps1`）或
`.\.venv\Scripts\pythonw.exe .\main.pyw`（源码版）。

调试：

```powershell
.\.venv\Scripts\python.exe main.pyw            # 看启动异常
.\.venv\Scripts\python.exe -m qtapp.cli status # 业务层直连
.\.venv\Scripts\python.exe main.pyw --selftest # 离屏自检
```

## 离屏自检覆盖什么

`--selftest` 在 offscreen 平台加载真实页面，然后：

1. 点一次「清理旧 server」，确认**页内确认条出现**；
2. 点「取消」，确认确认条关闭、日志区仍然为空（即没有真的发出请求）；
3. 请求 `/api/windows`，确认返回 JSON `rows`；
4. 点「加载」按钮，确认恢复窗口表格被渲染出来。

输出形如：

```
{"selftest": {"load": true, "page": "{\"confirmVisible\":true,\"confirmClosed\":true,
 \"logEmpty\":true,\"windowApiRows\":37,\"windowTableRows\":37,...}", "ok": true}}
```

## 与旧 JS 版的对等性（清理前已比对）

同一时刻对比 `main` 分支的 `src/dsh-zed.js`：

| 项 | 结果 |
|---|---|
| `status --json` | 顶层键、servers/acp/locks 完全一致 |
| `windows` 表格 | 逐字符一致 |
| `link --dry-run` | 输出逐行一致 |
| 前端页面 | 离屏自检通过，表格行数与真实数据一致 |

## 设计取舍

- **本地 HTTP 而非自定义 scheme**：`src/web` 一行不用改就能复用；后续若要零端口，
  可换 `QWebEngineUrlSchemeHandler` + `FetchApiAllowed`（Qt 6.6+）。
- **页内确认条而非 `window.confirm`**：QtWebEngine 默认会弹原生对话框，风格割裂；
  现在确认条是页面的一部分，`Esc` 取消、`Enter` 确认。
- **`/api/windows` 返回 JSON**：旧版返回文本表格、前端用正则解析，字段一改就崩。
- **确认交互放在前端**：后端所有动作都是「已确认」语义，CLI 复用同一层。

## 打包

`build.ps1` 用 PyInstaller `--onedir --windowed` 出 `dist\DSH-Z\DSH-Z.exe`：

- 静态资源通过 `--add-data` 放进 `_internal\src\web`、`_internal\remote\zed-status.sh`，
  运行时由 `config.RESOURCE_ROOT`（`sys._MEIPASS`）定位；
- 图标 `assets/dsh-z.ico` 由 `tools/make_icon.py` 生成（Pillow 绘制，可重跑）；
- 打包后自检靠 `DSHZ_SELFTEST_OUT` 环境变量落地 JSON，因为 `--windowed` 没有 stdout；
- 产物 509 MB → 精简到 373 MB：删掉 `qtwebengine_devtools_resources*.pak`（仅开发者工具用）
  和 `PyQt6/Qt6/translations`（无 tr() 调用）；
- 实测冷启动到窗口出现约 3.2 秒，内存约 210 MB。

## 还没做

- 锁冲突后台告警 / 自动处理
- 会话分支：`session/fork` + 新线程绑定
- 集成 clangd 索引、串口状态
