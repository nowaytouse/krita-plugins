# Run with PowerShell 7 on Windows from a trusted checkout.
$ErrorActionPreference = "Stop"
if (-not $IsWindows) { throw "Windows is required" }
Push-Location "$PSScriptRoot/.."
try {
    cargo build --locked --features store --bins
    if ($LASTEXITCODE) { throw "Shelf build failed" }
    $app = "target/Krita Shelf"
    $resources = "$app/Resources"
    $source = "crates/processor/src"
    New-Item -ItemType Directory -Force -Path "$resources/$source", "$resources/patches" | Out-Null
    Copy-Item target/debug/krita-shelf.exe, target/debug/krita-plugins.exe -Destination $app
    Copy-Item plugins.json, extras.json, brushes.json, LICENSE -Destination $resources
    Copy-Item patches/*.patch -Destination "$resources/patches"
    Copy-Item "$source/update.py", "$source/bundles.py", "$source/management.py", "$source/assets.py" -Destination "$resources/$source"
    python -I -B scripts/pack-trial.py $app
    if ($LASTEXITCODE) { throw "Trial packaging failed" }
    Write-Output (Resolve-Path "$app/krita-shelf.exe")
} finally {
    Pop-Location
}
