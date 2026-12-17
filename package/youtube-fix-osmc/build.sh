#!/bin/bash

. ../common.sh

echo -e "Building package youtube-fix-osmc"
dpkg_build files/ youtube-fix-osmc.deb
