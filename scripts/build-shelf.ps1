# Run with PowerShell 7 on Windows from a trusted checkout.
$ErrorActionPreference = "Stop"
if (-not $IsWindows) { throw "Windows is required" }
Push-Location "$PSScriptRoot/.."
try {
    if (-not (Get-Command python.exe -ErrorAction SilentlyContinue)) {
        throw "Shelf requires Python 3.11+ on PATH. This is separate from Krita's Python plugin manager."
    }
    python.exe -I -B scripts/stage-shelf.py
    if ($LASTEXITCODE) { throw "Shelf staging failed" }
    $app = "target/Krita Shelf"
    Write-Output (Resolve-Path "$app/krita-shelf.exe")
    Get-FileHash -Algorithm SHA256 "target/Krita-Shelf-Windows.zip"
} finally {
    Pop-Location
}
