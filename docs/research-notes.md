# Yealink WPP30 BYOD pod on Linux — reverse-engineering notes

> **Superseded in part (2026-11-24).** These are the original investigation notes. Their main
> conclusion — that the mode switch is the pod's own decision and cannot be fixed from the
> host — turned out to be wrong. The pod switches when the host reads its Microsoft OS 2.0
> descriptor before configuration; see [`how-it-works.md`](how-it-works.md). Specifically
> outdated: the TL;DR, §3 (state machine), §5 "the host sent nothing vendor-specific", §6 row
> "Windows handshake", §9 conclusions 2–4 and §11. Also, `EP 0x04` on IF5 is an OUT endpoint
> (laptop audio to the room), not a capture endpoint. The descriptor maps, the vnet tunnel
> (§7) and the macOS client notes (§8) still stand.

Everything we (a human and an AI agent) established in one afternoon of poking at a
**Yealink WPP30 wireless presentation pod** ("IP BYOD" dongle) connected to a Linux laptop,
including why its camera never shows up on Linux while it works fine on Windows.

**TL;DR**

* The pod is *not* a UVC webcam that Linux fails to drive. Linux binds `uvcvideo` to it
  perfectly — the pod only keeps its "dock" USB personality (the one containing the camera)
  alive for **~5 seconds** and then re-enumerates itself into a cut-down "casting" personality
  without the camera. That switch is device-initiated: it happens with no host drivers bound,
  with USB autosuspend disabled, and with the Windows WCID handshake replayed inside the window.
* On Windows the same pod flips the *other* way (casting → dock) and stays there, exposing the
  camera as stock UVC. The Windows capture proves **no vendor command is involved** — the
  decision is the pod's own state machine, primed by whatever host it saw last.
* Practical conclusion: **not fixable from the host side.** Screen share works on Linux because
  it is DP alt-mode; room mic works because it is USB Audio Class; the room camera is only
  reachable through Yealink's own client (macOS ships a `YealinkVCam.plugin` virtual camera
  because they don't use UVC there either).
* Bonus finding: the vendor interface (class `0xff/0x42/0x03`, `"YealinkGalleryStream"`) is an
  **Ethernet-over-USB tunnel** for the pod's own Wi-Fi network. `tools/ylbridge.py` bridges it to
  a Linux TAP device, which puts the host on the pod's network (`192.168.133.1/24`, mDNS
  `_yldevds-v1._udp`, control services on TCP `62100/63003/63008/64310-12/65000/65001/65201`).

All device identifiers (serial, MAC, hostnames, GUID names) are redacted below. Nothing in this
repo requires the original captures; where raw captures matter they are `.gitignore`d.

---

## 1. Hardware and topology

| property | value |
|---|---|
| USB VID:PID | `6993:b090` ("Yealink Room") |
| `bcdDevice` | `0x0202` |
| `bcdUSB` | `2.10` (High Speed, 480 Mbps on this host) |
| `bDeviceClass` | `0xEF / 0x02 / 0x01` (misc, IAD – composite gadget) |
| `bNumConfigurations` | `1` |
| `iSerialNumber` | `SN-REDACTED` |
| self-powered | yes (`bmAttributes=0xc0`, 2–500 mA declared) |
| pod firmware (from mDNS TXT) | `270.360.0.10` |

**One single cable.** The pod is a **USB-C DisplayPort-alt-mode sink**: it advertises an EDID
with manufacturer string `Yealink`, so the laptop sees an extra display (`DP-1`, EDID vendor
`Yealink`). The pod captures that framebuffer, hardware-encodes it (marketing: 4K/30) and sends it
to the room device over its own Wi-Fi radio. Consequences:

* Screen sharing works on Linux with **zero** software — it is plain DP alt-mode.
* Because 4 DP lanes are in use, the USB side comes up as **USB 2.0 High Speed** only.
* The pod is therefore *never* a normal monitor cable + separate USB device; unplugging it
  removes both the display and the USB gadget.

## 2. Two USB personalities under one VID/PID

The same device (same serial) serves two completely different configuration descriptors:

| | **casting** | **dock** |
|---|---|---|
| `wTotalLength` | **220** (`0xdc`) | **658** (`0x292`) |
| interfaces | 6 | 11 |
| camera | — | **UVC** (`IF6` VC + `IF7` VS) |
| room speaker | — | ISO OUT `EP 0x05` |
| room mic | ISO IN `EP 0x04` | ISO IN `EP 0x86` |
| mass storage (virtual CD) | yes | yes |
| vnet / "GalleryStream" | yes | yes |

