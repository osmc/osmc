#!/bin/bash

. ../common.sh

echo -e "Building package archery-osmc"
dpkg_build files/ archery-osmc.deb
