# DSH-Z Qt 版（开发中）

`qtworktree` 分支：把原来的 Node CLI + 浏览器页面，替换成 **一个 Python 进程 + 一个 Qt 原生窗口**。
不再需要终端窗口，也不再打开浏览器；`src/web` 前端原样复用，只换了外壳。

## 结构

```
main.pyw              图形入口（pythonw 运行，无控制台）
qtapp/config.py       路径、主机名等常量（可用仓库根 config.local.py 覆盖）
qtapp/proc.py         子进程封装（强制 CREATE_NO_WINDOW）
qtapp/remote.py       ssh + 远端状态采集（复用 remote/zed-status.sh）
qtapp/zeddb.py        Zed db（WAL）读写、备份、工作区清理
qtapp/link.py         线程 session_id 绑定（link-zed-threads.js 的 Python 版）
qtapp/core.py         status/start/release/clean/windows/link 业务逻辑
qtapp/server.py       本地 API（与旧 ui.js 相同的 HTTP 契约）
qtapp/ui.py           Qt 窗口 + 托盘 + 单实例 + WebEngine
qtapp/cli.py          调试 CLI（对等性比对用）
install-qt.ps1        venv + 依赖检查 + 桌面快捷方式
```

## 跑起来

```powershell
cd D:\code\tools\zed-dsh-launcher-qtworktree
powershell -ExecutionPolicy Bypass -File .\install-qt.ps1
```

之后双击桌面 `ss\DSH-Z.lnk`（`pythonw.exe`，无黑框）。

调试（有控制台）：

```powershell
.\.venv\Scripts\python.exe main.pyw            # 看启动异常
.\.venv\Scripts\python.exe -m qtapp.cli status # 业务层直连
.\.venv\Scripts\python.exe main.pyw --selftest # 离屏自检：加载页面 + 读表格行数
```

## 与 JS 版的对等性

已验证（同一时刻对比 `main` 分支的 `src/dsh-zed.js`）：

| 项 | 结果 |
|---|---|
| `status --json` | 顶层键、servers/acp/locks 完全一致 |
| `windows` 表格 | 逐字符一致 |
| `link --dry-run` | 输出逐行一致 |
| 前端页面 | 离屏自检：`load=true`，7 行表格（2 server + 2 acp + 3 锁） |

## 已完成 / 未做

- [x] 本地 API 契约不变，前端零改动
- [x] 全部子进程无窗口（`CREATE_NO_WINDOW`）
- [x] SQLite 备份改用在线备份 API（比直接复制文件安全）
- [x] 单实例、托盘、关闭最小化、窗口位置记忆
- [ ] `window.confirm` 换成页内确认条（当前走 QtWebEngine 默认对话框）
- [ ] `/api/windows` 从文本表格改为 JSON（前端那段正则最脆）
- [ ] 旧 `bin/`、`desktop/`、`src/*.js` 的移除（等对等运行一段时间后）
- [ ] PyInstaller `--onedir` 便携打包（当前是 venv + 快捷方式）
