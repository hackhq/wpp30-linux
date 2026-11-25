# Draft: notice to Yealink

Not sent yet. Fill in the bracketed parts and send it through your Yealink support channel or
reseller.

---

**Subject:** WPP30 BYOD on Linux — open-source helper, notice and a feature request

Hello,

I am [name], [role] at [organisation]. We use Yealink WPP30 presentation pods with MeetingBoard
room systems, and some of our staff work on Linux laptops.

**What we observed.** On Linux the WPP30 shares the screen but does not offer BYOD: the room
camera, microphone and speaker never appear. The pod (USB `6993:b090`, firmware 270.360.0.10)
keeps its BYOD USB configuration only for hosts that read its Microsoft OS 2.0 descriptor
before configuring the device, which Windows does and Linux does not.

**What we built.** A small set of Debian/Ubuntu packages, licensed GPL-3.0-or-later:

* a udev helper that sends that one standard, read-only descriptor request at the right
  moment, after which the room devices work with the stock Linux UVC and USB-Audio drivers;
* an optional command-line tool and tray icon that read the room name and pod firmware version
  from the pod and switch BYOD on and off, using the HID interface that your own desktop client
  uses.

It contains no Yealink code or firmware, does not modify the pod, and does not bypass any
authentication or pairing. It was developed by observing the USB traffic of devices we own.
Device identifiers, captures and your client software are not part of the repository.

**What we would like to know.**

1. It is published at [repository URL]. Do you have any objection or anything you would like
   changed?
2. Would you consider enabling BYOD on the WPP30 for hosts that do not send the Microsoft OS
   descriptor request, or offering it as a setting on the room device? That would make Linux
   and ChromeOS work without any helper.
3. Is the HID interface used for room information and BYOD on/off expected to stay stable
   across firmware versions?

We are glad to share technical details or test firmware builds.

Kind regards,
[name, organisation, contact]
