/* fir_pendrive.c -- o fluxo do FIR pela linha de comando, sem o app.
 *
 * Na placa (make fir_pendrive), janela e on/off pelas chaves, status no display:
 *   ./fir_pendrive --placa /mnt/usb/SinalRuidoso.wav /mnt/usb/saida_filtrada_%s.wav \
 *                  --ref /mnt/usb/saida_esperada_q1516_hamming.txt
 *
 * No PC (make fir_pendrive_pc), a mesma conta do fir_core.v em software:
 *   ./fir_pendrive_pc -j hamming ../SinalRuidoso.wav saida.wav \
 *                     --ref ../fir/saida/saida_esperada_q1516_hamming.txt
 *
 * Um %s no nome da saida vira a janela (ou sem_filtro): saida_filtrada_hamming.wav.
 * --fp 3175 --fst 3525: outra transicao (corte no meio, L calculado para ela,
 * ate 511); a saida vira saida_filtrada_hamming_fp3175_fst3525.wav.
 * Os coeficientes sao calculados aqui (fir_coef.c), com o fs do WAV.
 * -d: em vez disso, le os coef_<janela>.hex dessa pasta (os do projetar_fir.py). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fir_arquivo.h"

static int comparar(const char *ref, const int32_t *y, uint32_t n) {
    FILE *f = fopen(ref, "r");
    if (!f) { printf("nao abri %s\n", ref); return -1; }
    uint32_t i = 0, dif = 0;
    long long v, maior = 0;
    while (i < n && fscanf(f, "%lld", &v) == 1) {
        long long d = llabs(v - y[i]);
        if (d) dif++;
        if (d > maior) maior = d;
        i++;
    }
    fclose(f);
    int ok = i == n && dif == 0;
    printf("referencia: %u amostras, %u diferentes, maior diferenca %lld LSB%s\n",
           i, dif, maior, ok ? "  -> IGUAL BIT A BIT" : "");
    return ok ? 0 : -1;
}

int main(int argc, char **argv) {
    const char *entrada = NULL, *saida = NULL, *dir = NULL, *ref = NULL;
    int placa = 0, janela = -1;
    double fp = 0, fst = 0;

    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--placa")) placa = 1;
        else if (!strcmp(argv[i], "-d") && i + 1 < argc) dir = argv[++i];
        else if (!strcmp(argv[i], "--ref") && i + 1 < argc) ref = argv[++i];
        else if (!strcmp(argv[i], "--fp") && i + 1 < argc) fp = atof(argv[++i]);
        else if (!strcmp(argv[i], "--fst") && i + 1 < argc) fst = atof(argv[++i]);
        else if (!strcmp(argv[i], "-j") && i + 1 < argc) {
            const char *nome = argv[++i];
            for (int k = 0; k < 4; k++)
                if (!strcmp(nome, FIR_JANELAS[k])) janela = k;
            if (janela < 0) { fprintf(stderr, "janela desconhecida: %s\n", nome); return 2; }
        }
        else if (!entrada) entrada = argv[i];
        else if (!saida) saida = argv[i];
        else { fprintf(stderr, "argumento a mais: %s\n", argv[i]); return 2; }
    }
    if (!entrada || !saida || (!placa && janela < 0)) {
        fprintf(stderr, "uso: %s [--placa] [-j retangular|hanning|hamming|blackman] [--fp Hz --fst Hz] [-d pasta_coef_hex] "
                        "[--ref esperada.txt] entrada.wav saida.wav\n"
                        "     sem --placa, o -j e obrigatorio (nao ha chaves)\n"
                        "     --fp/--fst: bordas da transicao (Hz); sem eles, 3000 e 3700\n", argv[0]);
        return 2;
    }

    if ((fp != 0) != (fst != 0)) { fprintf(stderr, "use --fp e --fst juntos\n"); return 2; }
    fir_resultado r;
    char erro[640];
    printf("entrada %s -> saida %s (%s)\n", entrada, saida, placa ? "FIR na FPGA" : "FIR em software");
    if (fir_processar(entrada, saida, dir, janela, fp, fst, placa, &r, erro, sizeof erro) < 0) {
        fprintf(stderr, "ERRO: %s\n", erro);
        return 1;
    }
    if (r.ligado)
        printf("janela %s, fp = %.0f Hz, fst = %.0f Hz (transicao %.0f Hz), L = %d%s, "
               "%u amostras a %u Hz, filtro em %.3f s\n",
               FIR_JANELAS[r.janela], r.fp, r.fst, r.fst - r.fp, r.L,
               r.L_espec > r.L ? " (limitado: a especificacao pede mais)" : "",
               r.n, r.fs, r.t_filtro);
    else
        printf("filtro desligado (SW0 = 0): saida = entrada, %u amostras\n", r.n);
    printf("gravado: %s\n", r.arquivo);

    int ok = ref ? comparar(ref, r.y, r.n) : 0;
    free(r.y);
    return ok == 0 ? 0 : 1;
}
