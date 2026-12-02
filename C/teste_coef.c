/* teste_coef.c -- confere o fir_coef.c com os coef_<janela>.hex do projetar_fir.py.
 *
 *   make teste_coef && ./teste_coef ../fir/saida [fs]
 *
 * Para cada janela: o L e cada coeficiente Q15.16 tem de ser iguais, bit a bit.
 * Roda no PC e na placa (o que importa e a libm da placa). */
#include <stdio.h>
#include <stdlib.h>

#include "fir_coef.h"

#define MAX 4096

static const char *const NOMES[4] = { "retangular", "hanning", "hamming", "blackman" };

static int ler_hex(const char *caminho, int32_t *h, int max) {
    FILE *f = fopen(caminho, "r");
    if (!f) return -1;
    unsigned v;
    int n = 0;
    while (n < max && fscanf(f, "%x", &v) == 1) h[n++] = (int32_t)v;
    fclose(f);
    return n;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "uso: %s pasta_dos_coef_hex [fs]\n", argv[0]);
        return 2;
    }
    double fs = argc > 2 ? atof(argv[2]) : 44100.0;
    int falhas = 0;

    for (int j = 0; j < 4; j++) {
        static int32_t ref[MAX], h[MAX];
        char caminho[1024];
        snprintf(caminho, sizeof caminho, "%s/coef_%s.hex", argv[1], NOMES[j]);
        int Lr = ler_hex(caminho, ref, MAX);
        if (Lr < 0) { printf("%-11s nao abri %s\n", NOMES[j], caminho); falhas++; continue; }

        int L = fir_coef_projetar(j, fs, FIR_FP_HZ, FIR_FST_HZ, 0, h, MAX);
        int dif = 0, maior = 0;
        for (int i = 0; i < L && i < Lr; i++) {
            int d = abs(h[i] - ref[i]);
            if (d) {
                if (dif < 5) printf("  %s h[%d]: C %d, Python %d\n", NOMES[j], i, h[i], ref[i]);
                dif++;
            }
            if (d > maior) maior = d;
        }
        int ok = L == Lr && dif == 0;
        printf("%-11s L = %3d (Python %3d), %d diferentes, maior diferenca %d LSB  %s\n",
               NOMES[j], L, Lr, dif, maior, ok ? "IGUAL" : "DIFERENTE");
        if (!ok) falhas++;
    }
    printf(falhas ? "FALHOU\n" : "os 4 iguais, bit a bit, ao projetar_fir.py\n");
    return falhas ? 1 : 0;
}
