"""
Hermes — core/strategies.py
Familias de estrategia de Fase 1 (originales y de reemplazo).

Cada una devuelve una lista de Signal. Ninguna mira al futuro: la decisión se
toma con el cierre de la barra i y la ejecución ocurre en la apertura de i+1.

Todas comparten filtros que no son opcionales:
  - ventana horaria (fuera de ella es otra estrategia, no la misma)
  - régimen permitido (si la estrategia lo usa)
  - stop definido por ATR o por una estructura de precio, no por ticks fijos

v1.3: las tres originales están vectorizadas con numpy. Producen EXACTAMENTE las
mismas señales que la implementación por bucle de v1.2 (tests/test_regresion_v12.py).
Las de reemplazo (momentum_intradia, opening_range_5m, vwap_target) son las
hipótesis de la sección 7 del REPORTE_FASE1 anterior, pre-registradas en
state/edge-log.md.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .engine import Signal

RTH_INICIO_MIN = 9 * 60 + 30


def _minutos(idx) -> np.ndarray:
    idx = pd.DatetimeIndex(idx)
    return (idx.hour * 60 + idx.minute).to_numpy()


def _en_ventana(idx, inicio: str, fin: str) -> np.ndarray:
    m = _minutos(idx)
    t0, t1 = pd.to_datetime(inicio).time(), pd.to_datetime(fin).time()
    return (m >= t0.hour * 60 + t0.minute) & (m <= t1.hour * 60 + t1.minute)


def _dia_id(idx) -> np.ndarray:
    return pd.factorize(pd.DatetimeIndex(idx).normalize())[0]


def _reg_ok(regimen, regimenes_ok, n: int) -> np.ndarray:
    """Máscara de barras cuyo régimen está permitido. None → todas."""
    if regimenes_ok is None:
        return np.ones(n, dtype=bool)
    reg = np.asarray(regimen.to_numpy() if hasattr(regimen, "to_numpy") else regimen, dtype=object)
    return np.isin(reg, list(regimenes_ok))


def _primero_por_dia(cand: np.ndarray, dia: np.ndarray) -> np.ndarray:
    """Índices del primer True de `cand` dentro de cada día."""
    if not cand.any():
        return np.array([], dtype=int)
    pos = np.flatnonzero(cand)
    d = dia[pos]
    primero = np.r_[True, d[1:] != d[:-1]]
    return pos[primero]


def _emitir(indices: np.ndarray, direccion: int, stop: np.ndarray, target: np.ndarray,
            setup: str, reg: np.ndarray) -> list[Signal]:
    return [Signal(int(i), direccion, float(stop[i]), float(target[i]), setup, str(reg[i]))
            for i in indices]


def _regimen_array(regimen, n: int) -> np.ndarray:
    if regimen is None:
        return np.full(n, "", dtype=object)
    return np.asarray(regimen.to_numpy() if hasattr(regimen, "to_numpy") else regimen, dtype=object)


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
    banda de N desviaciones del VWAP y luego la recupera. Objetivo: rr × stop.

    Requiere la recuperación (no solo el toque) porque en día de tendencia el
    precio puede quedarse fuera de la banda durante horas — entrar en el toque
    es apostar contra una tendencia establecida.
    """
    b = bars
    n = len(b)
    c, vwap, atr = b["close"].to_numpy(float), b["vwap"].to_numpy(float), b["atr"].to_numpy(float)
    if banda_sd != 2.0:
        sd = b["vwap_sd"].to_numpy(float)
        up, dn = vwap + banda_sd * sd, vwap - banda_sd * sd
    else:
        up, dn = b["vwap_up2"].to_numpy(float), b["vwap_dn2"].to_numpy(float)
    reg = _regimen_array(regimen, n)

    ok = _en_ventana(b.index, *ventana) & _reg_ok(regimen, regimenes_ok, n) & ~np.isnan(atr) & (atr > 0)
    ok[0] = False
    with np.errstate(invalid="ignore"):
        c_prev, up_prev, dn_prev = np.r_[np.nan, c[:-1]], np.r_[np.nan, up[:-1]], np.r_[np.nan, dn[:-1]]
        stop_d = atr_stop * atr
        corto = ok & (c_prev > up_prev) & (c <= up) & ((c - rr * stop_d) > vwap - 3 * atr)
        largo = ok & ~((c_prev > up_prev) & (c <= up)) & (c_prev < dn_prev) & (c >= dn) \
            & ((c + rr * stop_d) < vwap + 3 * atr)
    señales = _emitir(np.flatnonzero(corto), -1, c + stop_d, c - rr * stop_d, "vwap_reversion", reg)
    señales += _emitir(np.flatnonzero(largo), +1, c - stop_d, c + rr * stop_d, "vwap_reversion", reg)
    return sorted(señales, key=lambda s: s.idx)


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
    n = len(b)
    c, orh, orl = b["close"].to_numpy(float), b["or_high"].to_numpy(float), b["or_low"].to_numpy(float)
    atr, listo = b["atr"].to_numpy(float), b["or_listo"].to_numpy(bool)
    reg = _regimen_array(regimen, n)
    dia = _dia_id(b.index)

    ok = (_en_ventana(b.index, *ventana) & listo & _reg_ok(regimen, regimenes_ok, n)
          & ~np.isnan(atr) & (atr > 0) & ~np.isnan(orh))
    ok[0] = False
    with np.errstate(invalid="ignore"):
        buf, stop_d = buffer_atr * atr, atr_stop * atr
        up = ok & (c > orh + buf)
        dn = ok & (c < orl - buf)
    señales = _emitir(_primero_por_dia(up, dia), +1, c - stop_d, c + rr * stop_d, "opening_range", reg)
    señales += _emitir(_primero_por_dia(dn, dia), -1, c + stop_d, c - rr * stop_d, "opening_range", reg)
    return sorted(señales, key=lambda s: s.idx)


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
    n = len(b)
    m = max_barras_reclaim
    c, h, lo = b["close"].to_numpy(float), b["high"].to_numpy(float), b["low"].to_numpy(float)
    ph, pl = b["prev_high"].to_numpy(float), b["prev_low"].to_numpy(float)
    atr = b["atr"].to_numpy(float)
    reg = _regimen_array(regimen, n)
    dia = _dia_id(b.index)

    ok = _en_ventana(b.index, *ventana) & _reg_ok(regimen, regimenes_ok, n) & ~np.isnan(atr) & (atr > 0) & ~np.isnan(ph)
    ok[:m] = False
    # máximo/mínimo de las m barras ANTERIORES a i (ventana [i-m, i))
    hmax = pd.Series(h).rolling(m).max().shift(1).to_numpy()
    lmin = pd.Series(lo).rolling(m).min().shift(1).to_numpy()
    c_prev = np.r_[np.nan, c[:-1]]
    with np.errstate(invalid="ignore"):
        stop_d = atr_stop * atr
        hi_cond = ok & (hmax > ph) & (c < ph) & (c_prev >= ph)
        lo_cond = ok & (lmin < pl) & (c > pl) & (c_prev <= pl)
    hi_first = _primero_por_dia(hi_cond, dia)
    # el `elif` del bucle original: en la barra que emite el corto no se evalúa el largo
    lo_cond[hi_first] = False
    lo_first = _primero_por_dia(lo_cond, dia)

    with np.errstate(invalid="ignore"):
        stop_hi = np.maximum(hmax, c + stop_d * 0.5) + 0.25
        tgt_hi = c - rr * (stop_hi - c)
        stop_lo = np.minimum(lmin, c - stop_d * 0.5) - 0.25
        tgt_lo = c + rr * (c - stop_lo)
    señales = _emitir(hi_first, -1, stop_hi, tgt_hi, "liquidity_sweep", reg)
    señales += _emitir(lo_first, +1, stop_lo, tgt_lo, "liquidity_sweep", reg)
    return sorted(señales, key=lambda s: s.idx)


