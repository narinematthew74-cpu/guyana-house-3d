# Downloads free (CC0) photo-scanned textures from Poly Haven (polyhaven.com)
# into frontend/public/textures and writes textures/manifest.json, which the
# viewer reads. Materials without a downloaded photo texture keep using the
# built-in procedural textures, so this is optional.
#
# Run it by double-clicking "Get Photo Textures.cmd" in the project folder.
# Licence: Poly Haven assets are CC0 (public domain) - no attribution needed.

param(
  [string]$Resolution = "1k"
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = "SilentlyContinue"   # makes Invoke-WebRequest much faster

# Keep this list in sync with the `photo` ids in frontend/src/lib/materials.ts
# (a unit test checks it).
$Assets = @(
  "leafy_grass",
  "brushed_concrete",
  "corrugated_iron",
  "rusty_corrugated_iron",
  "concrete_block_wall",
  "white_stucco",
  "terrazzo_tiles"
)

$Headers = @{ "User-Agent" = "guyana-house-3d texture downloader (personal project)" }
$Root = Join-Path $PSScriptRoot "..\frontend\public\textures"
$Root = [IO.Path]::GetFullPath($Root)
New-Item -ItemType Directory -Force -Path $Root | Out-Null

function Get-MapUrl($files, [string[]]$names, [string]$res) {
  foreach ($n in $names) {
    $node = $files.$n
    if ($null -ne $node) {
      $jpg = $node.$res.jpg
      if ($null -ne $jpg -and $jpg.url) { return $jpg.url }
    }
  }
  return $null
}

$manifest = [ordered]@{
  source     = "Poly Haven (https://polyhaven.com), CC0"
  resolution = $Resolution
  assets     = [ordered]@{}
}

foreach ($id in $Assets) {
  Write-Host "Downloading $id ..."
  try {
    $files = Invoke-RestMethod -Uri "https://api.polyhaven.com/files/$id" -Headers $Headers
    $info = $null
    try { $info = Invoke-RestMethod -Uri "https://api.polyhaven.com/info/$id" -Headers $Headers } catch { }

    $maps = [ordered]@{
      diff   = Get-MapUrl $files @("Diffuse", "diff", "Color") $Resolution
      nor_gl = Get-MapUrl $files @("nor_gl") $Resolution
      arm    = Get-MapUrl $files @("arm") $Resolution
      rough  = Get-MapUrl $files @("Rough", "rough") $Resolution
    }
    if (-not $maps.diff) { throw "no colour map found for $id" }

    $dir = Join-Path $Root "polyhaven\$id"
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $entry = [ordered]@{ files = [ordered]@{}; dimensions = $null }
    foreach ($key in @("diff", "nor_gl", "arm", "rough")) {
      $url = $maps[$key]
      if (-not $url) { continue }
      if ($key -eq "rough" -and $maps.arm) { continue }   # arm already has roughness
      $name = "${id}_${key}_${Resolution}.jpg"
      Invoke-WebRequest -Uri $url -OutFile (Join-Path $dir $name) -Headers $Headers -UseBasicParsing
      $entry.files[$key] = "textures/polyhaven/$id/$name"
    }
    if ($null -ne $info -and $null -ne $info.dimensions) { $entry.dimensions = @($info.dimensions) }
    $manifest.assets[$id] = $entry
    Write-Host "  ok"
  } catch {
    Write-Warning "  skipped $id : $($_.Exception.Message)"
  }
}

$json = $manifest | ConvertTo-Json -Depth 6
[IO.File]::WriteAllText((Join-Path $Root "manifest.json"), $json)
Write-Host ""
Write-Host "Done. $($manifest.assets.Count) of $($Assets.Count) textures saved to $Root"
