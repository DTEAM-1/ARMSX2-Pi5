// SPDX-License-Identifier: GPL-3.0+
// gcc -O2 -shared -fPIC -o v3dv_mapcache.so v3dv_mapcache.c -ldl -pthread ; LD_PRELOAD=v3dv_mapcache.so armsx2-qt
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>
/* Mesa V3DV keeps its freed GPU buffers in a cache, but redoes mmap/munmap every
   time one is reused. Keep the mapping until the buffer is really closed.
   v2: the offset of a buffer never changes (V3D_MMAP_BO), and a buffer seen idle
   stays idle until something is submitted to the GPU (V3D_WAIT_BO). Both are
   answered here, without entering the kernel; V3DV_MAPCACHE_ANSWERS=0 turns that off. */
#define N 16384
struct mapping { uint64_t off; void *a; size_t len; uint32_t h; int fd; int state; }; /* 0 empty, 1 in use, 2 kept, 3 buffer already closed */
static struct mapping T[N];
static int top;
static uint32_t PO[65536], PA[65536], PH[65536]; /* index+1 by offset, address, handle */
static uint32_t so[N], sa[N], sh[N], free_slots[N]; static int nfree;
static __thread uint32_t last_h; static __thread uint64_t last_off; static __thread int last_fd = -1;
static pthread_mutex_t m = PTHREAD_MUTEX_INITIALIZER;
static unsigned long n_new, n_reused, n_closed, n_offsets_saved, n_waits_saved;
static uint64_t OFF[65536]; static int OFD[65536];     /* by handle: offset, fd+1 (0 = unknown) */
static unsigned gen = 1;                               /* bumped before and after each submit, and on each close */
static __thread uint32_t idle_h; static __thread int idle_fd = -1; static __thread unsigned idle_gen; /* last buffer seen idle */
static int answers = 1;
__attribute__((constructor)) static void setup(void) { const char *e = getenv("V3DV_MAPCACHE_ANSWERS"); answers = !e || *e != '0'; }
static unsigned hx(uint64_t v) { v >>= 12; return (unsigned)((v * 0x9E3779B97F4A7C15ull) >> 48); }
static void unlink_slot(uint32_t *head, uint32_t *next, int i) {
    for (uint32_t *p = head; *p; p = &next[*p - 1]) if (*p == (uint32_t)i + 1) { *p = next[i]; return; }
}
static void drop(int i) {
    syscall(SYS_munmap, T[i].a, T[i].len);
    unlink_slot(&PO[hx(T[i].off)], so, i); unlink_slot(&PA[hx((uintptr_t)T[i].a)], sa, i); unlink_slot(&PH[T[i].h & 65535], sh, i);
    T[i].state = 0; free_slots[nfree++] = i; n_closed++;
}
int ioctl(int fd, unsigned long req, ...)
{
    static int (*real)(int, unsigned long, ...);
    va_list v; va_start(v, req); void *arg = va_arg(v, void *); va_end(v);
    if (!real) real = (int (*)(int, unsigned long, ...))dlsym(RTLD_NEXT, "ioctl");
    unsigned nr = _IOC_TYPE(req) == 'd' ? _IOC_NR(req) : 0;
    if (nr == 0x43 && _IOC_SIZE(req) == 16) {                     /* V3D_MMAP_BO */
        uint32_t h = *(uint32_t *)arg;
        if (answers && h < 65536 && __atomic_load_n(&OFD[h], __ATOMIC_ACQUIRE) == fd + 1) {
            last_h = h; last_off = ((uint64_t *)arg)[1] = OFF[h]; last_fd = fd;
            __atomic_fetch_add(&n_offsets_saved, 1, __ATOMIC_RELAXED); return 0;
        }
    }
    if (nr == 0x41 && _IOC_SIZE(req) == 16) {                     /* V3D_WAIT_BO */
        uint32_t h = *(uint32_t *)arg; unsigned g = __atomic_load_n(&gen, __ATOMIC_SEQ_CST);
        if (answers && idle_h == h && idle_fd == fd && idle_gen == g) { __atomic_fetch_add(&n_waits_saved, 1, __ATOMIC_RELAXED); return 0; }
        int r = real(fd, req, arg);
        if (r == 0) { idle_h = h; idle_fd = fd; idle_gen = g; }
        return r;
    }
    if (nr == 0x40 || nr == 0x46 || nr == 0x47 || nr == 0x4b) {   /* V3D_SUBMIT_CL, TFU, CSD, CPU */
        __atomic_fetch_add(&gen, 1, __ATOMIC_SEQ_CST);
        int r = real(fd, req, arg);
        __atomic_fetch_add(&gen, 1, __ATOMIC_SEQ_CST); return r;
    }
    if (nr == 0x09) {                                             /* DRM_IOCTL_GEM_CLOSE */
        uint32_t h = *(uint32_t *)arg; int e = errno;
        __atomic_fetch_add(&gen, 1, __ATOMIC_SEQ_CST);
        if (h < 65536 && __atomic_load_n(&OFD[h], __ATOMIC_RELAXED) == fd + 1) __atomic_store_n(&OFD[h], 0, __ATOMIC_RELEASE);
        pthread_mutex_lock(&m);
        for (uint32_t k = PH[h & 65535], s; k; k = s) {
            int i = k - 1; s = sh[i];
            if (T[i].h != h || T[i].fd != fd) continue;
            if (T[i].state == 2) drop(i); else if (T[i].state == 1) T[i].state = 3;
        }
        errno = e; int r = real(fd, req, arg); e = errno;
        pthread_mutex_unlock(&m); errno = e; return r;
    }
    int r = real(fd, req, arg);
    if (r == 0 && nr == 0x43 && _IOC_SIZE(req) == 16) { /* V3D_MMAP_BO */
        last_h = *(uint32_t *)arg; last_off = ((uint64_t *)arg)[1]; last_fd = fd;
        if (last_h < 65536) { OFF[last_h] = last_off; __atomic_store_n(&OFD[last_h], fd + 1, __ATOMIC_RELEASE); }
    }
    return r;
}
void *mmap(void *a, size_t len, int prot, int flags, int fd, off_t off)
{
    int tracked = fd >= 0 && a == NULL && off != 0 && flags == MAP_SHARED && prot == (PROT_READ | PROT_WRITE) &&
                fd == last_fd && (uint64_t)off == last_off && last_h < 65536;
    if (tracked) {
        pthread_mutex_lock(&m);
        for (uint32_t k = PO[hx(off)]; k; k = so[k - 1]) {
            struct mapping *p = &T[k - 1];
            if (p->state == 2 && p->off == (uint64_t)off && p->fd == fd && p->len == len && p->h == last_h) {
                p->state = 1; n_reused++; void *r = p->a; pthread_mutex_unlock(&m); return r;
            }
        }
        pthread_mutex_unlock(&m);
    }
    void *r = (void *)syscall(SYS_mmap, a, len, prot, flags, fd, off);
    if (r != MAP_FAILED && tracked) {
        pthread_mutex_lock(&m);
        int i = nfree ? (int)free_slots[--nfree] : (top < N ? top++ : -1);
        if (i >= 0) {
            T[i] = (struct mapping){(uint64_t)off, r, len, last_h, fd, 1};
            so[i] = PO[hx(off)]; PO[hx(off)] = i + 1;
            sa[i] = PA[hx((uintptr_t)r)]; PA[hx((uintptr_t)r)] = i + 1;
            sh[i] = PH[last_h]; PH[last_h] = i + 1;
            n_new++;
        }
        pthread_mutex_unlock(&m);
    }
    return r;
}
void *mmap64(void *a, size_t len, int prot, int flags, int fd, off_t off) { return mmap(a, len, prot, flags, fd, off); }
int munmap(void *a, size_t len)
{
    if (top) {
        pthread_mutex_lock(&m);
        for (uint32_t k = PA[hx((uintptr_t)a)]; k; k = sa[k - 1]) {
            struct mapping *p = &T[k - 1];
            if (p->a == a && (p->state == 1 || p->state == 3)) {
                if (p->len == len && p->state == 1) p->state = 2; else { p->len = len; drop(k - 1); }
                pthread_mutex_unlock(&m); return 0;
            }
        }
        pthread_mutex_unlock(&m);
    }
    return (int)syscall(SYS_munmap, a, len);
}
__attribute__((destructor)) static void report(void)
{
    FILE *f = fopen("/dev/shm/v3dv_mapcache.txt", "w");
    if (f) { fprintf(f, "mappings new=%lu reused=%lu closed=%lu, calls saved: offset=%lu wait=%lu\n",
                     n_new, n_reused, n_closed, n_offsets_saved, n_waits_saved); fclose(f); }
}
