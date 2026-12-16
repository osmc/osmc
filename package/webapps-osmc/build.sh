#!/bin/bash

. ../common.sh

echo -e "Building package webapps-osmc"
dpkg_build files/ webapps-osmc.deb
