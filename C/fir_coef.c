/* fir_coef.c -- passa-baixas FIR por janela, calculado no HPS (ver fir_coef.h).
 *
 * Cada linha espelha uma linha do fir/fir_comum.py, inclusive a ordem das
 * contas: o resultado em Q15.16 tem de bater bit a bit com o coef_<janela>.hex
 * do projetar_fir.py. */
#include "fir_coef.h"

#include <math.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

/* Ifeachor & Jervis, tabela 7.7: N = k / (df/fs). Indice = FIR_JANELAS. */
static const double K_JANELA[4] = { 0.9, 3.1, 3.3, 5.5 };

/* comprimento(): N = ceil(k/df), arredondado para o impar de cima */
static int comprimento(int janela, double df_n) {
    int N = (int)ceil(K_JANELA[janela] / df_n);
    return N % 2 ? N : N + 1;
}

/* janela(): forma centrada, n de -(N-1)/2 a (N-1)/2 */
static double janela_w(int janela, double n, int N) {
    switch (janela) {
    case 0: return 1.0;
    case 1: return 0.5 + 0.5 * cos(2 * M_PI * n / N);
    case 2: return 0.54 + 0.46 * cos(2 * M_PI * n / N);
    default:
        return 0.42 + 0.5 * cos(2 * M_PI * n / (N - 1))
                    + 0.08 * cos(4 * M_PI * n / (N - 1));
    }
}

/* np.sinc(u) = sen(pi*u)/(pi*u), com u = 0 trocado por 1e-20 (da 1.0) */
static double sinc(double u) {
    double y = M_PI * (u == 0.0 ? 1.0e-20 : u);
    return sin(y) / y;
}

/* para_q1516(): np.round arredonda o empate para o par, como o rint() */
static int32_t para_q1516(double v) {
    double q = rint(v * 65536.0);
    if (q < -2147483648.0) q = -2147483648.0;
    if (q > 2147483647.0) q = 2147483647.0;
    return (int32_t)q;
}

int fir_coef_comprimento(int janela, double fs, double fp, double fst) {
    if (janela < 0 || janela > 3 || fs <= 0 || fp <= 0 || fst <= fp) return -1;
    double df_n = (fst - fp) / fs;
    if (K_JANELA[janela] / df_n > 1e6) return 1000001;  /* transicao absurda: nao estoura o int */
    return comprimento(janela, df_n);
}

int fir_coef_projetar(int janela, double fs, double fp, double fst, int L,
                      int32_t *h, int max) {
    if (janela < 0 || janela > 3 || fs <= 0 || fp <= 0 || fst <= fp) return -1;

    /* projetar_fir.py: df = fst - fp, fc = fp + df/2, normalizados por fs */
    double df = fst - fp;
    double fc_n = (fp + df / 2) / fs;

    int N = L;
    if (N <= 0) {
        N = fir_coef_comprimento(janela, fs, fp, fst);
        int teto = max % 2 ? max : max - 1;
        if (N > teto) N = teto;
    }
    if (N < 3 || N > max || N % 2 == 0) return -1;

    /* passa_baixas(): h[n] = 2 fc sinc(2 fc n) * w[n] */
    int meio = (N - 1) / 2;
    for (int i = 0; i < N; i++) {
        int n = i - meio;
        double hd = 2 * fc_n * sinc(2 * fc_n * n);
        double w = janela_w(janela, (double)i - (N - 1) / 2.0, N);
        h[i] = para_q1516(hd * w);
    }
    return N;
}
