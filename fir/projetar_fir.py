"""
Projeta o passa-baixas FIR das 4 janelas e gera os coeficientes, os WAVs de
referencia e os vetores do testbench.

    python projetar_fir.py ../SinalRuidoso.wav --janela hamming
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import matplotlib
import matplotlib.pyplot as plt

from fir_comum import (JANELAS, ESCALA, comprimento, de_q1516, filtrar_q1516, gravar_wav,
                       hex32, ler_wav, para_q1516, passa_baixas, resposta, welch)

AQUI = os.path.dirname(os.path.abspath(__file__))


def medir(h, fs, fp, fst):
    """Retorna (ripple da banda passante, atenuacao minima), em dB."""
    f, H = resposta(h, fs)
    HdB = 20 * np.log10(H + 1e-300)
    return np.max(np.abs(HdB[f <= fp])), -np.max(HdB[f >= fst])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wav")
    ap.add_argument("--fp", type=float, default=3000.0, help="borda da banda passante (Hz)")
    ap.add_argument("--fst", type=float, default=3700.0, help="borda da banda de rejeicao (Hz)")
    ap.add_argument("--janela", default="hamming", choices=list(JANELAS))
    ap.add_argument("--palavras-x", type=int, default=4096,
                    help="tamanho da RAM de entrada da FPGA (para o vetor do testbench)")
    ap.add_argument("--saida", default=os.path.join(AQUI, "saida"))
    ap.add_argument("--mostrar", action="store_true", help="abre as figuras alem de salvar")
    a = ap.parse_args()
    if not a.mostrar:
        matplotlib.use("Agg")

    x, fs = ler_wav(a.wav)
    os.makedirs(a.saida, exist_ok=True)

    df = a.fst - a.fp
    df_n = df / fs
    fc = a.fp + df / 2
    fc_n = fc / fs
    print(f"fs = {fs} Hz   fp = {a.fp:.0f} Hz   fst = {a.fst:.0f} Hz")
    print(f"df = fst - fp = {df:.0f} Hz  ->  df/fs = {df_n:.6f}")
    print(f"fc = fp + df/2 = {fc:.0f} Hz  ->  fc/fs = {fc_n:.6f}   (wc = {2 * np.pi * fc_n:.5f} rad/amostra)\n")

    print(f"{'janela':<11}{'k':>5}{'N = k/(df/fs)':>16}{'N impar':>9}{'As tabela':>11}"
          f"{'As float':>10}{'As Q15.16':>11}{'ripple dB':>11}")
    projetos = {}
    for nome, (k, _, as_tab) in JANELAS.items():
        N = comprimento(nome, df_n)
        h = passa_baixas(fc_n, N, nome)
        hq = para_q1516(h)
        rp, As = medir(h, fs, a.fp, a.fst)
        _, Asq = medir(de_q1516(hq), fs, a.fp, a.fst)
        projetos[nome] = (N, h, hq)
        print(f"{nome:<11}{k:>5}{k / df_n:>16.1f}{N:>9}{as_tab:>9} dB{As:>8.1f} dB{Asq:>8.1f} dB{rp:>11.4f}")

        base = os.path.join(a.saida, f"coef_{nome}")
        with open(base + ".hex", "w") as fh:
            fh.write("\n".join(hex32(hq)) + "\n")
        np.savetxt(base + ".txt", np.column_stack([h, hq]), fmt=["%.12e", "%d"],
                   header=f"{nome}: N={N} fc={fc:.1f}Hz fs={fs}Hz  colunas: float, Q15.16 (inteiro)")

    N, h, hq = projetos[a.janela]
    D = (N - 1) // 2
    print(f"\nescolhida: {a.janela}, N = {N}, atraso de grupo D = (N-1)/2 = {D} amostras "
          f"= {1000 * D / fs:.2f} ms")
    print(f"  maior |h| = {np.abs(h).max():.6f} -> {np.abs(hq).max()} em Q15.16; "
          f"soma h (ganho DC) = {h.sum():.6f}")
    print(f"  erro de quantizacao dos coeficientes: max {np.abs(de_q1516(hq) - h).max():.2e} "
          f"(1/2 LSB = {0.5 / ESCALA:.2e})")

    xq = para_q1516(x)
    y_hw = filtrar_q1516(xq, hq)
    y_f = np.convolve(x, h)[:x.size]
    err = de_q1516(y_hw) - y_f
    lsb = 1 / ESCALA
    snr_q = 10 * np.log10(np.sum(y_f ** 2) / np.sum(err ** 2))
    print(f"\nhardware (Q15.16) x float64, {x.size} amostras:")
    print(f"  erro max {np.abs(err).max():.3e} ({np.abs(err).max() / lsb:.1f} LSB)   "
          f"rms {np.sqrt(np.mean(err ** 2)):.3e} ({np.sqrt(np.mean(err ** 2)) / lsb:.2f} LSB)   "
          f"SNR de quantizacao {snr_q:.1f} dB")
    acc_max = np.abs(np.convolve(xq, hq)).max()
    print(f"  maior |acumulador| = {acc_max} ~ 2^{np.log2(acc_max):.1f}  "
          f"(o fir_core usa 64 bits; |y| max = {np.abs(de_q1516(y_hw)).max():.3f}, sem saturar)")

    fw, Px = welch(x[2000:-2000], fs, 8192)
    _, Py = welch(y_f[2000:-2000], fs, 8192)
    m_r = fw >= a.fst
    m_p = fw <= a.fp
    print(f"\nruido acima de {a.fst:.0f} Hz: {10 * np.log10(np.sum(Px[m_r])):.1f} dB antes, "
          f"{10 * np.log10(np.sum(Py[m_r])):.1f} dB depois "
          f"(-{10 * np.log10(np.sum(Px[m_r]) / np.sum(Py[m_r])):.1f} dB)")
    print(f"razao banda passante / resto: {10 * np.log10(np.sum(Px[m_p]) / np.sum(Px[m_r])):.1f} dB antes, "
          f"{10 * np.log10(np.sum(Py[m_p]) / np.sum(Py[m_r])):.1f} dB depois")

    # compensa o atraso de grupo D
    xz = np.concatenate([x, np.zeros(D)])
    gravar_wav(os.path.join(a.saida, "referencia_float.wav"), np.convolve(xz, h)[D:D + x.size], fs)
    y_hw_c = filtrar_q1516(para_q1516(xz), hq)[D:D + x.size]
    gravar_wav(os.path.join(a.saida, f"saida_esperada_q1516_{a.janela}.wav"), de_q1516(y_hw_c), fs)
    np.savetxt(os.path.join(a.saida, f"saida_esperada_q1516_{a.janela}.txt"), y_hw_c, fmt="%d")

    # vetores do testbench: bloco 0 com L-1 zeros de historia
    vet = os.path.join(AQUI, "sim", "vetores")
    os.makedirs(vet, exist_ok=True)
    n_out = a.palavras_x - (N - 1)
    x_ram = np.concatenate([np.zeros(N - 1, dtype=np.int64), xq[:n_out]])
    for nome, v in (("tb_x.hex", x_ram), ("tb_h.hex", hq), ("tb_y.hex", y_hw[:n_out])):
        with open(os.path.join(vet, nome), "w") as fh:
            fh.write("\n".join(hex32(v)) + "\n")
    with open(os.path.join(vet, "tb_param.vh"), "w") as fh:
        fh.write(f"// gerado por projetar_fir.py: janela {a.janela}, fp {a.fp:.0f} Hz, fst {a.fst:.0f} Hz\n"
                 f"localparam TB_N_TAPS = {N};\nlocalparam TB_N_OUT  = {n_out};\n"
                 f"localparam TB_X_WORDS = {a.palavras_x};\n")
    print(f"\ntestbench: bloco 0 ({N - 1} zeros de historia + {n_out} amostras) em {vet}")

    fig, ax = plt.subplots(2, 1, figsize=(12, 9))
    for nome, (Nj, hj, _) in projetos.items():
        f, H = resposta(hj, fs)
        ax[0].plot(f, 20 * np.log10(H + 1e-12), label=f"{nome} (N={Nj})", lw=0.9)
        ax[1].plot(f, 20 * np.log10(H + 1e-12), lw=0.9)
    for eixo in ax:
        eixo.axvline(a.fp, color="g", ls="--", lw=0.8)
        eixo.axvline(a.fst, color="r", ls="--", lw=0.8)
        eixo.grid(alpha=0.4)
        eixo.set(xlabel="f (Hz)", ylabel="|H| (dB)")
    ax[0].set(title=f"as quatro janelas, fc = {fc:.0f} Hz", ylim=(-130, 5))
    ax[0].legend()
    ax[1].set(title="zoom na transicao", xlim=(a.fp - 1500, a.fst + 1500), ylim=(-100, 3))
    fig.tight_layout()
    fig.savefig(os.path.join(a.saida, "janelas.png"), dpi=90)

    fig, ax = plt.subplots(3, 1, figsize=(12, 12))
    n = np.arange(N) - D
    ax[0].stem(n, h, markerfmt=".", basefmt=" ")
    ax[0].set(title=f"h[n], {a.janela}, N = {N}", xlabel="n - D")
    f, H = resposta(h, fs)
    _, Hq = resposta(de_q1516(hq), fs)
    ax[1].plot(f, 20 * np.log10(H + 1e-12), label="float64")
    ax[1].plot(f, 20 * np.log10(Hq + 1e-12), label="Q15.16", lw=0.7)
    ax[1].set(title="resposta em frequencia", xlabel="f (Hz)", ylabel="dB", ylim=(-140, 5))
    ax[1].legend()
    ax[2].plot(fw, 10 * np.log10(Px + 1e-300), label="entrada", lw=0.8)
    ax[2].plot(fw, 10 * np.log10(Py + 1e-300), label="saida (float)", lw=0.8)
    ax[2].set(title="PSD antes e depois", xlabel="f (Hz)", ylabel="dB/Hz")
    ax[2].legend()
    for eixo in ax[1:]:
        eixo.axvline(a.fp, color="g", ls="--", lw=0.8)
        eixo.axvline(a.fst, color="r", ls="--", lw=0.8)
        eixo.grid(alpha=0.4)
    fig.tight_layout()
    fig.savefig(os.path.join(a.saida, f"filtro_{a.janela}.png"), dpi=90)
    print(f"arquivos em {a.saida}")
    if a.mostrar:
        plt.show()


if __name__ == "__main__":
    main()
