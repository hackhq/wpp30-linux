#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the project website and the signed APT repository, and publish them to GitHub Pages
# (branch gh-pages, replaced by a single fresh commit each time).
#
#   ./packaging/publish-site.sh            build into build/site and publish
#   ./packaging/publish-site.sh --no-push  build only (inspect build/site)
#
# The APT repository contains the .deb files of every GitHub release, downloaded with gh, so
# what apt installs is byte-for-byte what the release pages offer.
#
# Signing key: a dedicated GnuPG home, by default ~/.local/share/wpp30-linux/gnupg
# (override with WPP30_GNUPGHOME). Keep a backup of that directory: without the key the
# repository cannot be updated for existing users.
set -eu
cd "$(dirname "$0")/.."
GNUPGHOME="${WPP30_GNUPGHOME:-$HOME/.local/share/wpp30-linux/gnupg}"
export GNUPGHOME
OUT=build/site
DEBS=build/release-debs

slug=$(gh repo view --json nameWithOwner -q .nameWithOwner)
owner=${slug%/*}; repo=${slug#*/}
base="https://$owner.github.io/$repo"
version=$(gh release view --json tagName -q .tagName | sed 's/^v//')
[ -d "$GNUPGHOME" ] || { echo "signing key not found in $GNUPGHOME" >&2; exit 1; }
keyid=$(gpg --batch --list-secret-keys --with-colons | awk -F: '/^fpr/ {print $10; exit}')

rm -rf "$OUT" "$DEBS"
mkdir -p "$OUT" "$DEBS"
for tag in $(gh release list --json tagName -q '.[].tagName'); do
    gh release download "$tag" --pattern '*.deb' --dir "$DEBS" --clobber
done

# website
cp -a site/. "$OUT/"
sed -i -e "s|{{BASE_URL}}|$base|g" -e "s|{{REPO_URL}}|https://github.com/$slug|g" \
       -e "s|{{VERSION}}|$version|g" "$OUT/index.html"
touch "$OUT/.nojekyll"
gpg --batch --armor --export "$keyid" > "$OUT/wpp30-linux.asc"

# APT repository
python3 packaging/make-apt-repo.py "$DEBS" "$OUT/apt"
dist="$OUT/apt/dists/stable"
gpg --batch --yes --local-user "$keyid" --clearsign --output "$dist/InRelease" "$dist/Release"
gpg --batch --yes --local-user "$keyid" --armor --detach-sign --output "$dist/Release.gpg" "$dist/Release"
echo "built $OUT for $base (latest release $version, key $keyid)"

[ "${1:-}" = "--no-push" ] && exit 0

# publish: one fresh commit on gh-pages
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp -a "$OUT/." "$tmp/"
git -C "$tmp" init -q -b gh-pages
git -C "$tmp" add -A
git -C "$tmp" -c user.name="$(git config user.name)" -c user.email="$(git config user.email)" \
    commit -q -m "Publish site and APT repository ($version)"
git -C "$tmp" push -q -f "$(git remote get-url origin)" gh-pages
echo "published to $base"
