#!/bin/bash

. ../common.sh

echo -e "Building package display-osmc"
dpkg_build files/ display-osmc.deb
