"""
fir_window.py -- janela do FIR: o fluxo do Problema 03 disparado pelo app.

O botao manda o pedido FIR (sem payload). Na placa, o servidor le o
SinalRuidoso.wav do pendrive, escolhe a janela pelas chaves (SW0 liga, SW2..SW1
a janela), calcula os coeficientes no HPS (C/fir_coef.c), filtra em blocos no
fir_core.v, grava o saida_filtrada_<janela>.wav
no pendrive e devolve o y em Q15.16.

Aqui, com o mesmo WAV aberto no PC, a janela calcula duas referencias:
  - o modelo em ponto fixo (a conta do fir_core.v, fir/fir_comum.py): a placa
    tem de dar igual bit a bit -- prova que o hardware esta certo;
  - o filtro ideal em float64: a diferenca e o erro do ponto fixo (Q15.16),
    mostrado no grafico do meio com RMS, maximo e SNR.
E mostra a entrada e a saida no tempo e os espectros antes e depois do filtro.
"""
from __future__ import annotations

import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from typing import Optional

import numpy as np

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import dsp_core as dsp
import morphe_theme as theme
from morphe_protocol import build_fir_request, decode_fir_response
from plot_toolbar import PlotToolbar

_RAIZ = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(_RAIZ, "fir"))
from fir_comum import (ESCALA, JANELAS, comprimento, filtrar_q1516, ler_wav,  # noqa: E402
                       passa_baixas, para_q1516, de_q1516, welch)

# A especificacao do filtro: a mesma do C/fir_coef.h (FIR_FP_HZ, FIR_FST_HZ)
# e os padroes do projetar_fir.py. Mudar aqui exige mudar la tambem.
FP_HZ = 3000.0
FST_HZ = 3700.0

ZOOM_S = (1.0, 1.05)     # trecho mostrado no tempo; a barra de ferramentas da zoom/pan


L_MAX = 511   # o maior L impar que cabe na fir_h (512 palavras), como no C


def referencia(x: np.ndarray, fs: int, janela: str, ligado: bool,
               fp: float = FP_HZ, fst: float = FST_HZ
               ) -> tuple[np.ndarray, np.ndarray, int, int]:
    """(modelo Q15.16, ideal float64, L usado, L que fp/fst pedem), com o
    atraso de grupo compensado, como o saida_esperada e o referencia_float do
    projetar_fir.py. A mesma conta do C/fir_coef.c: corte em (fp + fst)/2, L de
    k/((fst - fp)/fs), limitado a L_MAX.
    O modelo e o que o hardware tem de dar, bit a bit; o ideal e o filtro sem
    quantizacao (coeficientes, entrada e soma em float64)."""
    xq = para_q1516(x)
    if not ligado:
        return xq, np.asarray(x, dtype=np.float64), 0, 0
    df = fst - fp
    fc_n = (fp + df / 2) / fs
    N_espec = comprimento(janela, df / fs)
    N = min(N_espec, L_MAX)
    h = passa_baixas(fc_n, N, janela)
    D = (h.size - 1) // 2
    xz = np.concatenate([xq, np.zeros(D, dtype=np.int64)])
    modelo = filtrar_q1516(xz, para_q1516(h))[D:D + x.size]
    ideal = np.convolve(np.concatenate([x, np.zeros(D)]), h)[D:D + x.size]
    return modelo, ideal, N, N_espec


def erro_ponto_fixo(y_q: np.ndarray, ideal: np.ndarray, L: int) -> tuple[np.ndarray, dict]:
    """Erro da saida Q15.16 contra o ideal, em LSB, e as medidas dele.

    max_miolo ignora as L primeiras e ultimas amostras: o SinalRuidoso.wav tem
    um transitorio nas pontas (|x| chega a 185, contra ~1 no resto), e o erro
    dos coeficientes, proporcional a |x|, passa de 100 LSB so ali."""
    e = de_q1516(y_q) - ideal
    e_lsb = e * ESCALA
    snr = (10 * np.log10(np.sum(ideal ** 2) / np.sum(e ** 2))
           if np.any(e) else float("inf"))
    k = max(L, 1)
    miolo = e_lsb[k:-k] if e_lsb.size > 2 * k else e_lsb
    return e_lsb, {"rms": float(np.sqrt(np.mean(e_lsb ** 2))),
                   "max": float(np.max(np.abs(e_lsb))),
                   "max_miolo": float(np.max(np.abs(miolo))) if miolo.size else 0.0,
                   "snr": float(snr)}


