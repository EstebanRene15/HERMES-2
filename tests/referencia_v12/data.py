"""
Hermes — core/data.py
Carga de datos e indicadores de sesión.

IMPORTANTE: el contenedor donde se construyó esto no tiene acceso de red a
proveedores de datos de mercado. Por eso hay dos caminos:

  cargar_csv()   Para correr en TU máquina con datos reales exportados de
                 Tradovate, NinjaTrader, Databento o similar.

  sintetico()    Generador con estructura de sesión realista, para validar que
                 el motor funciona. NO sirve para validar una estrategia: los
                 datos sintéticos no tienen la microestructura real y cualquier
                 edge que aparezca acá es artefacto del generador.

Zona horaria de referencia: America/New_York. Bogotá = ET - 1 en horario de
verano, ET en invierno. Colombia no aplica DST, así que la ventana en hora
local se corre una hora dos veces al año. El código trabaja en ET siempre.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

TZ = "America/New_York"
RTH_INICIO = "09:30"
RTH_FIN = "16:00"


def cargar_csv(path: str | Path, tz_origen: str = "UTC") -> pd.DataFrame:
    """
    Carga OHLCV de un CSV. Espera columnas datetime/timestamp, open, high, low,
    close y opcionalmente volume.
    """
    df = pd.read_csv(path)
    cols = {c.lower().strip(): c for c in df.columns}
    tcol = next((cols[k] for k in ("datetime", "timestamp", "time", "date") if k in cols), None)
    if tcol is None:
        raise ValueError(f"No encuentro columna de tiempo en {list(df.columns)}")

    df = df.rename(columns={tcol: "dt", **{cols[k]: k for k in
                   ("open", "high", "low", "close", "volume") if k in cols}})
    df["dt"] = pd.to_datetime(df["dt"], utc=(tz_origen == "UTC"))
    if tz_origen != "UTC":
        df["dt"] = df["dt"].dt.tz_localize(tz_origen)
    df = df.set_index("dt").tz_convert(TZ).sort_index()
    if "volume" not in df.columns:
        df["volume"] = np.nan
    return df[["open", "high", "low", "close", "volume"]]


def filtrar_rth(bars: pd.DataFrame, inicio=RTH_INICIO, fin=RTH_FIN) -> pd.DataFrame:
    return bars.between_time(inicio, fin)


# ------------------------------------------------------------ indicadores --
def añadir_indicadores(bars: pd.DataFrame) -> pd.DataFrame:
    """
    VWAP de sesión con bandas, ATR, volumen relativo, rango de apertura y
    niveles del día previo. Todo calculado sin mirar al futuro.
    """
    b = bars.copy()
    b["fecha"] = b.index.date
    tp = (b["high"] + b["low"] + b["close"]) / 3
    vol = b["volume"].fillna(1.0).replace(0, 1.0)

    g = b.groupby("fecha", sort=False)
    b["vwap"] = (tp * vol).groupby(b["fecha"]).cumsum() / vol.groupby(b["fecha"]).cumsum()
    dev2 = ((tp - b["vwap"]) ** 2 * vol).groupby(b["fecha"]).cumsum() / vol.groupby(b["fecha"]).cumsum()
    b["vwap_sd"] = np.sqrt(dev2.clip(lower=0))
    b["vwap_up2"] = b["vwap"] + 2 * b["vwap_sd"]
    b["vwap_dn2"] = b["vwap"] - 2 * b["vwap_sd"]

    prev = b["close"].shift(1)
    tr = pd.concat([b["high"] - b["low"], (b["high"] - prev).abs(),
                    (b["low"] - prev).abs()], axis=1).max(axis=1)
    b["atr"] = tr.rolling(14, min_periods=5).mean()

    b["vol_rel"] = vol / vol.rolling(60, min_periods=20).mean()

    # rango de apertura: primeros 30 minutos de cada sesión
    b["bar_del_dia"] = g.cumcount()
    or_mask = b["bar_del_dia"] < 30
    b["or_high"] = b["high"].where(or_mask).groupby(b["fecha"]).cummax().ffill()
    b["or_low"] = b["low"].where(or_mask).groupby(b["fecha"]).cummin().ffill()
    b["or_listo"] = b["bar_del_dia"] >= 30

    # niveles del día previo (shift por fecha, sin lookahead)
    dia = g.agg(hi=("high", "max"), lo=("low", "min"), cl=("close", "last"))
    dia_prev = dia.shift(1)
    b["prev_high"] = b["fecha"].map(dia_prev["hi"])
    b["prev_low"] = b["fecha"].map(dia_prev["lo"])
    b["prev_close"] = b["fecha"].map(dia_prev["cl"])

    return b


# ------------------------------------------------------------- sintético --
def sintetico(
    n_dias: int = 250,
    bars_por_dia: int = 390,
    precio0: float = 5000.0,
    vol_anual: float = 0.16,
    seed: int = 0,
    prob_dia_tendencia: float = 0.35,
    reversion: float = 0.02,
    drift_mult: float = 1.2,
) -> pd.DataFrame:
    """
    Barras de 1 minuto con estructura de sesión: apertura volátil, mediodía
    tranquilo, cierre activo. Alterna días de tendencia y de rango.

    Sirve para probar el motor. NO para validar una estrategia.
    """
    rng = np.random.default_rng(seed)
    sigma_min = vol_anual / np.sqrt(252 * bars_por_dia)

    # curva en U de volatilidad intradía
    x = np.linspace(0, 1, bars_por_dia)
    perfil = 0.6 + 1.8 * np.exp(-((x - 0.02) / 0.10) ** 2) + 0.9 * np.exp(-((x - 0.98) / 0.12) ** 2)

    filas, precio = [], precio0
    inicio = pd.Timestamp("2025-01-02 09:30", tz=TZ)
    d = 0
    while len(filas) < n_dias * bars_por_dia:
        ts0 = inicio + pd.Timedelta(days=d)
        d += 1
        if ts0.weekday() >= 5:
            continue

        tendencia = rng.random() < prob_dia_tendencia
        drift = rng.normal(0, sigma_min * drift_mult) if tendencia else 0.0
        gap = precio * rng.normal(0, sigma_min * np.sqrt(bars_por_dia) * 0.4)
        precio += gap
        ancla = precio

        for k in range(bars_por_dia):
            s = sigma_min * perfil[k]
            ruido = rng.normal(0, s)
            rev = 0.0 if tendencia else -reversion * (precio - ancla) / precio
            ret = drift + ruido + rev
            nuevo = precio * (1 + ret)
            rango = abs(nuevo - precio) + precio * s * abs(rng.normal(0, 0.8))
            o, c = precio, nuevo
            hi = max(o, c) + rango * rng.random() * 0.5
            lo = min(o, c) - rango * rng.random() * 0.5
            v = max(1.0, rng.lognormal(np.log(1500 * perfil[k]), 0.35))
            filas.append((ts0 + pd.Timedelta(minutes=k),
                          round(o * 4) / 4, round(hi * 4) / 4,
                          round(lo * 4) / 4, round(c * 4) / 4, v))
            precio = nuevo

    df = pd.DataFrame(filas, columns=["dt", "open", "high", "low", "close", "volume"])
    return df.set_index("dt").sort_index()
