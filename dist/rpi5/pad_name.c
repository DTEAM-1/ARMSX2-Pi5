// SPDX-License-Identifier: GPL-3.0+
// gcc -O2 -shared -fPIC -o pad_name.so pad_name.c -ldl ; LD_PRELOAD=pad_name.so armsx2-qt
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdarg.h>
#include <string.h>
#include <linux/input.h>
#include <sys/ioctl.h>
/* SDL3 ignores a gamepad whose name contains " Keyboard". A Teensy with the "Keyboard + Mouse +
   Joystick" firmware is called "Teensyduino Keyboard/Mouse/Joystick". This renames it, only its
   joystick interface: BTN_TRIGGER is there, the A key is not. */
int ioctl(int fd, unsigned long req, ...)
{
    static int (*real)(int, unsigned long, ...);
    va_list v; va_start(v, req); void *arg = va_arg(v, void *); va_end(v);
    if (!real) real = (int (*)(int, unsigned long, ...))dlsym(RTLD_NEXT, "ioctl");
    int r = real(fd, req, arg);
    if (r > 0 && _IOC_TYPE(req) == 'E' && _IOC_NR(req) == 0x06 && _IOC_SIZE(req) >= 16 &&
        !strncmp((char *)arg, "Teensyduino", 11)) {
        unsigned char k[KEY_MAX / 8 + 1] = {0};
        if (real(fd, EVIOCGBIT(EV_KEY, sizeof(k)), k) >= 0 &&
            (k[BTN_TRIGGER / 8] >> (BTN_TRIGGER % 8) & 1) && !(k[KEY_A / 8] >> (KEY_A % 8) & 1)) {
            strcpy((char *)arg, "Teensy LC"); r = 10;
        }
    }
    return r;
}
