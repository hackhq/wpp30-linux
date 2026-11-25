#!/usr/bin/env python3
"""Watch the Yealink pod's USB personality: interface count, power state, v4l2 nodes.

Optionally grab a frame the instant a `Yealink` video4linux node appears -- the pod only
exposes its camera for ~5 s, so the grabber waits ~600 ms (for udev's uaccess ACL) and then
fires ffmpeg straight away.

    python3 ylwatch.py                # watch until Ctrl-C
    python3 ylwatch.py --grab         # also try to capture /tmp/yl_frame_*.png
    python3 ylwatch.py --seconds 90   # stop after 90 s

Exit summary is printed on Ctrl-C.
"""
import argparse, glob, os, subprocess, sys, time

VID, PID = '6993', 'b090'
MAGIC = 0.1


def rd(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return ''


def pod_dir():
    for d in glob.glob('/sys/bus/usb/devices/*'):
        if rd(d + '/idVendor') == VID and rd(d + '/idProduct') == PID:
            return d
    return None


def yealink_nodes():
    out = []
    for v in glob.glob('/dev/video*'):
        name = rd(f'/sys/class/video4linux/{os.path.basename(v)}/name')
        if 'Yealink' in name:
            out.append((v, name))
    return out


def grab(nodes):
    for v, name in nodes:
        time.sleep(0.6)  # let udev apply the uaccess ACL
        if not os.path.exists(v):
            print(f"     {v} ({name}) vanished before grab")
            continue
        out = f'/tmp/yl_frame_{os.path.basename(v)}.png'
        cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'warning', '-f', 'v4l2',
               '-i', v, '-frames:v', '1', '-y', out]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        size = os.path.getsize(out) if os.path.exists(out) else 0
        print(f"     {v} ({name}): ffmpeg rc={r.returncode} -> {out} ({size} bytes)")
        if r.stderr.strip():
            print('       ' + r.stderr.strip().replace('\n', '\n       '))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--grab', action='store_true', help='grab a frame when a Yealink camera node appears')
    ap.add_argument('--seconds', type=float, default=0, help='stop after N seconds (0 = forever)')
    a = ap.parse_args()

    t0 = time.time()
    prev = None
    seen_ifaces = []
    grabbed = False
    print("watching for 6993:b090 (Ctrl-C to stop)")
    try:
        while True:
            now = time.time() - t0
            if a.seconds and now > a.seconds:
                break
            d = pod_dir()
            if d:
                nif = rd(d + '/bNumInterfaces')
                state = (rd(d + '/devnum'), nif)
                if state != prev:
                    prev = state
                    seen_ifaces.append((round(now, 2), nif))
                    print(f"  [{now:7.2f}s] IF={nif:<3} dev={state[0]:<4} "
                          f"ctrl={rd(d+'/power/control'):<4} run={rd(d+'/power/runtime_status'):<6} "
                          f"delay={rd(d+'/power/autosuspend_delay_ms')}")
                if a.grab and not grabbed:
                    nodes = yealink_nodes()
                    if nodes:
                        print(f"  [{now:7.2f}s] Yealink camera node(s): "
                              f"{', '.join(v for v, _ in nodes)} - grabbing")
                        grab(nodes)
                        grabbed = True
            else:
                if prev is not None:
                    print(f"  [{now:7.2f}s] pod gone")
                prev = None
            time.sleep(MAGIC)
    except KeyboardInterrupt:
        print("\ninterrupted")
    print("\ninterface-count timeline:", seen_ifaces)
    print("dock mode (>6 interfaces) seen:", any(int(n or 0) > 6 for _, n in seen_ifaces))


if __name__ == '__main__':
    sys.exit(main())
