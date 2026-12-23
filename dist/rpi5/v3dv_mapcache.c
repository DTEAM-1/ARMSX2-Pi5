// SPDX-License-Identifier: GPL-3.0+
// gcc -O2 -shared -fPIC -o v3dv_mapcache.so v3dv_mapcache.c -ldl -pthread ; LD_PRELOAD=v3dv_mapcache.so armsx2-qt
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>
/* Mesa V3DV garde ses tampons GPU en cache, mais refait mmap/munmap a chaque
   reutilisation. On garde la projection jusqu'a la vraie fermeture du tampon.
   v2 : l'adresse d'un tampon ne change pas (V3D_MMAP_BO), et un tampon vu libre
   le reste tant que rien n'est soumis au GPU (V3D_WAIT_BO). On repond sans noyau. */
#define N 16384
struct proj { uint64_t off; void *a; size_t len; uint32_t h; int fd; int etat; }; /* 0 vide, 1 utilisee, 2 en reserve, 3 tampon deja ferme */
static struct proj T[N];
static int haut;
static uint32_t PO[65536], PA[65536], PH[65536]; /* index+1 par offset, adresse, handle */
static uint32_t so[N], sa[N], sh[N], libre[N]; static int nlibre;
static __thread uint32_t der_h; static __thread uint64_t der_off; static __thread int der_fd = -1;
static pthread_mutex_t m = PTHREAD_MUTEX_INITIALIZER;
static unsigned long neufs, repris, fermes, adr_evitees, att_evitees;
static uint64_t OFF[65536]; static int OFD[65536];     /* par handle : adresse, fd+1 (0 = inconnue) */
static unsigned gen = 1;                               /* change avant et apres chaque soumission, et a chaque fermeture */
static __thread uint32_t lib_h; static __thread int lib_fd = -1; static __thread unsigned lib_gen; /* dernier tampon vu libre */
static unsigned hx(uint64_t v) { v >>= 12; return (unsigned)((v * 0x9E3779B97F4A7C15ull) >> 48); }
static void ote(uint32_t *tete, uint32_t *suiv, int i) {
    for (uint32_t *p = tete; *p; p = &suiv[*p - 1]) if (*p == (uint32_t)i + 1) { *p = suiv[i]; return; }
}
static void jette(int i) {
    syscall(SYS_munmap, T[i].a, T[i].len);
    ote(&PO[hx(T[i].off)], so, i); ote(&PA[hx((uintptr_t)T[i].a)], sa, i); ote(&PH[T[i].h & 65535], sh, i);
    T[i].etat = 0; libre[nlibre++] = i; fermes++;
}
int ioctl(int fd, unsigned long req, ...)
{
    static int (*reel)(int, unsigned long, ...);
    va_list v; va_start(v, req); void *arg = va_arg(v, void *); va_end(v);
    if (!reel) reel = (int (*)(int, unsigned long, ...))dlsym(RTLD_NEXT, "ioctl");
    unsigned nr = _IOC_TYPE(req) == 'd' ? _IOC_NR(req) : 0;
    if (nr == 0x43 && _IOC_SIZE(req) == 16) {                     /* V3D_MMAP_BO */
        uint32_t h = *(uint32_t *)arg;
        if (h < 65536 && __atomic_load_n(&OFD[h], __ATOMIC_ACQUIRE) == fd + 1) {
            der_h = h; der_off = ((uint64_t *)arg)[1] = OFF[h]; der_fd = fd;
            __atomic_fetch_add(&adr_evitees, 1, __ATOMIC_RELAXED); return 0;
        }
    }
    if (nr == 0x41 && _IOC_SIZE(req) == 16) {                     /* V3D_WAIT_BO */
        uint32_t h = *(uint32_t *)arg; unsigned g = __atomic_load_n(&gen, __ATOMIC_SEQ_CST);
        if (lib_h == h && lib_fd == fd && lib_gen == g) { __atomic_fetch_add(&att_evitees, 1, __ATOMIC_RELAXED); return 0; }
        int r = reel(fd, req, arg);
        if (r == 0) { lib_h = h; lib_fd = fd; lib_gen = g; }
        return r;
    }
    if (nr == 0x40 || nr == 0x46 || nr == 0x47 || nr == 0x4b) {   /* V3D_SUBMIT_CL, TFU, CSD, CPU */
        __atomic_fetch_add(&gen, 1, __ATOMIC_SEQ_CST);
        int r = reel(fd, req, arg);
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
            if (T[i].etat == 2) jette(i); else if (T[i].etat == 1) T[i].etat = 3;
        }
        errno = e; int r = reel(fd, req, arg); e = errno;
        pthread_mutex_unlock(&m); errno = e; return r;
    }
    int r = reel(fd, req, arg);
    if (r == 0 && nr == 0x43 && _IOC_SIZE(req) == 16) { /* V3D_MMAP_BO */
        der_h = *(uint32_t *)arg; der_off = ((uint64_t *)arg)[1]; der_fd = fd;
        if (der_h < 65536) { OFF[der_h] = der_off; __atomic_store_n(&OFD[der_h], fd + 1, __ATOMIC_RELEASE); }
    }
    return r;
}
void *mmap(void *a, size_t len, int prot, int flags, int fd, off_t off)
{
    int suivi = fd >= 0 && a == NULL && off != 0 && flags == MAP_SHARED && prot == (PROT_READ | PROT_WRITE) &&
                fd == der_fd && (uint64_t)off == der_off && der_h < 65536;
    if (suivi) {
        pthread_mutex_lock(&m);
        for (uint32_t k = PO[hx(off)]; k; k = so[k - 1]) {
            struct proj *p = &T[k - 1];
            if (p->etat == 2 && p->off == (uint64_t)off && p->fd == fd && p->len == len && p->h == der_h) {
                p->etat = 1; repris++; void *r = p->a; pthread_mutex_unlock(&m); return r;
            }
        }
        pthread_mutex_unlock(&m);
    }
    void *r = (void *)syscall(SYS_mmap, a, len, prot, flags, fd, off);
    if (r != MAP_FAILED && suivi) {
        pthread_mutex_lock(&m);
        int i = nlibre ? (int)libre[--nlibre] : (haut < N ? haut++ : -1);
        if (i >= 0) {
            T[i] = (struct proj){(uint64_t)off, r, len, der_h, fd, 1};
            so[i] = PO[hx(off)]; PO[hx(off)] = i + 1;
            sa[i] = PA[hx((uintptr_t)r)]; PA[hx((uintptr_t)r)] = i + 1;
            sh[i] = PH[der_h]; PH[der_h] = i + 1;
            neufs++;
        }
        pthread_mutex_unlock(&m);
    }
    return r;
}
void *mmap64(void *a, size_t len, int prot, int flags, int fd, off_t off) { return mmap(a, len, prot, flags, fd, off); }
int munmap(void *a, size_t len)
{
    if (haut) {
        pthread_mutex_lock(&m);
        for (uint32_t k = PA[hx((uintptr_t)a)]; k; k = sa[k - 1]) {
            struct proj *p = &T[k - 1];
            if (p->a == a && (p->etat == 1 || p->etat == 3)) {
                if (p->len == len && p->etat == 1) p->etat = 2; else { p->len = len; jette(k - 1); }
                pthread_mutex_unlock(&m); return 0;
            }
        }
        pthread_mutex_unlock(&m);
    }
    return (int)syscall(SYS_munmap, a, len);
}
__attribute__((destructor)) static void fin(void)
{
    FILE *f = fopen("/dev/shm/v3dv_mapcache.txt", "w");
    if (f) { fprintf(f, "projections neuves=%lu reprises=%lu fermees=%lu adresses evitees=%lu attentes evitees=%lu\n",
                     neufs, repris, fermes, adr_evitees, att_evitees); fclose(f); }
}
