#!/bin/bash
# Inputs are clean DESTDIR staging trees. Only the HL module, its configs, icon and dictionary are distributed.
set -euo pipefail
umask 022
repo=$(cd "$(dirname "$0")/.." && pwd)
src=$(realpath "$1")
core=$(realpath "$2")/opt/fcitx5-grid
debhl=$(realpath "$3")/opt/fcitx5-grid
rpmhl=$(realpath "${5:-$3}")/opt/fcitx5-grid
out=$(realpath -m "$4")
mkdir -p "$out"
work=$(mktemp -d)
version=${GRID_VERSION:-1.1.0}
revision=${GRID_REVISION:-1}
[[ $version =~ ^[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}$ && $revision =~ ^[1-9][0-9]{0,5}$ ]] || exit 2
test "$(uname -m)" = x86_64
test -e "$core/lib/fcitx5/libclassicui.so"
test -e "$debhl/lib/fcitx5/libhlime.so"
test -e "$rpmhl/lib/fcitx5/libhlime.so"
# Fedora libcurl does not export Ubuntu's CURL_OPENSSL_4 symbol version.
if grep -aq 'CURL_OPENSSL_4' "$rpmhl/lib/fcitx5/libhlime.so"; then
    echo "Pass the Fedora-linked HL staging directory as argument 5" >&2
    exit 1
fi

