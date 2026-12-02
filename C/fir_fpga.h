/* fir_fpga.h -- o fir_core.v na placa, pelas pontes HPS-FPGA (/dev/mem). So Linux. */
#ifndef FIR_FPGA_H
#define FIR_FPGA_H

#include <stdint.h>
#include "fir_bloco.h"

enum { FIR_ST_PARADO, FIR_ST_LENDO, FIR_ST_PROCESSANDO, FIR_ST_GRAVANDO,
       FIR_ST_ERRO, FIR_ST_FIM };

/* 0 se a FPGA esta com o bitstream do FIR; -1 com a explicacao em erro.
 * Nada e acessado na ponte antes de conferir a assinatura e o sysid. */
int  fir_fpga_abrir(char *erro, int n_erro);
void fir_fpga_fechar(void);

fir_backend fir_backend_fpga(void);
uint32_t    fir_fpga_chaves(void);
void        fir_fpga_status(int st);

#endif
