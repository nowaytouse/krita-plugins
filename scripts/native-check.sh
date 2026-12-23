#!/bin/bash
# Run in a disposable build directory with the patched Krita checkout in ./krita.
set -eo pipefail
root=$PWD
mime="${MIME_XML:-$(brew --prefix)/share/mime/packages/freedesktop.org.xml}"
test -s "$mime"
python3 - "$mime" <<'PY'
import sys
import xml.etree.ElementTree as ET

root = ET.parse(sys.argv[1]).getroot()
ns = "{http://www.freedesktop.org/standards/shared-mime-info}"
types = root.findall(ns + "mime-type")
if root.tag != ns + "mime-info" or not any(t.get("type") == "image/png" for t in types):
    raise SystemExit("Missing PNG support in shared MIME database")
print(f"Verified shared MIME database with {len(types)} types including image/png")
PY
fetch() {
    git init -q "$1"
    git -C "$1" fetch --depth 1 "https://invent.kde.org/packaging/$2.git" "$3"
    git -C "$1" checkout -q --detach "$3"
}
fetch deps krita-deps-management 36a3ba7a8f349c71a510b9ed0ef4dbdd2b0a3213
fetch deps/ci-utilities krita-ci-utilities b591f0ef834d061329707e8841b97ff6a0b3c48b
python3 -m venv venv
venv/bin/python -m pip install --require-hashes -r deps/requirements.txt
export PYTHONUNBUFFERED=1
venv/bin/python deps/tools/setup-env.py --venv venv --full-krita-env --branch transition.now/qt6
source ./base-env
source ./env
export MACOSX_DEPLOYMENT_TARGET=12
cmake -G Ninja -S krita -B build -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_WITH_QT6=ON -DALLOW_UNSTABLE=QT6 -DCMAKE_OSX_ARCHITECTURES="$(uname -m)" \
    -DCMAKE_TOOLCHAIN_FILE="$root/deps/tools/macos-toolchain-krita.cmake" \
    -DCMAKE_INSTALL_PREFIX="$root/_install" -DBUILD_TESTING=ON -DHIDE_SAFE_ASSERTS=OFF
cmake --build build --parallel 3 --target kis_clipboard_test krita \
    kritalcmsengine kritadefaultpaintops kritakraimport kritakraexport kritapngimport kritapngexport \
    krita_shape_image krita_shape_paths
cmake --install build/krita/data
mkdir -p _install/lib/kritaplugins
cp build/bin/*.so _install/lib/kritaplugins/
test -d _install/share/kritaplugins || ln -s ../lib/kritaplugins _install/share/kritaplugins
export KIS_TEST_PREFIX_PATH="$root/_install"
home=$(mktemp -d "$root/test-home.XXXXXXXX")
trap 'rm -rf -- "$home"' EXIT
# Qt's test mode searches .qttest. Without shared MIME data the PNG import
# test opens a modal unsupported-format dialog on the offscreen platform.
for base in "$home" "$home/.qttest"; do
    mkdir -p "$base/Library/Application Support/mime/packages"
    cp "$mime" "$base/Library/Application Support/mime/packages/freedesktop.org.xml"
done
export HOME="$home" CFFIXED_USER_HOME="$home" QT_QPA_PLATFORM=offscreen
ditto build/bin/krita.app _install/bin/krita.app
_install/bin/krita.app/Contents/MacOS/krita --version
ctest --test-dir build -R 'kis_clipboard_test$' --no-tests=error --output-on-failure --timeout 600