# =============================== hipótesis de reemplazo (pre-registradas) ==
# ------------------------------- 4. momentum primera → última media hora --
def momentum_intradia(
    bars: pd.DataFrame,
    regimen: pd.Series = None,
    regimenes_ok=None,
    dummy: int = 0,
) -> list[Signal]:
    """
    H4 (Gao, Han, Li y Zhou, JFE 2018): el retorno de la primera media hora
    (09:30–10:00 ET) predice el de la última (15:30–16:00). Un trade por día,
    en la dirección del signo de la primera media hora.

    Cero parámetros libres. Señal al cierre de la barra 15:30, entrada en la
    apertura de 15:31, salida al cierre del día (fin_dia). Stop de desastre:
    un rango de apertura (or_high − or_low) desde la entrada; el objetivo se
    pone lejos para que no se toque (la salida es por tiempo). R = ese stop.
    """
    b = bars
    n = len(b)
    c, o = b["close"].to_numpy(float), b["open"].to_numpy(float)
    orh, orl = b["or_high"].to_numpy(float), b["or_low"].to_numpy(float)
    reg = _regimen_array(regimen, n)
    minutos = _minutos(b.index)
    dia = _dia_id(b.index)

    # retorno de la primera media hora: cierre de 09:59 − apertura de 09:30
    df = pd.DataFrame({"dia": dia, "m": minutos, "o": o, "c": c})
    ap = df[df.m == RTH_INICIO_MIN].groupby("dia")["o"].first()
    ci = df[df.m == RTH_INICIO_MIN + 29].groupby("dia")["c"].last()
    ret = (ci - ap).reindex(range(dia.max() + 1))
    ret_bar = ret.to_numpy()[dia]
    with np.errstate(invalid="ignore"):
        rango = orh - orl
        ok = (minutos == 15 * 60 + 30) & ~np.isnan(ret_bar) & (ret_bar != 0) & (rango > 0)
    largo = ok & (ret_bar > 0)
    corto = ok & (ret_bar < 0)
    lejos = 50.0
    señales = _emitir(_primero_por_dia(largo, dia), +1, c - rango, c + lejos * rango, "momentum_intradia", reg)
    señales += _emitir(_primero_por_dia(corto, dia), -1, c + rango, c - lejos * rango, "momentum_intradia", reg)
    return sorted(señales, key=lambda s: s.idx)


