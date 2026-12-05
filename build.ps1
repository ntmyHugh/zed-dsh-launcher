# 打包 DSH-Z 为便携目录（PyInstaller --onedir，无控制台）
# 用法: powershell -ExecutionPolicy Bypass -File .\build.ps1
$ErrorActionPreference = 'Stop'

$repo = $PSScriptRoot
$python = Join-Path $repo '.venv\Scripts\python.exe'
$icon = Join-Path $repo 'assets\dsh-z.ico'
$dist = Join-Path $repo 'dist\DSH-Z'
$exe = Join-Path $dist 'DSH-Z.exe'

if (-not (Test-Path $python)) { throw '找不到 .venv，先运行 install.ps1' }

Write-Host '== 1/5 准备图标'
if (-not (Test-Path $icon)) {
    & $python (Join-Path $repo 'tools\make_icon.py')
} else {
    Write-Host "  复用 $icon"
}

Write-Host '== 2/5 清理旧产物'
foreach ($dir in @('build', 'dist')) {
    $path = Join-Path $repo $dir
    if (Test-Path $path) { Remove-Item $path -Recurse -Force }
}

Write-Host '== 3/5 PyInstaller 打包（约 1-3 分钟）'
$arguments = @(
    '-m', 'PyInstaller',
    '--noconfirm', '--clean',
    '--onedir', '--windowed',
    '--name', 'DSH-Z',
    '--icon', $icon,
    '--add-data', "$repo\src\web;src/web",
    '--add-data', "$repo\remote\zed-status.sh;remote/zed-status.sh",
    '--hidden-import', 'PyQt6.QtWebEngineWidgets',
    '--exclude-module', 'tkinter',
    "$repo\main.pyw"
)
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 失败（exit $LASTEXITCODE）" }

Write-Host '== 4/5 精简产物'
# devtools 资源只在打开开发者工具时用到（本应用不打开），Qt 翻译也没有用武之地
$pruneFiles = @(
    'dist\DSH-Z\_internal\PyQt6\Qt6\resources\qtwebengine_devtools_resources.pak',
    'dist\DSH-Z\_internal\PyQt6\Qt6\resources\qtwebengine_devtools_resources.debug.pak'
)
foreach ($rel in $pruneFiles) {
    $path = Join-Path $repo $rel
    if (Test-Path $path) { Remove-Item $path -Force }
}
$pruneDirs = @('dist\DSH-Z\_internal\PyQt6\Qt6\translations')
foreach ($rel in $pruneDirs) {
    $path = Join-Path $repo $rel
    if (Test-Path $path) { Remove-Item $path -Recurse -Force }
}

Write-Host '== 5/5 验证打包结果'
$probe = Join-Path $env:TEMP 'dshz-frozen-selftest.json'
if (Test-Path $probe) { Remove-Item $probe -Force }
$env:DSHZ_SELFTEST_OUT = $probe
$proc = Start-Process -FilePath $exe -ArgumentList '--selftest' -PassThru -Wait
Remove-Item Env:\DSHZ_SELFTEST_OUT -ErrorAction SilentlyContinue

if (-not (Test-Path $probe)) { throw "自检没有输出结果文件（exit=$($proc.ExitCode)）" }
$result = Get-Content $probe -Raw
Write-Host "  自检: $result"
if ($result -notmatch '"ok": true') { throw '打包后的自检未通过' }

$size = (Get-ChildItem $dist -Recurse -File | Measure-Object Length -Sum).Sum
Write-Host ''
Write-Host ("完成: $exe")
Write-Host ("目录大小: {0:N0} MB" -f ($size / 1MB))
Write-Host '双击该 exe 即可运行；整个 dist\DSH-Z 目录可拷贝到其他机器（需 WebView 无关，Qt 已内置）。'
