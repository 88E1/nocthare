<# 
  Removes local artifacts that bloat the repo / sdists:
  - __pycache__ folders
  - *.pyc files
  - common tooling caches

  Usage (PowerShell):
    ./scripts/clean.ps1
#>

$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $root

Write-Host "Cleaning local artifacts under $root"

# Remove __pycache__ folders
Get-ChildItem -Path $root -Directory -Recurse -Force -ErrorAction SilentlyContinue |
  Where-Object { $_.Name -eq "__pycache__" } |
  ForEach-Object {
    try {
      Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction Stop
    } catch {
      Write-Warning "Failed to remove $($_.FullName): $($_.Exception.Message)"
    }
  }

# Remove *.pyc files (in case any remain outside __pycache__)
Get-ChildItem -Path $root -File -Recurse -Force -ErrorAction SilentlyContinue -Filter *.pyc |
  ForEach-Object {
    try {
      Remove-Item -LiteralPath $_.FullName -Force -ErrorAction Stop
    } catch {
      Write-Warning "Failed to remove $($_.FullName): $($_.Exception.Message)"
    }
  }

# Tool caches
$cacheDirs = @(".pytest_cache", ".mypy_cache", ".ruff_cache", "build", "dist")
foreach ($d in $cacheDirs) {
  $p = Join-Path $root $d
  if (Test-Path $p) {
    try {
      Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction Stop
    } catch {
      Write-Warning "Failed to remove $p: $($_.Exception.Message)"
    }
  }
}

Write-Host "Done."


