#include "fir_wav.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint16_t le16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
static uint32_t le32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
static void pe16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static void pe32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24);
}

int fir_wav_ler(const char *caminho, fir_wav *w, char *erro, size_t n_erro) {
    memset(w, 0, sizeof *w);
    FILE *f = fopen(caminho, "rb");
    if (!f) { snprintf(erro, n_erro, "nao abri %s", caminho); return -1; }

    uint8_t cab[12];
    if (fread(cab, 1, 12, f) != 12 || memcmp(cab, "RIFF", 4) || memcmp(cab + 8, "WAVE", 4)) {
        snprintf(erro, n_erro, "%s nao e WAV (RIFF/WAVE)", caminho);
        fclose(f);
        return -1;
    }

    /* Percorre os chunks: o fmt diz o formato, o data traz as amostras.
     * Outros (LIST, fact...) sao pulados. */
    int tem_fmt = 0;
    uint8_t ck[8];
    while (fread(ck, 1, 8, f) == 8) {
        uint32_t tam = le32(ck + 4);
        if (!memcmp(ck, "fmt ", 4)) {
            uint8_t fmt[16];
            if (tam < 16 || fread(fmt, 1, 16, f) != 16) break;
            uint16_t formato = le16(fmt), canais = le16(fmt + 2), bits = le16(fmt + 14);
            w->fs = le32(fmt + 4);
            if (formato != 3 || canais != 1 || bits != 32) {
                snprintf(erro, n_erro, "%s: esperado float 32 bits mono (formato 3), veio "
                         "formato %u, %u canal(is), %u bits", caminho, formato, canais, bits);
                fclose(f);
                return -1;
            }
            fseek(f, (long)(tam - 16 + (tam & 1)), SEEK_CUR);
            tem_fmt = 1;
        } else if (!memcmp(ck, "data", 4)) {
            if (!tem_fmt) break;
            w->n = tam / 4;
            w->amostras = malloc((size_t)w->n * sizeof(float));
            if (!w->amostras || fread(w->amostras, 4, w->n, f) != w->n) {
                snprintf(erro, n_erro, "%s: dados incompletos", caminho);
                fir_wav_liberar(w);
                fclose(f);
                return -1;
            }
            fclose(f);
            return 0;
        } else {
            fseek(f, (long)(tam + (tam & 1)), SEEK_CUR);
        }
    }
    snprintf(erro, n_erro, "%s: sem chunk fmt/data valido", caminho);
    fclose(f);
    return -1;
}

int fir_wav_gravar(const char *caminho, const float *a, uint32_t n, uint32_t fs) {
    FILE *f = fopen(caminho, "wb");
    if (!f) return -1;
    uint8_t c[44];
    memcpy(c, "RIFF", 4);      pe32(c + 4, 36 + n * 4);
    memcpy(c + 8, "WAVE", 4);
    memcpy(c + 12, "fmt ", 4); pe32(c + 16, 16);
    pe16(c + 20, 3);           pe16(c + 22, 1);          /* float, mono */
    pe32(c + 24, fs);          pe32(c + 28, fs * 4);
    pe16(c + 32, 4);           pe16(c + 34, 32);
    memcpy(c + 36, "data", 4); pe32(c + 40, n * 4);
    int ok = fwrite(c, 1, 44, f) == 44 && fwrite(a, 4, n, f) == n;
    return (fclose(f) == 0 && ok) ? 0 : -1;
}

void fir_wav_liberar(fir_wav *w) {
    free(w->amostras);
    w->amostras = NULL;
    w->n = 0;
}
