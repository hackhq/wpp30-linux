#!/usr/bin/env python3
"""Capture and summarise the Yealink vnet tunnel (bulk-in EP 0x83).

Frames: <u16 len = eth_len + 4> <Ethernet frame> 0xDEADBEEF

    python3 yltap.py 20                 # capture 20 s, summarise, save /tmp/ylframes.bin
    python3 yltap.py 20 -o vnet.bin

Prints protocol mix, local IPs, UDP ports and MAC pairs, which is how the pod's mDNS
(_yldevds-v1._udp, 192.168.133.1) was identified.

Note: claiming interface 2 steals the tunnel from any other consumer (nothing uses it on Linux),
and we never inject frames here, so the pod's own stack just sees an unresponsive peer.
"""
import argparse, binascii, collections, ctypes, struct, sys, time

LIB = '/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0'
VID, PID = 0x6993, 0xb090
MAGIC = b'\xde\xad\xbe\xef'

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


def split_frames(blob):
    i = 0
    while True:
        j = blob.find(MAGIC, i)
        if j < 0:
            return
        chunk = blob[i:j]
        i = j + 4
        if len(chunk) < 2:
            continue
        ln = struct.unpack('<H', chunk[:2])[0]
        yield ln, chunk[2:2 + max(0, ln - 4)]


def l3info(eth):
    if len(eth) < 14:
        return 'short', None, None, None, None
    et = struct.unpack('>H', eth[12:14])[0]
    l3 = eth[14:]
    if et == 0x86dd and len(l3) >= 40:
        nxt, src, dst, off = l3[6], binascii.hexlify(l3[8:24]).decode(), \
            binascii.hexlify(l3[24:40]).decode(), 40
    elif et == 0x0800 and len(l3) >= 20:
        nxt = l3[9]
        src = '.'.join(map(str, l3[12:16]))
        dst = '.'.join(map(str, l3[16:20]))
        off = (l3[0] & 0xf) * 4
        if nxt == 0:                     # hop-by-hop
            nxt, off = l3[off], off + 8
    elif et == 0x0806:
        return 'arp', None, None, None, None
    else:
        return f'eth:0x{et:04x}', None, None, None, None

    if nxt == 17 and len(l3) >= off + 8:
        sp, dp = struct.unpack('>HH', l3[off:off + 4])
        return 'udp', src, dst, sp, dp
    if nxt == 6:
        sp, dp = struct.unpack('>HH', l3[off:off + 4]) if len(l3) >= off + 4 else (None, None)
        return 'tcp', src, dst, sp, dp
    return f'ip-nh{nxt}', src, dst, None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('seconds', nargs='?', type=int, default=20)
    ap.add_argument('-o', '--out', default='/tmp/ylframes.bin')
    a = ap.parse_args()

    ctx, h = open_pod()
    if not h:
        sys.exit('pod (6993:b090) not found / not openable')
    if lib.libusb_claim_interface(h, 2) != 0:
        sys.exit('cannot claim interface 2 (already in use by ylbridge?)')

    buf = ctypes.create_string_buffer(65536)
    got = ctypes.c_int(0)
    raw = bytearray()
    t0 = time.time()
    print(f'capturing {a.seconds}s from EP 0x83 ...', flush=True)
    while time.time() - t0 < a.seconds:
        rc = lib.libusb_bulk_transfer(h, 0x83, buf, 65536, ctypes.byref(got), 300)
        if rc == 0 and got.value:
            raw += buf.raw[:got.value]
        elif rc == -4:
            print('  device disappeared (personality switch)')
            break
        elif rc not in (-7, 0):
            print('  error:', lib.libusb_error_name(rc).decode())
            break

    lib.libusb_release_interface(h, 2)
    lib.libusb_close(h)
    open(a.out, 'wb').write(raw)
    print(f'wrote {len(raw)} bytes -> {a.out}\n')

    frames = list(split_frames(bytes(raw)))
    print(f'frames: {len(frames)}  (avg {len(raw) // max(1, len(frames))} B)')
    protos, srcs, ports = collections.Counter(), collections.Counter(), collections.Counter()
    for ln, eth in frames:
        proto, src, dst, sp, dp = l3info(eth)
        protos[proto] += 1
        if src:
            srcs[src] += 1
        if proto in ('udp', 'tcp'):
            ports[(sp, dp)] += 1
    print('protocols:', protos.most_common())
    print('top source IPs:', srcs.most_common(6))
    print('top L4 ports (src,dst):', ports.most_common(8))
    print('\nfirst frames (dst MAC <- src MAC, ethertype):')
    for ln, eth in frames[:5]:
        mac = lambda x: ':'.join(f'{b:02x}' for b in x)
        print(f"  {mac(eth[0:6])} <- {mac(eth[6:12])}  len={ln}  "
              f"type=0x{struct.unpack('>H', eth[12:14])[0]:04x}")


if __name__ == '__main__':
    main()
