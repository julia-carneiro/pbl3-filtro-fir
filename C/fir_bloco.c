#include "fir_bloco.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int32_t fir_para_q1516(float v) {
    /* rint: empate para o par, como o np.round do projetar_fir.py */
    double q = rint((double)v * (1 << FIR_FRAC));
    if (q > INT32_MAX) return INT32_MAX;
    if (q < INT32_MIN) return INT32_MIN;
    return (int32_t)q;
}

float fir_de_q1516(int32_t q) { return (float)((double)q / (1 << FIR_FRAC)); }

int fir_ler_coef(const char *caminho, int32_t *h, int max) {
    FILE *f = fopen(caminho, "r");
    if (!f) return -1;
    char linha[64];
    int L = 0;
    while (fgets(linha, sizeof linha, f)) {
        char *fim;
        unsigned long v = strtoul(linha, &fim, 16);
        if (fim == linha) continue;             /* linha vazia */
        if (L == max) { fclose(f); return -1; }
        h[L++] = (int32_t)(uint32_t)v;
    }
    fclose(f);
    return L > 0 ? L : -1;
}

/* ---- a mesma conta do fir_core.v, no PC ---- */

typedef struct {
    int32_t h[FIR_H_MAX];
    int     L;
} sw_ctx;

static sw_ctx g_sw;

static int sw_carregar_h(void *ctx, const int32_t *h, int L) {
    sw_ctx *c = ctx;
    memcpy(c->h, h, (size_t)L * sizeof *h);
    c->L = L;
    return 0;
}

static int sw_bloco(void *ctx, const int32_t *x, int n_out, int32_t *y) {
    const sw_ctx *c = ctx;
    for (int n = 0; n < n_out; n++) {
        int64_t acc = 0;
        for (int k = 0; k < c->L; k++)
            acc += (int64_t)c->h[k] * x[n + c->L - 1 - k];
        acc = (acc + (1 << (FIR_FRAC - 1))) >> FIR_FRAC;
        y[n] = acc > INT32_MAX ? INT32_MAX : acc < INT32_MIN ? INT32_MIN : (int32_t)acc;
    }
    return 0;
}

fir_backend fir_backend_software(void) {
    fir_backend b = { sw_carregar_h, sw_bloco, &g_sw };
    return b;
}

/* ---- o sinal inteiro ---- */

int fir_filtrar(const fir_backend *b, const int32_t *h, int L,
                const int32_t *x, int n, int32_t *y, int compensa,
                void (*progresso)(int feitas, int total)) {
    if (L < 1 || L > FIR_H_MAX) return -1;
    if (b->carregar_h(b->ctx, h, L) < 0) return -1;

    const int D = compensa ? (L - 1) / 2 : 0;
    const int total = n + D;                  /* x seguido de D zeros */
    const int n_out_max = FIR_X_MAX - (L - 1);
    static int32_t bx[FIR_X_MAX], by[FIR_X_MAX];

    memset(bx, 0, (size_t)(L - 1) * sizeof *bx);   /* historico do 1o bloco */
    for (int pos = 0; pos < total; ) {
        int m = total - pos < n_out_max ? total - pos : n_out_max;
        for (int j = 0; j < m; j++)
            bx[L - 1 + j] = pos + j < n ? x[pos + j] : 0;
        if (b->bloco(b->ctx, bx, m, by) < 0) return -1;
        for (int j = 0; j < m; j++)
            if (pos + j >= D) y[pos + j - D] = by[j];
        memmove(bx, bx + m, (size_t)(L - 1) * sizeof *bx);   /* ultimas L-1 */
        pos += m;
        if (progresso) progresso(pos < n ? pos : n, n);
    }
    return 0;
}
