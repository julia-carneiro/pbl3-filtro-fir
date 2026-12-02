/* fir_bloco.h -- Q15.16, coeficientes e o sinal inteiro em blocos (overlap-save).
 *
 * Quem filtra um bloco e trocavel: fir_backend_software() faz a mesma conta
 * do fir_core.v no PC; fir_backend_fpga() (fir_fpga.c) usa a placa. O resto do
 * programa e o mesmo nos dois. */
#ifndef FIR_BLOCO_H
#define FIR_BLOCO_H

#include <stdint.h>

#define FIR_FRAC   16
#define FIR_X_MAX  4096    /* palavras da fir_x e da fir_y */
#define FIR_H_MAX  512     /* palavras da fir_h */

int32_t fir_para_q1516(float v);
float   fir_de_q1516(int32_t q);

/* Le um .hex do projetar_fir.py (uma palavra por linha). Devolve L ou -1. */
int fir_ler_coef(const char *caminho, int32_t *h, int max);

typedef struct {
    /* escreve h[0..L-1] (fir_h) e L (fir_n_taps) */
    int (*carregar_h)(void *ctx, const int32_t *h, int L);
    /* x tem L-1 de historico + n_out novas; devolve n_out saidas em y */
    int (*bloco)(void *ctx, const int32_t *x, int n_out, int32_t *y);
    void *ctx;
} fir_backend;

fir_backend fir_backend_software(void);

/* y[0..n-1] = h * x, bloco a bloco. Com compensa = 1, a saida sai adiantada
 * em D = (L-1)/2 amostras (atraso de grupo), como a saida_esperada do
 * projetar_fir.py. progresso (pode ser NULL) e chamado a cada bloco. */
int fir_filtrar(const fir_backend *b, const int32_t *h, int L,
                const int32_t *x, int n, int32_t *y, int compensa,
                void (*progresso)(int feitas, int total));

#endif
