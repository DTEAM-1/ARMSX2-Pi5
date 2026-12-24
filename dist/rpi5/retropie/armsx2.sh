#!/usr/bin/env bash

# This file is part of RetroPie-Extra, a supplement to RetroPie.
# For more information, please visit:
#
# https://github.com/RetroPie/RetroPie-Setup
# https://github.com/Exarkuniv/RetroPie-Extra
#
# See the LICENSE file distributed with this source and at
# https://raw.githubusercontent.com/Exarkuniv/RetroPie-Extra/master/LICENSE
#

rp_module_id="armsx2"
rp_module_desc="PlayStation 2 emulator - ARMSX2 for the Raspberry Pi 5 (Vulkan)"
rp_module_help="ROM Extensions: .iso .chd .cso .gz .bin\n\nCopy your PS2 games to $romdir/ps2\n\nCopy your PS2 BIOS (for example ps2-0230a-20080220.bin) to $biosdir/ps2\n\nGamepad: Select is the hotkey, as in RetroArch.\nStart: quit, R1: save state, L1: load state, Right/Left: state slot, X: menu, B: reset, L3: screenshot"
rp_module_licence="GPL3 https://raw.githubusercontent.com/DTEAM-1/ARMSX2-Pi5/rpi5/COPYING.GPLv3"
rp_module_repo="file https://github.com/DTEAM-1/ARMSX2-Pi5/releases/download/3.0.5-rpi5.1/armsx2-rpi5.tar.xz"
rp_module_section="exp"
rp_module_flags="!all rpi5 !32bit"

# One archive for Raspberry Pi OS / Debian Bookworm (12) and Trixie (13), 64-bit. It holds ARMSX2 with its
# own Vulkan driver (Mesa 26.3), which only ARMSX2 uses: the system's Mesa and SDL2 stay as they are.
# How it is built: https://github.com/DTEAM-1/ARMSX2-Pi5/blob/rpi5/.github/workflows/rpi5-release.yml

function depends_armsx2() {
    if [[ "$__os_debian_ver" -lt 12 ]]; then
        md_ret_errors+=("$md_desc needs Raspberry Pi OS Bookworm or Trixie.")
        return 1
    fi
    # (one line: the release workflow installs the same list on a bare system to check that it is enough)
    local depends=(xorg matchbox-window-manager xz-utils python3 libasound2-dev libegl1 libgl1 libopengl0 libvulkan1 libfontconfig1 libfreetype6 libharfbuzz0b libxcb-cursor0 libxcb-keysyms1 libxkbcommon-x11-0 libcom-err2 libgpg-error0)
    getDepends "${depends[@]}"
}

function install_bin_armsx2() {
    local url="${md_repo_url}"
    local tmp="$(mktemp -d)"
    if download "$url" "$tmp/armsx2-rpi5.tar.xz" && download "$url.sha256" "$tmp/sum" \
        && (cd "$tmp" && sha256sum -c sum); then
        # nothing left from an older version, and no test build chosen by hand (version_active, mesa_version)
        rm -rf "$md_inst/usr" "$md_inst/mesa" "$md_inst/version_active" "$md_inst/mesa_version"
        tar -xJf "$tmp/armsx2-rpi5.tar.xz" -C "$md_inst" --strip-components=1
    else
        md_ret_errors+=("Could not download $md_desc.")
    fi
    rm -rf "$tmp"
    md_ret_require=("$md_inst/usr/bin/armsx2-qt" "$md_inst/mesa/libvulkan_broadcom.so" "$md_inst/armsx2.sh")
}

function _ini_armsx2() {
    echo "$md_conf_root/ps2/ARMSX2/inis/PCSX2.ini"
}

# _set_armsx2 SECTION KEY VALUE [KEY VALUE ...]: changes settings and leaves the rest of the file alone
function _set_armsx2() {
    python3 - "$(_ini_armsx2)" "$@" <<'_EOF_'
import re, sys
path, section, *pairs = sys.argv[1:]
lines = open(path).read().split("\n")
head = "[" + section + "]"
if head not in lines:
    lines += [head]
for key, value in zip(pairs[::2], pairs[1::2]):
    at = lines.index(head) + 1
    end = next((i for i in range(at, len(lines)) if lines[i].startswith("[")), len(lines))
    rest = [l for l in lines[at:end] if not re.match(re.escape(key) + r"\s*=", l)]
    lines[at:end] = [key + " = " + value] + rest
open(path, "w").write("\n".join(lines))
_EOF_
}

function _get_armsx2() {
    sed -n "s/^$1 *= *//p" "$(_ini_armsx2)" | head -n1
}

function _overlay_armsx2() {
    _set_armsx2 "EmuCore/GS" OsdShowSpeed "$1" OsdShowFPS "$1" OsdShowVPS false OsdShowCPU "$1" OsdShowGPU "$1" \
        OsdShowGPUStats false OsdShowGPUDebug false OsdShowResolution false OsdShowGSStats "$1" OsdShowFrameTimes "$1" \
        OsdShowHardwareInfo false OsdShowVersion false OsdShowSettings false OsdshowPatches false OsdShowInputs false
}

function _log_armsx2() {
    case "$1" in
        minimal) _set_armsx2 "Logging" EnableFileLogging true EnableMinimal true EnableVerbose false ;;
        full)    _set_armsx2 "Logging" EnableFileLogging true EnableMinimal false EnableVerbose false ;;
        off)     _set_armsx2 "Logging" EnableFileLogging false EnableMinimal true EnableVerbose false ;;
    esac
}

