# How the WPP30 decides between casting and BYOD, and how the package handles it

Established on 2026-11-24/25 with one pod (firmware 270.360.0.10) paired to a MeetingBoard Pro,
on Ubuntu 26.04 / kernel 7.0. Earlier notes are in [`research-notes.md`](research-notes.md).

## The mechanism

The pod serves two configuration descriptors under the same VID:PID (`6993:b090`):

| personality | `wTotalLength` | interfaces | room camera / mic / speaker |
|---|---|---|---|
| casting | 220 | 6 | no |
| dock (BYOD) | 658 | 11 | yes: UVC on IF6/7, USB Audio on IF8–10 |

Its BOS descriptor advertises a Microsoft OS 2.0 platform capability (vendor code `0x01`). The
descriptor set is fetched with:

```
bmRequestType=0xC0  bRequest=0x01  wValue=0x0000  wIndex=0x0007  wLength=0x00A6
```

Observed behaviour:

1. **In casting mode, that request makes the pod switch.** It drops off the bus within
   0.4–0.7 s and comes back about 7.5 s later in dock mode. Reproduced on every attempt.
2. **In dock mode, the pod falls back to casting after about 5.5 s** unless the same request
   arrived after the bus reset and *before the first `SET_CONFIGURATION`*.
3. With the request in that position, dock mode stays (verified for several minutes, with
   camera frames and microphone audio).

Windows fetches this descriptor set during every enumeration, before configuring the device,
so it satisfies both steps without any vendor software. Linux never sends it.

## Why the Windows capture looked like "no host command"

The USBPcap capture shows the pod enumerating in casting mode, an idle bus, and a
re-enumeration in dock mode 7.86 s later. USBPcap does not record the earliest part of
enumeration, where Windows reads the BOS and MS OS 2.0 descriptors, so the trigger is simply
missing from the file. The 7.86 s gap matches the ~7.5 s the pod takes to come back after the
request is sent from Linux.

## What the package does

Linux configures a new USB device before user space can talk to it, so the helper uses the
kernel's device-authorization switch to get the ordering right:

1. Pod appears in casting mode → write `0` to `authorized_default` of the pod's USB bus, arm a
   25 s systemd timer that restores it, send the request.
2. Pod re-appears in dock mode, left unconfigured by the kernel → send the request, write `1`
   to the pod's `authorized` attribute (the kernel now sends `SET_CONFIGURATION`), restore
   `authorized_default` and cancel the timer.

Side effect: for those ~8 seconds, other devices newly plugged into the same bus stay
unconfigured. Devices already connected are not affected.

## What does not hold dock mode

Each was tried with the pod in dock mode; all fell back to casting after 5.4–5.7 s.

| attempt | result |
|---|---|
| MS OS 2.0 request after configuration, once or every 0.25 s | lost |
| MS OS 2.0 request, then a port reset | lost |
| de-authorize, MS OS 2.0 request, authorize (request after the first configuration) | lost |
| de-authorize, port reset, MS OS 2.0 request, authorize | lost |
| vendor HID session (info, sysinfo, 1 Hz polling) | lost |
| playing audio to the pod's sound card | lost |
| opening the camera stream | lost, no frames |
| vendor HID `byodmode_set 1` in casting mode | no reply, no change |

And once dock mode has been established, a port reset does not end it.

A usbmon capture of a failing dock window shows the host finishing normal driver setup by
1.8 s and then nothing until the pod disconnects, so the fallback is the pod's own timer.

## Turning BYOD off and on without reconnecting

Once the pod is in dock mode, a USB port reset does not make it leave. The pod's own command
does the job instead: gadget request `0x32` with a 32-bit `0` or `1` in the payload closes or
opens BYOD. The pod answers with event `0x33` (closed) or `0x32` (open) and the USB devices
stay connected. With BYOD closed the camera delivered about 47 kB in 4 s instead of 2.7 MB.
In the casting USB mode the same request is ignored and a query returns event `0x35`.
`wpp30ctl mode` uses this.

## The vendor HID protocols (used by `wpp30ctl`, not by the BYOD package)

Interface 1 carries two vendor channels in 1024-byte HID reports. `tools/ylgadget.py` speaks
both.

**Report `0x01`, the "gadget" protocol** (implemented by `libgadget.dylib` in the macOS client):

```
+0x00 u8  0x01     +0x01 u8  type     +0x02 u16 sequence id (echoed)
+0x04 u32 0x118    +0x08 u16 0x118    +0x0a u16 flags (0x20 in replies)
+0x0c u32 result / handle             +0x10 payload
```

Types seen or recovered: `0x01/0x02/0x04` tunnelled socket open/close/data, `0x1e` system
info, `0x1f`/`0x20` flag clear/set, `0x28` Wi-Fi info, `0x32`/`0x33` BYOD mode set/get,
`0x64` events from the pod. BYOD-mode events: `0x32` open, `0x33` closed, `0x35` not available
(casting USB mode); `0x34` has not been observed.

**Report `0xc8`:** a fragmented request/reply channel. The Windows client uses it to read
`net.cfg` and `host.conf` from the pod (room device name, addresses, `byod.switch`,
`byod_mode`, `byod_type`) and to exchange device certificates.

The Windows client also opens a TLS session to the pod through the gadget protocol and later
over the Ethernet-over-USB interface. None of that is needed for the room camera, microphone
or speaker.

## How the tray icon is started

`wpp30-indicator` does not run permanently. Its udev rule tags the pod's USB device
for systemd and sets `SYSTEMD_USER_WANTS=wpp30-indicator.service`, so the user's
service manager starts the program in the desktop session when the pod appears. The program
quits by itself once the pod has been gone for 60 seconds; seeing the pod again cancels the
countdown, and the short disconnects during a mode switch do not count as unplugged. A login
autostart entry covers the case of a pod that is already attached at login.

## Open questions

* Other firmware versions, other room devices, and pods behind an external USB hub are untested.
* Behaviour across suspend/resume and when the laptop boots with the pod already attached.
* Whether Yealink would enable dock mode for hosts that do not send the request, which would
  make this package unnecessary.
