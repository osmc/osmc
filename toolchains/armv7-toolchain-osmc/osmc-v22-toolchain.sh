#!/bin/bash
# Kodi v22 bring-up on Bullseye: GCC 14 and CMake 3.31 for the armv7 toolchain chroot.
# Temporary and not part of OSMC's build system.
#
# Copy it to /opt/osmc-tc/armv7-toolchain-osmc/root and run it inside the chroot, as root:
#   chroot /opt/osmc-tc/armv7-toolchain-osmc /bin/bash /root/osmc-v22-toolchain.sh <command>
#   install     build GCC 14 and CMake 3.31 (once), then make them the defaults
#   deactivate  go back to Bullseye's GCC 10 and CMake 3.18, keeping the builds
#   remove      deactivate and delete the builds
#   status      show which compiler and CMake builds will use

GCC_VERSION="14.2.0"
CMAKE_VERSION="3.31.12"
# Unmodified GCC and CMake release tarballs, downloaded only from OSMC's server and checked against these checksums
SOURCE_URL="https://download.osmc.tv/toolchain/newchain-bullseye-to-trixie"
GCC_SHA256="a7b39bc69cbf9e25826c5a60ab26477001f7c08d85cec04bc0e29cabed6f3cc9"
CMAKE_SHA256="5f3fd5a54dfa65602bdbed64f981a72673cc19f2d304cc2955cf0dfa0cfd8272"
GCC_PREFIX="/opt/osmc-gcc14"
CMAKE_PREFIX="/opt/osmc-cmake"
RUNTIME_DIR="/usr/osmc/lib"
LINK_DIR="/usr/local/bin"
WORK_DIR="/root/osmc-v22-toolchain"
MANIFEST="/opt/osmc-v22-toolchain.manifest"
JOBS=$(nproc)

# <name in LINK_DIR>:<program in the prefix's bin>
GCC_LINKS="cc:gcc c++:g++ gcc:gcc g++:g++ cpp:cpp gcc-ar:gcc-ar gcc-nm:gcc-nm gcc-ranlib:gcc-ranlib"
CMAKE_LINKS="cmake:cmake ctest:ctest cpack:cpack"
RUNTIME_LIBS="libstdc++.so.6 libgcc_s.so.1 libatomic.so.1"

die() { echo "Error: $*" >&2; exit 1; }

# fetch <file> <sha256>: keep a copy that matches, otherwise download it from OSMC's server
fetch()
{
	if [ -f "$1" ] && echo "$2  $1" | sha256sum -c --quiet - >/dev/null 2>&1; then return 0; fi
	rm -f "$1"
	wget -O "$1" "${SOURCE_URL}/$1" || { rm -f "$1"; die "couldn't download $1 from ${SOURCE_URL}"; }
	echo "$2  $1" | sha256sum -c --quiet - || { rm -f "$1"; die "$1 from ${SOURCE_URL} doesn't match its checksum"; }
}

check_env()
{
	[ "$(id -u)" == 0 ] || die "run as root"
	ischroot
	[ $? != 1 ] || die "run this inside the toolchain chroot: chroot /opt/osmc-tc/armv7-toolchain-osmc /bin/bash /root/osmc-v22-toolchain.sh <command>"
	[ "$(dpkg --print-architecture)" == "armhf" ] || die "this is for the armhf (armv7) toolchain"
}

