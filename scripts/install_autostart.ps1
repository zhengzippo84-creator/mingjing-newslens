# 在当前用户的「启动」文件夹创建明镜快捷方式。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root "明镜.exe"
$start = Join-Path $root "start.bat"
$target = if (Test-Path -LiteralPath $exe) { $exe } else { $start }
if (-not (Test-Path -LiteralPath $target)) {
    throw "找不到 明镜.exe 或 start.bat：$root"
}
$startup = [Environment]::GetFolderPath("Startup")
$linkPath = Join-Path $startup "明镜 NewsLens.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath = $target
$shortcut.WorkingDirectory = $root
$shortcut.WindowStyle = 7
$shortcut.Description = "明镜 NewsLens 本地资讯雷达"
$shortcut.Save()
Write-Host "已安装开机自启：$linkPath" -ForegroundColor Green
Write-Host "下次登录 Windows 时会自动在后台启动。"
