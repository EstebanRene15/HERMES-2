"""Ronda 4 (2026-10-08, RR 1:3): bloques de 15 min, compresion_15m (H13), vwap_pullback (H14), config."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.core import strategies as S  # noqa: E402
from hermes.core.engine import CostModel, backtest  # noqa: E402
from hermes.core.prop_sim import MES  # noqa: E402

RAW = D.sintetico(n_dias=60, seed=13)
BARS = D.añadir_indicadores(D.filtrar_rth(RAW))
HM = BARS.index.strftime("%H:%M")
TICK = 0.25


def _bloques(g):
    """OHLC por bloque de 15 min de un día (recalculado desde las barras, independiente de data.py)."""
    m = g.index.hour * 60 + g.index.minute
    k = (m - 570) // 15
    return g.groupby(k).agg(hi=("high", "max"), lo=("low", "min"))


# ------------------------------------------------------- bloques de 15 min --
def test_bloques_15m_prev_e_inside_causales():
    for fecha, g in list(BARS.groupby("fecha"))[:8]:
        bl = _bloques(g)
        for k in bl.index:
            fila = g[g["bloque_15m"] == k].iloc[0]
            if k == 0:
                assert np.isnan(fila["hi_15m_prev"]) and not fila["inside_15m_prev"]
                continue
            assert fila["hi_15m_prev"] == bl.hi[k - 1] and fila["lo_15m_prev"] == bl.lo[k - 1]
            esperado = bool(k >= 2 and bl.hi[k - 1] <= bl.hi[k - 2] and bl.lo[k - 1] >= bl.lo[k - 2])
            assert bool(fila["inside_15m_prev"]) == esperado, (fecha, k)
            # constante dentro del bloque
            assert g.loc[g["bloque_15m"] == k, "hi_15m_prev"].nunique(dropna=False) == 1
    # el primer bloque del día nunca mira al día anterior
    primeros = BARS[BARS["bloque_15m"] == 0]
    assert primeros["hi_15m_prev"].isna().all() and (~primeros["inside_15m_prev"]).all()


def test_bloques_15m_no_cambian_al_cortar_el_futuro():
    cort = D.añadir_indicadores(D.filtrar_rth(RAW.iloc[:390 * 30 + 200]))   # día 31 a medias
    d = cort.index[-1].normalize()
    a = cort[cort.index.normalize() == d][["hi_15m_prev", "lo_15m_prev", "inside_15m_prev"]]
    b = BARS[BARS.index.normalize() == d][["hi_15m_prev", "lo_15m_prev", "inside_15m_prev"]].iloc[:len(a)]
    pd.testing.assert_frame_equal(a, b)


# --------------------------------------------------------- compresion_15m --
def test_compresion_15m_reglas():
    sigs = S.compresion_15m(BARS, None)
    assert len(sigs) > 0
    setups = set()
    for s in sigs:
        i = s.idx
        fila = BARS.iloc[i]
        k = int(fila["bloque_15m"])
        assert 3 <= k <= 20                                    # señal en el bloque k+1 del setup k ∈ [2, 19]
        assert fila["inside_15m_prev"]
        hp, lp = fila["hi_15m_prev"], fila["lo_15m_prev"]
        assert (hp - lp) >= 0.5 * fila["atr_5m"] - 1e-9
        c = fila["close"]
        if s.direccion > 0:
            assert c > hp and abs(s.stop - (lp - TICK)) < 1e-9
        else:
            assert c < lp and abs(s.stop - (hp + TICK)) < 1e-9
        riesgo = (c - s.stop) * s.direccion
        assert riesgo > 0 and abs((s.target - c) * s.direccion - 3 * riesgo) < 1e-9
        clave = (fila["fecha"], k)
        assert clave not in setups                               # una señal por setup
        setups.add(clave)
        # es la PRIMERA barra del bloque que cierra fuera del rango comprimido
        g = BARS[(BARS["fecha"] == fila["fecha"]) & (BARS["bloque_15m"] == k)]
        antes = g[g.index < BARS.index[i]]
        assert not ((antes["close"] > hp) | (antes["close"] < lp)).any()
    # y toda ruptura válida genera señal: recuento independiente
    esperado = 0
    for fecha, g in BARS.groupby("fecha"):
        for k in range(3, 21):
            gb = g[g["bloque_15m"] == k]
            if not len(gb) or not gb["inside_15m_prev"].iloc[0]:
                continue
            hp, lp, atr5 = gb["hi_15m_prev"].iloc[0], gb["lo_15m_prev"].iloc[0], gb["atr_5m"].iloc[0]
            if np.isnan(atr5) or (hp - lp) < 0.5 * atr5:
                continue
            if ((gb["close"] > hp) | (gb["close"] < lp)).any():
                esperado += 1
    assert len(sigs) == esperado


def test_compresion_15m_sin_inside_no_opera_y_rr_param():
    b = BARS.copy()
    b["inside_15m_prev"] = False
    assert S.compresion_15m(b, None) == []
    a = S.compresion_15m(BARS, None, rr=3.0)
    c2 = S.compresion_15m(BARS, None, rr=2.0)
    assert [(s.idx, s.stop) for s in a] == [(s.idx, s.stop) for s in c2]
    for x, y in zip(a, c2):
        cx = BARS["close"].iloc[x.idx]
        assert abs((x.target - cx) / (y.target - cx) - 1.5) < 1e-9


def test_compresion_15m_backtest_objetivo_3r():
    sigs = S.compresion_15m(BARS, None)
    t = backtest(BARS, sigs, CostModel(MES, 0.0, 0.0), 1, max_bars=390)
    # max_bars solo puede aparecer en el último día de los datos (fin de la serie, no una salida real)
    assert len(t) > 0 and set(t["motivo"]) <= {"target", "stop", "fin_dia", "max_bars"}
    tg = t[t.motivo == "target"]
    # el 3R se define sobre el cierre de la señal; el motor mide R sobre la entrada real (apertura
    # siguiente): con gap de apertura el RR realizado baja. Mediana ≈ 3R, nunca por debajo de 1.5R.
    if len(tg):
        assert tg["r_multiplo"].median() > 2.5 and (tg["r_multiplo"] > 1.5).all()
    st = t[t.motivo == "stop"]
    if len(st):
        assert (st["r_multiplo"] < 0).all() and (st["r_multiplo"] > -1.5).all()


# ---------------------------------------------------------- vwap_pullback --
def test_vwap_pullback_reglas():
    sigs = S.vwap_pullback(BARS, None)
    assert len(sigs) > 0
    claves = [(BARS.index[s.idx].date(), s.direccion) for s in sigs]
    assert len(claves) == len(set(claves))                      # primera por lado y día
    for s in sigs:
        i = s.idx
        f = BARS.iloc[i]
        assert "10:00" <= HM[i] <= "14:30"
        g = BARS[(BARS["fecha"] == f["fecha"])]
        antes = g[g.index < BARS.index[i]]
        if s.direccion > 0:
            assert (antes["close"] > antes["vwap_up2"]).any()           # extensión previa hoy
            assert f["low"] <= f["vwap"] < f["close"]
            esperado_stop = BARS["low"].iloc[i - 2:i + 1].min() - 0.1 * f["atr_5m"]
        else:
            assert (antes["close"] < antes["vwap_dn2"]).any()
            assert f["high"] >= f["vwap"] > f["close"]
            esperado_stop = BARS["high"].iloc[i - 2:i + 1].max() + 0.1 * f["atr_5m"]
        assert abs(s.stop - esperado_stop) < 1e-9
        riesgo = (f["close"] - s.stop) * s.direccion
        assert riesgo >= 0.25 * f["atr_5m"] - 1e-9
        assert abs((s.target - f["close"]) * s.direccion - 3 * riesgo) < 1e-9


def test_vwap_pullback_sin_extension_no_opera():
    b = BARS.copy()
    b["vwap_up2"] = b["close"] + 1e6          # nunca se cierra por encima de la banda
    b["vwap_dn2"] = b["close"] - 1e6
    assert S.vwap_pullback(b, None) == []


def test_ronda4_config_y_registro():
    c = cfg()
    for est in ("compresion_15m", "vwap_pullback"):
        e = c.estrategias[est]
        assert e["familia"] == "ronda4" and not e["requiere_regimen"] and e["requiere_tramo"] and e["max_bars"] == 390
        assert est in S.SIN_REGIMEN and est in S.ESTRATEGIAS
        assert c.grilla(est)["rr"] == [3.0]
    assert set(c.nombres_estrategias("ronda4")) == {"compresion_15m", "vwap_pullback"}
    assert S.MAX_BARS["compresion_15m"] == 390 and S.MAX_BARS["vwap_pullback"] == 390
