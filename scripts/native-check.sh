#!/bin/bash
# Run in a disposable build directory with the patched Krita checkout in ./krita.
set -eo pipefail
root=$PWD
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
cmake --build build --parallel 3 --target kis_clipboard_test krita
QT_QPA_PLATFORM=offscreen ctest --test-dir build -R 'kis_clipboard_test$' --no-tests=error --output-on-failure
