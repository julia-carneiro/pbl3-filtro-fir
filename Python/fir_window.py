"""
fir_window.py -- janela do FIR: y[n] = soma_k h[k] * x[n-k] calculada na FPGA.

Adaptada da soma_window.py, o modulo de exemplo do roteiro "Como criar um
modulo no Quartus e liga-lo ao Morphe" (docs/roteiro-modulo). Reaproveita o
mesmo que ela:

  - o sinal vem do SignalPanel, o mesmo de todas as janelas;
  - o desenho e o _stem_signal da janela da FFT;
  - a placa e a do painel "Placas do laboratorio" (master.tcp_panel);
  - o pedido vai em uma thread, para a janela nao congelar esperando a rede.

A diferenca em relacao a soma e que o FIR tem UM operando: os coeficientes
h[k] estao no proprio fir.v, nao vao no payload. Por isso ha um SignalPanel so
(o x[n]) e o n_h do cabecalho do protocolo nao e usado.

A referencia e a mesma conta em ponto fixo no NumPy, com o mesmo truncamento e
a mesma saturacao do fir.v: a comparacao com a FPGA tem de dar igualdade BIT A
BIT.
"""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Optional

import numpy as np

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import dsp_core as dsp
import morphe_theme as theme
from fft_window import _stem_signal
from morphe_config import FIR_N_MAX
from morphe_protocol import build_fir_request, decode_fir_response
from plot_toolbar import PlotToolbar
from signal_panel import SignalPanel

# Q15.16: o inteiro de 32 bits guardado e o valor vezes 2^16.
Q1516_FRAC = 16
Q1516_ESCALA = 1 << Q1516_FRAC
Q1516_MIN = -(1 << 31)
Q1516_MAX = (1 << 31) - 1

# ======================================================================
# OS COEFICIENTES PRECISAM SER OS MESMOS QUE ESTAO NO fir.v.
#
# Eles nao viajam no protocolo: quem filtra e o hardware, com os h[k] que
# foram compilados no bitstream. Esta tupla existe so para a REFERENCIA do
# NumPy. Se ela nao bater com o Verilog, a comparacao bit a bit acusa
# diferenca mesmo com a FPGA certa -- e o erro parece ser do hardware.
#
# O valor abaixo e o exemplo: media movel de 4 pontos (h[k] = 1/4), que em
# Q15.16 da 16384 em cada tap, exato, sem erro de arredondamento.
# ======================================================================
FIR_COEFS = (0.25, 0.25, 0.25, 0.25)


def para_q1516(x: np.ndarray) -> np.ndarray:
    """Valores reais -> inteiros Q15.16 (arredonda e satura em 32 bits)."""
    q = np.round(np.asarray(x, dtype=np.float64) * Q1516_ESCALA)
    return np.clip(q, Q1516_MIN, Q1516_MAX).astype(np.int64)


def de_q1516(q: np.ndarray) -> np.ndarray:
    """Inteiros Q15.16 -> valores reais."""
    return np.asarray(q, dtype=np.float64) / Q1516_ESCALA


def fir_referencia(x_q: np.ndarray, coefs=FIR_COEFS) -> np.ndarray:
    """A conta do fir.v em NumPy.

    y[n] = soma_k h[k] * x[n-k], com x[n] = 0 para n < 0 -- o fir.v zera a
    linha de atraso na borda de subida do start, entao a saida comeca no
    transitorio, igual aqui.

    O produto de dois Q15.16 e um Q31.32: o deslocamento de 16 bits a direita
    traz de volta para Q15.16. O acumulador e de 64 bits e a saturacao
    acontece so no fim.

    SE O SEU fir.v FOR DIFERENTE, a mudanca e aqui, e so aqui:
      - arredonda em vez de truncar  -> somar (1 << (Q1516_FRAC - 1)) antes do >>
      - satura a cada produto        -> clipar dentro de um laco por tap
      - acumulador mais estreito     -> clipar na largura dele a cada soma
    O deslocamento de inteiro com sinal no NumPy e aritmetico (arredonda para
    baixo), o mesmo que o >>> do Verilog em signed.
    """
    x = np.asarray(x_q, dtype=np.int64)
    h = para_q1516(np.asarray(coefs, dtype=np.float64))
    if x.size == 0:
        return x.copy()
    acc = np.convolve(x, h)[: x.size]          # Q31.32, em 64 bits
    y = acc >> Q1516_FRAC                      # volta a Q15.16, truncando
    return np.clip(y, Q1516_MIN, Q1516_MAX)


