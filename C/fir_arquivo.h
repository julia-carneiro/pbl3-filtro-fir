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
    int      L_espec;     /* o L que fp/fst pedem; > L quando limitado a fir_h */
    double   fp, fst;     /* a especificacao usada (Hz) */
    uint32_t n, fs;
    int32_t *y;           /* n amostras Q15.16 (malloc: o chamador da free) */
    double   t_filtro;    /* segundos so no filtro */
    char     arquivo[512];/* o caminho gravado (com o %s ja trocado) */
} fir_resultado;

/* saida: um "%s" no caminho vira o nome da janela (ou "sem_filtro" com o
 * filtro desligado), para cada janela gravar o seu arquivo; sem "%s", o
 * caminho e usado como esta. O caminho final fica em r->arquivo.
 * janela = -1: pelas chaves (so com placa = 1).
 * fp, fst: bordas da banda passante e da de rejeicao (Hz); 0 e 0 = o projeto
 * (FIR_FP_HZ, FIR_FST_HZ). O corte fica em (fp + fst)/2 e o L sai de
 * k/((fst - fp)/fs), limitado a FIR_H_MAX - 1. Com outra especificacao o nome
 * da saida ganha "_fp<fp>_fst<fst>". Nao vale com coef_dir. coef_dir = NULL: os
 * coeficientes sao calculados aqui (fir_coef.c, com o fs do WAV); senao vem de
 * <coef_dir>/coef_<janela>.hex. Com placa = 1 o status vai para o display. */
int fir_processar(const char *entrada, const char *saida, const char *coef_dir,
                  int janela, double fp, double fst, int placa,
                  fir_resultado *r, char *erro, int n_erro);

#endif
