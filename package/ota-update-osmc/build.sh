#!/bin/bash

. ../common.sh

echo -e "Building package ota-update-osmc"
dpkg_build files/ ota-update-osmc.deb
