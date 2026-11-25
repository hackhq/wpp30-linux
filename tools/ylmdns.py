#!/usr/bin/env python3
"""Query and decode the pod's DNS-SD records over the vnet bridge.

The pod answers on `_yldevds-v1._udp.local` (SRV -> port 62100) and
`_services._dns-sd._udp.local`. Requires a working bridge (see ylbridge.py) and the interface
to have an address on the pod's subnet (e.g. 192.168.133.2/24).

    python3 ylmdns.py -i yltap0

Prints PTR/SRV/TXT/A/AAAA answers. TXT records include `sn`, `swver`, `ipv4`, `netmaskv4`, `mac`
plus an opaque binary blob (likely pairing/crypto material) — values are shown raw; redact them
if you publish output.
"""
import argparse, binascii, select, socket, struct, sys, time

SERVICE = '_yldevds-v1._udp.local'
MDNS = ('224.0.0.251', 5353)
SO_BINDTODEVICE = 25


def encode_name(name):
    out = b''
    for label in name.split('.'):
        out += bytes([len(label)]) + label.encode()
    return out + b'\x00'


def read_name(d, o):
    labels = []
    jumped = False
    ret = o
    while True:
        ln = d[o]
        if ln == 0:
            o += 1
            break
        if ln & 0xc0:
            ptr = ((ln & 0x3f) << 8) | d[o + 1]
            if not jumped:
                ret = o + 2
                jumped = True
            o = ptr
            continue
        labels.append(d[o + 1:o + 1 + ln].decode('utf8', 'replace'))
        o += 1 + ln
    return '.'.join(labels), (ret if jumped else o)


def parse(d):
    qd, an, ns, ar = struct.unpack('>HHHH', d[4:12])
    o = 12
    for _ in range(qd):
        _, o = read_name(d, o)
        o += 4
    for section, count in (('AN', an), ('NS', ns), ('AR', ar)):
        for _ in range(count):
            name, o = read_name(d, o)
            rtype, rclass, ttl, rdlen = struct.unpack('>HHIH', d[o:o + 10])
            o += 10
            rdata = d[o:o + rdlen]
            if rtype == 1 and rdlen == 4:
                val = '.'.join(map(str, rdata))
            elif rtype == 28:
                val = binascii.hexlify(rdata).decode()
            elif rtype == 12:
                val = read_name(d, o)[0]
            elif rtype == 33 and rdlen >= 6:
                prio, _, port = struct.unpack('>HHH', rdata[:6])
                target = read_name(d, o + 6)[0]
                val = f'port={port} target={target} prio={prio}'
            elif rtype == 16:
                val = ' | '.join(x.decode('utf8', 'replace') for x in rdata.split(b'\x00') if x)
            else:
                val = rdata[:48].hex()
            yield section, name, rtype, ttl, val
            o += rdlen


TYPES = {1: 'A', 12: 'PTR', 16: 'TXT', 28: 'AAAA', 33: 'SRV'}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('-i', '--interface', default='yltap0')
    ap.add_argument('-w', '--wait', type=float, default=5.0)
    a = ap.parse_args()

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.setsockopt(socket.SOL_SOCKET, SO_BINDTODEVICE, (a.interface + '\0').encode())
    except PermissionError as e:
        sys.exit(f'cannot bind to {a.interface}: {e} (try sudo)')
    s.settimeout(1)

    for name in (SERVICE, '_services._dns-sd._udp.local'):
        pkt = struct.pack('>HHHHHH', 0, 0, 1, 0, 0, 0) + encode_name(name) + struct.pack('>HH', 12, 1)
        s.sendto(pkt, MDNS)
        print(f'-> query {name}')

    seen = set()
    end = time.time() + a.wait
    while time.time() < end:
        r, _, _ = select.select([s], [], [], 0.5)
        if not r:
            continue
        data, addr = s.recvfrom(9000)
        for section, name, rtype, ttl, val in parse(data):
            key = (section, name, rtype, val)
            if key in seen:
                continue
            seen.add(key)
            print(f'{addr[0]:>15} {section} {TYPES.get(rtype, str(rtype)):5} {name:45} ttl={ttl:<4} {val}')


if __name__ == '__main__':
    main()