build_gcc()
{
	if [ -x ${GCC_PREFIX}/bin/gcc ] && [ "$(${GCC_PREFIX}/bin/gcc -dumpfullversion)" == "${GCC_VERSION}" ] \
		&& ${GCC_PREFIX}/bin/gcc -v 2>&1 | grep -q -- "--enable-linker-build-id"
	then
		echo "GCC ${GCC_VERSION} is already built"; return
	fi
	apt-get install -y build-essential wget ca-certificates xz-utils libgmp-dev libmpfr-dev libmpc-dev zlib1g-dev || die "apt-get failed"
	mkdir -p ${WORK_DIR} && cd ${WORK_DIR} || die "can't use ${WORK_DIR}"
	fetch gcc-${GCC_VERSION}.tar.xz ${GCC_SHA256}
	rm -rf gcc-${GCC_VERSION} gcc-build && tar xf gcc-${GCC_VERSION}.tar.xz && mkdir gcc-build && cd gcc-build || die "extract failed"
	# Bullseye's gcc-10 builds it (not whatever cc is in PATH). Same armhf defaults as gcc-10.
	# libgomp and libitm are left out so nothing can need newer copies than Bullseye ships.
	# Like Debian's GCC, give every binary a build ID: the debug packages are found by it.
	CC=/usr/bin/gcc CXX=/usr/bin/g++ CFLAGS="-O2" CXXFLAGS="-O2" \
	../gcc-${GCC_VERSION}/configure \
		--prefix=${GCC_PREFIX} \
		--build=arm-linux-gnueabihf --host=arm-linux-gnueabihf --target=arm-linux-gnueabihf \
		--with-pkgversion="OSMC v22 bring-up" \
		--enable-languages=c,c++ --disable-multilib --enable-multiarch \
		--with-arch=armv7-a --with-fpu=vfpv3-d16 --with-float=hard --with-mode=thumb \
		--enable-default-pie --enable-linker-build-id --enable-threads=posix --with-system-zlib --without-isl \
		--enable-checking=release --disable-bootstrap --disable-nls \
		--disable-libsanitizer --disable-libgomp --disable-libitm || die "GCC configure failed"
	make -j${JOBS} || die "GCC build failed"
	make install-strip || die "GCC install failed"
	cd / && rm -rf ${WORK_DIR}/gcc-${GCC_VERSION} ${WORK_DIR}/gcc-build
}

build_cmake()
{
	if [ -x ${CMAKE_PREFIX}/bin/cmake ] && ${CMAKE_PREFIX}/bin/cmake --version | grep -q "version ${CMAKE_VERSION}$"
	then
		echo "CMake ${CMAKE_VERSION} is already built"; return
	fi
	apt-get install -y build-essential wget libcurl4-openssl-dev libssl-dev ca-certificates || die "apt-get failed"
	mkdir -p ${WORK_DIR} && cd ${WORK_DIR} || die "can't use ${WORK_DIR}"
	fetch cmake-${CMAKE_VERSION}.tar.gz ${CMAKE_SHA256}
	rm -rf cmake-${CMAKE_VERSION} && tar xf cmake-${CMAKE_VERSION}.tar.gz && cd cmake-${CMAKE_VERSION} || die "extract failed"
	# Built with gcc-10 so it runs without the new runtime. System curl for HTTPS: Kodi downloads
	# its internal dependencies over HTTPS.
	CC=/usr/bin/gcc CXX=/usr/bin/g++ ./bootstrap --prefix=${CMAKE_PREFIX} --parallel=${JOBS} --system-curl --no-qt-gui \
		-- -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF || die "CMake bootstrap failed"
	make -j${JOBS} || die "CMake build failed"
	make install || die "CMake install failed"
	rm -rf ${CMAKE_PREFIX}/doc
	cd / && rm -rf ${WORK_DIR}/cmake-${CMAKE_VERSION}
}

record() { echo "$1" >> ${MANIFEST}; }

add_link()
{
	[ -x "$1" ] || die "$1 is missing"
	if [ -e "$2" ] && [ ! -L "$2" ]; then die "$2 exists and is not a symlink"; fi
	ln -sfn "$1" "$2" && record "$2"
}

