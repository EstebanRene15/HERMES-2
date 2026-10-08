"""Estrategias: lookahead, reglas estructurales de cada hipótesis, grillas de la config."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.core import strategies as S  # noqa: E402
from hermes.core.engine import CostModel, backtest  # noqa: E402
from hermes.core.prop_sim import MES  # noqa: E402
from hermes.core.regime import regimen_reglas  # noqa: E402

RAW = D.sintetico(n_dias=80, seed=9)
BARS = D.añadir_indicadores(D.filtrar_rth(RAW))
REG = regimen_reglas(BARS)


def _firma(sigs, bars, lim):
    return [(bars.index[s.idx], s.direccion, round(s.stop, 6), round(s.target, 6)) for s in sigs if bars.index[s.idx] <= lim]


@pytest.mark.parametrize("nombre", list(S.ESTRATEGIAS))
def test_sin_lookahead(nombre):
    """Las señales hasta la barra k no cambian si se borra el futuro (día completo)."""
    k = len(RAW) - 390 * 15
    cort = D.añadir_indicadores(D.filtrar_rth(RAW.iloc[:k]))
    lim = cort.index[cort.index.normalize() < cort.index[-1].normalize()][-1]
    fn = S.ESTRATEGIAS[nombre]
    a = _firma(fn(BARS, REG), BARS, lim)
    b = _firma(fn(cort, regimen_reglas(cort)), cort, lim)
    assert a == b, nombre


@pytest.mark.parametrize("nombre", list(S.ESTRATEGIAS))
def test_grilla_config_es_valida(nombre):
    """Cada combinación de la grilla configurada corre sin error."""
    import itertools
    g = cfg().grilla(nombre)
    for v in itertools.product(*g.values()):
        p = dict(zip(g, v))
        S.ESTRATEGIAS[nombre](BARS, REG, **p)


def test_momentum_un_trade_por_dia_y_salida_fin_dia():
    sigs = S.momentum_intradia(BARS, REG)
    dias = pd.DatetimeIndex([BARS.index[s.idx] for s in sigs]).normalize()
    assert dias.is_unique
    assert all(BARS.index[s.idx].strftime("%H:%M") == "15:30" for s in sigs)
    t = backtest(BARS, sigs, CostModel(MES, 0.5, 0.5), 1)
    assert set(t["motivo"]) <= {"fin_dia", "stop", "max_bars"}
    assert (t["motivo"] == "target").sum() == 0
    # dirección = signo de la primera media hora
    for s in sigs[:20]:
        d = BARS.index[s.idx].normalize()
        g = BARS[BARS.index.normalize() == d]
        ret = g["close"].iloc[29] - g["open"].iloc[0]
        assert np.sign(ret) == s.direccion


def test_vwap_target_objetivo_es_vwap_y_dia_de_rango():
    sigs = S.vwap_target(BARS, REG, atr_stop=1.0, banda_sd=2.0)
    assert len(sigs) > 0
    for s in sigs:
        assert abs(s.target - BARS["vwap"].iloc[s.idx]) < 1e-9
        assert BARS["atr_dia_prev_pct"].iloc[s.idx] <= 0.40
        assert abs(s.target - BARS["close"].iloc[s.idx]) >= 0.5 * abs(s.stop - BARS["close"].iloc[s.idx]) - 1e-9


def test_opening_range_5m_solo_cierres_de_bloque_y_primera_ruptura():
    sigs = S.opening_range_5m(BARS, REG, atr_stop=1.0, rr=2.0)
    assert len(sigs) > 0
    for s in sigs:
        assert BARS["cierre_5m"].iloc[s.idx]
        assert BARS.index[s.idx].minute % 5 == 4
    claves = [(BARS.index[s.idx].date(), s.direccion) for s in sigs]
    assert len(claves) == len(set(claves))
    # stop en múltiplos del ATR de 5 min, no del de 1 min
    s = sigs[0]
    assert abs(abs(s.stop - BARS["close"].iloc[s.idx]) - BARS["atr_5m"].iloc[s.idx]) < 1e-9


def test_opening_range_primera_ruptura_por_lado():
    sigs = S.opening_range(BARS, REG)
    claves = [(BARS.index[s.idx].date(), s.direccion) for s in sigs]
    assert len(claves) == len(set(claves))
    for s in sigs:
        assert BARS["or_listo"].iloc[s.idx]


def test_sin_regimen_ignora_clasificador():
    reg_todo_expansion = pd.Series("expansion", index=BARS.index, dtype=object)
    a = S.momentum_intradia(BARS, REG)
    b = S.momentum_intradia(BARS, reg_todo_expansion)
    assert [(s.idx, s.direccion) for s in a] == [(s.idx, s.direccion) for s in b]


def test_indicador_atr_dia_prev_es_causal():
    """El percentil del ATR diario previo de un día no cambia al agregar días futuros."""
    cort = D.añadir_indicadores(D.filtrar_rth(RAW.iloc[:390 * 60]))
    d = cort.index[-1].normalize()
    a = cort.loc[cort.index.normalize() == d, "atr_dia_prev_pct"].iloc[0]
    b = BARS.loc[BARS.index.normalize() == d, "atr_dia_prev_pct"].iloc[0]
    assert a == b or (np.isnan(a) and np.isnan(b))
