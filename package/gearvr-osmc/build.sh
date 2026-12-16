#!/bin/bash

. ../common.sh

echo -e "Building package gearvr-osmc"
dpkg_build files/ gearvr-osmc.deb
