#!/bin/bash
# ARMSX2 launcher for RetroPie on the Raspberry Pi 5. Everything is next to this script:
#   usr/             the emulator, as the RetroPie module installs it
#   mesa/            Mesa's Vulkan driver for ARMSX2 only; the system's stays as it is
#   version_active   to compare builds: folder of the build to run instead of usr (prN, squashfs-root)
#   mesa_version     same for the driver: use the folder mesa-VERSION
#   mapcache_off     if present, the V3DV buffer cache is not loaded (only used with the system's Mesa)
# ARMSX2_BUILD, ARMSX2_MESA (empty for the system's) and ARMSX2_MAPCACHE (0 or 1) override them for one run.
D=$(dirname "$(readlink -f "$0")")

# An unattended session is waiting (ps2auto.py): it starts this launcher again for each run.
if [ -f "$HOME/ps2auto/plan.json" ] && [ -f "$D/ps2auto.py" ] && [ -z "$PS2AUTO" ]; then exec python3 "$D/ps2auto.py" run "$@"; fi

V=${ARMSX2_BUILD:-$(cat "$D/version_active" 2>/dev/null)}
[ -n "$V" ] && [ -x "$D/$V/usr/bin/armsx2-qt" ] || V=.
[ -x "$D/$V/usr/bin/armsx2-qt" ] || V=squashfs-root

# From 26.3, Mesa reads the render target in the tile buffer and keeps its buffers mapped by itself.
MESA=${ARMSX2_MESA-$(cat "$D/mesa_version" 2>/dev/null || echo default)}
[ "$MESA" = default ] && ICD="$D/mesa/icd.json" || ICD="$D/mesa-$MESA/icd.json"
if [ -n "$MESA" ] && [ -f "$ICD" ]; then export VK_DRIVER_FILES="$ICD"; ARMSX2_MAPCACHE=0; fi
[ -f "$D/mapcache_off" ] && : "${ARMSX2_MAPCACHE:=0}"
[ "$ARMSX2_MAPCACHE" != 0 ] && [ -f "$D/v3dv_mapcache.so" ] && LD_PRELOAD="$D/v3dv_mapcache.so:$LD_PRELOAD"

# A Teensy with the Porta Pi Ultra firmware: SDL3 would ignore it because of its name (pad_name.c),
# and its four stick axes are inverted. Other gamepads need nothing.
if grep -qs "Teensyduino.*Joystick" /proc/bus/input/devices; then
  M="Teensy LC,platform:Linux,a:b4,b:b3,x:b1,y:b2,back:b0,start:b9,leftshoulder:b10,rightshoulder:b12,lefttrigger:b11,righttrigger:b13,leftstick:b14,rightstick:b15,dpup:b5,dpdown:b6,dpleft:b7,dpright:b8,leftx:a2~,lefty:a3~,rightx:a0~,righty:a1~,"
  export SDL_GAMECONTROLLERCONFIG="03005810c01600008204000011010000,$M
03000000c01600008204000011010000,$M
$(grep -v 'c01600008204000011010000' /opt/retropie/configs/all/sdl2_gamecontrollerdb.txt 2>/dev/null)"
  [ -f "$D/pad_name.so" ] && LD_PRELOAD="$D/pad_name.so:$LD_PRELOAD"
fi

export LD_PRELOAD QT_QPA_PLATFORM=xcb
exec "$D/$V/usr/bin/armsx2-qt" "$@"