stage() {
    local base="$dest/opt/fcitx5-grid"
    mkdir -p "$base/share/versions"
    printf '%s-%s\n' "$version" "$revision" > "$base/share/versions/$pkg.version"
    if [[ "$pkg" == fcitx5-grid ]]; then
        mkdir -p "$base"/{bin,lib,share,licenses}
        cp -a "$core/bin/." "$base/bin/"
        cp -a "$core/lib/fcitx5" "$core"/lib/libFcitx*.so.* "$base/lib/"
        cp -a "$core/share/fcitx5" "$core/share/locale" "$base/share/"
        install -m644 "$src"/LICENSES/*.txt "$base/licenses/"
        install -m644 "$src/third_party/yoga/LICENSE" "$base/licenses/yoga-MIT.txt"
        install -Dm644 "$core/share/icons/hicolor/scalable/apps/fcitx.svg" "$dest/usr/share/icons/hicolor/scalable/apps/fcitx5-grid.svg"
        install -Dm644 "$repo/packaging/fcitx5-grid.desktop" "$dest/usr/share/applications/fcitx5-grid.desktop"
        install -Dm755 "$repo/packaging/fcitx5-grid" "$dest/usr/bin/fcitx5-grid"
        install -Dm755 "$repo/packaging/fcitx5-grid-check" "$base/libexec/fcitx5-grid-check"
        install -Dm644 "$repo/packaging/linux_release.py" "$base/libexec/linux_release.py"
        ln -s /opt/fcitx5-grid/libexec/fcitx5-grid-check "$dest/usr/bin/fcitx5-grid-check"
        local unit="$dest/usr/lib/systemd/user"
        mkdir -p "$unit/timers.target.wants"
        install -m644 "$repo"/packaging/fcitx5-grid-update.{service,timer} "$unit"
        ln -s ../fcitx5-grid-update.timer "$unit/timers.target.wants/"
    else
        for f in lib/fcitx5/libhlime.so share/fcitx5/{addon,inputmethod}/hlime.conf share/hlime/hl_dict.bin; do
            install -Dm644 "$hl/$f" "$base/$f"
        done
        if ! grep -qx 'Icon=hlime' "$base/share/fcitx5/inputmethod/hlime.conf"; then
            echo "Rebuild the HL staging tree with the hlime icon: $hl" >&2
            exit 1
        fi
        local icons="$dest/usr/share/icons" assets="$hl/share/icons/hicolor/scalable/apps"
        install -Dm644 "$assets/hlime.svg" "$icons/hicolor/scalable/apps/hlime.svg"
        local mode
        for mode in Dark Light; do
            install -Dm644 "$repo/packaging/icons/HLime-$mode/index.theme" "$icons/HLime-$mode/index.theme"
        done
        install -Dm644 "$assets/hlime.svg" "$icons/HLime-Dark/scalable/apps/hlime.svg"
        install -Dm644 "$assets/hlime-light.svg" "$icons/HLime-Light/scalable/apps/hlime.svg"
        chmod 755 "$base/lib/fcitx5/libhlime.so"
        install -m644 "$repo/packaging/default-profile" "$base/share/hlime/"
        install -m644 "$repo/packaging/HL-NOTICE" "$base/share/hlime/"
    fi
    chmod -R a+rX "$dest"
}
deb() {
    mkdir -p "$dest/DEBIAN"
    cat > "$dest/DEBIAN/control" <<CONTROL
Package: $pkg
Version: $version-${revision}ubuntu24.04
Section: utils
Priority: optional
Architecture: amd64
Maintainer: yanyaoer <192066+yanyaoer@users.noreply.github.com>
Homepage: https://github.com/yanyaoer/fcitx5-greidview-niri
Depends: $debdeps
Description: $summary
CONTROL
    dpkg-deb --root-owner-group -Zxz -z4 --build "$dest" "$out/${pkg}_$version-${revision}ubuntu24.04_amd64.deb"
}
rpm_package() {
    local top="$work/rpm-$pkg"
    mkdir -p "$top"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
    cat >"$top/SPECS/p.spec" <<SPEC
%global debug_package %{nil}
%global _build_id_links none
%global __os_install_post %{nil}
%global __provides_exclude ^lib.*
%global __requires_exclude ^libFcitx5.*
Name: $pkg
Version: $version
Release: $revision.fc43
Summary: $summary
License: $license
URL: https://github.com/yanyaoer/fcitx5-greidview-niri
Requires: $rpmdeps
ExclusiveArch: x86_64

%description
$summary

%install
mkdir -p %{buildroot}
cp -a "$dest/." %{buildroot}/

%files
%defattr(-,root,root,-)
SPEC
    if [[ "$pkg" = fcitx5-grid ]]; then
        printf '%s\n' '/opt/fcitx5-grid' '/usr/bin/fcitx5-grid*' '/usr/share/applications/fcitx5-grid.desktop' '/usr/share/icons/hicolor/scalable/apps/fcitx5-grid.svg' '/usr/lib/systemd/user/fcitx5-grid-update.*' '/usr/lib/systemd/user/timers.target.wants/fcitx5-grid-update.timer' >> "$top/SPECS/p.spec"
    else
        printf '%s\n' '/opt/fcitx5-grid/lib/fcitx5/libhlime.so' '/opt/fcitx5-grid/share/fcitx5/addon/hlime.conf' '/opt/fcitx5-grid/share/fcitx5/inputmethod/hlime.conf' '/opt/fcitx5-grid/share/hlime' '/opt/fcitx5-grid/share/versions/fcitx5-algo-hl.version' '/usr/share/icons/hicolor/scalable/apps/hlime.svg' \
            '/usr/share/icons/HLime-Dark' '/usr/share/icons/HLime-Light' >> "$top/SPECS/p.spec"
    fi
    rpmbuild --define "_topdir $top" --define "_buildhost localhost" -bb "$top/SPECS/p.spec"
    cp "$top/RPMS/x86_64/"*.rpm "$out/"
}
for platform in ubuntu24.04 fedora43; do
    hl=$debhl
    if [[ "$platform" = fedora43 ]]; then hl=$rpmhl; fi
    for pkg in fcitx5-grid fcitx5-algo-hl; do
        dest="$work/$platform-$pkg"
        if [[ "$pkg" = fcitx5-grid ]]; then
            summary='Fcitx 5.1.21 with scrollable six-column Classic UI'
            license='LGPL-2.1-or-later AND MIT AND Unicode-DFS-2016'
            debdeps='libc6 (>= 2.39), libstdc++6 (>= 13), libgcc-s1, libcairo2, libexpat1, libgdk-pixbuf-2.0-0, libglib2.0-0t64, libpango-1.0-0, libpangocairo-1.0-0, libsystemd0, libuuid1, libwayland-client0, libwayland-cursor0, libxcb-ewmh2, libxcb-icccm4, libxcb-imdkit1, libxcb-keysyms1, libxcb-randr0, libxcb-util1, libxcb-xfixes0, libxcb-xinerama0, libxcb-xkb1, libxcb1, libxkbcommon-x11-0, libxkbcommon0, libxkbfile1, iso-codes, xkb-data, python3, libnotify-bin, ca-certificates'
            rpmdeps='python3, libnotify, ca-certificates, xkeyboard-config, iso-codes'
        else
            summary='HL offline Pinyin engine and dictionary for Fcitx 5 Grid'
            license='LicenseRef-HL'
            debdeps='fcitx5-grid (>= 1.0.0), libstdc++6, libc6, libgcc-s1'
            rpmdeps='fcitx5-grid >= 1.0.0'
            if grep -qx 'Configurable=True' "$hl/share/fcitx5/addon/hlime.conf"; then
                debdeps+=', libcurl4t64, ca-certificates'
                rpmdeps+=', libcurl.so.4()(64bit), ca-certificates'
                summary='HL R4 Pinyin with optional weekly anonymous candidate counts'
            fi
        fi
        stage
        if [[ "$platform" = fedora43 ]]; then rpm_package; else deb; fi
    done
done
