#!/usr/bin/env python3
"""Dump a USB device's active configuration from sysfs: interfaces, classes, endpoints.

    python3 ylusb.py                # auto-detect Yealink pod (6993:b090)
    python3 ylusb.py 3-1            # explicit sysfs devpath
    python3 ylusb.py --all          # every USB device

No root needed: /sys/bus/usb/devices/*/descriptors is world-readable.
"""
import sys, os, glob

CLASS = {
    0x01: 'AUDIO', 0x02: 'CDC', 0x03: 'HID', 0x07: 'PRINTER', 0x08: 'MASS-STORAGE',
    0x09: 'HUB', 0x0a: 'CDC-DATA', 0x0b: 'SMARTCARD', 0x0e: 'VIDEO(UVC)', 0x0f: 'HEALTHCARE',
    0x10: 'AV', 0xdc: 'DIAGNOSTIC', 0xe0: 'WIRELESS', 0xef: 'MISC', 0xfe: 'APP-SPECIFIC',
    0xff: 'VENDOR',
}
XFER = {0: 'CTRL', 1: 'ISO', 2: 'BULK', 3: 'INT'}

VID, PID = '6993', 'b090'


def rd(path, default=''):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def print_descriptors(devdir):
    name = rd(f'{devdir}/product', '?')
    vid, pid = rd(f'{devdir}/idVendor'), rd(f'{devdir}/idProduct')
    print(f"\n=== {os.path.basename(devdir)}  {vid}:{pid}  {name}  "
          f"{rd(devdir+'/speed')} Mbps  bcdDevice={rd(devdir+'/bcdDevice')} ===")
    try:
        d = open(f'{devdir}/descriptors', 'rb').read()
    except OSError as e:
        print(f"  cannot read descriptors: {e}")
        return
    i = 0
    while i < len(d):
        ln, ty = d[i], d[i + 1]
        if ln == 0:
            break
        b = d[i:i + ln]
        if ty == 2:
            total = b[2] | (b[3] << 8)
            print(f"CONFIG   wTotalLength={total}  bNumInterfaces={b[4]}  "
                  f"bConfigurationValue={b[5]}  power={b[7]} (0x{b[7]:02x})")
        elif ty == 4:
            cls, sub, proto = b[5], b[6], b[7]
            print(f"  IF {b[2]}.{b[3]:<2} class=0x{cls:02x} {CLASS.get(cls, '?'):<13} "
                  f"sub=0x{sub:02x} proto=0x{proto:02x}  eps={b[4]}")
        elif ty == 5:
            maxt = {0: 'CTRL', 1: 'ISO', 2: 'BULK', 3: 'INT'}[b[3] & 3]
            mps = b[4] | (b[5] << 8)
            print(f"      EP 0x{b[2]:02x} {'IN ' if b[2] & 0x80 else 'OUT'} {maxt:<4} "
                  f"maxpkt={mps:<5} interval={b[6]}")
        elif ty == 0x24:
            print(f"      (class-specific IF descriptor, subtype 0x{b[2]:02x})")
        elif ty == 0x25:
            print(f"      (class-specific EP descriptor, subtype 0x{b[2]:02x})")
        i += ln


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    if '--all' in sys.argv:
        for devdir in sorted(glob.glob('/sys/bus/usb/devices/*/descriptors')):
            print_descriptors(os.path.dirname(devdir))
        return
    if args:
        for a in args:
            print_descriptors(f'/sys/bus/usb/devices/{a}')
        return
    found = False
    for devdir in glob.glob('/sys/bus/usb/devices/*'):
        if rd(f'{devdir}/idVendor') == VID and rd(f'{devdir}/idProduct') == PID:
            print_descriptors(devdir)
            found = True
    if not found:
        print("Yealink pod (6993:b090) not found. Try: python3 ylusb.py --all")


if __name__ == '__main__':
    main()
