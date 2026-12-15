<#
.SYNOPSIS
Sync and launch the native Windows Electron shell for the ANPM Research Console.
#>
param(
    [switch]$InstallOnly,
    [int]$Port = 18770
)

$ErrorActionPreference = "Stop"

$repoUnc = "\\wsl.localhost\Ubuntu-20.04\home\david\projects\anpm"
$appDir = Join-Path $env:LOCALAPPDATA "ANPM\electron-app"
$assetsDir = Join-Path $appDir "assets"

New-Item -ItemType Directory -Force -Path $assetsDir | Out-Null
Copy-Item -Force (Join-Path $repoUnc "desktop\package.json") (Join-Path $appDir "package.json")
Copy-Item -Force (Join-Path $repoUnc "desktop\main.js") (Join-Path $appDir "main.js")
Copy-Item -Force (Join-Path $repoUnc "desktop\preload.js") (Join-Path $appDir "preload.js")
Copy-Item -Force (Join-Path $repoUnc "web\assets\anpm-icon.ico") (Join-Path $assetsDir "anpm-icon.ico")
Copy-Item -Force (Join-Path $repoUnc "web\assets\anpm-icon-256.png") (Join-Path $assetsDir "anpm-icon-256.png")

$electronExe = Join-Path $appDir "node_modules\electron\dist\electron.exe"
if (-not (Test-Path $electronExe)) {
    Write-Host "Installing Electron runtime into $appDir..."
    Push-Location $appDir
    try {
        npm.cmd install --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm install failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }
}

if ($InstallOnly) {
    Write-Host "Electron runtime ready at $electronExe"
    exit 0
}

$env:ANPM_WEB_PORT = "$Port"
Start-Process -FilePath $electronExe -ArgumentList "`"$appDir`"" -WorkingDirectory $appDir
