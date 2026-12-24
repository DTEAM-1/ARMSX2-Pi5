#!/bin/bash
# ARMSX2 launcher for RetroPie on the Raspberry Pi 5.
#   version_active   folder of the build to run (squashfs-root is the official one)
#   submit_direct    if present, Mesa submits to the GPU from the calling thread
#   mapcache_off     if present, the V3DV buffer cache is not loaded
#   mesa_version     version of our own Mesa driver to use (folder mesa-VERSION); absent for the system's
# ARMSX2_BUILD, ARMSX2_DIRECT, ARMSX2_MAPCACHE (0 or 1) and ARMSX2_MESA override them for one run.
D=/opt/retropie/emulators/armsx2

# An unattended session is waiting (ps2auto.py bench): it starts this launcher again for each run.
if [ -f "$HOME/ps2auto/plan.json" ] && [ -z "$PS2AUTO" ]; then exec python3 $D/ps2auto.py run "$@"; fi

# The four stick axes of the Teensy LC gamepad are inverted.
DB=/opt/retropie/configs/all/sdl2_gamecontrollerdb.txt
M="Teensy LC,platform:Linux,a:b4,b:b3,x:b1,y:b2,back:b0,start:b9,leftshoulder:b10,rightshoulder:b12,lefttrigger:b11,righttrigger:b13,leftstick:b14,rightstick:b15,dpup:b5,dpdown:b6,dpleft:b7,dpright:b8,leftx:a2~,lefty:a3~,rightx:a0~,righty:a1~,"
export SDL_GAMECONTROLLERCONFIG="03005810c01600008204000011010000,$M
03000000c01600008204000011010000,$M
$(grep -v 'c01600008204000011010000' "$DB" 2>/dev/null)"
export QT_QPA_PLATFORM=xcb

V=${ARMSX2_BUILD:-$(cat $D/version_active 2>/dev/null)}
[ -n "$V" ] && [ -x "$D/$V/usr/bin/armsx2-qt" ] || V=squashfs-root
[ -f $D/submit_direct ] && : "${ARMSX2_DIRECT:=1}"
[ "$ARMSX2_DIRECT" = 1 ] && export MESA_VK_ENABLE_SUBMIT_THREAD=0

# From 26.3, Mesa reads the render target in the tile buffer and keeps its buffers mapped by itself.
MESA=${ARMSX2_MESA-$(cat $D/mesa_version 2>/dev/null)}
if [ -n "$MESA" ] && [ -f "$D/mesa-$MESA/icd.json" ]; then
  export VK_DRIVER_FILES="$D/mesa-$MESA/icd.json"; ARMSX2_MAPCACHE=0
fi

# SDL3 ignores a gamepad whose name contains " Keyboard": nom_teensy.so renames it.
LD_PRELOAD=$D/nom_teensy.so
[ -f $D/mapcache_off ] && : "${ARMSX2_MAPCACHE:=0}"
[ "$ARMSX2_MAPCACHE" = 0 ] || LD_PRELOAD=$D/v3dv_mapcache.so:$LD_PRELOAD
export LD_PRELOAD
exec "$D/$V/usr/bin/armsx2-qt" "$@"
