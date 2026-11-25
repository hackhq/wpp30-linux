#!/usr/bin/env python3
"""ylbridge - bridge the Yealink WPP30 USB tunnel (interface 2, "YealinkGalleryStream")
onto a Linux TAP device, putting the host on the pod's own Wi-Fi network.

Wire format on bulk EP 0x83 (IN) / 0x03 (OUT):

    <u16 little-endian length = ethernet_frame_len + 4> <Ethernet frame> 0xDEADBEEF

Setup (the TAP device must exist and be up; needs root once):

    sudo ip tuntap add dev yltap0 mode tap user "$USER"
    sudo ip link set yltap0 up
    sudo ip addr add 192.168.133.2/24 dev yltap0

Then:

    python3 ylbridge.py -t yltap0 -p /tmp/vnet.pcap
    ping -c3 192.168.133.1

The pod (192.168.133.1) runs mDNS `_yldevds-v1._udp` (port 62100) plus a handful of binary TCP
services (62100, 63003, 63008, 64310-12, 65000, 65001, 65201).

The interface has no kernel driver, so claiming it from userspace is safe: nothing else on Linux
uses the tunnel. Press Ctrl-C to detach.
"""
import argparse, ctypes, fcntl, os, select, struct, sys, threading, time, binascii

LIB = '/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0'
IFNAMSIZ = 16
TUNSETIFF = 0x400454CA
IFF_TAP = 0x0002
IFF_NO_PI = 0x1000
MAGIC = b'\xde\xad\xbe\xef'
VID, PID = 0x6993, 0xb090

lib = ctypes.CDLL(LIB)


class DevDesc(ctypes.Structure):
    _fields_ = [('bLength', ctypes.c_uint8), ('bDescriptorType', ctypes.c_uint8),
                ('bcdUSB', ctypes.c_uint16), ('bDeviceClass', ctypes.c_uint8),
                ('bDeviceSubClass', ctypes.c_uint8), ('bDeviceProtocol', ctypes.c_uint8),
                ('bMaxPacketSize0', ctypes.c_uint8), ('idVendor', ctypes.c_uint16),
                ('idProduct', ctypes.c_uint16), ('bcdDevice', ctypes.c_uint16),
                ('iManufacturer', ctypes.c_uint8), ('iProduct', ctypes.c_uint8),
                ('iSerialNumber', ctypes.c_uint8), ('bNumConfigurations', ctypes.c_uint8)]


lib.libusb_init.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
lib.libusb_get_device_list.restype = ctypes.c_ssize_t
lib.libusb_get_device_list.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))]
lib.libusb_get_device_descriptor.argtypes = [ctypes.c_void_p, ctypes.POINTER(DevDesc)]
lib.libusb_open.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
lib.libusb_close.argtypes = [ctypes.c_void_p]
lib.libusb_free_device_list.argtypes = [ctypes.c_void_p, ctypes.c_int]
lib.libusb_claim_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
lib.libusb_release_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
lib.libusb_bulk_transfer.argtypes = [ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_char_p,
                                     ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.c_uint]
lib.libusb_error_name.argtypes = [ctypes.c_int]
lib.libusb_error_name.restype = ctypes.c_char_p

stats = {'rx_frames': 0, 'rx_bytes': 0, 'tx_frames': 0, 'tx_bytes': 0, 'rx_drop': 0}
running = True
verbose = True
pcap = None


class PcapWriter:
    """Minimal DLT_EN10MB pcap writer."""

    def __init__(self, path):
        self.f = open(path, 'wb')
        self.f.write(struct.pack('<IHHiIII', 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1))

    def write(self, frame):
        t = time.time()
        self.f.write(struct.pack('<IIII', int(t), int((t % 1) * 1e6), len(frame), len(frame)))
        self.f.write(frame)
        self.f.flush()


def log(*a):
    if verbose:
        print(time.strftime('%H:%M:%S'), *a, flush=True)


def open_pod():
    ctx = ctypes.c_void_p()
    lib.libusb_init(ctypes.byref(ctx))
    lst = ctypes.POINTER(ctypes.c_void_p)()
    n = lib.libusb_get_device_list(ctx, ctypes.byref(lst))
    h = ctypes.c_void_p()
    ok = False
    for i in range(n):
        d = DevDesc()
        if lib.libusb_get_device_descriptor(lst[i], ctypes.byref(d)) != 0:
            continue
        if d.idVendor == VID and d.idProduct == PID:
            ok = lib.libusb_open(lst[i], ctypes.byref(h)) == 0
            break
    lib.libusb_free_device_list(lst, 1)
    return ctx, (h if ok else None)


