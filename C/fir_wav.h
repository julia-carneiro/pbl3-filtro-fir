/* fir_wav.h -- WAV mono em float de 32 bits (formato 3), o do SinalRuidoso.wav. */
#ifndef FIR_WAV_H
#define FIR_WAV_H

#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint32_t fs;
    uint32_t n;
    float   *amostras;
} fir_wav;

/* 0 se leu; -1 com a explicacao em erro. */
int  fir_wav_ler(const char *caminho, fir_wav *w, char *erro, size_t n_erro);
int  fir_wav_gravar(const char *caminho, const float *a, uint32_t n, uint32_t fs);
void fir_wav_liberar(fir_wav *w);

#endif
