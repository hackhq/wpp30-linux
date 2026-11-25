#!/usr/bin/env python3
"""Parse a USBPcap .pcapng capture and summarise the Yealink pod's USB traffic.

USBPcap writes pcapng with link type 249 ("USBPcap"), where each packet is a 28-byte header:

    u16 headerLen | u64 irpId | u32 status | u16 function | u8 info | u16 bus |
    u8 device | (pad) | u8 endpoint | u8 transfer | pad | u32 dataLength | ... payload

`info` 0 = submit, 1 = complete. `transfer` 2 = control, 3 = bulk (0 = iso, 1 = interrupt).

    python3 winparse.py /path/to/win-pod.pcapng

Outputs: the pod's device addresses, the host's control requests, bulk endpoint volumes, the
first host->pod bulk payloads, and per-second per-endpoint byte counts (which reveals the mode
switch, the CD extraction, the audio stream and the MJPEG camera stream on EP 0x85).
"""
import argparse, binascii, collections, struct, sys

VID, PID = b'\x93\x69', b'\x90\xb0'   # 6993:b090 little-endian in the descriptor


def read_pcapng(path):
    d = open(path, 'rb').read()
    off, pkts = 0, []
    while off + 12 <= len(d):
        btype, blen = struct.unpack('<II', d[off:off + 8])
        if blen < 12 or off + blen > len(d):
            break
        body = d[off + 8:off + blen - 4]
        if btype == 6:  # Enhanced Packet Block
            ifid, tsh, tsl, cap, _orig = struct.unpack('<IIIII', body[:20])
            pkts.append((tsh + tsl / 1e6, ifid, body[20:20 + cap]))
        off += blen
    return pkts


def parse_usbpcap(data):
    if len(data) < 28:
        return None
    hlen = struct.unpack('<H', data[0:2])[0]
    irp = struct.unpack('<Q', data[2:10])[0]
    status = struct.unpack('<i', data[10:14])[0]
    function = struct.unpack('<H', data[14:16])[0]
    info = data[16]
    bus = struct.unpack('<H', data[17:19])[0]
    device = data[19]
    endpoint = data[21]
    transfer = data[22]
    dlen = struct.unpack('<I', data[23:27])[0]
    return dict(irp=irp, status=status, function=function, info=info, bus=bus, device=device,
                endpoint=endpoint, transfer=transfer, dlen=dlen,
                payload=data[hlen:hlen + dlen])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('capture')
    ap.add_argument('--max-requests', type=int, default=60)
    a = ap.parse_args()

    parsed = []
    for ts, _ifid, raw in read_pcapng(a.capture):
        u = parse_usbpcap(raw)
        if u:
            u['ts'] = ts
            parsed.append(u)
    print(f'packets: {len(parsed)}')

    # find the pod by its device descriptor payload
    pod = set()
    for u in parsed:
        p = u['payload']
        if len(p) >= 18 and p[0] == 0x12 and p[1] == 0x01 and p[8:10] == VID and p[10:12] == PID:
            pod.add((u['bus'], u['device']))
    print('pod device addresses (bus,dev):', pod or 'NOT FOUND')
    if not pod:
        return 1

    sel = [u for u in parsed if (u['bus'], u['device']) in pod]
    t0 = sel[0]['ts']
    print(f'pod packets: {len(sel)}  span={sel[-1]["ts"] - t0:.1f}s')

    print('\n=== configuration descriptors served by the pod ===')
    for u in sel:
        p = u['payload']
        if len(p) >= 9 and p[0] == 0x09 and p[1] == 0x02:
            total = struct.unpack('<H', p[2:4])[0]
            print(f'  t+{u["ts"] - t0:7.3f}s dev={u["device"]} config '
                  f'wTotalLength={total} bNumInterfaces={p[4]}')
        if len(p) >= 18 and p[0] == 0x12 and p[1] == 0x01:
            print(f'  t+{u["ts"] - t0:7.3f}s dev={u["device"]} DEVICE descriptor '
                  f'bcdUSB=0x{struct.unpack("<H", p[2:4])[0]:04x} bNumConfigurations={p[17]}')

    print('\n=== host control requests (submit) ===')
    n = 0
    for u in sel:
        if u['transfer'] == 2 and u['info'] == 0 and len(u['payload']) >= 8:
            rt, rq, val, idx, ln = struct.unpack('<BBHHH', u['payload'][:8])
            print(f'  t+{u["ts"] - t0:7.3f}s {"IN " if rt & 0x80 else "OUT"} '
                  f'bmRequestType=0x{rt:02x} bRequest=0x{rq:02x} wValue=0x{val:04x} '
                  f'wIndex=0x{idx:04x} wLength={ln}')
            n += 1
            if n >= a.max_requests:
                print('  ...')
                break

    print('\n=== bulk endpoints ===')
    cnt, vol = collections.Counter(), collections.Counter()
    for u in sel:
        if u['transfer'] == 3:
            k = (hex(u['endpoint']), 'IN' if u['endpoint'] & 0x80 else 'OUT')
            cnt[k] += 1
            vol[k] += u['dlen']
    for k, c in cnt.most_common():
        print(f'  {k[0]:5} {k[1]:3} {c:6} URBs  {vol[k]:10} bytes')

    print('\n=== first host -> pod bulk payloads ===')
    n = 0
    for u in sel:
        if u['transfer'] == 3 and not (u['endpoint'] & 0x80) and u['dlen']:
            print(f'  t+{u["ts"] - t0:7.3f}s ep=0x{u["endpoint"]:02x} len={u["dlen"]:5} '
                  f'{binascii.hexlify(u["payload"][:48]).decode()}')
            n += 1
            if n >= 15:
                break

    print('\n=== per-second payload bytes by endpoint ===')
    per = collections.defaultdict(collections.Counter)
    for u in sel:
        per[int(u['ts'] - t0)][hex(u['endpoint'])] += u['dlen']
    for sec in sorted(per):
        row = '  '.join(f'{ep}:{b}' for ep, b in per[sec].most_common(6))
        print(f'  t+{sec:4}s  {row}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
