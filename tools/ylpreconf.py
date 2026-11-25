#!/usr/bin/env python3
"""Experiment (needs root): enumerate the WPP30 the way Windows does.

Windows fetches the MS OS 2.0 descriptor set *before* SET_CONFIGURATION on every enumeration.
Linux cannot do that from user space once the kernel has configured the device, so this tool:

  1. sets authorized_default=0 on the pod's root hub (new devices stay unconfigured),
  2. triggers the pod's casting -> dock switch (MS OS 2.0 request),
  3. when the pod re-appears unconfigured, sends the MS OS 2.0 request, then authorizes it
     (which makes the kernel send SET_CONFIGURATION),
  4. watches whether dock mode survives, and always restores authorized_default.

    sudo python3 tools/ylpreconf.py [--watch 30]
"""
import argparse, glob, os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ylhold

MSOS2 = ylhold.REQUESTS['msos2']
stamp = ylhold.stamp


def pod_raw():
    """(sysfs dir, node, devnum, wTotalLength of config 0, authorized) or None."""
    for d in glob.glob('/sys/bus/usb/devices/*'):
        try:
            if open(d + '/idVendor').read().strip() != ylhold.VID or \
               open(d + '/idProduct').read().strip() != ylhold.PID:
                continue
            bus, dev = int(open(d + '/busnum').read()), int(open(d + '/devnum').read())
            desc = open(d + '/descriptors', 'rb').read()
            total = struct.unpack('<H', desc[20:22])[0] if len(desc) >= 22 else 0
            auth = open(d + '/authorized').read().strip() == '1'
            return d, f'/dev/bus/usb/{bus:03d}/{dev:03d}', dev, total, auth
        except (OSError, ValueError):
            continue
    return None


def mode(total):
    return {220: 'casting', 658: 'DOCK'}.get(total, f'config {total} B')


def log(msg):
    print(f'[{stamp()}] {msg}', flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--watch', type=float, default=30)
    a = ap.parse_args()
    if os.geteuid() != 0:
        sys.exit('needs root (writes sysfs authorized attributes)')
    pod = pod_raw()
    if not pod:
        sys.exit('pod not found')
    hub = os.path.join('/sys/bus/usb/devices', 'usb' + open(pod[0] + '/busnum').read().strip())
    auth_default = hub + '/authorized_default'
    saved = open(auth_default).read().strip()
    log(f'pod is {mode(pod[3])}; {auth_default} was {saved}')
    try:
        open(auth_default, 'w').write('0')
        if pod[3] != 658:
            ylhold.control(pod[1], *MSOS2)
            log('casting: sent MS OS 2.0 request, waiting for re-enumeration')
        old = pod[2]
        end = time.time() + 25
        while time.time() < end:
            pod = pod_raw()
            if pod and pod[2] != old:
                break
            time.sleep(0.02)
        else:
            sys.exit('pod did not re-enumerate')
        t0 = time.time()
        log(f'pod re-appeared: devnum {pod[2]} {mode(pod[3])} authorized={pod[4]}')
        try:
            n = len(ylhold.control(pod[1], *MSOS2))
            log(f'pre-configuration MS OS 2.0 request: {n} bytes')
        except OSError as e:
            log(f'pre-configuration MS OS 2.0 request FAILED: {e}')
        open(pod[0] + '/authorized', 'w').write('1')
        log('authorized (kernel sends SET_CONFIGURATION now)')
        open(auth_default, 'w').write(saved)
        dev = pod[2]
        while time.time() - t0 < a.watch:
            pod = pod_raw()
            if not pod or pod[2] != dev:
                log(f'dock LOST after {time.time() - t0:.1f}s '
                    f'(now: {mode(pod[3]) if pod else "absent"})')
                break
            time.sleep(0.1)
        else:
            log(f'RESULT: still {mode(pod[3])} after {a.watch:.0f}s')
    finally:
        open(auth_default, 'w').write(saved)
        pod = pod_raw()
        if pod and not pod[4]:
            open(pod[0] + '/authorized', 'w').write('1')
        log(f'restored {auth_default}={saved}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
