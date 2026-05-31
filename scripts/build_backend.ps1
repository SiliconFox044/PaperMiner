param(
  [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$distDir = Join-Path $root "dist\backend"
$specPath = Join-Path $root "paperminer-backend.spec"
$workDir = Join-Path $root "build\pyinstaller"

if (Test-Path $distDir) {
  Remove-Item -Recurse -Force $distDir
}

& $PythonExe -m PyInstaller `
  --noconfirm `
  --clean `
  --distpath $distDir `
  --workpath $workDir `
  $specPath

if ($LASTEXITCODE -ne 0) {
  throw "PyInstaller build failed."
}

Write-Host "Backend build output:" (Join-Path $distDir "paperminer-backend")
