"""
fir_window.py -- janela do FIR: o fluxo do Problema 03 disparado pelo app.

O botao manda o pedido FIR (sem payload). Na placa, o servidor le o
SinalRuidoso.wav do pendrive, escolhe a janela pelas chaves (SW0 liga, SW2..SW1
a janela), calcula os coeficientes no HPS (C/fir_coef.c), filtra em blocos no
fir_core.v, grava o saida_filtrada.wav no
pendrive e devolve o y em Q15.16.

Aqui, com o mesmo WAV aberto no PC, a janela calcula a referencia com a mesma
conta do projetar_fir.py (fir/fir_comum.py) e mostra: entrada, saida da placa e
referencia no tempo; o erro em LSB; os espectros antes e depois do filtro. A
comparacao tem de dar igual bit a bit.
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
from fir_comum import (comprimento, filtrar_q1516, ler_wav, passa_baixas,  # noqa: E402
                       para_q1516, de_q1516, welch)

# A especificacao do filtro: a mesma do C/fir_coef.h (FIR_FP_HZ, FIR_FST_HZ)
# e os padroes do projetar_fir.py. Mudar aqui exige mudar la tambem.
FP_HZ = 3000.0
FST_HZ = 3700.0

ZOOM_S = (1.0, 1.05)     # trecho mostrado no tempo; a barra de ferramentas da zoom/pan


def referencia(x: np.ndarray, fs: int, janela: str, ligado: bool) -> tuple[np.ndarray, int]:
    """A saida que o hardware tem de dar (Q15.16) e o L do projeto, com o
    atraso de grupo compensado, como o saida_esperada do projetar_fir.py."""
    xq = para_q1516(x)
    if not ligado:
        return xq, 0
    df_n = (FST_HZ - FP_HZ) / fs
    fc_n = (FP_HZ + (FST_HZ - FP_HZ) / 2) / fs
    N = comprimento(janela, df_n)
    hq = para_q1516(passa_baixas(fc_n, N, janela))
    D = (N - 1) // 2
    xz = np.concatenate([xq, np.zeros(D, dtype=np.int64)])
    return filtrar_q1516(xz, hq)[D:D + x.size], N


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
        self.x: Optional[np.ndarray] = None
        self.fs = 0
        self.y_q: Optional[np.ndarray] = None
        self.ref_q: Optional[np.ndarray] = None

        self.status = tk.StringVar(value="Espete o pendrive na placa, escolha a janela nas "
                                         "chaves e clique em Processar pendrive.")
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
        self._hint(placa, "No pendrive: SinalRuidoso.wav. A placa calcula os coeficientes.\n"
                          "SW0 liga o filtro. SW2..SW1 escolhem a janela:\n"
                          "00 retangular · 01 hanning · 10 hamming · 11 blackman.\n"
                          "A placa grava saida_filtrada.wav no pendrive.")
        self.btn = ttk.Button(placa, text="Processar pendrive", style="Primary.TButton",
                              command=self._on_processar)
        self.btn.pack(fill="x")

        pc = self._card(parent, "Referência no PC")
        self._hint(pc, "O mesmo WAV que está no pendrive. A referência usa a conta do "
                       f"projetar_fir.py (fp = {FP_HZ:.0f} Hz, fst = {FST_HZ:.0f} Hz).")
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
        self.ax_t.set_title("Tempo: entrada, saída da placa e referência", fontsize=10)
        self.ax_e.set_title("Erro: placa − referência (LSB de Q15.16)", fontsize=10)
        self.ax_f.set_title("Espectro (Welch): antes e depois do filtro", fontsize=10)

        if self.x is not None and self.y_q is not None:
            t = np.arange(self.x.size) / self.fs
            self.ax_t.plot(t, self.x, color=dsp.COLOR_X, lw=0.8, alpha=0.5, label="entrada x")
            self.ax_t.plot(t, de_q1516(self.ref_q), color="k", lw=1.4, ls="--",
                           label="referência (Python)")
            self.ax_t.plot(t, de_q1516(self.y_q), color=dsp.COLOR_Y, lw=0.9, label="saída da placa")
            self.ax_t.set_xlim(*ZOOM_S)
            trecho = self.x[int(ZOOM_S[0] * self.fs):int(ZOOM_S[1] * self.fs)]
            if trecho.size:
                m = 1.1 * float(np.max(np.abs(trecho)))
                self.ax_t.set_ylim(-m, m)
            self.ax_t.set_xlabel("t (s)")
            self.ax_t.legend(fontsize=8, loc="upper right")

            self.ax_e.plot(t, (self.y_q - self.ref_q).astype(float), color="tab:red", lw=0.8)
            self.ax_e.set_xlabel("t (s)")

            f, Px = welch(self.x, self.fs)
            _, Py = welch(de_q1516(self.y_q), self.fs)
            self.ax_f.plot(f, 10 * np.log10(Px + 1e-30), color=dsp.COLOR_X, lw=0.9, label="entrada")
            self.ax_f.plot(f, 10 * np.log10(Py + 1e-30), color=dsp.COLOR_Y, lw=0.9, label="saída da placa")
            for fr, cor in ((FP_HZ, "g"), (FST_HZ, "r")):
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
        caminho = self.var_wav.get()
        try:
            x, fs = ler_wav(caminho)
        except Exception as e:
            messagebox.showerror("WAV no PC", f"Não li o WAV de referência:\n{e}")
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
                y_q, info = decode_fir_response(client.request(build_fir_request()))
                dt = time.monotonic() - t0
                self.after(0, lambda: self._on_resultado(x, fs, y_q, info, dt))
            except Exception as e:
                self.after(0, lambda err=e: self._on_erro(err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_resultado(self, x, fs, y_q, info, dt):
        self.btn.config(state="normal")
        if y_q.size != x.size:
            self._on_erro(RuntimeError(
                f"a placa devolveu {y_q.size} amostras e o WAV do PC tem {x.size}: "
                "não é o mesmo arquivo do pendrive?"))
            return
        ref_q, N = referencia(x, fs, info["janela"], info["ligado"])
        self.x, self.fs, self.y_q, self.ref_q = x, fs, y_q, ref_q

        dif = np.abs(y_q - ref_q)
        iguais = int(np.sum(dif == 0))
        filtro = (f"janela {info['janela']}, L = {info['L']}" if info["ligado"]
                  else "filtro desligado (SW0 = 0)")
        self.var_res.set(f"{filtro}\n{y_q.size} amostras a {fs} Hz\n"
                         f"iguais à referência: {iguais} de {y_q.size}\n"
                         f"maior diferença: {int(dif.max())} LSB\n"
                         f"tempo total (rede + placa): {dt:.1f} s")
        self._redraw()

        if info["ligado"] and info["L"] != N:
            self.status.set(f"ATENÇÃO: a placa usou L = {info['L']}, mas o projeto padrão da janela "
                            f"{info['janela']} tem L = {N}: o fp/fst do C/fir_coef.h e o daqui "
                            "não são os mesmos.")
        elif iguais == y_q.size:
            self.status.set(f"OK: {filtro}. A saída da placa é igual, bit a bit, à referência do "
                            "Python. saida_filtrada.wav gravado no pendrive.")
        else:
            self.status.set(f"ATENÇÃO: só {iguais} de {y_q.size} amostras iguais à referência "
                            f"(maior diferença: {int(dif.max())} LSB).")

    def _on_erro(self, err: Exception):
        self.btn.config(state="normal")
        self.status.set("Erro — ver mensagem.")
        messagebox.showerror("Erro no FIR", str(err))
