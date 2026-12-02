#include "fir_arquivo.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "fir_bloco.h"
#include "fir_coef.h"
#include "fir_wav.h"
#ifndef SEM_FPGA
#include "fir_fpga.h"
#endif

const char *const FIR_JANELAS[4] = { "retangular", "hanning", "hamming", "blackman" };

enum { ST_PARADO, ST_LENDO, ST_PROCESSANDO, ST_GRAVANDO, ST_ERRO, ST_FIM };

static int g_placa;

static void status(int st) {
#ifndef SEM_FPGA
    if (g_placa) fir_fpga_status(st);
#else
    (void)st;
#endif
}

/* troca o primeiro "%s" de modelo por nome (sem printf: o modelo pode vir
 * da linha de comando) */
static void montar_saida(char *dst, size_t n, const char *modelo, const char *nome) {
    const char *p = strstr(modelo, "%s");
    if (!p) { snprintf(dst, n, "%s", modelo); return; }
    snprintf(dst, n, "%.*s%s%s", (int)(p - modelo), modelo, nome, p + 2);
}

static double agora(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

int fir_processar(const char *entrada, const char *saida, const char *coef_dir,
                  int janela, double fp, double fst, int placa,
                  fir_resultado *r, char *erro, int n_erro) {
    const int espec_propria = fp != 0 || fst != 0;
    if (!espec_propria) { fp = FIR_FP_HZ; fst = FIR_FST_HZ; }
    memset(r, 0, sizeof *r);
    r->ligado = 1;
    r->janela = janela;
    r->fp = fp;
    r->fst = fst;
    g_placa = placa;

    fir_backend b = fir_backend_software();
    if (placa) {
#ifdef SEM_FPGA
        snprintf(erro, n_erro, "compilado sem a FPGA");
        return -1;
#else
        if (fir_fpga_abrir(erro, n_erro) < 0) return -1;
        b = fir_backend_fpga();
        if (janela < 0) {
            uint32_t sw = fir_fpga_chaves();
            r->ligado = sw & 1;
            r->janela = (sw >> 1) & 3;
        }
#endif
    }
    if (r->janela < 0 || r->janela > 3) {
        snprintf(erro, n_erro, "janela invalida");
        goto falha;
    }
    if (espec_propria && coef_dir) {
        snprintf(erro, n_erro, "fp/fst escolhidos nao valem com os .hex (-d)");
        goto falha;
    }

    status(ST_LENDO);
    fir_wav w;
    if (fir_wav_ler(entrada, &w, erro, (size_t)n_erro) < 0) goto falha;
    r->n = w.n;
    r->fs = w.fs;
    int32_t *x = malloc((size_t)w.n * sizeof *x);
    r->y = malloc((size_t)w.n * sizeof *r->y);
    if (!x || !r->y) {
        snprintf(erro, n_erro, "sem memoria para %u amostras", w.n);
        free(x);
        fir_wav_liberar(&w);
        goto falha;
    }
    for (uint32_t i = 0; i < w.n; i++) x[i] = fir_para_q1516(w.amostras[i]);

    status(ST_PROCESSANDO);
    if (r->ligado) {
        static int32_t h[FIR_H_MAX];
        if (coef_dir) {
            char coef[512];
            snprintf(coef, sizeof coef, "%s/coef_%s.hex", coef_dir, FIR_JANELAS[r->janela]);
            r->L = fir_ler_coef(coef, h, FIR_H_MAX);
            if (r->L < 0) snprintf(erro, n_erro, "nao li os coeficientes %s", coef);
        } else {
            /* o caminho normal: o HPS projeta o filtro da janela das chaves */
            if (fp <= 0 || fst <= fp || fst >= w.fs / 2.0) {
                snprintf(erro, n_erro, "especificacao invalida: precisa 0 < fp < fst < fs/2 "
                         "(fp = %.0f, fst = %.0f, fs/2 = %.0f Hz)", fp, fst, w.fs / 2.0);
                r->L = -1;
            } else {
                r->L_espec = fir_coef_comprimento(r->janela, w.fs, fp, fst);
                r->L = fir_coef_projetar(r->janela, w.fs, fp, fst, 0, h, FIR_H_MAX);
                if (r->L < 0) snprintf(erro, n_erro, "nao calculei os coeficientes da janela %s",
                                       FIR_JANELAS[r->janela]);
            }
        }
        if (r->L < 0) {
            r->L = 0;
            free(x);
            fir_wav_liberar(&w);
            goto falha;
        }
        double t0 = agora();
        if (fir_filtrar(&b, h, r->L, x, (int)w.n, r->y, 1, NULL) < 0) {
            snprintf(erro, n_erro, placa ? "a FPGA nao respondeu (done nao subiu)" : "falha no filtro");
            free(x);
            fir_wav_liberar(&w);
            goto falha;
        }
        r->t_filtro = agora() - t0;
    } else {
        memcpy(r->y, x, (size_t)w.n * sizeof *x);
    }
    free(x);

    status(ST_GRAVANDO);
    char nome[64];
    if (!r->ligado) snprintf(nome, sizeof nome, "sem_filtro");
    else if (espec_propria) snprintf(nome, sizeof nome, "%s_fp%.0f_fst%.0f",
                                     FIR_JANELAS[r->janela], fp, fst);
    else snprintf(nome, sizeof nome, "%s", FIR_JANELAS[r->janela]);
    montar_saida(r->arquivo, sizeof r->arquivo, saida, nome);
    for (uint32_t i = 0; i < w.n; i++) w.amostras[i] = fir_de_q1516(r->y[i]);
    int gravou = fir_wav_gravar(r->arquivo, w.amostras, w.n, w.fs);
    fir_wav_liberar(&w);
    if (gravou < 0) {
        snprintf(erro, n_erro, "nao gravei %s", r->arquivo);
        goto falha;
    }

    status(ST_FIM);
#ifndef SEM_FPGA
    if (placa) fir_fpga_fechar();
#endif
    return 0;

falha:
    status(ST_ERRO);
#ifndef SEM_FPGA
    if (placa) fir_fpga_fechar();
#endif
    free(r->y);
    r->y = NULL;
    return -1;
}
