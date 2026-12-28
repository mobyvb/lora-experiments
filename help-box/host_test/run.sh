#!/bin/sh
# Builds help_box.ino for the host (USB link, no sound) and runs it against sim_gateway.py.
set -e
cd "$(dirname "$0")"
mkdir -p build
sed -e 's/^#define SOUND_MODE .*/#define SOUND_MODE SOUND_NONE/' \
    -e 's/^#define LINK_OVER_USB 0/#define LINK_OVER_USB 1/' \
    -e 's/^#define PLAY(pattern).*/&\nvoid play(const Note *pattern, uint8_t steps);/' \
    ../help_box/help_box.ino > build/sketch.cpp
cp ../help_box/protocol.h build/
c++ -std=c++17 -include Arduino.h -I. -Ibuild -o build/boxhost main.cpp
../.venv/bin/python e2e.py
