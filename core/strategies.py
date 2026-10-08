"""
Hermes — core/strategies.py
Las tres familias de estrategia de Fase 1.

Cada una devuelve una lista de Signal. Ninguna mira al futuro: la decisión se
toma con el cierre de la barra i y la ejecución ocurre en la apertura de i+1.

Todas comparten tres filtros que no son opcionales:
  - ventana horaria (fuera de ella es otra estrategia, no la misma)
  - régimen permitido
  - stop definido por ATR, no por un número fijo de ticks

El stop por ATR importa: un stop fijo de 8 ticks es una apuesta distinta en un
día de ATR alto que en uno de ATR bajo, y mezclarlos en el mismo backtest
produce una expectancy que no describe ninguna de las dos.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .engine import Signal


def _en_ventana(idx, inicio: str, fin: str) -> np.ndarray:
    t = pd.DatetimeIndex(idx).time
    t0, t1 = pd.to_datetime(inicio).time(), pd.to_datetime(fin).time()
    return np.array([(x >= t0) and (x <= t1) for x in t])


# ------------------------------------------------- 1. reversión al VWAP --
def vwap_reversion(
    bars: pd.DataFrame,
    regimen: pd.Series,
    regimenes_ok=("rango",),
    ventana=("09:30", "12:00"),
    atr_stop: float = 1.2,
    rr: float = 1.5,
    banda_sd: float = 2.0,
) -> list[Signal]:
    """
    Entrada contra el movimiento cuando el precio se extiende más allá de la
    banda de N desviaciones del VWAP y luego la recupera. Objetivo: el VWAP.

    Requiere la recuperación (no solo el toque) porque en día de tendencia el
    precio puede quedarse fuera de la banda durante horas — entrar en el toque
    es apostar contra una tendencia establecida.
    """
    b = bars
    ok = _en_ventana(b.index, *ventana)
    c, up, dn = b["close"].to_numpy(), b["vwap_up2"].to_numpy(), b["vwap_dn2"].to_numpy()
    vwap, atr = b["vwap"].to_numpy(), b["atr"].to_numpy()
    reg = regimen.to_numpy()

    # ajustar la banda si se pide distinta de 2 sd
    if banda_sd != 2.0:
        sd = b["vwap_sd"].to_numpy()
        up, dn = vwap + banda_sd * sd, vwap - banda_sd * sd

    señales = []
    for i in range(1, len(b)):
        if not ok[i] or reg[i] not in regimenes_ok or np.isnan(atr[i]) or atr[i] <= 0:
            continue
        stop_d = atr_stop * atr[i]

        if c[i - 1] > up[i - 1] and c[i] <= up[i]:          # extendido arriba y recupera
            entrada = c[i]
            stop = entrada + stop_d
            objetivo = entrada - rr * stop_d
            if objetivo > vwap[i] - 3 * atr[i]:
                señales.append(Signal(i, -1, stop, objetivo, "vwap_reversion", reg[i]))

        elif c[i - 1] < dn[i - 1] and c[i] >= dn[i]:        # extendido abajo y recupera
            entrada = c[i]
            stop = entrada - stop_d
            objetivo = entrada + rr * stop_d
            if objetivo < vwap[i] + 3 * atr[i]:
                señales.append(Signal(i, +1, stop, objetivo, "vwap_reversion", reg[i]))

    return señales


# --------------------------------------------- 2. rango de apertura (OR) --
def opening_range(
    bars: pd.DataFrame,
    regimen: pd.Series,
    regimenes_ok=("tendencia", "expansion"),
    ventana=("10:00", "11:30"),
    atr_stop: float = 1.0,
    rr: float = 2.0,
    buffer_atr: float = 0.10,
) -> list[Signal]:
    """
    Ruptura del rango de los primeros 30 minutos, con buffer proporcional al
    ATR para no entrar en un roce.

    Solo la PRIMERA ruptura de cada lado por día: la segunda y la tercera son
    una estrategia distinta (reingreso tras falla) y mezclarlas contamina la
    medición.
    """
    b = bars
    ok = _en_ventana(b.index, *ventana)
    c, orh, orl = b["close"].to_numpy(), b["or_high"].to_numpy(), b["or_low"].to_numpy()
    atr, listo = b["atr"].to_numpy(), b["or_listo"].to_numpy()
    fechas = pd.DatetimeIndex(b.index).date
    reg = regimen.to_numpy()

    señales, usados = [], set()
    for i in range(1, len(b)):
        if not (ok[i] and listo[i]) or reg[i] not in regimenes_ok:
            continue
        if np.isnan(atr[i]) or atr[i] <= 0 or np.isnan(orh[i]):
            continue
        buf = buffer_atr * atr[i]
        stop_d = atr_stop * atr[i]

        clave_up, clave_dn = (fechas[i], "up"), (fechas[i], "dn")
        if c[i] > orh[i] + buf and clave_up not in usados:
            usados.add(clave_up)
            señales.append(Signal(i, +1, c[i] - stop_d, c[i] + rr * stop_d,
                                  "opening_range", reg[i]))
        elif c[i] < orl[i] - buf and clave_dn not in usados:
            usados.add(clave_dn)
            señales.append(Signal(i, -1, c[i] + stop_d, c[i] - rr * stop_d,
                                  "opening_range", reg[i]))

    return señales


# ------------------------------------------ 3. barrido de liquidez (sweep) --
def liquidity_sweep(
    bars: pd.DataFrame,
    regimen: pd.Series,
    regimenes_ok=("rango", "tendencia"),
    ventana=("09:30", "12:00"),
    atr_stop: float = 1.0,
    rr: float = 2.0,
    max_barras_reclaim: int = 5,
) -> list[Signal]:
    """
    El precio atraviesa el máximo o mínimo del día previo (toma de stops) y
    vuelve a entrar al rango dentro de N barras. Entrada en la recuperación,
    stop más allá del extremo del barrido.

    La lógica económica: los stops agrupados en niveles obvios son liquidez, y
    el barrido que no sostiene indica que el movimiento fue búsqueda de
    liquidez y no continuación.
    """
    b = bars
    ok = _en_ventana(b.index, *ventana)
    c, h, l = b["close"].to_numpy(), b["high"].to_numpy(), b["low"].to_numpy()
    ph, pl = b["prev_high"].to_numpy(), b["prev_low"].to_numpy()
    atr = b["atr"].to_numpy()
    fechas = pd.DatetimeIndex(b.index).date
    reg = regimen.to_numpy()

    señales, usados = [], set()
    for i in range(max_barras_reclaim, len(b)):
        if not ok[i] or reg[i] not in regimenes_ok:
            continue
        if np.isnan(atr[i]) or atr[i] <= 0 or np.isnan(ph[i]):
            continue
        stop_d = atr_stop * atr[i]
        w = slice(i - max_barras_reclaim, i)

        clave_alto, clave_bajo = (fechas[i], "hi"), (fechas[i], "lo")
        # barrido del máximo previo y recuperación hacia abajo → short
        if (h[w].max() > ph[i] and c[i] < ph[i] and c[i - 1] >= ph[i]
                and clave_alto not in usados):
            usados.add(clave_alto)
            extremo = h[w].max()
            stop = max(extremo, c[i] + stop_d * 0.5) + 0.25
            riesgo = stop - c[i]
            señales.append(Signal(i, -1, stop, c[i] - rr * riesgo,
                                  "liquidity_sweep", reg[i]))

        # barrido del mínimo previo y recuperación hacia arriba → long
        elif (l[w].min() < pl[i] and c[i] > pl[i] and c[i - 1] <= pl[i]
              and clave_bajo not in usados):
            usados.add(clave_bajo)
            extremo = l[w].min()
            stop = min(extremo, c[i] - stop_d * 0.5) - 0.25
            riesgo = c[i] - stop
            señales.append(Signal(i, +1, stop, c[i] + rr * riesgo,
                                  "liquidity_sweep", reg[i]))

    return señales


ESTRATEGIAS = {
    "vwap_reversion": vwap_reversion,
    "opening_range": opening_range,
    "liquidity_sweep": liquidity_sweep,
}

# Grillas de parámetros para el walk-forward. Deliberadamente PEQUEÑAS: cada
# combinación adicional es una prueba más en la corrección por búsqueda
# múltiple. Una grilla grande no encuentra mejores estrategias, encuentra
# mejores ilusiones.
GRILLAS = {
    "vwap_reversion": {"atr_stop": [1.0, 1.5], "rr": [1.5, 2.0], "banda_sd": [2.0, 2.5]},
    "opening_range": {"atr_stop": [1.0, 1.5], "rr": [1.5, 2.0, 3.0]},
    "liquidity_sweep": {"atr_stop": [1.0, 1.5], "rr": [2.0, 3.0]},
}
