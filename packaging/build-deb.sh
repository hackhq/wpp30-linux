#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the .deb packages into dist/ (needs only dpkg-deb).
#   ./packaging/build-deb.sh            build all packages
#   VERSION=1.1.0 ./packaging/build-deb.sh
set -eu
cd "$(dirname "$0")/.."
VERSION="${VERSION:-1.0.0}"
MAINTAINER="${MAINTAINER:-$(git config user.name) <$(git config user.email)>}"
AUTHOR="$(git config user.name)"
mkdir -p dist

# build <package> <source dir> <depends> <short description> ; long description on stdin
build() {
    pkg="$1"; src="$2"; depends="$3"; short="$4"
    stage="build/$pkg"
    rm -rf "$stage"
    mkdir -p "$stage/DEBIAN" "$stage/usr/share/doc/$pkg"
    cp -a "$src/root/." "$stage/"
    find "$stage" -name __pycache__ -prune -exec rm -rf {} +
    {
        printf 'Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: %s\n' \
            "$pkg" "$VERSION" "$MAINTAINER"
        printf 'Section: utils\nPriority: optional\nDepends: %s\n' "$depends"
        # packages were called yealink-<name> before 1.0.0
        printf 'Conflicts: yealink-%s\nReplaces: yealink-%s\n' "$pkg" "$pkg"
        printf 'Description: %s\n' "$short"
        sed -e 's/^$/./' -e 's/^/ /'
        printf ' .\n Not affiliated with or endorsed by Yealink.\n'
    } > "$stage/DEBIAN/control"
    for script in postinst postrm; do
        if [ -f "$src/$script" ]; then
            install -m 755 "$src/$script" "$stage/DEBIAN/$script"
        fi
    done
    if [ -d "$stage/etc" ]; then
        (cd "$stage" && find etc -type f | sed 's|^|/|') > "$stage/DEBIAN/conffiles"
    fi
    [ -f "$src/README" ] && cp "$src/README" "$stage/usr/share/doc/$pkg/README"
    cat > "$stage/usr/share/doc/$pkg/copyright" <<DOC
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Files: *
Copyright: $(date +%Y) $AUTHOR
License: GPL-3+
 This program is free software: you can redistribute it and/or modify it
 under the terms of the GNU General Public License as published by the Free
 Software Foundation, either version 3 of the License, or (at your option)
 any later version.
 .
 On Debian systems, the full text of the GNU General Public License version 3
 can be found in /usr/share/common-licenses/GPL-3.
DOC
    chmod -R u=rwX,go=rX "$stage"
    dpkg-deb --root-owner-group --build "$stage" "dist/${pkg}_${VERSION}_all.deb"
}

build wpp30-byod packaging/byod "python3, udev" \
    "BYOD camera, microphone and speaker for the Yealink WPP30 pod" <<'DESC'
The Yealink WPP30 wireless presentation pod only exposes the meeting-room
camera, microphone and speaker as standard USB devices to hosts that read
its Microsoft OS 2.0 descriptor before configuring it, as Windows does.
This package installs a udev rule and a small helper that send that
read-only request, so the room devices show up as an ordinary webcam and
sound card. Screen sharing over DisplayPort is not affected.
DESC

build wpp30-tools packaging/tools "python3, udev, polkitd | policykit-1, wpp30-byod (>= 1.0.0)" \
    "Status, room information and mode control for the Yealink WPP30 pod" <<'DESC'
Provides wpp30ctl, a command-line tool for the Yealink WPP30 wireless
presentation pod: show whether the pod is in BYOD or casting mode, read
room and pod details from the pod, and switch between BYOD (room camera,
microphone and speaker) and plain screen casting.
DESC

build wpp30-indicator packaging/indicator "python3, python3-gi, gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1, wpp30-tools (>= 1.0.0)" \
    "Tray icon for the Yealink WPP30 pod" <<'DESC'
Shows a tray icon while a Yealink WPP30 pod is connected: switch between
BYOD (room camera, microphone and speaker) and screen casting, see which
room and room device the pod is paired with, and choose whether BYOD
starts when the pod is plugged in. Starts automatically at login.
DESC