### 2.1 casting personality (220 bytes, 6 interfaces)

```
IF 0.0  0x08 Mass Storage      bulk 0x81 IN / 0x01 OUT (512)      ← virtual CD
IF 1.0  0x03 HID (boot kbd)    int  0x82 IN / 0x02 OUT (1024)     ← touch-back + consumer keys
IF 2.0  0xff Vendor 0x42/0x03  bulk 0x83 IN / 0x03 OUT (512)      ← "YealinkGalleryStream" (vnet)
IF 3.0  0x03 HID (vendor)      int  0x84 IN (1024)
IF 4.0  0x01 Audio control
IF 5.1  0x01 Audio streaming   iso  0x04 IN (192)
```

### 2.2 dock personality (658 bytes, 11 interfaces)

```
IF 0.0   0x08 Mass Storage      bulk 0x81 / 0x01
IF 1.0   0x03 HID (boot kbd)    int  0x82 / 0x02
IF 2.0   0xff Vendor 0x42/0x03  bulk 0x83 / 0x03                  ← vnet
IF 3.0   0x03 HID (vendor)      int  0x84
IF 4.0   0x01 Audio control
IF 5.1   0x01 Audio streaming   iso  0x04 IN (192)                ← "share" audio in
IF 6.0   0x0e UVC VideoControl  (class-specific VC header/terminals)
IF 7.0   0x0e UVC VideoStream   **bulk 0x85 IN (512)**            ← MJPEG camera
IF 8.0   0x01 Audio control
IF 9.1   0x01 Audio streaming   iso  0x86 IN (192)                ← room mic
IF 10.1  0x01 Audio streaming   iso  0x05 OUT (192)               ← room speaker
```

Notes:

* The UVC video endpoint is **bulk**, not isochronous. `uvcvideo` handles that (UVC 1.0 bulk
  mode) and reports `Found UVC 1.00 device Yealink Room`.
* Reproduce the maps with `tools/ylusb.py` (parses `/sys/.../descriptors` directly, no root).

## 3. The pod's state machine (observed behaviour)

Dock mode appears **only when the pod's previous host was Windows**. Everything else comes up
in casting mode and stays there.

| previous host | plug result | after a few seconds |
|---|---|---|
| Windows | **dock** (`IF=11`) | flips to casting at ~5 s, stays |
| Linux (any prior plug) | casting (`IF=6`) | stays casting (no flip, watched 90 s+) |
| Windows (as captured on the Windows box) | casting (`220 B` config) | flips to **dock** at ~7.9 s and **stays** ≥70 s |

Things that did **not** change the outcome on Linux (see §6): drivers bound or not, autosuspend,
replaying the Windows WCID handshake, forcing a re-enumeration, leaving it untouched.

Interpretation (hypothesis, not proven): the pod latches a mode across sessions and flips once
per boot; the flip is gated on its own Wi-Fi/session state, not on anything the host sends during
enumeration. Dock mode looks like a *pre-link* state — the vnet is silent during it, and the
socket-level flip coincides with the pod coming up on Wi-Fi.

## 4. The camera on Linux — exact failure

With the pod in dock mode (Windows-primed plug):

```
uvcvideo 3-1:1.6: Found UVC 1.00 device Yealink Room (6993:b090)
usb 3-1: 9:1: cannot get freq at ep 0x86      ← room mic (benign)
usb 3-1: 10:1: cannot get freq at ep 0x5      ← room speaker (benign)
uvcvideo 3-1:1.6: UVC non compliance: GET_DEF control 13 on unit 1 returned 1 bytes when we expected 8
usb 3-1: 1.7: Non-zero status (-71) in video completion handler   (×5, EPROTO)
usb 3-1: USB disconnect, device number N      ← pod re-enumerates into casting mode
```

* `/dev/video4` and `/dev/video5` appear, named `Yealink Room: Yealink Room Camera`
  (VC/VS pair). They are only writable by `root:video`, and the per-user ACL from `udev`'s
  `uaccess` arrives a few ms later — a grab started immediately after the node appears fails with
  `EACCES`.
* `ffmpeg` negotiates **MJPEG 640×360**, but every buffer dequeues as
  `contains corrupted data (0 bytes)`; then the endpoint returns `-71` and disappears.
* Timeline is always ~5 s from enumeration to self-reset, with or without a capture attempt.

So the camera interface *works* theoretically but the pod never feeds it on Linux: it is tearing
the personality down.

## 5. Windows reference behaviour (USBPcap capture)

Captured with USBPcap + Wireshark on a Windows 10 host, pod plugged in, ~78 s, then opening the
built-in *Camera* app. Parsed with `tools/winparse.py`.

