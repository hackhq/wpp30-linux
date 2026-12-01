#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the Arch Linux / Omarchy .pkg.tar.zst split packages into dist/ (needs makepkg).
#   ./packaging/build-arch.sh            build all packages
#   VERSION=1.1.0 ./packaging/build-arch.sh
set -eu
cd "$(dirname "$0")/.."
root="$PWD"

VERSION="${VERSION:-1.0.0}"
PKGREL="${PKGREL:-1}"
PKGEXT="${PKGEXT:-.pkg.tar.zst}"
DIST_DIR="${DIST_DIR:-$root/dist}"

case "$VERSION" in
    ''|*[!A-Za-z0-9._+]*)
        printf 'build-arch.sh: invalid Arch pkgver: %s\n' "$VERSION" >&2
        exit 1
        ;;
esac

case "$PKGREL" in
    ''|*[!0-9.]*|.*|*.)
        printf 'build-arch.sh: invalid Arch pkgrel: %s\n' "$PKGREL" >&2
        exit 1
        ;;
esac

if ! command -v makepkg >/dev/null 2>&1; then
    printf 'build-arch.sh: makepkg is required\n' >&2
    exit 1
fi

stage="$root/build/arch"
rm -rf "$stage"
mkdir -p "$stage" "$DIST_DIR"
cp "$root/packaging/arch/PKGBUILD" "$root/packaging/arch/"*.install "$stage/"
sed -i "s/^pkgver=.*/pkgver=$VERSION/; s/^pkgrel=.*/pkgrel=$PKGREL/" "$stage/PKGBUILD"

(
    cd "$stage"
    WPP30_SOURCE_DIR="$root" \
    PKGDEST="$DIST_DIR" \
    BUILDDIR="$stage/work" \
    SRCDEST="$stage/src" \
    PKGEXT="$PKGEXT" \
    makepkg -f --noconfirm
)