def open_tap(name):
    fd = os.open('/dev/net/tun', os.O_RDWR)
    ifr = struct.pack('16sH', name.encode()[:IFNAMSIZ - 1], IFF_TAP | IFF_NO_PI)
    fcntl.ioctl(fd, TUNSETIFF, ifr)
    return fd


def usb_to_tap(handle, tapfd):
    buf = ctypes.create_string_buffer(65536)
    got = ctypes.c_int(0)
    acc = b''
    while running:
        rc = lib.libusb_bulk_transfer(handle, 0x83, buf, 65536, ctypes.byref(got), 300)
        if rc == 0 and got.value:
            acc += buf.raw[:got.value]
            while True:
                j = acc.find(MAGIC)
                if j < 0:
                    if len(acc) > (1 << 20):
                        acc = b''
                    break
                chunk, acc = acc[:j], acc[j + 4:]
                if len(chunk) < 2:
                    continue
                ln = struct.unpack('<H', chunk[:2])[0]
                flen = ln - 4                      # length field includes the trailing magic
                frame = chunk[2:2 + flen]
                if len(frame) < 14 or flen != len(frame):
                    stats['rx_drop'] += 1
                    continue
                if pcap:
                    pcap.write(frame)
                try:
                    os.write(tapfd, frame)
                    stats['rx_frames'] += 1
                    stats['rx_bytes'] += len(frame)
                except OSError as e:
                    log('tap write:', e)
        elif rc == -4:
            log('pod disappeared (re-enumerated)')
            break
        elif rc not in (-7, 0):
            log('bulk in:', lib.libusb_error_name(rc).decode())
            break


def tap_to_usb(handle, tapfd):
    while running:
        r, _, _ = select.select([tapfd], [], [], 0.3)
        if not r:
            continue
        try:
            frame = os.read(tapfd, 65536)
        except OSError:
            continue
        if len(frame) < 14:
            continue
        pkt = struct.pack('<H', len(frame) + 4) + frame + MAGIC
        sent = ctypes.c_int(0)
        rc = lib.libusb_bulk_transfer(handle, 0x03, pkt, len(pkt), ctypes.byref(sent), 300)
        if rc == 0:
            stats['tx_frames'] += 1
            stats['tx_bytes'] += len(frame)
        elif rc == -4:
            log('pod gone during tx')
            break


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('-t', '--tap', default='yltap0', help='TAP interface to attach to')
    ap.add_argument('-p', '--pcap', default=None, help='also dump bridged frames to a pcap file')
    ap.add_argument('-q', '--quiet', action='store_true')
    ap.add_argument('-s', '--stats-every', type=int, default=5)
    a = ap.parse_args()

    global verbose, pcap, running
    verbose = not a.quiet
    if a.pcap:
        pcap = PcapWriter(a.pcap)

    ctx, h = open_pod()
    if not h:
        sys.exit('ylbridge: pod (6993:b090) not found on USB')
    rc = lib.libusb_claim_interface(h, 2)
    if rc:
        sys.exit('ylbridge: cannot claim interface 2: ' + lib.libusb_error_name(rc).decode())
    tapfd = open_tap(a.tap)
    log(f'bridging USB IF2 <-> {a.tap}')

    t_rx = threading.Thread(target=usb_to_tap, args=(h, tapfd), daemon=True)
    t_tx = threading.Thread(target=tap_to_usb, args=(h, tapfd), daemon=True)
    t_rx.start()
    t_tx.start()
    try:
        while t_rx.is_alive():
            time.sleep(a.stats_every)
            if verbose:
                log(f"rx {stats['rx_frames']} frames/{stats['rx_bytes']}B  "
                    f"tx {stats['tx_frames']} frames/{stats['tx_bytes']}B  drop {stats['rx_drop']}")
    except KeyboardInterrupt:
        pass
    running = False
    time.sleep(0.5)
    lib.libusb_release_interface(h, 2)
    lib.libusb_close(h)
    os.close(tapfd)
    log('stopped', stats)


if __name__ == '__main__':
    main()