```
t+ 0.000  device descriptor, bNumConfigurations=1
t+ 0.000  config descriptor wTotalLength=220, bNumInterfaces=6      ← casting
t+ 0.020  SET_CONFIGURATION(1)
t+ 0.43   HID SET_IDLE + GET_DESCRIPTOR(report) on IF1/IF3
t+ 7.857  RE-ENUMERATION (new device address)
t+ 7.857  config descriptor wTotalLength=658, bNumInterfaces=11     ← DOCK (camera!)
t+ 8.2    uvcvideo-equivalent probing (UVC GET_CUR/GET_DEF on units)
t+ 9–10   1.27 MB/s bulk IN on 0x81                                 ← CD read (launcher)
t+12–16   HID traffic 0x02/0x82, then 186 kB/s ISO OUT on 0x04      ← room speaker audio
t+17      vnet starts: 0x83 IN / 0x03 OUT (~1 kB/s idle)
t+65      1 MB/s bulk IN on 0x85                                    ← Camera app opened
          payload: 02 80 | ff d8 ff e0 00 10 4a 46 49 46 ...        ← UVC bulk header + JFIF
t+65–78   dock personality stays, video streams continuously
```

Key points:

* **The host sent nothing vendor-specific.** Between `t+0.46` and `t+7.86` the bus is idle, and
  the pod re-enumerates into dock mode anyway. The switch is not triggered by a command we could
  replay — it is internal.
* Camera = **MJPEG over bulk `EP 0x85`**, ~1 MB/s, 16 kB URBs. Frames only flow while an
  application has the camera open (idle ≠ streaming).
* Dock mode on Windows carries **both** UVC and the vnet simultaneously, so "Wi-Fi up" and
  "camera present" are not mutually exclusive in general — they just are, on Linux.

### 5.1 Why "no installation needed" on Windows

The pod's BOS descriptor advertises a **Microsoft OS 2.0 platform capability**
(UUID `df60ddd8-8945-c74c-9cd2-659d9e648a9f`, `dwWindowsVersion=0x0a000000`,
`wTotalLength=0x00a6`, `bMS_VendorCode=0x01`, `wIndex=0x0007`). Fetching the descriptor set
(`bmRequestType=0xC0 bRequest=0x01 wValue=0 wIndex=0x0007 wLength=0x00A6`) returns:

```
SET_HEADER              dwWindowsVersion=0x0a000000  total=166 B
SUBSET_HEADER_FUNCTION  bFirstInterface = 2                        ← the vendor/vnet interface
FEATURE_COMPATIBLE_ID   "WINUSB"
FEATURE_REG_PROPERTY    DeviceInterfaceGUID = N{7690XXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX}
```

