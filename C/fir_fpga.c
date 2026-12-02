#include "fir_fpga.h"

#include <fcntl.h>
#include <stdio.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#include "address_map_arm.h"
#include "hps_0.h"

#if defined(FIR_X_BASE) && defined(FIR_Y_BASE) && defined(FIR_H_BASE) && \
    defined(FIR_START_BASE) && defined(FIR_DONE_BASE) && defined(FIR_N_TAPS_BASE) && \
    defined(FIR_N_OUT_BASE) && defined(FIR_SW_BASE) && defined(FIR_STATUS_BASE)

#define PAGINA        0x1000U
#define FPGAMGR_BASE  0xFF706000U
#define FPGAMGR_GPI   0x14U
#define ASSINATURA    0x4D525048U        /* "MRPH", ligada no h2f_gp_in pelo ghrd_top.v */
#define H2F_SPAN      ((FIR_H_BASE + FIR_H_SPAN + PAGINA - 1) & ~(PAGINA - 1))
#define TIMEOUT_MS    2000

static int g_fd = -1;
static volatile uint8_t *g_h2f, *g_lw;

#define MEM(base)  ((volatile int32_t *)(g_h2f + (base)))
#define PIO(base)  ((volatile uint32_t *)(g_lw + (base)))

static void *mapear(uint32_t fisico, uint32_t span) {
    if (g_fd < 0) return NULL;
    void *p = mmap(NULL, span, PROT_READ | PROT_WRITE, MAP_SHARED, g_fd, fisico);
    return p == MAP_FAILED ? NULL : p;
}

int fir_fpga_abrir(char *erro, int n_erro) {
    g_fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (g_fd < 0) { snprintf(erro, n_erro, "/dev/mem: rode como root"); return -1; }

    /* Acesso a endereco sem componente trava o barramento: primeiro a
     * assinatura (registrador do HPS, sempre existe), depois o sysid. */
    volatile uint32_t *mgr = mapear(FPGAMGR_BASE, PAGINA);
    uint32_t gpi = mgr ? mgr[FPGAMGR_GPI / 4] : 0;
    if (mgr) munmap((void *)mgr, PAGINA);
    if (gpi != ASSINATURA) {
        snprintf(erro, n_erro, "FPGA sem o bitstream do Morphe: rode o morphe-up.sh");
        fir_fpga_fechar();
        return -1;
    }
    volatile uint32_t *sysid = mapear(LW_BRIDGE_BASE + SYSID_QSYS_BASE, PAGINA);
    uint32_t ts = sysid ? sysid[1] : 0;
    if (sysid) munmap((void *)sysid, PAGINA);
    if (ts != SYSID_QSYS_TIMESTAMP) {
        snprintf(erro, n_erro, "bitstream na FPGA (sysid %u) nao e o deste hps_0.h (%u): "
                 "rode o morphe-up.sh com o .sof do FIR", ts, SYSID_QSYS_TIMESTAMP);
        fir_fpga_fechar();
        return -1;
    }

    g_h2f = mapear(FPGA_ONCHIP_BASE, H2F_SPAN);
    g_lw  = mapear(LW_BRIDGE_BASE, LW_BRIDGE_SPAN);
    if (!g_h2f || !g_lw) {
        snprintf(erro, n_erro, "mmap das pontes falhou");
        fir_fpga_fechar();
        return -1;
    }
    *PIO(FIR_START_BASE) = 0;
    return 0;
}

void fir_fpga_fechar(void) {
    if (g_h2f) munmap((void *)g_h2f, H2F_SPAN);
    if (g_lw)  munmap((void *)g_lw, LW_BRIDGE_SPAN);
    if (g_fd >= 0) close(g_fd);
    g_h2f = g_lw = NULL;
    g_fd = -1;
}

uint32_t fir_fpga_chaves(void) { return *PIO(FIR_SW_BASE) & 0x3FF; }
void     fir_fpga_status(int st) { *PIO(FIR_STATUS_BASE) = (uint32_t)st; }

static int g_L;

static int fpga_carregar_h(void *ctx, const int32_t *h, int L) {
    (void)ctx;
    for (int k = 0; k < L; k++) MEM(FIR_H_BASE)[k] = h[k];
    *PIO(FIR_N_TAPS_BASE) = (uint32_t)L;
    g_L = L;
    return 0;
}

static long ms_desde(const struct timespec *t0) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (t.tv_sec - t0->tv_sec) * 1000L + (t.tv_nsec - t0->tv_nsec) / 1000000L;
}

static int fpga_bloco(void *ctx, const int32_t *x, int n_out, int32_t *y) {
    (void)ctx;
    for (int i = 0; i < g_L - 1 + n_out; i++) MEM(FIR_X_BASE)[i] = x[i];
    *PIO(FIR_N_OUT_BASE) = (uint32_t)n_out;

    *PIO(FIR_START_BASE) = 0;
    *PIO(FIR_START_BASE) = 1;
    struct timespec t0;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    while ((*PIO(FIR_DONE_BASE) & 1) == 0) {
        if (ms_desde(&t0) > TIMEOUT_MS) {
            *PIO(FIR_START_BASE) = 0;
            return -1;
        }
    }
    for (int i = 0; i < n_out; i++) y[i] = MEM(FIR_Y_BASE)[i];
    *PIO(FIR_START_BASE) = 0;
    return 0;
}

fir_backend fir_backend_fpga(void) {
    fir_backend b = { fpga_carregar_h, fpga_bloco, NULL };
    return b;
}

#else  /* hps_0.h sem o FIR: o servidor compila e recusa o pedido */

int fir_fpga_abrir(char *erro, int n_erro) {
    snprintf(erro, n_erro, "o hps_0.h nao tem o FIR: gere o soc_system e rode gen_hps_header.py");
    return -1;
}
void fir_fpga_fechar(void) {}
fir_backend fir_backend_fpga(void) { return fir_backend_software(); }
uint32_t fir_fpga_chaves(void) { return 0; }
void fir_fpga_status(int st) { (void)st; }

#endif
