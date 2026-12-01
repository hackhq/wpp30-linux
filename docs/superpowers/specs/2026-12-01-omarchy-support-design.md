# Omarchy / Arch Linux Support — Short Design

**Date:** 2026-12-01  
**Scope:** Small change (Arch/Omarchy packaging + Hyprland/Quickshell compatibility, no live `pacman`/`yay` installation or AUR publishing yet)

## Intent & Why

Make `wpp30-linux` work and be cleanly distributable on **Omarchy** (Arch-based, Hyprland + Quickshell) without duplicating the existing runtime code that powers the Debian packages.

## Goals, Non-Goals, Anti-Goals

- **Goals:**
  - Package `wpp30-byod`, `wpp30-tools`, and `wpp30-indicator` as native Arch split packages (`PKGBUILD` + `.install` hooks + build script) reusing `packaging/{byod,tools,indicator}/root/` directly.
  - Ensure `wpp30-byod`, `wpp30-tools`, and `wpp30-indicator` work cleanly on Omarchy 4.5 (Arch, systemd, polkit, Hyprland, Quickshell SystemTray & Notifications).
  - Keep everything ready for future distribution (local `makepkg`, `.pkg.tar.zst` release artifacts, or AUR) and compatible with upstream `xezpeleta/wpp30-linux`.
  - Document Arch/Omarchy build and install steps in `README.md`.
- **Non-Goals (this phase):**
  - Installing packages onto the host via `pacman`/`yay` or publishing to AUR.
  - Rewriting `wpp30-indicator` in Qt/QML or adding Omarchy-specific theme overrides.
  - Hosting a signed custom Pacman repository on GitHub Pages.
- **Anti-Goals:**
  - Duplicating scripts, udev rules, or systemd units between Debian and Arch packaging (causes drift).
  - Breaking existing `.deb` builds (`./packaging/build-deb.sh`).

## Constraints

- Host target: Omarchy 4.5.0 (`ID=omarchy`, `ID_LIKE=arch`), Hyprland on Wayland, Quickshell (`StatusNotifierWatcher` + `org.freedesktop.Notifications`), `polkit-kde-agent`, system Python at `/usr/bin/python3` (`python-gobject`, `gtk3`, `libayatana-appindicator` installed).
- Must not touch or install packages with `pacman`/`yay` during this task.
- All three packages remain architecture-independent (`arch=('any')`).

## Approaches Considered

1. **Arch split `PKGBUILD` + `build-arch.sh` in `packaging/arch/` (Chosen):** Mirrors the 3-package Debian structure (`wpp30-byod`, `wpp30-tools`, `wpp30-indicator`), reuses `packaging/*/root/` directly, uses `.install` hooks for `udevadm`, and outputs `.pkg.tar.zst` to `dist/`. Best fit for Omarchy/Arch users (`makepkg`/AUR) and cleanest to upstream.
2. **Prebuilt Pacman repository on GitHub Pages:** Avoids building locally, but adds GPG key management and repo indexing overhead unnecessary before AUR/release distribution is decided.
3. **Standalone `install.sh` script:** Cross-distro, but bypasses `pacman` tracking, making upgrades and clean removal brittle on Arch/Omarchy.

## Design & Decisions

- **Packaging layout (our call):**
  - `packaging/arch/PKGBUILD` — split package (`pkgbase=wpp30-linux`, `pkgname=('wpp30-byod' 'wpp30-tools' 'wpp30-indicator')`), `arch=('any')`, `license=('GPL-3.0-or-later')`, reading directly from `packaging/{byod,tools,indicator}/root/` and installing docs/license to `/usr/share/doc/<pkg>/`.
  - Arch dependency mapping (our call):
    - `wpp30-byod`: `depends=('python' 'systemd')`
    - `wpp30-tools`: `depends=('python' 'systemd' 'polkit' "wpp30-byod=$pkgver")`
    - `wpp30-indicator`: `depends=('python' 'python-gobject' 'gtk3' 'libayatana-appindicator' "wpp30-tools=$pkgver")`
  - `packaging/arch/wpp30-{byod,tools,indicator}.install` — `post_install`, `post_upgrade`, and `post_remove` hooks mirroring Debian's `postinst`/`postrm` (`udevadm control --reload` and targeted `udevadm trigger`).
  - `packaging/build-arch.sh` — builds the three `.pkg.tar.zst` packages into `dist/` (via a temporary staging dir under `build/arch` so the repo tree stays clean), respecting `VERSION` just like `packaging/build-deb.sh`.
  - `.gitignore` — ignore Arch build artifacts (`*.pkg.tar.*`).
- **Omarchy / Hyprland compatibility (our call):**
  - Verify `wpp30-indicator.service` under Hyprland/Omarchy: keep `ConditionEnvironment=|WAYLAND_DISPLAY` and `ConditionEnvironment=|DISPLAY` (Omarchy runs `dbus-update-activation-environment --systemd --all`), and review `PartOf=graphical-session.target` / `After=graphical-session.target` so udev's `SYSTEMD_USER_WANTS` starts cleanly whether launched via `uwsm` or plain `hyprland`.
  - Keep `wpp30-indicator` on GTK3 + `AyatanaAppIndicator3` (already supported by Quickshell's `SystemTray` and `Notifications`, and `#!/usr/bin/python3` avoids `mise`/`uv` Python shims).
  - Verify `wpp30-dock` and `wpp30-mode` paths (`/usr/bin/systemctl`, `/usr/bin/systemd-run`, `/usr/lib/wpp30/`, `/usr/lib/udev/rules.d/`, `/usr/share/polkit-1/actions/`) — all match Arch/Omarchy defaults.
- **Documentation:**
  - Add an Arch / Omarchy build & install section to `README.md`.

## Left to the Builder

- Exact `PKGBUILD` staging mechanics (e.g. copying `packaging/*/root` into `build/arch` or referencing `srcdir` cleanly so both `./packaging/build-arch.sh` and standalone `makepkg` work).
- Verification tests: running `./packaging/build-arch.sh` (without installing), inspecting generated `.pkg.tar.zst` file lists and `.PKGINFO`/`.INSTALL` metadata, and verifying `./packaging/build-deb.sh` (if `dpkg-deb` is available) and Python syntax/imports.