activate()
{
	# Versioned sonames only: builds put /usr/osmc/lib on LD_LIBRARY_PATH and Kodi's rpath,
	# but also use -L/usr/osmc/lib, which must not find an unversioned libstdc++.so
	local libdir
	libdir=$(dirname "$(${GCC_PREFIX}/bin/g++ -print-file-name=libstdc++.so.6)")
	mkdir -p ${RUNTIME_DIR}
	for lib in ${RUNTIME_LIBS}
	do
		for f in ${libdir}/${lib}*
		do
			[ -e "$f" ] || die "can't find ${lib} in ${libdir}"
			case "$f" in *-gdb.py) continue ;; esac
			dest=${RUNTIME_DIR}/$(basename "$f")
			if dpkg -S "${dest}" >/dev/null 2>&1; then die "${dest} belongs to a package"; fi
			cp -a "$f" "${dest}" && record "${dest}"
		done
	done
	for l in ${GCC_LINKS}; do add_link "${GCC_PREFIX}/bin/${l##*:}" "${LINK_DIR}/${l%%:*}"; done
	for l in ${CMAKE_LINKS}; do add_link "${CMAKE_PREFIX}/bin/${l##*:}" "${LINK_DIR}/${l%%:*}"; done
	sort -u -o ${MANIFEST} ${MANIFEST}
	hash -r
}

smoke_test()
{
	[ "$(command -v c++)" == "${LINK_DIR}/c++" ] || die "c++ in PATH is not ${LINK_DIR}/c++"
	[ "$(command -v cmake)" == "${LINK_DIR}/cmake" ] || die "cmake in PATH is not ${LINK_DIR}/cmake"
	local t
	t=$(mktemp -d)
	cat > ${t}/test.cpp << 'EOF'
#include <algorithm>
#include <format>
#include <ranges>
#include <span>
#include <vector>

int main()
{
	std::vector<int> v{3, 1, 2};
	std::ranges::sort(v);
	std::span<const int> s(v);
	return std::format("{}{}{}", s[0], s[1], s[2]) == "123" ? 0 : 1;
}
EOF
	c++ -std=c++20 -O2 ${t}/test.cpp -o ${t}/test || die "C++20 test failed to compile"
	LD_LIBRARY_PATH=${RUNTIME_DIR} ${t}/test || die "C++20 test failed to run with ${RUNTIME_DIR}"
	readelf -n ${t}/test | grep -q "Build ID" || die "GCC doesn't give binaries a build ID"
	cat > ${t}/https.cmake << 'EOF'
file(DOWNLOAD https://mirrors.kodi.tv/build-deps/sources/ ${CMAKE_CURRENT_LIST_DIR}/https.out STATUS s TLS_VERIFY ON)
list(GET s 0 code)
if(NOT code EQUAL 0)
  message(FATAL_ERROR "HTTPS download failed: ${s}")
endif()
EOF
	cmake -P ${t}/https.cmake || die "CMake HTTPS test failed"
	rm -rf ${t}
	echo "Smoke tests passed"
}

deactivate()
{
	[ -f ${MANIFEST} ] || { echo "Nothing to deactivate"; return; }
	while read -r f
	do
		case "$f" in
			${LINK_DIR}/*) if [ -L "$f" ]; then rm -f "$f"; fi ;;
			${RUNTIME_DIR}/*) rm -f "$f" ;;
		esac
	done < ${MANIFEST}
	rm -f ${MANIFEST}
	hash -r
}

status()
{
	for p in cc c++ cmake
	do
		path=$(command -v $p)
		printf "%-6s %s -> %s\n" "$p" "${path}" "$(readlink -f ${path})"
	done
	cc --version | head -n 1
	cmake --version | head -n 1
	ls -l ${RUNTIME_DIR}/libstdc++.so.6* 2>/dev/null || echo "No libstdc++ in ${RUNTIME_DIR}"
}

check_env
case "$1" in
	install)    build_gcc; build_cmake; deactivate >/dev/null; activate; smoke_test; status ;;
	deactivate) deactivate; status ;;
	remove)     deactivate; rm -rf ${GCC_PREFIX} ${CMAKE_PREFIX} ${WORK_DIR}; status ;;
	status)     status ;;
	*)          echo "Usage: $0 install|deactivate|remove|status"; exit 1 ;;
esac