# --------------------------------- 5. opening range en barras de 5 minutos --
def opening_range_5m(
    bars: pd.DataFrame,
    regimen: pd.Series,
    regimenes_ok=("tendencia", "expansion"),
    ventana=("10:00", "11:30"),
    atr_stop: float = 1.0,
    rr: float = 2.0,
    buffer_atr: float = 0.10,
) -> list[Signal]:
    """
    H5: misma hipótesis económica que opening_range, evaluada al cierre de
    cada bloque de 5 minutos y con stop en múltiplos del ATR de 5 minutos
    (≥ 1 ATR_5m). El costo relativo por R cae ~2–3×. Primera ruptura por lado.
    Se ejecuta sobre barras de 1 minuto (misma convención stop-primero).
    """
    b = bars
    n = len(b)
    c, orh, orl = b["close"].to_numpy(float), b["or_high"].to_numpy(float), b["or_low"].to_numpy(float)
    atr5, listo = b["atr_5m"].to_numpy(float), b["or_listo"].to_numpy(bool)
    cierre5 = b["cierre_5m"].to_numpy(bool)
    reg = _regimen_array(regimen, n)
    dia = _dia_id(b.index)

    ok = (_en_ventana(b.index, *ventana) & listo & cierre5 & _reg_ok(regimen, regimenes_ok, n)
          & ~np.isnan(atr5) & (atr5 > 0) & ~np.isnan(orh))
    ok[0] = False
    with np.errstate(invalid="ignore"):
        buf, stop_d = buffer_atr * atr5, atr_stop * atr5
        up = ok & (c > orh + buf)
        dn = ok & (c < orl - buf)
    señales = _emitir(_primero_por_dia(up, dia), +1, c - stop_d, c + rr * stop_d, "opening_range_5m", reg)
    señales += _emitir(_primero_por_dia(dn, dia), -1, c + stop_d, c - rr * stop_d, "opening_range_5m", reg)
    return sorted(señales, key=lambda s: s.idx)


