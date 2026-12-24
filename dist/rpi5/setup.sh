#!/bin/bash
# Installs the files of this folder next to ARMSX2. Safe to run again.
D=/opt/retropie/emulators/armsx2; cd "$(dirname "$0")" || exit 1
fail() { echo "STOP: $1"; exit 1; }
pgrep -x armsx2-qt >/dev/null && fail "close the game first"
[ -f $D/nom_teensy.so ] && [ -x $D/squashfs-root/usr/bin/armsx2-qt ] || fail "ARMSX2 is not installed in $D"
bash -n armsx2.sh && python3 -m py_compile ps2auto.py || fail "damaged download"
gcc -O2 -shared -fPIC -o v3dv_mapcache.so v3dv_mapcache.c -ldl -pthread || fail "compilation"
sudo install -m 755 armsx2.sh ps2auto.py $D/ && sudo install -m 644 v3dv_mapcache.c v3dv_mapcache.so $D/ || fail "installation"
echo "Installed. Active build: $(cat $D/version_active 2>/dev/null || echo squashfs-root), direct submit: $([ -f $D/submit_direct ] && echo on || echo off)"
