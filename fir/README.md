# Filtro FIR (Problema 03)

| arquivo | o que faz |
|---|---|
| `../Quartus/fir_core.v` | o filtro FIR em Verilog |
| `projetar_fir.py`, `fir_comum.py` | calculam os coeficientes das 4 janelas e geram os vetores do testbench |
| `sim/tb_fir_pequeno.v` | teste com h = 1, 2, 1 e x = 3, 0, 2, 5, 1 |
| `sim/tb_fir_core.v` | teste com um bloco do `SinalRuidoso.wav`, comparado com o Python |
| `quartus_fir/` | projeto Quartus só com o `fir_core.v` |

## Gerar os coeficientes

```bash
cd fir
python projetar_fir.py ../SinalRuidoso.wav --janela hamming
```

Gera `saida/coef_<janela>.hex`, a saída esperada `saida/saida_esperada_q1516_<janela>.txt`
e os vetores em `sim/vetores/`. As janelas são `retangular`, `hanning`, `hamming` e
`blackman`. Precisa de `numpy` e `matplotlib`.

Na placa, os coeficientes não vêm destes arquivos: o HPS calcula os da janela das chaves
(`C/fir_coef.c`, a mesma conta do `fir_comum.py`). Para conferir que os dois dão o mesmo
Q15.16, bit a bit:

```bash
cd C && make teste_coef && ./teste_coef ../fir/saida
```

## Simular no ModelSim

1. File > New > Project, com a pasta `fir/sim`.
2. Adicionar `../../Quartus/fir_core.v` e o testbench (`tb_fir_pequeno.v` ou `tb_fir_core.v`).
3. Para o `tb_fir_core.v`: Properties > Verilog & SystemVerilog > Include Directory = `fir/sim/vetores`.
4. Compile > Compile All.
5. Simulate > Start Simulation > `work` > o testbench, com "Enable optimization" desmarcado.
6. No Transcript: `run -all`.

O `tb_fir_pequeno` termina com `OK: o fir_core fez a mesma conta do papel` e o
`tb_fir_core` com `OK: saida do fir_core identica ao modelo Python, bit a bit`.

## Ligação com o HPS

A RAM de entrada tem as L-1 amostras do bloco anterior (zeros no primeiro bloco)
e depois as `n_out` amostras novas. A saída y[0] fica no endereço 0 da RAM de saída.