function _pad_armsx2() {
    local n="$1"
    cat <<_EOF_

[Pad$((n + 1))]
Type = DualShock2
Up = SDL-$n/DPadUp
Right = SDL-$n/DPadRight
Down = SDL-$n/DPadDown
Left = SDL-$n/DPadLeft
Triangle = SDL-$n/FaceNorth
Circle = SDL-$n/FaceEast
Cross = SDL-$n/FaceSouth
Square = SDL-$n/FaceWest
Select = SDL-$n/Back
Start = SDL-$n/Start
L1 = SDL-$n/LeftShoulder
L2 = SDL-$n/+LeftTrigger
R1 = SDL-$n/RightShoulder
R2 = SDL-$n/+RightTrigger
L3 = SDL-$n/LeftStick
R3 = SDL-$n/RightStick
LUp = SDL-$n/-LeftY
LRight = SDL-$n/+LeftX
LDown = SDL-$n/+LeftY
LLeft = SDL-$n/-LeftX
RUp = SDL-$n/-RightY
RRight = SDL-$n/+RightX
RDown = SDL-$n/+RightY
RLeft = SDL-$n/-RightX
Analog = SDL-$n/Guide
LargeMotor = SDL-$n/LargeMotor
SmallMotor = SDL-$n/SmallMotor
_EOF_
}

# Settings measured on a Pi 5, for speed: native resolution, basic blending, readbacks that do not make the
# game wait (HWDownloadMode 5: Gran Turismo 3 from 66 to 84 % of full speed), and no split of the GS thread
# (GSSplitChoice 2: it never paid off on four cores). Missing keys take ARMSX2's defaults.
function _defaults_armsx2() {
    local ini="$(_ini_armsx2)"
    [[ -f "$ini" ]] && cp -a "$ini" "$ini.old"
    cat >"$ini" <<_EOF_
[UI]
SettingsVersion = 1
SetupWizardIncomplete = false
ConfirmShutdown = false
StartFullscreen = true
HideMouseCursor = true

[AutoUpdater]
CheckAtStartup = false

[Folders]
Bios = $biosdir/ps2

[EmuCore]
EnableFastBoot = true
SaveStateOnShutdown = false
WarnAboutUnsafeSettings = false

[EmuCore/GS]
Renderer = 14
upscale_multiplier = 1
accurate_blending_unit = 1
HWDownloadMode = 5
GSSplitChoice = 2

[Logging]
EnableFileLogging = true
EnableMinimal = true

[InputSources]
Keyboard = true
Mouse = true
SDL = true

[Hotkeys]
OpenPauseMenu = Keyboard/Escape
OpenPauseMenu = SDL-0/Back & SDL-0/FaceNorth
ShutdownVM = SDL-0/Back & SDL-0/Start
SaveStateToSlot = Keyboard/F1
SaveStateToSlot = SDL-0/Back & SDL-0/RightShoulder
LoadStateFromSlot = Keyboard/F3
LoadStateFromSlot = SDL-0/Back & SDL-0/LeftShoulder
NextSaveStateSlot = Keyboard/F2
NextSaveStateSlot = SDL-0/Back & SDL-0/DPadRight
PreviousSaveStateSlot = SDL-0/Back & SDL-0/DPadLeft
ResetVM = SDL-0/Back & SDL-0/FaceSouth
Screenshot = Keyboard/F8
Screenshot = SDL-0/Back & SDL-0/LeftStick
_EOF_
    _pad_armsx2 0 >>"$ini"
    _pad_armsx2 1 >>"$ini"
    _overlay_armsx2 false
    chown "$__user":"$__group" "$ini"
}

function configure_armsx2() {
    mkRomDir "ps2"
    addEmulator 1 "$md_id" "ps2" "XINIT-WM:$md_inst/armsx2.sh -nogui -fullscreen -- %ROM%"
    addSystem "ps2"

    moveConfigDir "$home/.config/ARMSX2" "$md_conf_root/ps2/ARMSX2"

    [[ "$md_mode" == "remove" ]] && return

    mkUserDir "$biosdir/ps2"
    mkUserDir "$md_conf_root/ps2/ARMSX2/inis"
    # an update keeps the player's settings
    [[ -f "$(_ini_armsx2)" ]] || _defaults_armsx2
}

function gui_armsx2() {
    if [[ ! -f "$(_ini_armsx2)" ]]; then
        printMsgs "dialog" "Install $md_id first."
        return
    fi
    while true; do
        local overlay="off" log="full"
        [[ "$(_get_armsx2 OsdShowSpeed)" == "true" ]] && overlay="on"
        [[ "$(_get_armsx2 EnableMinimal)" == "true" ]] && log="minimal"
        [[ "$(_get_armsx2 EnableFileLogging)" == "false" ]] && log="off"
        local cmd=(dialog --backtitle "$__backtitle" --menu "ARMSX2 (close the game first)" 22 76 16)
        local options=(
            1 "Performance overlay: $overlay"
            2 "Log file: $log"
            3 "Put the default settings and controls back"
        )
        local choice=$("${cmd[@]}" "${options[@]}" 2>&1 >/dev/tty)
        case "$choice" in
            1)
                [[ "$overlay" == "on" ]] && _overlay_armsx2 false || _overlay_armsx2 true
                ;;
            2)
                case "$log" in
                    minimal) _log_armsx2 full ;;
                    full)    _log_armsx2 off ;;
                    off)     _log_armsx2 minimal ;;
                esac
                ;;
            3)
                if dialog --defaultno --yesno "The present settings are kept in PCSX2.ini.old. Go on?" 8 60 2>&1 >/dev/tty; then
                    _defaults_armsx2
                fi
                ;;
            *)
                break
                ;;
        esac
    done
}
