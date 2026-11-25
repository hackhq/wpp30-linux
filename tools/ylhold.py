#!/usr/bin/env python3
"""Hold the Yealink WPP30 in its dock (BYOD) personality by behaving like a Windows host.

Finding: the pod decides its USB personality from whether the host fetches the Microsoft OS 2.0
descriptor set (vendor request 0x01, wIndex 7) after an enumeration. Windows does this on every
enumeration; Linux never does, so on Linux the pod falls back to "casting" (no camera/speaker).

This tool sends that one standard, read-only descriptor request each time the pod enumerates.
It uses usbfs directly (no libusb, no kernel driver is detached).

    ylhold.py [--request msos2|msos1|ee|all] [--delay S] [--seconds N] [--once]
"""
import argparse, ctypes, fcntl, glob, os, struct, sys, time

VID, PID = '6993', 'b090'
USBDEVFS_CONTROL = 0xC0185500          # _IOWR('U', 0, struct usbdevfs_ctrltransfer), 64-bit

REQUESTS = {
    # name: (bmRequestType, bRequest, wValue, wIndex, wLength)
    'msos2': (0xC0, 0x01, 0x0000, 0x0007, 0x00A6),   # MS OS 2.0 descriptor set
    'msos1': (0xC0, 0x01, 0x0000, 0x0004, 0x0010),   # MS OS 1.0 extended compat ID
    'ee':    (0x80, 0x06, 0x03EE, 0x0000, 0x0012),   # MS OS 1.0 string descriptor
}


def find_pod():
    """(sysfs dir, devnum, bNumInterfaces, /dev/bus/usb node) or None."""
    for d in glob.glob('/sys/bus/usb/devices/*'):
        try:
            if open(d + '/idVendor').read().strip() != VID or \
               open(d + '/idProduct').read().strip() != PID:
                continue
            bus = int(open(d + '/busnum').read())
            dev = int(open(d + '/devnum').read())
            nif = int(open(d + '/bNumInterfaces').read())
            return d, dev, nif, f'/dev/bus/usb/{bus:03d}/{dev:03d}'
        except (OSError, ValueError):
            continue
    return None


def control(node, rt, rq, val, idx, length, timeout_ms=1000):
    buf = ctypes.create_string_buffer(length)
    req = bytearray(struct.pack('<BBHHHI4xQ', rt, rq, val, idx, length, timeout_ms,
                                ctypes.addressof(buf)))
    fd = os.open(node, os.O_RDWR)
    try:
        n = fcntl.ioctl(fd, USBDEVFS_CONTROL, req)
        return buf.raw[:n]
    finally:
        os.close(fd)


def mode(nif):
    return {6: 'casting', 11: 'DOCK'}.get(nif, f'{nif} interfaces')


def stamp():
    return time.strftime('%H:%M:%S') + f'.{int(time.time() * 1000) % 1000:03d}'


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--request', default='msos2', choices=list(REQUESTS) + ['all', 'none'])
    ap.add_argument('--delay', type=float, default=0.3, help='seconds after enumeration')
    ap.add_argument('--seconds', type=float, default=0, help='stop after N seconds (0 = forever)')
    ap.add_argument('--once', action='store_true', help='send for the current enumeration only')
    a = ap.parse_args()
    names = list(REQUESTS) if a.request == 'all' else [] if a.request == 'none' else [a.request]

    end = time.time() + a.seconds if a.seconds else None
    handled, last_state, sent = None, None, 0
    while not end or time.time() < end:
        pod = find_pod()
        state = (pod[1], pod[2]) if pod else None
        if state != last_state:
            print(f'[{stamp()}] pod: ' + (f'devnum {pod[1]} {mode(pod[2])}' if pod else 'absent'),
                  flush=True)
            last_state = state
        if pod and pod[1] != handled and not (a.once and sent):
            time.sleep(a.delay)
            for name in names:
                try:
                    data = control(pod[3], *REQUESTS[name])
                    print(f'[{stamp()}]   sent {name}: {len(data)} bytes', flush=True)
                except OSError as e:
                    print(f'[{stamp()}]   sent {name}: {e.strerror}', flush=True)
            handled, sent = pod[1], sent + 1
        time.sleep(0.1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
