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
    char     arquivo[512];/* o caminho gravado (com o %s ja trocado) */
} fir_resultado;

/* saida: um "%s" no caminho vira o nome da janela (ou "sem_filtro" com o
 * filtro desligado), para cada janela gravar o seu arquivo; sem "%s", o
 * caminho e usado como esta. O caminho final fica em r->arquivo.
 * janela = -1: pelas chaves (so com placa = 1). L = 0: o L do projeto da
 * janela; L > 0 (impar, ate FIR_H_MAX - 1): esse L, e o nome da saida ganha
 * "_L<L>" (saida_filtrada_hamming_L101.wav). Nao vale com coef_dir. coef_dir = NULL: os
 * coeficientes sao calculados aqui (fir_coef.c, com o fs do WAV); senao vem de
 * <coef_dir>/coef_<janela>.hex. Com placa = 1 o status vai para o display. */
int fir_processar(const char *entrada, const char *saida, const char *coef_dir,
                  int janela, int L, int placa, fir_resultado *r, char *erro, int n_erro);

#endif
