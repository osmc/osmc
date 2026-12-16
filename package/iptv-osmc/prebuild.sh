#!/bin/bash
# Generate the probed channel list into the package tree ($1)
python3 "$(dirname "$0")/gen_playlist.py" "$1/usr/share/iptv-osmc"
