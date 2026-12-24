ARMSX2 3.0.5 for the **Raspberry Pi 5**, 64-bit Raspberry Pi OS / Debian **Bookworm or Trixie**. Unofficial build, not supported by the ARMSX2 team.

Install it with the RetroPie module `armsx2` ([script](https://github.com/DTEAM-1/ARMSX2-Pi5/blob/rpi5/dist/rpi5/retropie/armsx2.sh)). You need your own PS2 BIOS, in `RetroPie/BIOS/ps2`.

**What differs from the official 3.0.5**
- Mesa 26.3.3's Vulkan driver, used by ARMSX2 only, with a change that renders only the tiles a pass draws on. The system's Mesa stays as it is.
- Cheaper render passes on V3D, render passes grouped in Burnout 3, no redundant clears of the GS memory.
- Compiled with a profile of eight games recorded on a Pi 5.
- Gamepads and hotkeys are set, Select is the hotkey. No performance overlay, and a short log; the module's menu changes both.

**Measured on a Pi 5 overclocked to 3.0 GHz (GPU 1.0 GHz), native resolution**

| Game | Speed |
|---|---|
| Capcom vs. SNK 2, Grand Theft Auto III, Gradius V, Klonoa 2 | full |
| Gran Turismo 3, grid | full (about 80 fps without the limiter; official 3.0.5: 63) |
| Burnout 3 | about 83 % |
| God of War II | about 83 % |

A Pi 5 at its normal clock is slower than this.