# ------------------------------------- 6. reversión con objetivo = VWAP --
def vwap_target(
    bars: pd.DataFrame,
    regimen: pd.Series = None,
    regimenes_ok=None,
    ventana=("09:30", "12:00"),
    atr_stop: float = 1.0,
    banda_sd: float = 2.0,
    pct_atr_dia_max: float = 0.40,
    min_objetivo_stop: float = 0.5,
) -> list[Signal]:
    """
    H6: reversión a la media con objetivo = VWAP (no rr fijo), solo en días de
    rango clasificados con información del día previo: ATR diario del día
    anterior bajo el percentil 40 de su historia. No usa el clasificador
    intradía. Se exige |VWAP − entrada| ≥ 0.5 × stop (regla fija, sin grilla)
    para no abrir trades con objetivo pegado a la entrada.
    """
    b = bars
    n = len(b)
    c, vwap, atr = b["close"].to_numpy(float), b["vwap"].to_numpy(float), b["atr"].to_numpy(float)
    sd = b["vwap_sd"].to_numpy(float)
    pct = b["atr_dia_prev_pct"].to_numpy(float)
    reg = _regimen_array(regimen, n)

    with np.errstate(invalid="ignore"):
        up, dn = vwap + banda_sd * sd, vwap - banda_sd * sd
        ok = (_en_ventana(b.index, *ventana) & ~np.isnan(atr) & (atr > 0)
              & ~np.isnan(pct) & (pct <= pct_atr_dia_max))
        ok[0] = False
        c_prev, up_prev, dn_prev = np.r_[np.nan, c[:-1]], np.r_[np.nan, up[:-1]], np.r_[np.nan, dn[:-1]]
        stop_d = atr_stop * atr
        corto = ok & (c_prev > up_prev) & (c <= up) & ((c - vwap) >= min_objetivo_stop * stop_d)
        largo = ok & (c_prev < dn_prev) & (c >= dn) & ((vwap - c) >= min_objetivo_stop * stop_d)
    señales = _emitir(np.flatnonzero(corto), -1, c + stop_d, vwap, "vwap_target", reg)
    señales += _emitir(np.flatnonzero(largo), +1, c - stop_d, vwap, "vwap_target", reg)
    return sorted(señales, key=lambda s: s.idx)


# ================================== ronda 3 (pre-registrada 2026-10-08) ==
# ------------------------------------------- 7. momentum de cierre (H11) --
def momentum_cierre(
    bars: pd.DataFrame,
    regimen: pd.Series = None,
    regimenes_ok=None,
    umbral_atr: float = 0.5,
    stop_atr: float = 0.5,
    lejos: float = 50.0,
) -> list[Signal]:
    """
    H11 (Baltussen, Da, Lammers y Martens, JFE 2021; Cheng y Madhavan 2009): en
    días en que |close 15:30 − open 09:30| ≥ umbral_atr × ATR diario previo, el
    retorno 15:31 → 15:59 tiene el signo del movimiento del día (rebalanceo de
    ETFs apalancados proporcional al retorno del día y cobertura de dealers).

    Señal al cierre de la barra 15:30 (minuto exacto: si falta la barra no hay
    señal ese día), entrada en la apertura de 15:31, stop de desastre stop_atr ×
    ATR_d, objetivo lejano (la salida es por tiempo: fin_dia al cierre de 15:59).
    Un trade por día. Sin régimen. Grilla de 1 combinación: los parámetros son
    parte de la hipótesis (state/edge-log.md, 2026-10-08).
    """
    b = bars
    n = len(b)
    if n == 0:
        return []
    c, o = b["close"].to_numpy(float), b["open"].to_numpy(float)
    atr_d = b["atr_dia_prev"].to_numpy(float)
    reg = _regimen_array(regimen, n)
    minutos = _minutos(b.index)
    dia = _dia_id(b.index)

    # apertura de la sesión = open de la barra 09:30 exacta (NaN si falta)
    df = pd.DataFrame({"dia": dia, "m": minutos, "o": o})
    ap = df[df.m == RTH_INICIO_MIN].groupby("dia")["o"].first().reindex(range(dia.max() + 1))
    ap_bar = ap.to_numpy()[dia]
    with np.errstate(invalid="ignore"):
        mov = c - ap_bar
        ok = ((minutos == 15 * 60 + 30) & ~np.isnan(mov) & ~np.isnan(atr_d) & (atr_d > 0)
              & (np.abs(mov) >= umbral_atr * atr_d))
        stop_d = stop_atr * atr_d
    largo = ok & (mov > 0)
    corto = ok & (mov < 0)
    señales = _emitir(_primero_por_dia(largo, dia), +1, c - stop_d, c + lejos * atr_d, "momentum_cierre", reg)
    señales += _emitir(_primero_por_dia(corto, dia), -1, c + stop_d, c - lejos * atr_d, "momentum_cierre", reg)
    return sorted(señales, key=lambda s: s.idx)


