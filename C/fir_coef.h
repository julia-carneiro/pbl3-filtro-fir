/* fir_coef.h -- projeto do passa-baixas FIR por janela, no HPS.
 *
 * A mesma conta do fir/fir_comum.py (comprimento, janela, passa_baixas,
 * para_q1516), na mesma ordem de operacoes, para dar os mesmos coeficientes
 * Q15.16 que o projetar_fir.py grava em coef_<janela>.hex.
 *
 * fir_coef.c e compilado sem -funsafe-math-optimizations (ver o Makefile):
 * reordenar as contas mudaria o ultimo bit de algum coeficiente. */
#ifndef FIR_COEF_H
#define FIR_COEF_H

#include <stdint.h>

/* Especificacao do filtro (os padroes do projetar_fir.py e do fir_window.py). */
#define FIR_FP_HZ   3000.0   /* borda da banda passante */
#define FIR_FST_HZ  3700.0   /* borda da banda de rejeicao */

/* janela: 0 retangular, 1 hanning, 2 hamming, 3 blackman.
 * Escreve h[0..L-1] em Q15.16 e retorna L, ou -1 (janela invalida ou L > max). */
int fir_coef_projetar(int janela, double fs, double fp, double fst, int32_t *h, int max);

#endif