Windows therefore auto-binds **WinUSB** to interface 2, and the auto-running *Yealink Presentation
Assistant* (shipped on the pod's virtual CD) talks to it through that GUID. No driver install
needed — which is what made the "it works on Windows out of the box" impression.

## 6. What we ruled out (and how)

| hypothesis | test | result |
|---|---|---|
| Missing/incorrect Linux UVC driver | check `uvcvideo` binding + descriptor classes | binds fine, real UVC present in dock mode |
| Driver probing kills the gadget | unload `uvcvideo` **and** `snd_usb_audio` (blacklist), cold-plug | still flips at ~5 s |
| USB audio class requests kill it | same run, audio driver absent | still flips |
| USB autosuspend | `usbcore.autosuspend=-1`, verify `power/control=on`, `runtime_status=active` | still flips |
| Windows handshake (WCID/MS-OS) keeps it alive | replay MS-OS 2.0 descriptor reads 8× inside the window via libusb | no effect |
| Needs a re-enumeration to latch dock | `echo 0/1 > .../authorized` from casting mode | comes back as casting |
| Needs a long idle period | 90 s untouched on the desk | flips at 5 s regardless |
| Wrong cable / port / hub | single direct USB-C connection, `lsusb -t` clean | irrelevant (DP alt-mode is the same link) |
| Kernel log noise is the cause | `cannot get freq` warnings occur without any disconnect | benign |

Also checked and found irrelevant: kernel version (7.0.0-43-generic), Secure Boot/kernel lockdown
(only blocks the `usbmon` *debugfs text* interface; `/dev/usbmonN` + `tcpdump -i usbmon3` works),
`evdi`/DisplayLink (not present — display path is pure DP alt-mode).

## 7. The vendor interface is an Ethernet-over-USB tunnel ("vnet")

Interface 2 (`0xff/0x42/0x03`, `iInterface="YealinkGalleryStream"`) carries the pod's own Wi-Fi
network to the host. Framing on bulk `EP 0x83` (IN) and `EP 0x03` (OUT):

```
<u16 length = ethernet_frame_len + 4> <Ethernet frame> 0xDEADBEEF
```

Contents: ordinary Ethernet — IPv4/IPv6, UDP mDNS (`5353`), DNS-SD. The pod is `192.168.133.1/24`
and advertises itself:

```
PTR  _yldevds-v1._udp.local      → NNNNNNN@WPP30-REDACTED._yldevds-v1._udp.local
SRV  ...                          port=62100   target=WPP30-REDACTED.local
TXT  ...                          txtver=2.0 | (binary blob — pairing/crypto material)
PTR  _services._dns-sd._udp.local → _yldevds-v1._udp.local, _yldevds._udp.local
A    WPP30-REDACTED.local         192.168.133.1
```

TXT record fields seen in the pod's own announce (redacted): `sn=SN-REDACTED`,
`swver=270.360.0.10`, `ipv4=192.168.133.1`, `netmaskv4=255.255.255.0`, `mac=XXXXXXXXXXXX`.

TCP services on `192.168.133.1` (pod) — fingerprinted with raw probes:

| port | fingerprint |
|---|---|
| 62100 | discovery / DNS-SD endpoint (also UDP) |
| 65001 | binary control channel; server pushes `\x80\x01\x00\x04ping` (UCP heartbeat) |
| 65201 | `GSMU\x00…366.0.0.0.4.18.0;270.360.0.10` — gadget status/version |
| 63003, 63008, 64310, 64311, 64312, 65000 | binary, no banner (media/control channels) |

`tools/ylbridge.py` turns this into a Linux `tap0`-style interface, after which the host can
`ping 192.168.133.1`, browse the pod's mDNS and connect to those ports. See §10.

The room device itself is **not** an L3 neighbour on that segment (an `nmap -sn` sweep found only
the pod and the host), so the vnet is a pod-local network, not a transparent bridge to the room
system.

## 8. The macOS client — how Yealink does BYOD elsewhere

The pod's virtual CD (`SCSI model "WPP30"`, label `Yealink Pod WPP30`) contains a macOS
auto-run launcher:

```
config                              [Launcher] execute = Yealink Presentation Pod.app
Yealink Presentation Pod.app/       launcher (Mach-O x86_64, 652 KB)
YealinkPod.data                     24,588,464 B — XZ stream (fd 37 7a 58 5a 00)
```

`YealinkPod.data` decompresses to a ZIP (90,769,620 B) with the real client `Yealink Pod.app`:

* `Contents/Resources/YealinkVCam.plugin` — **CoreMediaIO virtual camera**
* `Contents/Resources/YealinkMacRoomAudio.driver` — **virtual room-audio driver**
* `Contents/Frameworks/libyrtc`, `libabase` (contains `RTSP/1.0` handling), `libavid`
  (`GetCameras`, `StartVideoCaptureWithCamera`, `SetRoiEnableCamera`), `libacasttransfer`
  (`CastTransfer.CreateChannel`, `SendClientUcpData`, `GetVnetInfo`, `GetWppVnetInfo`,
  `RequestKeyFrame`, `SendMDNS`, `Gadget*`), `libaaud`, Qt5, CEF, x264/x265/ffmpeg
* BYOD API surface in the main binary: `aqua::byod::ByodApi::{StartByod,StopByod,StartDriver,
  StartInstallDriver,GetCameraInstallResult,GetByodCapability,HasCameraPermissions,...}`

**Conclusion:** on macOS Yealink does *not* use the pod's UVC interface — it receives the camera
over the vnet/UCP channel and republishes it as a virtual camera, plus a virtual audio device.
That is exactly the layer Linux lacks, and it is why Windows (native UVC works) and macOS
(vendor client) both "just work" while Linux has neither.

The launcher imports CommonCrypto (`CCCryptor*`, `CCHmac*`, `CC_SHA*`), uses `NSTask`, has the
entitlement `com.apple.security.device.usb`, and contains the strings `Yealink Pod-Full`,
`Yealink Pod locked`, `Not enough space to run the Yealink Presentation Assistant`.

## 9. Conclusions

1. **The camera is not blocked by a Linux driver bug or a missing kernel feature.** UVC is
   present, binds, and can be opened; the pod simply withdraws the personality ~5 s after boot.
2. **The mode choice is the pod's own, not host-driven.** Proven on Windows (flip with an idle
   bus) and on Linux (flip with no drivers bound, autosuspend off, WCID replayed).