# ============================ ronda 4 (pre-registrada 2026-10-08, RR 1:3) ==
# ------------------------- 8. compresión de 15 min → ruptura, objetivo 3R --
def compresion_15m(
    bars: pd.DataFrame,
    regimen: pd.Series = None,
    regimenes_ok=None,
    rr: float = 3.0,
    min_rango_atr5: float = 0.5,
    bloque_min: int = 2,
    bloque_max: int = 19,
) -> list[Signal]:
    """
    H13: el bloque de 15 min anterior quedó contenido en el rango del que lo precede
    (inside) y su rango es ≥ min_rango_atr5 × ATR_5m. La primera barra de 1 min del
    bloque siguiente que cierra fuera de ese rango da la señal (entrada en la apertura
    de la barra siguiente); stop en el extremo opuesto del bloque comprimido ± 1 tick;
    objetivo = rr × riesgo. Una señal por setup; si una barra cierra fuera por ambos
    lados (imposible) no hay señal. Setups solo en bloques k ∈ [bloque_min, bloque_max]
    (la señal cae en el bloque k+1: 10:00–14:44 ET). Sin régimen. Pre-registro 2026-10-08.
    """
    b = bars
    n = len(b)
    if n == 0:
        return []
    c = b["close"].to_numpy(float)
    hp, lp = b["hi_15m_prev"].to_numpy(float), b["lo_15m_prev"].to_numpy(float)
    inside = b["inside_15m_prev"].to_numpy(bool)
    atr5 = b["atr_5m"].to_numpy(float)
    blq = b["bloque_15m"].to_numpy(int)
    reg = _regimen_array(regimen, n)
    dia = _dia_id(b.index)
    tick = 0.25
    with np.errstate(invalid="ignore"):
        ok = (inside & ~np.isnan(hp) & ~np.isnan(lp) & ~np.isnan(atr5) & (atr5 > 0)
              & ((hp - lp) >= min_rango_atr5 * atr5)
              & (blq - 1 >= bloque_min) & (blq - 1 <= bloque_max))
        up = ok & (c > hp)
        dn = ok & (c < lp)
    # primera ruptura (por cualquier lado) de cada setup (día, bloque): el setup vive solo
    # en el bloque k+1, así que la segunda ruptura del mismo bloque no cuenta
    setup = dia.astype(np.int64) * 1000 + blq
    pos = np.flatnonzero(up | dn)
    if len(pos) == 0:
        return []
    s = setup[pos]
    primero = pos[np.r_[True, s[1:] != s[:-1]]]
    señales = []
    for i in primero:
        d = 1 if up[i] else -1
        stop = lp[i] - tick if d > 0 else hp[i] + tick
        riesgo = (c[i] - stop) * d
        señales.append(Signal(int(i), d, float(stop), float(c[i] + d * rr * riesgo), "compresion_15m", str(reg[i])))
    return señales


