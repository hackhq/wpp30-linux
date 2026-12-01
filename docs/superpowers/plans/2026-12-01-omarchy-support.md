# Omarchy / Arch Linux Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Arch / Omarchy native split-package support (`PKGBUILD`, `.install` hooks, `build-arch.sh`), fix the Wayland/Quickshell tray startup race in `wpp30-indicator`, and document Arch/Omarchy build & install usage without modifying live system packages.

**Architecture:** Reuse the existing runtime trees in `packaging/{byod,tools,indicator}/root/` directly from a single Arch split `PKGBUILD` (`pkgbase=wpp30-linux`) staged through `build/arch/` into `dist/`. Replace the one-shot D-Bus tray check in `wpp30-indicator` with `Gio.bus_watch_name` so the indicator binds cleanly when Omarchy's Quickshell starts after autostart or restarts on shell reload.

**Tech Stack:** Bash/POSIX sh, Arch `makepkg` (`PKGBUILD`, `.install` hooks), Python 3 stdlib + PyGObject (`GTK 3`, `Gio`, `AyatanaAppIndicator3`), `bsdtar`, `shellcheck`, Python `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-01-omarchy-support-design.md`

## Global Constraints

- NEVER run `pacman` or `yay` to install/modify packages on the live system.
- NEVER duplicate files from `packaging/{byod,tools,indicator}/root/`; Arch packaging must consume those directories directly.
- Do NOT break existing Debian packaging (`packaging/build-deb.sh`).
- Always use `/usr/bin/python3` for verification commands.
- Set repo-local git email to `6234626+hackhq@users.noreply.github.com` before the first commit.
- All Arch packages must be `arch=('any')`, `license=('GPL-3.0-or-later')`, `options=('!debug' '!strip')`.
- Arch dependency mapping:
  - `wpp30-byod`: `depends=('python' 'systemd')`
  - `wpp30-tools`: `depends=('python' 'systemd' 'polkit' "wpp30-byod=$pkgver")`
  - `wpp30-indicator`: `depends=('python' 'python-gobject' 'gtk3' 'libayatana-appindicator' "wpp30-tools=$pkgver")`

## Review Focus

1. **Omarchy Quickshell startup race & reload:** `wpp30-indicator --background` launched before `org.kde.StatusNotifierWatcher` is owned must build the tray indicator once the watcher appears, and must not build a duplicate indicator when Quickshell restarts.
2. **Desktop without a tray:** When `org.kde.StatusNotifierWatcher` never appears or `AppIndicator` is `None`, `wpp30-indicator` must not crash and must leave `self.indicator` as `None`.
3. **Custom `VERSION` override and invalid `pkgver` rejection:** `VERSION=1.2.3 PKGREL=2 ./packaging/build-arch.sh` must emit `*-1.2.3-2-any.pkg.tar.zst` with matching inter-package version pins; invalid `VERSION` values must exit non-zero before running `makepkg`.
4. **File parity, permissions, and hygiene:** Every file under `packaging/{byod,tools,indicator}/root/` must appear in the corresponding `.pkg.tar.zst` with matching executable bits, zero `__pycache__`/`.pyc` entries, and zero stray leftovers in `packaging/arch/`.
5. **AUR `.SRCINFO` validity and shell quality:** `makepkg --printsrcinfo` inside `packaging/arch/` must succeed and list all three split packages; `shellcheck` must pass on `packaging/build-arch.sh` and `packaging/arch/*.install`.

---

### Task 1: Watch `StatusNotifierWatcher` asynchronously in `wpp30-indicator`
- [ ] Write headless unit tests in `tests/test_indicator_tray.py`
- [ ] Run tests to verify failure
- [ ] Replace `tray_available()` with `Gio.bus_watch_name` + `do_shutdown` cleanup in `packaging/indicator/root/usr/bin/wpp30-indicator`
- [ ] Verify tests and `py_compile` pass, then commit

### Task 2: Add Arch/Omarchy split `PKGBUILD`, `.install` hooks, `build-arch.sh`, and `.gitignore` updates
- [ ] Write packaging verification tests in `tests/test_arch_packaging.py`
- [ ] Run tests to verify failure
- [ ] Create `packaging/arch/wpp30-{byod,tools,indicator}.install`, `packaging/arch/PKGBUILD`, `packaging/build-arch.sh`, and update `.gitignore`
- [ ] Verify tests and `./packaging/build-arch.sh` pass, then commit

### Task 3: Update `README.md` and run final verification
- [ ] Document Arch/Omarchy build, install, and uninstall steps in `README.md`
- [ ] Run full test suite, `py_compile`, and check `git status` / `git log`
- [ ] Commit `README.md`