3. **No small host-side workaround exists.** A daemon cannot "keep dock mode", because there is
   no request that causes it — see §6.
4. **A real Linux BYOD client is possible but is a project**: vnet (done, §7) + UCP client
   (control on `65001`/`65201`, media on the `63xxx`/`64xxx`/`65000` ports) + publishing via
   `v4l2loopback`, mirroring `YealinkVCam.plugin`. Blockers: undocumented and possibly
   authenticated protocol, no symbols for the wire format, and the TXT blob on 62100 that looks
   like pairing material.
5. **What works today on Linux:** screen share (DP alt-mode), room microphone (USB Audio Class,
   `IF9`/`EP 0x86` in dock mode only), virtual CD, touch-back HID. The room speaker and camera
   need dock mode / the vendor client.

## 10. Tools

Requires `python3`, `libusb-1.0` (via ctypes, no `pyusb` needed), `ffmpeg` for frames, `nmap` and
`tcpdump` for the network side. All are read-only unless stated.

| tool | purpose |
|---|---|
| `tools/ylusb.py` | dump the pod's active config/interface/endpoint map from sysfs |
| `tools/ylwatch.py` | poll interface count + power state; optional auto-grab of a JPEG the instant a `Yealink` v4l2 node appears |
| `tools/ylwcid.py` | replay the Windows MS-OS 2.0 / WCID descriptor handshake via libusb |
| `tools/ylbridge.py` | bridge vnet `EP 0x83/0x03` <-> a TAP device (needs a pre-created tap) |
| `tools/yltap.py` | capture and summarise vnet frames (protocols, IPs, ports) |
| `tools/ylmdns.py` | query/parse the pod's DNS-SD records over the bridge |
| `tools/winparse.py` | parse a USBPcap `.pcapng`, reconstruct the Windows timeline |
| `tools/redact.py` | strip serials/MACs/hostnames from captured text before publishing |

Example session:

```bash
# what does the pod expose right now?
python3 tools/ylusb.py

# watch the mode flapping while plugging
python3 tools/ylwatch.py --grab

# join the pod's network
sudo ip tuntap add dev yltap0 mode tap user "$USER"
sudo ip link set yltap0 up
sudo ip addr add 192.168.133.2/24 dev yltap0
python3 tools/ylbridge.py -t yltap0 -p /tmp/vnet.pcap &
ping -c3 192.168.133.1
python3 tools/ylmdns.py -i yltap0

# analyse a capture taken on Windows
python3 tools/winparse.py /path/to/win-pod.pcapng
```

## 11. Open questions
* Is the dock personality *intended* to persist? Is there a firmware setting or a "Device Mode"
  toggle on the room device that pins it?
* Why does a Windows-primed pod start in dock mode at all — what exactly is being latched, and
  where (flash? RTC? the room device's session state)?
* Does the room camera stream exist on the vnet in casting mode (as macOS implies), and on which
  port, with what framing? Capturing the tunnel *while a macOS client is presenting* would
  answer it immediately.
* Would a SuperSpeed connection change the personality set? (DP alt-mode costs the SS lanes here,
  so all tests were USB 2.0.)

## 12. Repository layout

```
README.md                       this document
captures/                       sanitized evidence (publishable)
  descriptors-casting.txt        6-interface map, live dump
  descriptors-dock.txt           11-interface map (camera personality)
  kernel-usb-notes.txt           curated dmesg excerpt
  vnet-mdns.txt                  DNS-SD answers + service fingerprints
  windows-usb-timeline.txt       winparse.py output for the Windows capture
tools/                          the scripts used above
docs/yealink-notice-draft.md    notice to send to Yealink before going public
vendor/                         EXTRACTED VENDOR SOFTWARE — gitignored
  MANIFEST.md                   inventory + checksums (the only tracked file)
  wpp30-cd/                     contents of the pod's virtual CD
  wpp30-app/                    decompressed macOS client
```

Excluded from git on purpose (see `.gitignore`): `vendor/*` except its manifest, `License_*.dat`,
all `.pcap`/`.pcapng` captures (they contain the device serial and MACs), logs and build outputs.
If you add new evidence, run it through `tools/redact.py` first — it rewrites serials, MACs and
hostnames — and keep raw captures out of the history.

## 13. Responsible disclosure / legality

Everything here was obtained from a device the author owns, by observing its own USB and network
traffic. No firmware was modified, no auth was bypassed, and no proprietary binary is
redistributed in this repository (the vendor app is only described, and its extraction artifacts
are `.gitignore`d). If you intend to publish tooling built on the UCP/vnet protocol, check with
Yealink first.
