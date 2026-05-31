param(
  [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$distDir = Join-Path $root "dist\backend"

if (Test-Path $distDir) {
  Remove-Item -Recurse -Force $distDir
}

& $PythonExe -m PyInstaller `
  --noconfirm `
  --clean `
  --onedir `
  --name paperminer-backend `
  --distpath $distDir `
  --hidden-import uvicorn.logging `
  --hidden-import uvicorn.loops.auto `
  --hidden-import uvicorn.protocols.http.auto `
  --hidden-import uvicorn.protocols.websockets.auto `
  --hidden-import uvicorn.lifespan.on `
  desktop_runner.py

if ($LASTEXITCODE -ne 0) {
  throw "PyInstaller build failed."
}

Write-Host "Backend build output:" (Join-Path $distDir "paperminer-backend")
