param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$workspaceRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$candidates = @(
  (Join-Path $workspaceRoot 'frontend\src-tauri\target\release\guyana-house-3d.exe'),
  (Join-Path $workspaceRoot 'desktop-runtime\stage3\guyana-house-3d.exe')
)
$available = foreach ($candidate in $candidates) {
  $directory = Split-Path -Parent $candidate
  $build = Join-Path $directory 'runtime\frontend\.next\BUILD_ID'
  $python = Join-Path $directory 'runtime\python\python.exe'
  if ((Test-Path -LiteralPath $candidate) -and (Test-Path -LiteralPath $build) -and (Test-Path -LiteralPath $python)) {
    [pscustomobject]@{ Executable=$candidate; Built=(Get-Item -LiteralPath $build).LastWriteTimeUtc }
  }
}
$chosen = $available | Sort-Object Built -Descending | Select-Object -First 1
if (-not $chosen) { throw 'Build the Windows application with Build Desktop.cmd first.' }
if ($CheckOnly) { Write-Output $chosen.Executable; exit 0 }
# This launcher is explicitly invoked to open the interactive application.
Start-Process -FilePath $chosen.Executable
