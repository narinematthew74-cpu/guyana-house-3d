param([Parameter(Mandatory=$true)][string]$Installer)
$ErrorActionPreference='Stop'
$workspaceRoot=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$uninstallKey='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GuyanaHouse 3D'
if(Test-Path -LiteralPath $uninstallKey){throw 'An existing registered application is present; do not silently replace it during verification.'}
$programsRoot=[IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs'))
$destination=[IO.Path]::GetFullPath((Join-Path $programsRoot 'GuyanaHouse 3D'))
if(Test-Path -LiteralPath $destination){$destination=[IO.Path]::GetFullPath((Join-Path $programsRoot ('GuyanaHouse 3D Stage5B-'+(Get-Date -Format 'yyyyMMdd-HHmmss'))))}
if(-not $destination.StartsWith($programsRoot+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){throw 'Unexpected per-user install target'}
$installerPath=[IO.Path]::GetFullPath($Installer)
$expected=[IO.Path]::GetFullPath((Join-Path $workspaceRoot 'frontend\src-tauri\target\release\bundle\nsis\GuyanaHouse 3D_0.1.0_x64-setup.exe'))
if($installerPath -ne $expected -or -not (Test-Path -LiteralPath $installerPath)){throw 'Unexpected installer artifact'}
# /NS is the generated Tauri installer no-shortcut option. /D must be last and
# unquoted according to NSIS; Start-Process supplies the joined argument string.
# No /R: do not launch the app against existing user projects during installation.
$installed=Start-Process -FilePath $installerPath -ArgumentList @('/S','/NS',"/D=$destination") -WindowStyle Hidden -Wait -PassThru
if($installed.ExitCode -ne 0){throw "Installer exited with $($installed.ExitCode)"}
$executable=Join-Path $destination 'guyana-house-3d.exe'
if(-not (Test-Path -LiteralPath $executable)){throw 'Installed executable missing'}
$receipt=@{passed=$true;scope='currentUser';directory=$destination;executable=$executable;installerSha256=(Get-FileHash -LiteralPath $installerPath -Algorithm SHA256).Hash.ToLowerInvariant();shortcutsRequested=$false;autoLaunchRequested=$false}
$receipt|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $workspaceRoot '.verification\stage5b\installed-location.json') -Encoding UTF8
$receipt|ConvertTo-Json