def arquivo_saida(info: dict, fp: int, fst: int) -> str:
    """O nome que a placa grava (MORPHE_FIR_SAIDA no C/morphe_config.h);
    fp = fst = 0: a especificacao do projeto."""
    if not info["ligado"]:
        return "saida_filtrada_sem_filtro.wav"
    espec = f"_fp{fp}_fst{fst}" if fp or fst else ""
    return f"saida_filtrada_{info['janela']}{espec}.wav"


class FirWindow(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Morphe — FIR: pendrive → FPGA → pendrive")
        self.geometry("1280x860")
        self.configure(bg=theme.COLORS["bg"])
        theme.setup_styles(self)

        padrao = os.path.join(_RAIZ, "SinalRuidoso.wav")
        self.var_wav = tk.StringVar(value=padrao if os.path.exists(padrao) else "")
        self.var_res = tk.StringVar(value="—")
        self.var_fp = tk.StringVar(value="0")
        self.var_fst = tk.StringVar(value="0")
        self.fp, self.fst = FP_HZ, FST_HZ   # a especificacao do ultimo resultado
        self.x: Optional[np.ndarray] = None
        self.fs = 0
        self.y_q: Optional[np.ndarray] = None
        self.e_lsb: Optional[np.ndarray] = None
        self.medidas: dict = {}

        self.status = tk.StringVar(value="")
        theme.make_status_bar(self, self.status).pack(side="bottom", fill="x")

        root = ttk.Frame(self, style="Main.TFrame", padding=12)
        root.pack(fill="both", expand=True)
        lado = ttk.Frame(root, style="Main.TFrame", width=320)
        lado.pack(side="left", fill="y", padx=(0, 12))
        self._build_sidebar(lado)
        area = ttk.Frame(root, style="Main.TFrame")
        area.pack(side="right", fill="both", expand=True)
        self._build_plots(area)
        self._redraw()

    # ------------------------------------------------------------------
    def _card(self, parent, titulo):
        c = ttk.LabelFrame(parent, text=f" {titulo} ", style="Card.TLabelframe",
                           padding=(14, 12, 14, 14))
        c.pack(fill="x", pady=(0, 12))
        return c

    def _hint(self, parent, texto):
        ttk.Label(parent, style="SectionHint.TLabel", wraplength=290, justify="left",
                  text=texto).pack(anchor="w", pady=(0, 8))

    def _build_sidebar(self, parent):
        placa = self._card(parent, "Na placa")
        self._hint(placa, "SW0 liga o filtro. SW2..SW1: 00 retangular · 01 hanning · "
                          "10 hamming · 11 blackman.")
        for rotulo, var in (("fp, fim da banda passante (Hz):", self.var_fp),
                            ("fst, início da rejeição (Hz):", self.var_fst)):
            linha = ttk.Frame(placa, style="Card.TFrame")
            linha.pack(fill="x", pady=(0, 4))
            ttk.Label(linha, text=rotulo).pack(side="left")
            ttk.Spinbox(linha, textvariable=var, from_=0, to=22000, increment=50,
                        width=7).pack(side="right")
        self._hint(placa, f"0 e 0 = o projeto (fp = {FP_HZ:.0f}, fst = {FST_HZ:.0f} Hz). "
                          "A placa calcula o L da janela para a transição fst − fp.")
        self.btn = ttk.Button(placa, text="Processar pendrive", style="Primary.TButton",
                              command=self._on_processar)
        self.btn.pack(fill="x")

        pc = self._card(parent, "Referência no PC")
        ttk.Label(pc, textvariable=self.var_wav, style="SectionHint.TLabel",
                  wraplength=290, justify="left").pack(anchor="w", pady=(0, 6))
        ttk.Button(pc, text="Escolher WAV…", command=self._on_escolher).pack(fill="x")

        res = self._card(parent, "Resultado")
        ttk.Label(res, textvariable=self.var_res, justify="left",
                  wraplength=290).pack(anchor="w")

    def _build_plots(self, parent):
        self.fig = Figure(figsize=(8, 8.4), dpi=100)
        self.fig.patch.set_facecolor(theme.COLORS["bg"])
        self.ax_t = self.fig.add_subplot(311)
        self.ax_e = self.fig.add_subplot(312)
        self.ax_f = self.fig.add_subplot(313)
        self.canvas = FigureCanvasTkAgg(self.fig, master=parent)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.toolbar = PlotToolbar(self.canvas)

    def _redraw(self):
        for ax in (self.ax_t, self.ax_e, self.ax_f):
            ax.clear()
            ax.grid(alpha=0.3)
        self.ax_t.set_title("Tempo: entrada e saída da placa", fontsize=10)
        self.ax_e.set_title("Erro do ponto fixo: placa (Q15.16) − filtro ideal (float64)",
                            fontsize=10)
        self.ax_f.set_title("Espectro (Welch): antes e depois do filtro", fontsize=10)

        if self.x is not None and self.y_q is not None:
            t = np.arange(self.x.size) / self.fs
            self.ax_t.plot(t, self.x, color=dsp.COLOR_X, lw=0.8, alpha=0.5, label="entrada x")
            self.ax_t.plot(t, de_q1516(self.y_q), color=dsp.COLOR_Y, lw=0.9, label="saída da placa")
            self.ax_t.set_xlim(*ZOOM_S)
            trecho = self.x[int(ZOOM_S[0] * self.fs):int(ZOOM_S[1] * self.fs)]
            if trecho.size:
                m = 1.1 * float(np.max(np.abs(trecho)))
                self.ax_t.set_ylim(-m, m)
            self.ax_t.set_xlabel("t (s)")
            self.ax_t.legend(fontsize=8, loc="upper right")

            m = self.medidas
            self.ax_e.plot(t, self.e_lsb, color="tab:red", lw=0.6,
                           label=f"RMS {m['rms']:.2f} LSB · SNR {m['snr']:.1f} dB")
            # escala pelo miolo: os picos das pontas do WAV achatariam o resto
            lim = max(1.3 * m["max_miolo"], 1.0)
            self.ax_e.set_ylim(-lim, lim)
            if m["max"] > lim:
                self.ax_e.text(0.01, 0.95, f"pontas do WAV fora da escala: até {m['max']:.0f} LSB "
                               f"(|x| até {np.max(np.abs(self.x)):.0f}); no resto, até "
                               f"{m['max_miolo']:.0f} LSB",
                               transform=self.ax_e.transAxes, fontsize=8, va="top")
            self.ax_e.set_xlabel("t (s)")
            self.ax_e.set_ylabel("LSB")
            self.ax_e.legend(fontsize=8, loc="upper right")

            f, Px = welch(self.x, self.fs)
            _, Py = welch(de_q1516(self.y_q), self.fs)
            self.ax_f.plot(f, 10 * np.log10(Px + 1e-30), color=dsp.COLOR_X, lw=0.9, label="entrada")
            self.ax_f.plot(f, 10 * np.log10(Py + 1e-30), color=dsp.COLOR_Y, lw=0.9, label="saída da placa")
            for fr, cor in ((self.fp, "g"), (self.fst, "r")):
                self.ax_f.axvline(fr, color=cor, ls="--", lw=0.8)
            self.ax_f.set_xlim(0, min(12000, self.fs / 2))
            self.ax_f.set_xlabel("f (Hz)")
            self.ax_f.set_ylabel("dB")
            self.ax_f.legend(fontsize=8, loc="upper right")

        self.fig.tight_layout()
        self.canvas.draw_idle()

    # ------------------------------------------------------------------
    def _on_escolher(self):
        caminho = filedialog.askopenfilename(parent=self, title="WAV de entrada",
                                             filetypes=[("Áudio WAV", "*.wav")])
        if caminho:
            self.var_wav.set(caminho)

    def _on_processar(self):
        try:
            fp, fst = int(self.var_fp.get() or 0), int(self.var_fst.get() or 0)
        except ValueError:
            messagebox.showerror("Especificação", "fp e fst são números inteiros, em Hz.")
            return
        caminho = self.var_wav.get()
        try:
            x, fs = ler_wav(caminho)
        except Exception as e:
            messagebox.showerror("WAV no PC", f"Não li o WAV de referência:\n{e}")
            return
        if (fp or fst) and not (0 < fp < fst < fs / 2):
            messagebox.showerror("Especificação",
                                 f"Precisa 0 < fp < fst < {fs / 2:.0f} Hz (fs/2), ou os dois em 0 "
                                 "para o projeto.")
            return
        try:
            client = self.master.tcp_panel.make_client()
        except Exception as e:
            messagebox.showerror("Configuração", str(e))
            return
        client.timeout = max(client.timeout, 60.0)   # a placa leva alguns segundos

        self.btn.config(state="disabled")
        self.status.set("Processando na placa: lendo o pendrive, filtrando na FPGA e gravando...")

        def worker():
            t0 = time.monotonic()
            try:
                y_q, info = decode_fir_response(client.request(build_fir_request(fp, fst)))
                dt = time.monotonic() - t0
                self.after(0, lambda: self._on_resultado(x, fs, y_q, info, dt, fp, fst))
            except Exception as e:
                self.after(0, lambda err=e: self._on_erro(err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_resultado(self, x, fs, y_q, info, dt, fp=0, fst=0):
        self.btn.config(state="normal")
        if y_q.size != x.size:
            self._on_erro(RuntimeError(
                f"a placa devolveu {y_q.size} amostras e o WAV do PC tem {x.size}: "
                "não é o mesmo arquivo do pendrive?"))
            return
        self.fp, self.fst = (fp, fst) if fp or fst else (FP_HZ, FST_HZ)
        modelo, ideal, N, N_espec = referencia(x, fs, info["janela"], info["ligado"],
                                               self.fp, self.fst)
        self.x, self.fs, self.y_q = x, fs, y_q
        self.e_lsb, self.medidas = erro_ponto_fixo(y_q, ideal, info["L"])
        m = self.medidas

        dif = np.abs(y_q - modelo)
        iguais = int(np.sum(dif == 0))
        filtro = (f"janela {info['janela']}, L = {info['L']}" if info["ligado"]
                  else "filtro desligado (SW0 = 0)")
        espec = (f"fp {self.fp:.0f} Hz, fst {self.fst:.0f} Hz → transição "
                 f"{self.fst - self.fp:.0f} Hz, corte {(self.fp + self.fst) / 2:.0f} Hz")
        if info["ligado"] and N_espec > N:
            real = JANELAS[info["janela"]][0] * fs / N
            espec += (f"\nL limitado a {N} (pedia {N_espec}): transição real ≈ {real:.0f} Hz")
        self.var_res.set(f"{filtro}\n{espec}\n{y_q.size} amostras a {fs} Hz · {dt:.1f} s\n"
                         f"bit a bit com o modelo: {iguais} de {y_q.size}\n"
                         f"ponto fixo × ideal: RMS {m['rms']:.2f} LSB, SNR {m['snr']:.1f} dB")
        self._redraw()

        if info["ligado"] and info["L"] != N:
            if fp or fst:
                self.status.set(f"ATENÇÃO: fp/fst pediam L = {N} e a placa usou L = {info['L']}: "
                                "o servidor da placa é anterior aos campos fp/fst (rodar o --deploy).")
            else:
                self.status.set(f"ATENÇÃO: a placa usou L = {info['L']}, mas o projeto padrão da "
                                f"janela {info['janela']} tem L = {N}: o fp/fst do C/fir_coef.h e o "
                                "daqui não são os mesmos.")
        elif iguais == y_q.size:
            self.status.set(f"OK: {filtro}. Igual bit a bit ao modelo. "
                            f"{arquivo_saida(info, fp, fst)} gravado no pendrive.")
        else:
            self.status.set(f"ATENÇÃO: só {iguais} de {y_q.size} amostras iguais ao modelo "
                            f"(maior diferença: {int(dif.max())} LSB).")

    def _on_erro(self, err: Exception):
        self.btn.config(state="normal")
        self.status.set("Erro — ver mensagem.")
        messagebox.showerror("Erro no FIR", str(err))
