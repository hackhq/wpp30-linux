#!/usr/bin/env python3
"""Talk the Yealink "gadget" protocol (HID report 0x01) to a WPP30 pod over hidraw.

Frame (1024-byte HID report on interface 1, EP 0x02 OUT / 0x82 IN), recovered from the Windows
capture and from libgadget.dylib:

    +0x00 u8   0x01            report id
    +0x01 u8   type            command / event class
    +0x02 u16  sid             request sequence id (echoed in the reply)
    +0x04 u32  0x118           length
    +0x08 u16  0x118           length
    +0x0a u16  flags           0 in requests, 0x20 set in replies
    +0x0c u32  result/handle
    +0x10 ...  payload

Types used here: 0x1e sysinfo, 0x33 byodmode_get, 0x32 byodmode_set, 0x64 event (pod -> host;
event id at +0x10, 0x32..0x35 are BYOD-mode events).

Subcommands:
    info            sysinfo handshake (read-only)
    byod-get        query BYOD mode (read-only)
    byod-set N      set BYOD mode to N  (CHANGES POD STATE)
    listen [SEC]    print pod events for SEC seconds (default 15)
    conf            read net.cfg and host.conf over the report-0xc8 channel (read-only)
    probe           info + byod-get + listen 10   (read-only)

Needs read/write access to the pod's hidraw node (run with sudo, or add a udev rule).
"""
import glob, os, select, struct, sys, time

VID, PID = '6993', 'b090'
REPORT_LEN = 1024
EVENTS = {0x32: 'BYODMODE open', 0x33: 'BYODMODE closed',
          0x34: 'BYODMODE 0x34 (disabled?)', 0x35: 'BYODMODE unsupported (casting USB mode)',
          0x00: 'SYS_READY', 0x01: 'SYS_REBOOTING', 0x0a: 'NET_DISCONNECT', 0x0b: 'NET_CONNECTED'}


def usb_state():
    """(sysfs path, bNumInterfaces) of the pod, or (None, 0)."""
    for d in glob.glob('/sys/bus/usb/devices/*'):
        try:
            if open(d + '/idVendor').read().strip() == VID and \
               open(d + '/idProduct').read().strip() == PID:
                return d, int(open(d + '/bNumInterfaces').read())
        except OSError:
            continue
    return None, 0


def mode_name(nif):
    return {0: 'absent', 6: 'casting', 11: 'DOCK'}.get(nif, f'{nif} interfaces')


def find_hidraw():
    """hidraw node of the pod's interface 1 (the one with the vendor collections)."""
    for h in sorted(glob.glob('/sys/class/hidraw/hidraw*')):
        real = os.path.realpath(h + '/device')
        try:
            uevent = open(real + '/uevent').read().upper()
        except OSError:
            continue
        if f'0000{VID.upper()}:0000{PID.upper()}' in uevent and ':1.1/' in real + '/':
            return '/dev/' + os.path.basename(h)
    return None


