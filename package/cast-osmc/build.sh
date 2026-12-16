#!/bin/bash

. ../common.sh

echo -e "Building package cast-osmc"
dpkg_build files/ cast-osmc.deb
