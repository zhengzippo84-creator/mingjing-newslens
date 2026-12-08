# 删除当前用户的明镜开机自启快捷方式。
$ErrorActionPreference = "Stop"
$startup = [Environment]::GetFolderPath("Startup")
$linkPath = Join-Path $startup "明镜 NewsLens.lnk"
if (Test-Path -LiteralPath $linkPath) {
    Remove-Item -LiteralPath $linkPath -Force
    Write-Host "已取消开机自启：$linkPath" -ForegroundColor Green
} else {
    Write-Host "没有找到开机自启快捷方式，无需取消。"
}
