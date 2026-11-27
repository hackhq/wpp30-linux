#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build an unsigned APT repository tree from a directory of .deb files.

    make-apt-repo.py <debs-dir> <out-dir>

Layout written under <out-dir>:
    pool/main/*.deb
    dists/stable/main/binary-<arch>/Packages[.gz]
    dists/stable/Release

All packages here are "Architecture: all", so the same index is published for every listed
architecture. Signing (InRelease, Release.gpg) is done by publish-site.sh.
"""
import email.utils, gzip, hashlib, os, shutil, subprocess, sys

SUITE = 'stable'
COMPONENT = 'main'
ARCHES = ['amd64', 'arm64', 'armhf', 'i386', 'riscv64']


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    debs, out = sys.argv[1], os.path.abspath(sys.argv[2])
    pool = os.path.join(out, 'pool', COMPONENT)
    os.makedirs(pool, exist_ok=True)
    names = sorted(f for f in os.listdir(debs) if f.endswith('.deb'))
    if not names:
        sys.exit(f'no .deb files in {debs}')
    for f in names:
        shutil.copy2(os.path.join(debs, f), pool)

    packages = subprocess.run(['dpkg-scanpackages', '--multiversion', 'pool'], cwd=out,
                              check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL).stdout
    dist = os.path.join(out, 'dists', SUITE)
    entries = []
    for arch in ARCHES:
        rel = f'{COMPONENT}/binary-{arch}'
        os.makedirs(os.path.join(dist, rel), exist_ok=True)
        for name, data in (('Packages', packages),
                           ('Packages.gz', gzip.compress(packages, mtime=0))):
            with open(os.path.join(dist, rel, name), 'wb') as f:
                f.write(data)
            entries.append((hashlib.sha256(data).hexdigest(), len(data), f'{rel}/{name}'))

    lines = [
        'Origin: wpp30-linux',
        'Label: wpp30-linux',
        f'Suite: {SUITE}',
        f'Codename: {SUITE}',
        f'Architectures: {" ".join(ARCHES)}',
        f'Components: {COMPONENT}',
        'Description: Yealink WPP30 BYOD on Linux (unofficial)',
        f'Date: {email.utils.formatdate(usegmt=True)}',
        'SHA256:',
    ] + [f' {digest} {size} {path}' for digest, size, path in entries]
    with open(os.path.join(dist, 'Release'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print(f'{len(names)} packages -> {out}')


if __name__ == '__main__':
    main()
