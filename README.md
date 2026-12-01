# Yealink WPP30 on Linux — room camera, microphone and speaker (BYOD)

The **Yealink WPP30** presentation pod shares your screen on Linux out of the box, but its
BYOD mode (using the meeting room's camera, microphone and speaker from your laptop) only
works on Windows and macOS. These packages make BYOD work on Linux: the room devices appear
as an ordinary webcam and sound card, with an optional tray icon to switch BYOD on and off.

Not affiliated with or endorsed by Yealink.

**Website and install instructions: <https://xezpeleta.github.io/wpp30-linux/>**

## Packages

| package | what it adds | needs |
|---|---|---|
| `wpp30-byod` | BYOD itself: room camera, microphone and speaker as standard devices | — |
| `wpp30-tools` | `wpp30ctl`: status, room information, BYOD on/off | `wpp30-byod` |
| `wpp30-indicator` | a tray icon and small window: BYOD on/off, room details | `wpp30-tools` |

The first one is enough for BYOD to work. Installing `wpp30-indicator` brings in all three.

## Install

**From the APT repository** (new versions arrive with your normal system updates):

```bash
sudo install -d -m 0755 /etc/apt/keyrings
sudo curl -fsSL https://xezpeleta.github.io/wpp30-linux/wpp30-linux.asc \
     -o /etc/apt/keyrings/wpp30-linux.asc
echo "deb [signed-by=/etc/apt/keyrings/wpp30-linux.asc] https://xezpeleta.github.io/wpp30-linux/apt stable main" \
     | sudo tee /etc/apt/sources.list.d/wpp30-linux.list
sudo apt update
sudo apt install wpp30-indicator
```

**Or one time, from downloaded files**: get the three `.deb` files from the
[latest release](../../releases/latest) and run:

```bash
sudo apt install ./wpp30-byod_1.0.0_all.deb ./wpp30-tools_1.0.0_all.deb \
                 ./wpp30-indicator_1.0.0_all.deb
```

**On Arch Linux / Omarchy** (build from this repository):

```bash
./packaging/build-arch.sh
sudo pacman -U dist/wpp30-byod-*.pkg.tar.zst dist/wpp30-tools-*.pkg.tar.zst \
               dist/wpp30-indicator-*.pkg.tar.zst
```

Or run `cd packaging/arch && makepkg -si` directly.

## BYOD

Package `wpp30-byod`. Plug the pod in. After 10–20 seconds (the pod reconnects once or twice on its own) you get:

* a camera named **Yealink Room Camera** (standard UVC, MJPEG up to 1920×1080),
* a sound card named **Yealink Room** with the room microphone and speaker,
* screen sharing over the same cable, as before.

Select them in your meeting application like any other device. BYOD must be enabled on the
room device the pod is paired with.

## wpp30ctl (optional)

Package `wpp30-tools`.

```
wpp30ctl status          current mode, camera and sound card
wpp30ctl info            room name, room device, pod firmware, Wi-Fi network
wpp30ctl mode cast       BYOD off: screen casting only (instant, no reconnect)
wpp30ctl mode byod       BYOD on
wpp30ctl autostart off   do not enable BYOD when the pod is plugged in
wpp30ctl autostart on    enable BYOD when the pod is plugged in (default)
wpp30ctl watch           follow state changes
```

`status`, `info` and `watch` accept `--json`. Switching BYOD on and off while the pod is
connected uses the pod's own command and needs no privileges; the USB devices stay connected.
Changing the plug-in behaviour, or turning BYOD on for a pod that was left in casting mode,
goes through polkit (no password for the logged-in local user).

## Tray icon (optional)

Package `wpp30-indicator`. No log-out is needed. Plug the pod in and a camera icon appears in the system tray. Its menu shows the room name,
switches BYOD on and off, and sets whether BYOD starts when the pod is plugged in.
**Details…** opens a small window with the same controls, and a notification tells you when
the room devices are ready.

Nothing runs while the pod is unplugged: a udev rule starts the program as a systemd user
service when the pod appears, and it quits a minute after the pod is removed (plugging it back
in cancels that). **Yealink Room** in the application menu opens the window by hand.

On desktops without a system tray (stock GNOME without an AppIndicator extension; Ubuntu has
one enabled by default) only the window is available.

## Status

| | |
|---|---|
| Tested on | Ubuntu 26.04, kernel 7.0, x86_64 |
| Pod firmware | 270.360.0.10 |
| Room device | MeetingBoard Pro |
| Desktop | GNOME 50 (Wayland) with Ubuntu's AppIndicator extension |
| Verified | camera video, microphone recording, screen share, BYOD on/off, tray icon |
| Tested units | one pod, two rooms |

Known limitations:

* While the pod is switching (about 8 seconds after plugging it in), newly connected USB
  devices **on the same USB bus** stay inactive until the switch finishes. The setting is
  restored automatically, by a timer if anything goes wrong.
* If a USB authorization tool such as USBGuard manages the bus, the helper does not interfere
  with it and the pod may stay in casting mode.
* The pod usually remembers BYOD mode from the last session; it then reconnects twice
  instead of once before BYOD is ready (about 20 seconds).
* After three failed attempts in a row the helper stops until the pod is plugged in again.
* The tray icon needs a systemd user session and a system tray. Its tray library
  (`libayatana-appindicator`) is marked deprecated upstream and may need replacing later.
* `wpp30ctl` and the tray icon talk to the pod over Yealink's own, undocumented HID protocol.
  A firmware update could change it; BYOD itself does not depend on it.

## Troubleshooting

```bash
journalctl -t wpp30          # what the BYOD helper did
wpp30ctl status                      # current mode (needs wpp30-tools)
systemctl --user status wpp30-indicator   # the tray icon service
python3 tools/ylusb.py               # current USB personality (6 interfaces = casting, 11 = BYOD)
```

Disable without uninstalling:

```bash
sudo mkdir -p /etc/wpp30 && sudo touch /etc/wpp30/disabled
```

Uninstall: `sudo apt remove wpp30-indicator wpp30-tools wpp30-byod` (Debian/Ubuntu) or
`sudo pacman -R wpp30-indicator wpp30-tools wpp30-byod` (Arch/Omarchy).

## How it works

The pod has two USB personalities under the same VID:PID (`6993:b090`): *casting* (no camera)
and *dock* (camera, microphone, speaker). It only stays in dock mode for hosts that read its
**Microsoft OS 2.0 descriptor** before configuring the device — something Windows does on
every plug and Linux never does. `wpp30-byod` installs a udev rule and a small Python
helper that send this one read-only request at the right moment. No kernel module, no vendor
code, and nothing is written to the pod.

Once the pod is in dock mode, BYOD can be switched off and on with the pod's own command over
its HID interface, without reconnecting. `wpp30ctl` and the tray icon use that.

Details and the evidence behind it: [`docs/how-it-works.md`](docs/how-it-works.md).

## Website and APT repository

The website (`site/`) and the signed APT repository are published to GitHub Pages by
`./packaging/publish-site.sh`. It downloads the `.deb` files of every GitHub release, builds
the repository index, signs it and replaces the `gh-pages` branch. Run it after each release.

The signing key lives outside the repository, in `~/.local/share/wpp30-linux/gnupg` on the
maintainer's machine. Without it the APT repository cannot be updated for existing users.

## Building the packages

Debian / Ubuntu (`.deb`, needs only `dpkg-deb`):

```bash
./packaging/build-deb.sh             # writes the three packages to dist/
VERSION=1.1.0 ./packaging/build-deb.sh
```

Arch Linux / Omarchy (`.pkg.tar.zst`, needs `makepkg`):

```bash
./packaging/build-arch.sh            # writes the three packages to dist/
VERSION=1.1.0 ./packaging/build-arch.sh
```

All packages are architecture-independent (`all` / `any`).

## Repository layout

```
packaging/
  build-deb.sh                          builds the three .deb packages
  build-arch.sh                         builds the three Arch/Omarchy .pkg.tar.zst packages
  arch/                                 Arch split PKGBUILD and .install hooks
  byod/                                 wpp30-byod: udev rule + wpp30-dock helper
  tools/                                wpp30-tools: wpp30ctl, polkit policy, udev rule
  indicator/                            wpp30-indicator: tray icon and window
  make-apt-repo.py, publish-site.sh     build and publish the website and APT repository
site/                                   the website (GitHub Pages)
docs/
  how-it-works.md                       the mechanism, the evidence, what does not work
  research-notes.md                     original investigation notes (partly superseded)
  yealink-notice-draft.md               notice and feature request for Yealink (draft)
tools/                                  research scripts, not needed to use the package
captures/                               sanitized evidence from the investigation
vendor/MANIFEST.md                      inventory of the vendor software studied (not included)
```

Raw captures, vendor binaries and device certificates are deliberately kept out of git (see
`.gitignore`): they contain serial numbers, MAC addresses and proprietary software.

## License

GPL-3.0-or-later, see [`LICENSE`](LICENSE). This covers the code and documentation in this
repository, not Yealink's software or firmware.
