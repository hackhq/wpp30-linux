#!/usr/bin/env python3
"""Redact device-identifying data from captured logs/text before publishing.

Replaces, by default:
  * the pod serial number(s)              -> SN-REDACTED
  * MAC addresses (12 hex / colon form)   -> MAC-REDACTED
  * the pod's mDNS hostname(s)            -> WPP30-REDACTED
  * local hostname/user of the test rig   -> linux-host

Usage:
    python3 redact.py < file.log > file.redacted.log
    python3 redact.py --extra "mysecret" --extra "192.168.1.50" < in.txt

Extend the list with --extra, or edit DEFAULTS below. Always eyeball the output before pushing:
USB captures contain descriptors with iSerialNumber, and mDNS TXT records contain MAC/IP/serial.
"""
import argparse, re, sys

DEFAULTS = [
    r'\b\d{6}[A-Z]\d{6,12}\b',                 # Yealink-style serial: 123456A789012345
    r'\b[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}\b',  # aa:bb:cc:dd:ee:ff
    r'\b[0-9a-fA-F]{12}\b',                    # aabbccddeeff (as seen in TXT mac=)
    r'\bWPP\d{2}[-_][0-9a-fA-F]{12}\b',        # WPP30-XXXXXXXXXXXX
    r'\b\d+@WPP\d{2}_[0-9a-fA-F]{12}\b',       # 1234567@WPP30_aabbccddeeff
    r'\btkn-[A-Za-z0-9-]+\b',                  # test-rig hostname
    r'\bxezpeleta\b',                          # test-rig user
]

REPLACEMENTS = ['SN-REDACTED', 'MAC-REDACTED', 'MAC-REDACTED', 'WPP30-REDACTED',
                'WPP30-USER-REDACTED', 'linux-host', 'user']


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--extra', action='append', default=[], help='extra literal to redact')
    ap.add_argument('--check', action='store_true', help='only report matches, exit 1 if any')
    a = ap.parse_args()

    data = sys.stdin.read()
    hits = []
    for pat, rep in zip(DEFAULTS, REPLACEMENTS):
        found = re.findall(pat, data)
        if found:
            hits.append((pat, len(found)))
            data = re.sub(pat, rep, data)
    for lit in a.extra:
        n = data.count(lit)
        if n:
            hits.append((lit, n))
            data = data.replace(lit, 'REDACTED')

    for pat, n in hits:
        print(f'# redacted {n:4}x {pat}', file=sys.stderr)
    if a.check:
        return 1 if hits else 0
    sys.stdout.write(data)
    return 0


if __name__ == '__main__':
    sys.exit(main())
