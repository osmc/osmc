#!/bin/bash

. ../common.sh

echo -e "Building package iptv-osmc"
bash prebuild.sh files
dpkg_build files/ iptv-osmc.deb
