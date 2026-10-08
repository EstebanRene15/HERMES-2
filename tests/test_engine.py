"""Pruebas mínimas del motor (v1.1). Correr: python -m pytest -q tests  o  python tests/test_engine.py"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.engine import CostModel, Signal, backtest, metricas
from core.prop_sim import MES

def _bars(rows, start="2025-03-03 15:55"):
    idx = pd.date_range(start, periods=len(rows), freq="1min", tz="America/New_York")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)

C = CostModel(MES, 0.5, 0.5)

def test_target_y_costos():
    b = _bars([(100,100,100,100),(100,100.5,99.9,100.2),(100.2,102.1,100,102)])
    t = backtest(b, [Signal(0, 1, 99, 102, "x")], C, 1)
    assert t.iloc[0]["motivo"] == "target"
    assert abs(t.iloc[0]["pnl"] - (2*5 - 2.49)) < 1e-9

def test_stop_y_target_misma_barra_es_stop():
    b = _bars([(100,100,100,100),(100,103,98,100)])
    t = backtest(b, [Signal(0, 1, 99, 102, "x")], C, 1)
    assert t.iloc[0]["motivo"] == "stop" and t.iloc[0]["salida"] == 99

def test_gap_mas_alla_del_stop_llena_en_apertura():
    b = _bars([(100,100,100,100),(100,100.2,99.8,100),(98,98.5,97.5,98)])
    t = backtest(b, [Signal(0, 1, 99, 102, "x")], C, 1)
    assert t.iloc[0]["salida"] == 98

def test_no_hay_overnight():
    rows = [(100,100,100,100)]*5 + [(105,105,105,105)]*3   # 15:55..16:02 cruza? usar dos días
    idx = list(pd.date_range("2025-03-03 15:57", periods=4, freq="1min", tz="America/New_York")) + \
          list(pd.date_range("2025-03-04 09:30", periods=4, freq="1min", tz="America/New_York"))
    b = pd.DataFrame([(100,100.1,99.9,100)]*4 + [(110,110,110,110)]*4,
                     columns=["open","high","low","close"], index=pd.DatetimeIndex(idx))
    t = backtest(b, [Signal(0, 1, 90, 120, "x")], C, 1)
    assert t.iloc[0]["motivo"] == "fin_dia" and t.iloc[0]["salida"] == 100

def test_p_una_cola_con_media_negativa():
    r = pd.DataFrame({"r_multiplo": np.full(300, -0.3) + np.random.default_rng(0).normal(0, 1, 300),
                      "pnl": np.zeros(300)})
    m = metricas(r, n_variantes=1)
    assert m["p_1cola"] > 0.5

def test_mae_mfe_y_diario():
    from core.prop_sim import daily_from_trades
    b = _bars([(100,100,100,100),(100,101.5,99.5,101),(101,102.2,100.8,102)])
    t = backtest(b, [Signal(0, 1, 99, 102, "x")], C, 1)
    assert t.iloc[0]["motivo"] == "target"
    assert abs(t.iloc[0]["mfe_usd"] - (2*5 - 2.49)) < 1e-9          # acotado al objetivo
    assert abs(t.iloc[0]["mae_usd"] - (-0.5*5 - 2.49)) < 1e-9
    d = daily_from_trades(t)
    assert d.iloc[0]["intraday_low"] < 0 and d.iloc[0]["intraday_peak"] > 0

def test_sin_lookahead_en_senales():
    """Las señales hasta la barra k no cambian si se borra el futuro."""
    from core import data as D
    from core.regime import regimen_reglas
    from core.strategies import ESTRATEGIAS
    full = D.añadir_indicadores(D.filtrar_rth(D.sintetico(n_dias=40, seed=3)))
    k = len(full) - 2000
    cort = D.añadir_indicadores(D.filtrar_rth(D.sintetico(n_dias=40, seed=3).iloc[:k]))
    # recortar en bruto puede dejar el último día incompleto: comparar hasta el día previo
    lim = cort.index[cort.index.normalize() < cort.index[-1].normalize()][-1]
    for nombre, fn in ESTRATEGIAS.items():
        a = [(full.index[x.idx], x.direccion, round(x.stop, 6)) for x in fn(full, regimen_reglas(full)) if full.index[x.idx] <= lim]
        b = [(cort.index[x.idx], x.direccion, round(x.stop, 6)) for x in fn(cort, regimen_reglas(cort)) if cort.index[x.idx] <= lim]
        assert a == b, nombre

def test_prop_aprobar_antes_de_morir_cuenta():
    from core.prop_sim import PropRules, simulate
    r = PropRules.from_config("mffu_50k_rapid_eod")
    dias = [900, 800, 700, 650, -3000, -3000]          # aprueba día 4 con consistencia ok? 900/3050<0.5
    d = pd.DataFrame({"pnl": dias, "intraday_peak": [max(0, x) for x in dias],
                      "intraday_low": [min(0, x) for x in dias]})
    res = simulate(d, r)
    assert not res.sobrevivio and res.dia_aprobacion == 4

def test_apex_trailing_intradia_mata_con_ganancia_devuelta():
    from core.prop_sim import PropRules, simulate
    r = PropRules.from_config("apex_50k_intraday")
    # sube 2400 no realizado y cierra el día en -200: el piso sube a 49.900 y el valle lo toca
    d = pd.DataFrame({"pnl": [-200.0], "intraday_peak": [2400.0], "intraday_low": [-200.0]})
    assert simulate(d, r).sobrevivio is False
    r2 = PropRules.from_config("mffu_50k_rapid_eod")
    assert simulate(d, r2).sobrevivio is True

if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("ok", k)
