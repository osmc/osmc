#!/bin/bash
# Build every package that has an 'ota' marker file into $1 with plain dpkg-deb.
# These packages are Architecture: all, so no OSMC toolchain is needed.
# Needs full git history (fetch-depth: 0) to date each package's last change.
set -e
out=$(realpath -m "${1:-out}")
mkdir -p "$out"
: > "$out/MANIFEST"
for marker in package/*/ota; do
	pkg=$(dirname "$marker")
	name=$(basename "$pkg")
	tmp=$(mktemp -d)
	cp -a "$pkg/files/." "$tmp/"
	sed -i '/^#/d' "$tmp/DEBIAN/control"
	# The version only moves when the package does: its last commit time, or the
	# build time for packages generated at build (prebuild.sh), so the device
	# skips packages that did not change.
	if [ -f "$pkg/prebuild.sh" ]; then
		stamp=$(date -u +%Y%m%d%H%M)
	else
		stamp=$(TZ=UTC git log -1 --format=%cd --date=format-local:%Y%m%d%H%M -- "$pkg")
	fi
	sed -i "s/^Version: \(.*\)/Version: \1+ota${stamp:-0}/" "$tmp/DEBIAN/control"
	[ -f "$pkg/prebuild.sh" ] && bash "$pkg/prebuild.sh" "$tmp"
	find "$tmp/DEBIAN" -type f \( -name 'pre*' -o -name 'post*' \) -exec chmod 755 {} +
	find "$tmp" -path '*/bin/*' -type f -exec chmod 755 {} +
	rm -f "$tmp/DEBIAN/debian-binary"
	dpkg-deb --root-owner-group -Zxz -b "$tmp" "$out/$name.deb"
	echo "$name.deb $(dpkg-deb -f "$out/$name.deb" Package) $(dpkg-deb -f "$out/$name.deb" Version)" >> "$out/MANIFEST"
	rm -rf "$tmp"
done
cd "$out" && sha256sum *.deb MANIFEST > SHA256SUMS
