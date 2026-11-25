# Vendor artifacts — inventory

Files in `vendor/` are **extracted from the pod's own virtual CD** (mass-storage LUN, label
`Yealink Pod WPP30`, SCSI model `WPP30`). They are Yealink's proprietary software, kept locally
for interoperability research only. **`vendor/` is `.gitignore`d** — do not publish it.

## `vendor/wpp30-cd/` — ISO as shipped by the pod (25 MB)

| file | bytes | sha256 |
|---|---|---|
| `config` | 50 | `6b3810973c0961619ea65e58dcfde46c0895899e5e42cb8bab6dffa954c4b681` |
| `YealinkPod.data` | 24,588,464 | `46b55a88cf8912661800e86246e3b3bbc0c7c3e110f597f2677ef40656d732dd` |
| `Yealink Presentation Pod.app/…` | — | macOS auto-run launcher (Mach-O x86_64, 652,464 B) |

`config` content:

```
[Launcher]
execute = Yealink Presentation Pod.app
```

`YealinkPod.data` is an **XZ stream** (`fd 37 7a 58 5a 00`) → decompresses to a **ZIP**
(90,769,620 B) containing the real client `Yealink Pod.app`.

Reproduce (do this in a scratch dir, results are gitignored):

```bash
xz -dc vendor/wpp30-cd/YealinkPod.data > /tmp/ypod.raw     # ~90 MB
unzip -q /tmp/ypod.raw -d /tmp/ypod
```

## `vendor/wpp30-app/` — decompressed client (88 MB)

The launcher's payload. Interesting members:

| member | why it matters |
|---|---|
| `Contents/Resources/YealinkVCam.plugin` | CoreMediaIO **virtual camera** — the camera path Yealink actually uses on macOS |
| `Contents/Resources/YealinkMacRoomAudio.driver` | virtual room-audio device |
| `Contents/Frameworks/libacasttransfer.dylib` | vnet + UCP control channel (`CastTransfer.CreateChannel`, `SendClientUcpData`, `GetVnetInfo`, `RequestKeyFrame`, `Gadget*`) |
| `Contents/Frameworks/libavid.dylib` | camera device abstraction (`GetCameras`, `StartVideoCaptureWithCamera`) |
| `Contents/Frameworks/libabase.dylib` | base lib, contains `RTSP/1.0` request/response handling |
| `Contents/Frameworks/libyrtc.dylib` | Yealink RTC engine |
| `Contents/MacOS/Yealink Pod-Full` | main binary (`aqua::byod::*`, `aqua::cast::*` symbol strings) |

## Notes

* The **launcher** binary (in `wpp30-cd`) imports CommonCrypto (`CCCryptor*`, `CCHmac*`,
  `CC_SHA*`), uses `NSTask`, and carries the entitlement `com.apple.security.device.usb`.
* No Windows client is present on this CD image; the Windows side relies on the pod's
  MS-OS 2.0 descriptor set binding **WinUSB** to interface 2 (see README §5.1).
* Sanitized, publishable evidence lives in `captures/` instead of here.
