#!/bin/bash
# Installs the files of this folder, with the test script, next to ARMSX2. Safe to run again.
# The RetroPie module does not need it.
D=/opt/retropie/emulators/armsx2; cd "$(dirname "$0")" || exit 1
fail() { echo "STOP: $1"; exit 1; }
pgrep -x armsx2-qt >/dev/null && fail "close the game first"
[ -d $D ] || fail "ARMSX2 is not installed in $D"
bash -n armsx2.sh && python3 -m py_compile ps2auto.py || fail "damaged download"
gcc -O2 -shared -fPIC -o v3dv_mapcache.so v3dv_mapcache.c -ldl -pthread && gcc -O2 -shared -fPIC -o pad_name.so pad_name.c -ldl || fail "compilation"
sudo install -m 755 armsx2.sh ps2auto.py $D/ && sudo install -m 644 v3dv_mapcache.so pad_name.so $D/ || fail "installation"
echo "Installed. Active build: $(cat $D/version_active 2>/dev/null || echo default), Mesa: $(cat $D/mesa_version 2>/dev/null || echo default)"
