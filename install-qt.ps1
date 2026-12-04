# 安装 DSH-Z（Qt 版）到本机
# 用法: powershell -ExecutionPolicy Bypass -File .\install-qt.ps1
$ErrorActionPreference = 'Stop'

$repo = $PSScriptRoot
$venv = Join-Path $repo '.venv'
$pythonw = Join-Path $venv 'Scripts\pythonw.exe'
$python = Join-Path $venv 'Scripts\python.exe'
$main = Join-Path $repo 'main.pyw'

Write-Host 'DSH-Z (Qt) 安装'

# 1) 解释器：优先系统 Python 3.11+（本机已装 PyQt6），否则提示
$basePythons = @(
    'C:\Software\Python\python.exe',
    (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    (Get-Command py -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
) | Where-Object { $_ -and (Test-Path $_) }

if (-not (Test-Path $python)) {
    $base = $basePythons | Select-Object -First 1
    if (-not $base) { throw '找不到 Python。请先安装 Python 3.11+。' }
    Write-Host "  创建虚拟环境: $venv"
    & $base -m venv --system-site-packages $venv
}

# 2) 依赖：优先复用系统已装的 PyQt6，缺了才装
& $python -c "import PyQt6.QtWebEngineWidgets" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host '  安装 PyQt6 + WebEngine（约 0.5 GB，首次较慢）'
    & $python -m pip install --upgrade pip | Out-Null
    & $python -m pip install PyQt6 PyQt6-WebEngine
} else {
    Write-Host '  复用系统已安装的 PyQt6'
}

# 3) 自检：离屏加载页面并读回表格行数
Write-Host '  运行离屏自检...'
$probeOut = Join-Path $env:TEMP 'dshz-selftest.out'
$probeErr = Join-Path $env:TEMP 'dshz-selftest.err'
$probe = Start-Process -FilePath $python -ArgumentList @($main, '--selftest') `
    -NoNewWindow -Wait -PassThru `
    -RedirectStandardOutput $probeOut -RedirectStandardError $probeErr
$selfTest = if (Test-Path $probeOut) { Get-Content $probeOut -Raw } else { '' }
if ($probe.ExitCode -eq 0 -and $selfTest -match '"ok": true') {
    Write-Host "  自检通过: $($selfTest.Trim())"
} else {
    Write-Host "  自检未通过（exit=$($probe.ExitCode)），见 $probeErr"
}

# 4) 桌面快捷方式（无控制台）
$desktop = [Environment]::GetFolderPath('Desktop')
$targetDir = Join-Path $desktop 'ss'
if (-not (Test-Path $targetDir)) { New-Item -ItemType Directory -Force -Path $targetDir | Out-Null }
$lnk = Join-Path $targetDir 'DSH-Z.lnk'

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnk)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = '"' + $main + '"'
$shortcut.WorkingDirectory = $repo
$shortcut.Description = 'DSH-Z — DSH + Zed 运维台'
$shortcut.IconLocation = "$pythonw,0"
$shortcut.Save()
Write-Host "  已创建快捷方式: $lnk"

# 5) 可选：开机自启（首次手动运行过再启用更稳妥）
$startup = [Environment]::GetFolderPath('Startup')
$startupLnk = Join-Path $startup 'DSH-Z.lnk'
if (Test-Path $startupLnk) { Remove-Item $startupLnk -Force }

Write-Host ''
Write-Host '完成。'
Write-Host '  启动: 双击桌面 ss\DSH-Z.lnk（无控制台窗口）'
Write-Host '  调试: .\.venv\Scripts\python.exe -m qtapp.cli status'
Write-Host '  日志: %LOCALAPPDATA%\DSH-Z\logs\app.log'
