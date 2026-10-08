"""Motor v1.4 (auditoría 2026-10-08): fills conservadores, barra 16:00, niveles previos, prop DLL y días operados."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.core import data as D  # noqa: E402
from hermes.core.engine import CostModel, Signal, backtest, simular_salidas  # noqa: E402
from hermes.core.prop_sim import MES, PropRules, simulate  # noqa: E402

C = CostModel(MES, 0.5, 0.5)


def _bars(rows, start="2025-03-03 10:00"):
    idx = pd.date_range(start, periods=len(rows), freq="1min", tz="America/New_York")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)


def test_stop_y_objetivo_se_redondean_al_tick_adverso():
    b = _bars([(100, 100, 100, 100), (100, 100.5, 99.5, 100), (100, 102.5, 99.75, 102)])
    # largo con stop 99.13 (→ 99.00) y objetivo 102.13 (→ 102.00)
    t = backtest(b, [Signal(0, 1, 99.13, 102.13, "x")], C, 1)
    assert t.iloc[0]["stop"] == 99.0 and t.iloc[0]["target"] == 102.0
    t12 = backtest(b, [Signal(0, 1, 99.13, 102.13, "x")], C, 1, compat_v12=True)
    assert t12.iloc[0]["stop"] == 99.13 and t12.iloc[0]["target"] == 102.13
    # corto: stop 100.87 → 101.00 (más lejos), objetivo 97.87 → 98.00 (más cerca)
    b2 = _bars([(100, 100, 100, 100), (100, 100.5, 99.5, 100), (100, 100.25, 97.5, 98)])
    t2 = backtest(b2, [Signal(0, -1, 100.87, 97.87, "x")], C, 1)
    assert t2.iloc[0]["stop"] == 101.0 and t2.iloc[0]["target"] == 98.0


def test_objetivo_requiere_trade_through():
    # la barra toca exactamente 102.00 pero no lo atraviesa
    b = _bars([(100, 100, 100, 100), (100, 102.0, 99.9, 101.5), (101.5, 102.25, 101, 102)])
    t = backtest(b, [Signal(0, 1, 99, 102, "x")], C, 1)
    assert t.iloc[0]["motivo"] == "target" and t.iloc[0]["exit_time"] == b.index[2]   # se llena en la barra que lo atraviesa
    t12 = backtest(b, [Signal(0, 1, 99, 102, "x")], C, 1, compat_v12=True)
    assert t12.iloc[0]["exit_time"] == b.index[1]
    t_sin = backtest(b, [Signal(0, 1, 99, 102, "x")], C, 1, trade_through=False)
    assert t_sin.iloc[0]["exit_time"] == b.index[1]


def test_max_bars_cuenta_barras_mantenidas():
    rows = [(100, 100.1, 99.9, 100)] * 10
    b = _bars(rows)
    t = backtest(b, [Signal(0, 1, 90, 110, "x")], C, 1, max_bars=3)
    assert t.iloc[0]["bars_held"] == 2 and t.iloc[0]["motivo"] == "max_bars"   # entra en 1, revisa 1,2,3 → sale en la 3
    t12 = backtest(b, [Signal(0, 1, 90, 110, "x")], C, 1, max_bars=3, compat_v12=True)
    assert t12.iloc[0]["bars_held"] == 3


def test_senal_en_ultima_barra_del_dia_no_entra_al_dia_siguiente():
    idx = list(pd.date_range("2025-03-03 15:58", periods=2, freq="1min", tz="America/New_York")) + \
          list(pd.date_range("2025-03-04 09:30", periods=3, freq="1min", tz="America/New_York"))
    b = pd.DataFrame([(100, 100.1, 99.9, 100)] * 5, columns=["open", "high", "low", "close"], index=pd.DatetimeIndex(idx))
    assert len(simular_salidas(b, [Signal(1, 1, 90, 110, "x")], 60, tick=0.25)) == 0
    assert len(simular_salidas(b, [Signal(1, 1, 90, 110, "x")], 60, compat_v12=True)) == 1


def test_rth_excluye_barra_1600_():
    raw = D.sintetico(n_dias=3, seed=1, bars_por_dia=391)
    rth = D.filtrar_rth(raw)
    assert rth.index.time.max().strftime("%H:%M") == "15:59"
    assert len(rth) == 3 * 390


def test_niveles_previos_no_se_contaminan_al_excluir_un_dia(tmp_path):
    raw = D.sintetico(n_dias=8, seed=3)
    df = raw.reset_index().rename(columns={"dt": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    p = tmp_path / "mes_1m.csv"
    df.to_csv(p, index=False)
    dias = sorted(set(raw.index.date))
    excl = [str(dias[4])]
    b = D.preparar(p, excl, None, usar_cache=False)
    completo = D.añadir_indicadores(D.filtrar_rth(D.cargar_csv(p)))
    d5 = completo[completo.index.date == dias[5]]
    b5 = b[b.index.date == dias[5]]
    # el día 5 conserva los niveles del día 4 (excluido para operar, pero real)
    assert b5["prev_high"].iloc[0] == d5["prev_high"].iloc[0] == completo[completo.index.date == dias[4]]["high"].max()
    assert dias[4] not in set(b.index.date)


def test_dll_corta_el_dia_en_menos_dll():
    r = PropRules.from_config("topstep_50k_combine")
    assert r.daily_loss_limit == 1000
    d = pd.DataFrame({"pnl": [-300.0], "intraday_peak": [0.0], "intraday_low": [-1200.0], "n_trades": [3]})
    res = simulate(d, r)
    assert res.sobrevivio and abs(res.pnl_neto + 1000) < 1e-9     # la recuperación posterior no cuenta


def test_dias_minimos_cuentan_solo_dias_operados():
    r = PropRules.from_config("mffu_50k_rapid_eod")
    assert r.min_trading_days == 4
    # 4 días de calendario pero solo 2 operados: no aprueba aunque el P&L alcance
    d = pd.DataFrame({"pnl": [800.0, 0.0, 0.0, 2500.0], "intraday_peak": [800.0, 0, 0, 2500.0],
                      "intraday_low": [0.0, 0, 0, 0.0], "n_trades": [2, 0, 0, 3]})
    res = simulate(d, r)
    assert res.sobrevivio and res.dia_aprobacion is None and any("días mínimos: 2/4" in b for b in res.bloqueos)
    d2 = pd.DataFrame({"pnl": [800.0, 700.0, 800.0, 900.0], "intraday_peak": [800.0, 700.0, 800.0, 900.0],
                       "intraday_low": [0.0] * 4, "n_trades": [1, 1, 1, 1]})
    assert simulate(d2, r).dia_aprobacion == 4
    assert np.isfinite(simulate(d2, r).balance_final)