class Pod:
    def __init__(self):
        self.sid = 0
        self.fd = None
        self.open()

    def open(self):
        node = find_hidraw()
        if not node:
            sys.exit('pod hidraw node (6993:b090 interface 1) not found - is it plugged in?')
        try:
            self.fd = os.open(node, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError:
            sys.exit(f'no access to {node} - run with sudo')
        print(f'[{stamp()}] opened {node}  ({mode_name(usb_state()[1])})')

    def send(self, typ, payload=b''):
        self.sid = (self.sid + 1) & 0xffff
        hdr = struct.pack('<BBHIHHI', 0x01, typ, self.sid, 0x118, 0x118, 0, 0)
        frame = (hdr + payload).ljust(REPORT_LEN, b'\0')
        os.write(self.fd, frame)
        print(f'[{stamp()}] > type={typ:#04x} sid={self.sid} {frame[:0x20].hex()}')
        return self.sid

    def recv(self, timeout):
        """Yield report-0x01 frames until timeout or device loss."""
        end = time.time() + timeout
        while True:
            left = end - time.time()
            if left <= 0:
                return
            r, _, _ = select.select([self.fd], [], [], min(left, 0.5))
            if not r:
                continue
            try:
                data = os.read(self.fd, REPORT_LEN + 1)
            except OSError as e:
                print(f'[{stamp()}] hidraw read failed ({e.strerror}) - pod re-enumerated? '
                      f'now: {mode_name(usb_state()[1])}')
                return
            if data and data[0] == 0x01:
                yield data

    def request(self, typ, payload=b'', timeout=2.0, dump=0x40):
        sid = self.send(typ, payload)
        for f in self.recv(timeout):
            show(f, dump)
            if f[1] == typ and struct.unpack('<H', f[2:4])[0] == sid:
                return f
        print(f'[{stamp()}] (no reply to type {typ:#04x})')
        return None


def c8_call(p, cmd, body, timeout=2.0):
    """One request on the report-0xc8 channel; returns the reassembled reply (after cmd+tag)."""
    tag = int(time.time() * 1000) & 0x7fff
    msg = struct.pack('<HH', cmd, tag) + body
    os.write(p.fd, (b'\xc8\x13' + struct.pack('<H', len(msg)) + msg).ljust(REPORT_LEN, b'\0'))
    buf, end = None, time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([p.fd], [], [], 0.3)
        if not r:
            continue
        f = os.read(p.fd, REPORT_LEN + 1)
        if not f or f[0] != 0xc8:
            continue
        if f[1] & 1:
            buf = b''
        if buf is None:
            continue
        upto = struct.unpack('<H', f[2:4])[0]
        buf += f[4:4 + (upto - len(buf))]
        if f[1] & 2:
            if struct.unpack('<HH', buf[:4]) == (cmd, tag):
                return buf[4:]
            buf = None
    return None


def c8_read_file(p, name, file_id):
    """Read one of the config files the vendor client reads at start-up (net.cfg / host.conf)."""
    r = c8_call(p, 0x0280, struct.pack('<III', 0x90, file_id, 0) + name.encode().ljust(0x90, b'\0'))
    if not r or len(r) < 12:
        print(f'  {name}: open failed ({r.hex() if r else "no reply"})')
        return None
    _, handle, size = struct.unpack('<III', r[:12])
    data = c8_call(p, 0x0281, struct.pack('<III', 0, handle, 0))
    c8_call(p, 0x0282, struct.pack('<III', 0, handle, 0))
    if data is None:
        print(f'  {name}: read failed')
        return None
    return data[12:12 + size].decode('utf-8', 'replace')


def cmd_conf(p):
    for name, fid in (('net.cfg', 0x0c), ('host.conf', 0x0d)):
        txt = c8_read_file(p, name, fid)
        if txt is not None:
            print(f'--- {name} ---\n{txt.rstrip()}')


def stamp():
    return time.strftime('%H:%M:%S') + f'.{int(time.time() * 1000) % 1000:03d}'


def show(f, dump=0x40):
    typ, sid = f[1], struct.unpack('<H', f[2:4])[0]
    flags, res = struct.unpack('<HI', f[0x0a:0x10])
    note = ''
    if typ == 0x64:
        ev = struct.unpack('<I', f[0x10:0x14])[0]
        note = f'  EVENT {ev:#x} {EVENTS.get(ev, "")}'
    print(f'[{stamp()}] < type={typ:#04x} sid={sid} flags={flags:#x} res={res:#x}{note}')
    body = f[:dump]
    for o in range(0, len(body), 32):
        chunk = body[o:o + 32]
        txt = ''.join(chr(c) if 32 <= c < 127 else '.' for c in chunk)
        print(f'      {o:04x} {chunk.hex()}  {txt}')


def cmd_info(p):
    # payload as sent by the Windows client: 00 00 00 3c "1.3.1.69"
    p.request(0x1e, b'\x00\x00\x00\x3c' + b'1.3.1.69', dump=0xc0)


def cmd_byod_get(p):
    p.request(0x33)


def cmd_byod_set(p, state):
    p.request(0x32, struct.pack('<I', state))


def cmd_listen(p, secs):
    print(f'[{stamp()}] listening {secs}s ...')
    last = usb_state()[1]
    end = time.time() + secs
    while time.time() < end:
        for f in p.recv(1.0):
            show(f)
        nif = usb_state()[1]
        if nif != last:
            print(f'[{stamp()}] USB personality: {mode_name(last)} -> {mode_name(nif)}')
            last = nif
            if nif:
                time.sleep(0.8)
                try:
                    os.close(p.fd)
                except OSError:
                    pass
                p.open()


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'):
        print(__doc__)
        return 0
    p = Pod()
    if a[0] == 'info':
        cmd_info(p)
    elif a[0] == 'byod-get':
        cmd_byod_get(p)
    elif a[0] == 'byod-set':
        cmd_byod_set(p, int(a[1], 0))
        cmd_listen(p, 20)
    elif a[0] == 'listen':
        cmd_listen(p, int(a[1]) if len(a) > 1 else 15)
    elif a[0] == 'conf':
        cmd_conf(p)
    elif a[0] == 'probe':
        cmd_info(p)
        cmd_byod_get(p)
        cmd_listen(p, 10)
    else:
        sys.exit(f'unknown command {a[0]!r}')
    print(f'[{stamp()}] done - pod is {mode_name(usb_state()[1])}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