class FirWindow(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Morphe — FIR via FPGA")
        self.geometry("1240x820")
        self.configure(bg=theme.COLORS["bg"])
        theme.setup_styles(self)

        self.x_sig: Optional[dsp.Signal] = None
        self.y_sig: Optional[dsp.Signal] = None
        self.ref_sig: Optional[dsp.Signal] = None

        self.status = tk.StringVar(value="Gere x[n] e clique em Filtrar na FPGA.")
        theme.make_status_bar(self, self.status).pack(side="bottom", fill="x")

        root = ttk.Frame(self, style="Main.TFrame", padding=12)
        root.pack(fill="both", expand=True)
        lado = ttk.Frame(root, style="Main.TFrame")
        lado.pack(side="left", fill="y", padx=(0, 12))
        self._build_sidebar(lado)
        area = ttk.Frame(root, style="Main.TFrame")
        area.pack(side="right", fill="both", expand=True)
        self._build_plots(area)
        self._redraw()

    # ------------------------------------------------------------------
    def _build_sidebar(self, parent):
        self.x_panel = SignalPanel(parent, title="Sinal x[n]", on_generate=self._on_gen_x,
                                   default_N=64, default_type="Senóide", max_N=FIR_N_MAX)
        self.x_panel.pack(fill="x")

        op = ttk.LabelFrame(parent, text=" Operação ", style="Card.TLabelframe",
                            padding=(14, 12, 14, 14))
        op.pack(fill="x", pady=(12, 0))
        h_txt = ", ".join(f"{c:g}" for c in FIR_COEFS)
        ttk.Label(op, style="SectionHint.TLabel", wraplength=300, justify="left",
                  text=f"Até {FIR_N_MAX} amostras, em Q15.16. Os coeficientes estão "
                       f"no fir.v e não são enviados:\nh = [{h_txt}]  "
                       f"({len(FIR_COEFS)} taps).").pack(anchor="w", pady=(0, 8))
        self.btn = ttk.Button(op, text="Filtrar na FPGA", style="Primary.TButton",
                              command=self._on_filtrar)
        self.btn.pack(fill="x")

    def _build_plots(self, parent):
        self.fig = Figure(figsize=(7, 8), dpi=100)
        self.fig.patch.set_facecolor(theme.COLORS["bg"])
        self.ax_x = self.fig.add_subplot(311)
        self.ax_y = self.fig.add_subplot(312)
        self.ax_ref = self.fig.add_subplot(313)
        self.canvas = FigureCanvasTkAgg(self.fig, master=parent)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.toolbar = PlotToolbar(self.canvas)

    def _redraw(self):
        _stem_signal(self.ax_x, self.x_sig, "x[n]", dsp.COLOR_X)
        _stem_signal(self.ax_y, self.y_sig, "y[n] = FIR(x[n])  (FPGA)", dsp.COLOR_Y)
        _stem_signal(self.ax_ref, self.ref_sig, "y[n] de referência (NumPy, ponto fixo)",
                     dsp.COLOR_X)
        self.fig.tight_layout()
        self.canvas.draw_idle()

    # ------------------------------------------------------------------
    def _on_gen_x(self, panel: SignalPanel):
        try:
            self.x_sig = panel.build()
            self._redraw()
        except Exception as e:
            messagebox.showerror("Erro em x[n]", str(e))

    def _on_filtrar(self):
        if self.x_sig is None:
            messagebox.showwarning("Atenção", "Gere x[n] antes.")
            return
        try:
            client = self.master.tcp_panel.make_client()
        except Exception as e:
            messagebox.showerror("Configuração", str(e))
            return

        x_q = para_q1516(self.x_sig.x)
        n = int(x_q.size)
        n0 = int(self.x_sig.n[0]) if self.x_sig.n.size else 0

        self.btn.config(state="disabled")
        self.status.set(f"Enviando {n} amostras de x à FPGA...")

        def worker():
            try:
                resp = client.request(build_fir_request(x_q))
                y_q = decode_fir_response(resp)
                self.after(0, lambda: self._on_resultado(y_q, x_q, n0))
            except Exception as e:
                self.after(0, lambda err=e: self._on_erro(err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_resultado(self, y_q, x_q, n0):
        ref = fir_referencia(x_q)
        iguais = int(np.sum(y_q == ref))
        n = y_q.size
        idx = np.arange(n) + n0
        self.y_sig = dsp.Signal(n=idx, x=de_q1516(y_q),
                                description=f"{n} amostras, Q15.16")
        self.ref_sig = dsp.Signal(n=idx, x=de_q1516(ref),
                                  description=f"{len(FIR_COEFS)} taps, Q15.16")
        self._redraw()
        self.btn.config(state="normal")
        if iguais == n:
            self.status.set(f"OK: as {n} amostras da FPGA são iguais, bit a bit, "
                            "ao FIR em ponto fixo feito no NumPy.")
        else:
            pior = int(np.max(np.abs(y_q.astype(np.int64) - ref))) if n else 0
            self.status.set(f"ATENÇÃO: só {iguais} de {n} amostras iguais à referência "
                            f"(maior diferença: {pior} LSB). Confira se os h[k] desta "
                            "janela são os do fir.v.")

    def _on_erro(self, err: Exception):
        self.btn.config(state="normal")
        self.status.set("Erro — ver mensagem.")
        messagebox.showerror("Erro no FIR", str(err))