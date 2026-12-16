#!/bin/bash
# Build every package that has an 'ota' marker file into $1 with plain dpkg-deb.
# These packages are Architecture: all, so no OSMC toolchain is needed.
set -e
out=$(realpath -m "${1:-out}")
mkdir -p "$out"
for marker in package/*/ota; do
	pkg=$(dirname "$marker")
	name=$(basename "$pkg")
	tmp=$(mktemp -d)
	cp -a "$pkg/files/." "$tmp/"
	sed -i '/^#/d' "$tmp/DEBIAN/control"
	# every release must sort newer than the last, or apt skips the reinstall
	sed -i "s/^Version: \(.*\)/Version: \1+ota${GITHUB_RUN_NUMBER:-0}/" "$tmp/DEBIAN/control"
	[ -f "$pkg/prebuild.sh" ] && bash "$pkg/prebuild.sh" "$tmp"
	find "$tmp/DEBIAN" -type f \( -name 'pre*' -o -name 'post*' \) -exec chmod 755 {} +
	find "$tmp" -path '*/bin/*' -type f -exec chmod 755 {} +
	rm -f "$tmp/DEBIAN/debian-binary"
	dpkg-deb --root-owner-group -Zxz -b "$tmp" "$out/$name.deb"
	rm -rf "$tmp"
done
cd "$out" && sha256sum *.deb > SHA256SUMS
