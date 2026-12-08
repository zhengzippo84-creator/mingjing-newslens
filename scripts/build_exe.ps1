# 重新打包免 Python 的 Windows 单文件程序。
# 用法：右键“使用 PowerShell 运行”，或在项目根目录执行：
#   powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $env:USERPROFILE ".dsh\dsh-runtimes\dsh-next-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $python = "python"
}
Push-Location $root
try {
    & $python -m pip install --disable-pip-version-check pyinstaller lxml pystray pillow
    $web = Join-Path $root "web"
    & $python -m PyInstaller --noconfirm --clean --onefile --windowed --name "明镜" `
        --icon (Join-Path $root "assets\icon.ico") `
        --add-data "$web;web" --collect-all lxml --collect-all pystray `
        --hidden-import pystray._win32 --hidden-import PIL.Image --paths "$root" `
        --distpath "$root\dist" --workpath "$root\build" --specpath "$root\build" `
        "$root\server.py"
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }
    Copy-Item -Force (Join-Path $root "dist\明镜.exe") (Join-Path $root "明镜.exe")
    Write-Host "打包完成：$root\明镜.exe" -ForegroundColor Green
} finally {
    Pop-Location
}
