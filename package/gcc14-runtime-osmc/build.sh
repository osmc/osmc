# (c) 2014-2026 Sam Nazarko
# email@samnazarko.co.uk

#!/bin/bash

. ../common.sh

# Build in native environment
build_in_env "${1}" $(pwd) "gcc14-runtime-osmc"
build_return=$?
if [ $build_return == 99 ]
then
	echo -e "Packaging GCC 14's C++ runtime"
	out=$(pwd)/files
	if [ -d files/usr ]; then rm -rf files/usr; fi
	sed '/Package/d' -i files/DEBIAN/control
	echo "Package: ${1}-gcc14-runtime-osmc" >> files/DEBIAN/control
	GXX="/opt/osmc-gcc14/bin/g++"
	if [ ! -x "${GXX}" ] || [ "$(${GXX} -dumpfullversion | cut -d. -f1)" != "14" ]; then echo "GCC 14 is not installed in the toolchain at /opt/osmc-gcc14" && exit 1; fi
	LIBSTDCXX=$(${GXX} -print-file-name=libstdc++.so.6)
	if [ ! -e "${LIBSTDCXX}" ]; then echo "Can't find GCC 14's libstdc++" && exit 1; fi
	LIBDIR=$(dirname "${LIBSTDCXX}")
	mkdir -p ${out}/usr/osmc/lib
	for lib in libstdc++.so.6 libgcc_s.so.1 libatomic.so.1
	do
		for f in ${LIBDIR}/${lib}*
		do
			if [ ! -e "$f" ]; then echo "Can't find ${lib} in ${LIBDIR}" && exit 1; fi
			case "$f" in *-gdb.py) continue ;; esac
			cp -a "$f" ${out}/usr/osmc/lib/
		done
	done
	fix_arch_ctl "files/DEBIAN/control"
	dpkg_build files ${1}-gcc14-runtime-osmc.deb
	build_return=$?
fi
teardown_env "${1}"
exit $build_return
