# Raspberry Pi 5 files

| File | Role |
|---|---|
| `retropie/armsx2.sh` | Module for RetroPie-Setup / RetroPie-Extra: installs the release, with gamepads and hotkeys set |
| `armsx2.sh` | Launcher |
| `pad_name.c` | Lets SDL3 see a Teensy gamepad whose name contains "Keyboard" |
| `v3dv_mapcache.c` | Buffer cache for the system's Mesa. Not used with Mesa 26.3, which has the same fix |
| `ps2auto.py`, `setup.sh` | Development only: compare builds from save states, record PGO profiles |

**Release:** a tag such as `3.0.5-rpi5.1` on `rpi5` runs `rpi5-release.yml`, which makes a draft release. Publish it by hand, then
put the same version in `rp_module_repo` of the module.
