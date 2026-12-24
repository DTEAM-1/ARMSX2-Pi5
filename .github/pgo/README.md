# Profile for the Raspberry Pi 5 build

`rpi5.profdata` tells clang which code the games really run. The `Raspberry Pi 5` workflow builds with it.

Recorded on Dec 23 and 24, 2026 on a Pi 5 with Mesa 26.3.3, 90 seconds from a save state in each of: Gran Turismo 3,
Capcom vs. SNK 2, Burnout 3, God of War II, Grand Theft Auto III, Gradius V, Klonoa 2, NHL 2K10.

NHL 2K10 was left out at first and did not gain: 8.5 % of what it runs was in functions that no other game used.
So record any game that needs more speed.

A function that changes after the recording is built without its profile, nothing breaks. Record again when
much of the GS code has changed, or with another version of clang:

1. Set `pgoProfile: record` in `.github/workflows/rpi5.yml` and install that (slower) build on the Pi.
2. `ps2auto.py train BUILD+mesa GT3 CVS2 BURNOUT GOW2 GTA3 GRADIUS KLONOA NHL`, then launch any PS2 game.
3. `xz -d TRAIN_*.profraw.xz`, then `prepare.py TRAIN_*.profraw rpi5.profdata` (one or more recordings of the same build) (needs python3-numpy and llvm-17).
4. Commit the file and set `pgoProfile` back to its path.
