"""
Hermes — multiactivo/estrategias.py
Hipótesis H16–H20 pre-registradas (state/edge-log.md, 2026-10-27). El MISMO código genera las señales
del backtest y las de los bots en vivo: lo que se valida es lo que se ejecuta.

Entrada: DataFrame M15 con índice ET (open, high, low, close, spread). Una señal se produce al CIERRE de la
barra `i`; la orden entra a la apertura de la barra `i + 1`.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd


@dataclass
class Entrada:
    i: int                       # barra de la señal (posición en el DataFrame)
    direccion: int               # +1 largo, −1 corto
    stop: float
    objetivo: float | None       # None → sin objetivo (salida por tiempo o stop)
    salida: pd.Timestamp         # salida al cierre de la barra que empieza a esta hora (o la última anterior)
    hipotesis: str
    rr: float | None = None      # objetivo en múltiplos del riesgo real (se recalcula con el precio de entrada)


# ------------------------------------------------------------- utilidades --
def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n, min_periods=n).mean()


def dia_operativo(idx: pd.DatetimeIndex) -> np.ndarray:
    """Fecha de Globex: 18:00 ET abre el día siguiente."""
    return (idx + pd.Timedelta(hours=6)).date


def _min(idx: pd.DatetimeIndex) -> np.ndarray:
    return idx.hour * 60 + idx.minute


def _a_las(fecha, hhmm: str, tz) -> pd.Timestamp:
    h, m = hhmm.split(":")
    return pd.Timestamp(f"{fecha} {h}:{m}", tz=tz)


# --------------------------------------------------------------- H16 --
def h16_rango_asiatico(df: pd.DataFrame, rr: float = 1.0) -> list[Entrada]:
    out = []
    m = _min(df.index)
    dop = dia_operativo(df.index)
    tz = df.index.tz
    pos = np.arange(len(df))
    en_rango = (m >= 18 * 60) | (m <= 2 * 60 + 45)
    en_ventana = (m >= 3 * 60) & (m <= 7 * 60 + 45)
    hi, lo, cl = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    for d in pd.unique(dop):
        sel = dop == d
        r = sel & en_rango
        if r.sum() < 20:
            continue
        top, bot = hi[r].max(), lo[r].min()
        if top <= bot:
            continue
        mid = (top + bot) / 2
        for i in pos[sel & en_ventana]:
            if cl[i] > top:
                out.append(Entrada(int(i), +1, mid, None, _a_las(d, "10:45", tz), "H16", rr))
                break
            if cl[i] < bot:
                out.append(Entrada(int(i), -1, mid, None, _a_las(d, "10:45", tz), "H16", rr))
                break
    return out


# --------------------------------------------------------------- H17 --
def h17_momentum_ny(df: pd.DataFrame, entrada: str = "15:00") -> list[Entrada]:
    out = []
    m = _min(df.index)
    a = atr(df).to_numpy()
    cl = df["close"].to_numpy()
    fechas = df.index.date
    tz = df.index.tz
    idx_cierre = {}                       # fecha → posición de la barra 15:45
    idx_0945 = {}
    idx_ent = {}
    hh, mm = (int(x) for x in entrada.split(":"))
    for i, (f, mi) in enumerate(zip(fechas, m)):
        if mi == 15 * 60 + 45:
            idx_cierre[f] = i
        elif mi == 9 * 60 + 45:
            idx_0945[f] = i
        elif mi == hh * 60 + mm:
            idx_ent[f] = i
    dias = sorted(idx_0945)
    previo = None
    for f in sorted(set(fechas)):
        if f in idx_0945 and f in idx_ent and previo is not None and previo in idx_cierre:
            r1 = cl[idx_0945[f]] - cl[idx_cierre[previo]]
            i = idx_ent[f] - 1                     # la señal se toma al cierre de la barra anterior a la entrada
            if r1 != 0 and i >= 0 and not np.isnan(a[i]):
                d = 1 if r1 > 0 else -1
                out.append(Entrada(int(i), d, cl[i] - d * 2 * a[i], None, _a_las(f, "15:30", tz), "H17"))
        if f in idx_cierre:
            previo = f
    del dias
    return out


# --------------------------------------------------------------- H18 --
def h18_orb_ny(df: pd.DataFrame, rr: float = 1.5) -> list[Entrada]:
    out = []
    m = _min(df.index)
    fechas = df.index.date
    tz = df.index.tz
    hi, lo, cl = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    pos = np.arange(len(df))
    for f in pd.unique(fechas):
        sel = fechas == f
        orb = pos[sel & (m == 9 * 60 + 30)]
        if not len(orb):
            continue
        top, bot = hi[orb[0]], lo[orb[0]]
        if top <= bot:
            continue
        for i in pos[sel & (m >= 9 * 60 + 45) & (m <= 11 * 60 + 30)]:
            if cl[i] > top:
                out.append(Entrada(int(i), +1, bot, None, _a_las(f, "15:30", tz), "H18", rr))
                break
            if cl[i] < bot:
                out.append(Entrada(int(i), -1, top, None, _a_las(f, "15:30", tz), "H18", rr))
                break
    return out


# --------------------------------------------------------------- H19 --
def movimiento_normalizado(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    mov = (df["close"] - df["open"]).abs()
    base = mov.rolling(20 * 92, min_periods=500).median()
    mn = mov / base
    umbral = mn.shift(1).expanding(min_periods=2000).quantile(0.90)     # solo pasado
    return mn, umbral


def h19_reversion_grandes(df: pd.DataFrame, k: int = 4) -> list[Entrada]:
    out = []
    m = _min(df.index)
    mn, umbral = movimiento_normalizado(df)
    ok = ((m >= 19 * 60) | (m <= 7 * 60 + 45)) & (mn >= umbral).to_numpy()
    op, cl = df["open"].to_numpy(), df["close"].to_numpy()
    idx = df.index
    for i in np.flatnonzero(ok):
        if i + 1 + k >= len(df):
            break
        tam = abs(cl[i] - op[i])
        if tam <= 0:
            continue
        d = -1 if cl[i] > op[i] else 1
        out.append(Entrada(int(i), d, cl[i] - d * tam, None, idx[i] + pd.Timedelta(minutes=15 * k), "H19", 1.0))
    return out


# --------------------------------------------------------------- H20 --
def h20_deriva_asia(df: pd.DataFrame) -> list[Entrada]:
    out = []
    m = _min(df.index)
    a = atr(df).to_numpy()
    cl = df["close"].to_numpy()
    idx = df.index
    for i in np.flatnonzero(m == 18 * 60 + 15):
        s = i - 1
        if s < 0 or np.isnan(a[s]) or idx[i].dayofweek == 4:          # viernes 18:15 no existe; por si acaso
            continue
        out.append(Entrada(int(s), +1, cl[s] - 3 * a[s], None, (idx[i] + pd.Timedelta(hours=8, minutes=15)), "H20"))
    return out


# ------------------------------------------------------------- registro --
HIPOTESIS = {
    "H16": {"nombre": "Ruptura del rango asiático", "fn": h16_rango_asiatico, "instrumentos": ["NQ", "ES", "XAU", "EUR"],
            "grilla": {"rr": [1.0, 2.0]}},
    "H17": {"nombre": "Momentum intradía de NY", "fn": h17_momentum_ny, "instrumentos": ["NQ", "ES"],
            "grilla": {"entrada": ["15:00", "15:30"]}},
    "H18": {"nombre": "Ruptura del rango de apertura NY", "fn": h18_orb_ny, "instrumentos": ["NQ", "ES", "XAU", "EUR"],
            "grilla": {"rr": [1.5, 2.0]}},
    "H19": {"nombre": "Reversión de movimientos grandes (Asia/Londres)", "fn": h19_reversion_grandes,
            "instrumentos": ["NQ", "ES", "XAU", "EUR"], "grilla": {"k": [4, 8]}},
    "H20": {"nombre": "Deriva de Asia", "fn": h20_deriva_asia, "instrumentos": ["NQ", "ES", "XAU"], "grilla": {}},
}


def variantes() -> list[tuple[str, str, dict]]:
    """[(hipótesis, instrumento, params)] — exactamente las 31 pre-registradas."""
    out = []
    for h, d in HIPOTESIS.items():
        claves = list(d["grilla"])
        combos = [dict(zip(claves, v)) for v in product(*d["grilla"].values())] or [{}]
        for ins in d["instrumentos"]:
            for p in combos:
                out.append((h, ins, p))
    return out


def senales(hipotesis: str, df: pd.DataFrame, params: dict) -> list[Entrada]:
    return HIPOTESIS[hipotesis]["fn"](df, **params)
