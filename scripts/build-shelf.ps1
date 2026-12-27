# Run with PowerShell 7 on Windows from a trusted checkout.
$ErrorActionPreference = "Stop"
if (-not $IsWindows) { throw "Windows is required" }
Push-Location "$PSScriptRoot/.."
try {
    python -I -B scripts/stage-shelf.py
    if ($LASTEXITCODE) { throw "Shelf staging failed" }
    $app = "target/Krita Shelf"
    Write-Output (Resolve-Path "$app/krita-shelf.exe")
} finally {
    Pop-Location
}
