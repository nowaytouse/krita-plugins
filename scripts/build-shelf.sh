#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
test "$(uname -s)" = Darwin
CARGO_PROFILE_DEV_DEBUG=0 python3 -I -B scripts/stage-shelf.py
app="target/Krita Shelf.app"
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
