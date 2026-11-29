"""Leitura de WAV, janelas, projeto do FIR e a conta em Q15.16 do fir_core.v."""
from __future__ import annotations

import math
import struct

import numpy as np

FRAC = 16
ESCALA = 1 << FRAC
Q_MIN = -(1 << 31)
Q_MAX = (1 << 31) - 1

# Ifeachor & Jervis, tabela 7.7: (k, ripple da banda passante em dB, atenuacao em dB)
JANELAS = {
    "retangular": (0.9, 0.7416, 21),
    "hanning":    (3.1, 0.0546, 44),
    "hamming":    (3.3, 0.0194, 53),
    "blackman":   (5.5, 0.0017, 75),
}

def ler_wav(caminho: str) -> tuple[np.ndarray, int]:
    """Retorna (x, fs). Usa so o primeiro canal."""
    with open(caminho, "rb") as f:
        dados = f.read()
    if dados[:4] != b"RIFF" or dados[8:12] != b"WAVE":
        raise ValueError(f"{caminho}: nao e um arquivo WAV")
    fmt = pcm = None
    i = 12
    while i + 8 <= len(dados):
        cid = dados[i:i + 4]
        tam = struct.unpack("<I", dados[i + 4:i + 8])[0]
        corpo = dados[i + 8:i + 8 + tam]
        if cid == b"fmt ":
            fmt = corpo
        elif cid == b"data":
            pcm = corpo
        i += 8 + tam + (tam & 1)
    if fmt is None or pcm is None:
        raise ValueError(f"{caminho}: sem os blocos fmt/data")
    formato, canais, fs, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if formato == 0xFFFE:  # WAVE_FORMAT_EXTENSIBLE
        formato = struct.unpack("<H", fmt[24:26])[0]

    if formato == 3:
        x = np.frombuffer(pcm, dtype="<f4" if bits == 32 else "<f8").astype(np.float64)
    elif formato == 1 and bits == 8:
        x = (np.frombuffer(pcm, dtype=np.uint8).astype(np.float64) - 128) / 128
    elif formato == 1 and bits == 24:
        b = np.frombuffer(pcm, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = np.where(v >= 1 << 23, v - (1 << 24), v) / float(1 << 23)
    elif formato == 1 and bits in (16, 32):
        x = np.frombuffer(pcm, dtype=f"<i{bits // 8}").astype(np.float64) / float(1 << (bits - 1))
    else:
        raise ValueError(f"{caminho}: formato {formato} com {bits} bits nao suportado")
    n = x.size // canais
    return x[:n * canais].reshape(n, canais)[:, 0].copy(), int(fs)


def gravar_wav(caminho: str, x: np.ndarray, fs: int) -> None:
    """Grava mono em float32."""
    pcm = np.asarray(x, dtype="<f4").tobytes()
    cab = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
    cab += b"fmt " + struct.pack("<IHHIIHH", 16, 3, 1, fs, fs * 4, 4, 32)
    cab += b"data" + struct.pack("<I", len(pcm))
    with open(caminho, "wb") as f:
        f.write(cab + pcm)

def welch(x: np.ndarray, fs: float, nper: int = 4096) -> tuple[np.ndarray, np.ndarray]:
    """PSD pelo metodo de Welch (janela Hann, 50 % de sobreposicao)."""
    nper = min(nper, x.size)
    w = np.hanning(nper)
    passo = nper // 2
    inicios = range(0, x.size - nper + 1, passo)
    seg = np.stack([x[i:i + nper] * w for i in inicios])
    P = np.mean(np.abs(np.fft.rfft(seg, axis=1)) ** 2, axis=0) / (fs * np.sum(w ** 2))
    P[1:-1] *= 2
    return np.fft.rfftfreq(nper, 1 / fs), P


def resposta(h: np.ndarray, fs: float, nfft: int = 1 << 16) -> tuple[np.ndarray, np.ndarray]:
    H = np.fft.rfft(h, nfft)
    return np.fft.rfftfreq(nfft, 1 / fs), np.abs(H)

def comprimento(janela: str, df_norm: float) -> int:
    """N = k/df, arredondado para o impar de cima."""
    N = math.ceil(JANELAS[janela][0] / df_norm)
    return N if N % 2 else N + 1


def janela(nome: str, N: int) -> np.ndarray:
    """Forma centrada do Ifeachor: n de -(N-1)/2 a (N-1)/2."""
    n = np.arange(N) - (N - 1) / 2
    if nome == "retangular":
        return np.ones(N)
    if nome == "hanning":
        return 0.5 + 0.5 * np.cos(2 * np.pi * n / N)
    if nome == "hamming":
        return 0.54 + 0.46 * np.cos(2 * np.pi * n / N)
    if nome == "blackman":
        return (0.42 + 0.5 * np.cos(2 * np.pi * n / (N - 1))
                + 0.08 * np.cos(4 * np.pi * n / (N - 1)))
    raise ValueError(f"janela desconhecida: {nome}")


def passa_baixas(fc_norm: float, N: int, nome: str) -> np.ndarray:
    """h[n] = hd[n] * w[n]."""
    n = np.arange(N) - (N - 1) // 2
    hd = 2 * fc_norm * np.sinc(2 * fc_norm * n)  # np.sinc(u) = sen(pi*u)/(pi*u)
    return hd * janela(nome, N)

def para_q1516(x: np.ndarray) -> np.ndarray:
    q = np.round(np.asarray(x, dtype=np.float64) * ESCALA)
    return np.clip(q, Q_MIN, Q_MAX).astype(np.int64)


def de_q1516(q: np.ndarray) -> np.ndarray:
    return np.asarray(q, dtype=np.float64) / ESCALA


def filtrar_q1516(xq: np.ndarray, hq: np.ndarray) -> np.ndarray:
    """Mesma conta do fir_core.v: soma em 64 bits, arredonda e satura em 32 bits."""
    acc = np.convolve(np.asarray(xq, dtype=np.int64), np.asarray(hq, dtype=np.int64))[:len(xq)]
    y = (acc + (1 << (FRAC - 1))) >> FRAC
    return np.clip(y, Q_MIN, Q_MAX)


def hex32(v: np.ndarray) -> list[str]:
    """Formato do $readmemh: 8 digitos hex em complemento de dois."""
    return [f"{int(a) & 0xFFFFFFFF:08X}" for a in v]
