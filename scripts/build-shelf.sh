#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
test "$(uname -s)" = Darwin
CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked --features store --bins
app="target/Krita Shelf.app"
resources="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$resources/crates/processor/src" "$resources/patches"
cp target/debug/krita-shelf target/debug/krita-plugins "$app/Contents/MacOS/"
cp plugins.json extras.json brushes.json LICENSE "$resources/"
cp patches/*.patch "$resources/patches/"
cp crates/processor/src/update.py crates/processor/src/management.py crates/processor/src/bundles.py "$resources/crates/processor/src/"
cp crates/processor/src/assets.py "$resources/crates/processor/src/"
python3 -I -B scripts/pack-trial.py target
cat > "$app/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.github.nowaytouse.krita-shelf</string>
<key>CFBundleName</key><string>Krita Shelf</string>
<key>CFBundleExecutable</key><string>krita-shelf</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - "$app/Contents/MacOS/krita-plugins"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
printf '%s\n' "$PWD/$app"
