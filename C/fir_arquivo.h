/* fir_arquivo.h -- o fluxo do problema: chaves -> WAV -> blocos no FIR -> WAV.
 * Usado pelo morphe_server.c (botao do app) e pelo fir_pendrive.c (linha de comando). */
#ifndef FIR_ARQUIVO_H
#define FIR_ARQUIVO_H

#include <stdint.h>

extern const char *const FIR_JANELAS[4];   /* indice = SW2..SW1 */

typedef struct {
    int      ligado;      /* SW0 */
    int      janela;      /* 0 retangular, 1 hanning, 2 hamming, 3 blackman */
    int      L;           /* 0 com o filtro desligado */
    uint32_t n, fs;
    int32_t *y;           /* n amostras Q15.16 (malloc: o chamador da free) */
    double   t_filtro;    /* segundos so no filtro */
} fir_resultado;

/* janela = -1: pelas chaves (so com placa = 1). coef_dir = NULL: os
 * coeficientes sao calculados aqui (fir_coef.c, com o fs do WAV); senao vem de
 * <coef_dir>/coef_<janela>.hex. Com placa = 1 o status vai para o display. */
int fir_processar(const char *entrada, const char *saida, const char *coef_dir,
                  int janela, int placa, fir_resultado *r, char *erro, int n_erro);

#endif