# --------------- 9. continuación tras regreso al VWAP en día de tendencia --
def vwap_pullback(
    bars: pd.DataFrame,
    regimen: pd.Series = None,
    regimenes_ok=None,
    ventana=("10:00", "14:30"),
    rr: float = 3.0,
    buffer_atr5: float = 0.1,
    min_riesgo_atr5: float = 0.25,
    barras_stop: int = 3,
) -> list[Signal]:
    """
    H14: el precio ya cerró más de 2σ por encima (debajo) del VWAP hoy; la primera barra
    que toca el VWAP (low ≤ vwap) y cierra por encima (close > vwap) es la señal larga;
    stop = mínimo de las últimas `barras_stop` barras − buffer × ATR_5m, con riesgo mínimo
    min_riesgo × ATR_5m; objetivo = rr × riesgo. Corto simétrico. Primera señal por lado y
    día. Continuación, no reversión (H1/H6 entraban contra la extensión). Sin régimen.
    Pre-registro 2026-10-08.
    """
    b = bars
    n = len(b)
    if n == 0:
        return []
    c, h, lo = b["close"].to_numpy(float), b["high"].to_numpy(float), b["low"].to_numpy(float)
    vwap, up2, dn2 = b["vwap"].to_numpy(float), b["vwap_up2"].to_numpy(float), b["vwap_dn2"].to_numpy(float)
    atr5 = b["atr_5m"].to_numpy(float)
    reg = _regimen_array(regimen, n)
    dia = _dia_id(b.index)
    fecha = pd.Series(dia)
    # extensión previa HOY (hasta la barra anterior): cummax por día, desplazado una barra
    ext_up = pd.Series(c > up2).groupby(fecha).cummax().shift(1).fillna(False).to_numpy(bool)
    ext_dn = pd.Series(c < dn2).groupby(fecha).cummax().shift(1).fillna(False).to_numpy(bool)
    ext_up &= np.r_[False, dia[1:] == dia[:-1]]
    ext_dn &= np.r_[False, dia[1:] == dia[:-1]]
    lmin = pd.Series(lo).rolling(barras_stop, min_periods=barras_stop).min().to_numpy()
    hmax = pd.Series(h).rolling(barras_stop, min_periods=barras_stop).max().to_numpy()
    with np.errstate(invalid="ignore"):
        ok = _en_ventana(b.index, *ventana) & ~np.isnan(atr5) & (atr5 > 0) & ~np.isnan(vwap)
        stop_l = lmin - buffer_atr5 * atr5
        stop_s = hmax + buffer_atr5 * atr5
        largo = ok & ext_up & (lo <= vwap) & (c > vwap) & ((c - stop_l) >= min_riesgo_atr5 * atr5)
        corto = ok & ext_dn & (h >= vwap) & (c < vwap) & ((stop_s - c) >= min_riesgo_atr5 * atr5)
    il, ic = _primero_por_dia(largo, dia), _primero_por_dia(corto, dia)
    señales = _emitir(il, +1, stop_l, c + rr * (c - stop_l), "vwap_pullback", reg)
    señales += _emitir(ic, -1, stop_s, c - rr * (stop_s - c), "vwap_pullback", reg)
    return sorted(señales, key=lambda s: s.idx)


ESTRATEGIAS = {
    "vwap_reversion": vwap_reversion,
    "opening_range": opening_range,
    "liquidity_sweep": liquidity_sweep,
    "momentum_intradia": momentum_intradia,
    "opening_range_5m": opening_range_5m,
    "vwap_target": vwap_target,
    "momentum_cierre": momentum_cierre,
    "compresion_15m": compresion_15m,
    "vwap_pullback": vwap_pullback,
}

# Estrategias que NO usan el clasificador de régimen: se evalúan una sola vez
# por contrato (duplicarlas por clasificador sería contar dos veces la misma prueba).
SIN_REGIMEN = {"momentum_intradia", "vwap_target", "momentum_cierre", "compresion_15m", "vwap_pullback"}

# Grillas de parámetros para el walk-forward. Deliberadamente PEQUEÑAS: cada
# combinación adicional es una prueba más en la corrección por búsqueda
# múltiple. Una grilla grande no encuentra mejores estrategias, encuentra
# mejores ilusiones. La fuente de verdad es config/hermes.toml; esto es el
# respaldo cuando se usa el motor sin la configuración.
GRILLAS = {
    "vwap_reversion": {"atr_stop": [1.0, 1.5], "rr": [1.5, 2.0], "banda_sd": [2.0, 2.5]},
    "opening_range": {"atr_stop": [1.0, 1.5], "rr": [1.5, 2.0, 3.0]},
    "liquidity_sweep": {"atr_stop": [1.0, 1.5], "rr": [2.0, 3.0]},
    "momentum_intradia": {"dummy": [0]},
    "opening_range_5m": {"atr_stop": [1.0, 2.0], "rr": [1.5, 2.0]},
    "vwap_target": {"atr_stop": [1.0, 1.5], "banda_sd": [2.0, 2.5]},
    "momentum_cierre": {"umbral_atr": [0.5], "stop_atr": [0.5]},
    "compresion_15m": {"rr": [3.0], "min_rango_atr5": [0.5]},
    "vwap_pullback": {"rr": [3.0], "buffer_atr5": [0.1], "min_riesgo_atr5": [0.25]},
}

MAX_BARS = {"opening_range_5m": 120, "compresion_15m": 390, "vwap_pullback": 390}
