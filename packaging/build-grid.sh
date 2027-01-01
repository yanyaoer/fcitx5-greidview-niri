#!/bin/bash
# Build an unmodified Fcitx checkout plus the scrollable UI patch.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
src=$(realpath "$1")
protocols=$(realpath "$2")
out=$(realpath -m "$3")
mkdir -p "$out/pc"
cd "$src"
git apply --check "$repo/fcitx5-5.1.21-classicui-candidate-grid.patch"
git apply "$repo/fcitx5-5.1.21-classicui-candidate-grid.patch"
printf 'pkgdatadir=%s\nName: Wayland Protocols\nDescription: Wayland protocols\nVersion: 1.46\n' "$protocols" > "$out/pc/wayland-protocols.pc"
export PKG_CONFIG_PATH="$out/pc${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
cmake -S . -B "$out/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX=/opt/fcitx5-grid -DCMAKE_INSTALL_LIBDIR=lib \
    -DENABLE_XDGAUTOSTART=OFF -DUSE_SYSTEM_PLASMA_WAYLAND_PROTOCOLS=OFF \
    -DENABLE_TEST=OFF -DENABLE_TESTING_ADDONS=OFF -DENABLE_ENCHANT=OFF \
    -DENABLE_EMOJI=OFF -DBUILD_SPELL_DICT=OFF -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG"
cmake --build "$out/build" --parallel "${JOBS:-4}"
DESTDIR="$out/stage" cmake --install "$out/build" --strip
