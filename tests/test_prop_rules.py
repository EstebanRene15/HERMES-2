"""Reglas de las tres firmas en el simulador: trailing, límite diario, consistencia, confianza."""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.core.prop_sim import (  # noqa: E402
    CONFIG_PATH,
    PropRules,
    daily_from_trades,
    montecarlo,
    sampler_bloques,
    simulate,
)


def _d(pnls, peaks=None, lows=None):
    peaks = peaks or [max(0, x) for x in pnls]
    lows = lows or [min(0, x) for x in pnls]
    return pd.DataFrame({"pnl": pnls, "intraday_peak": peaks, "intraday_low": lows})


def test_config_existe_y_marca_confianza():
    cfgj = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    esperado = {"topstep_50k_combine": True, "apex_50k_intraday": False, "mffu_50k_rapid_eod": False}
    for k, v in esperado.items():
        assert "confianza" in cfgj[k]
        assert PropRules.from_config(k).verificada is v, k
        # los campos de costo no cuentan para 'verificada'
        assert all(str(x).startswith("alta") for kk, x in cfgj[k]["confianza"].items() if not kk.startswith("costo")) is v


def test_topstep_limite_diario_corta_el_dia_sin_matar():
    r = PropRules.from_config("topstep_50k_combine")
    assert r.daily_loss_limit == 1000
    res = simulate(_d([-1500.0], lows=[-1500.0]), r)
    assert res.sobrevivio and abs(res.pnl_neto + 1000) < 1e-9


def test_topstep_breach_intradia_con_no_realizado():
    r = PropRules.from_config("topstep_50k_combine")
    # sin límite diario para aislar el trailing: pérdida abierta de 2.100 toca el piso aunque cierre en 0
    r.daily_loss_limit = None
    res = simulate(_d([0.0], lows=[-2100.0]), r)
    assert not res.sobrevivio and "intradía" in res.causa


def test_topstep_consistencia_sube_objetivo_no_reprueba():
    r = PropRules.from_config("topstep_50k_combine")
    r.daily_loss_limit = None
    d = _d([2000.0, 400.0, 400.0, 400.0])   # total 3200 ≥ 3000 pero mejor día 2000 > 55% de 3000 (1650)
    res = simulate(d, r)
    assert res.sobrevivio and res.dia_aprobacion is None
    assert abs(res.objetivo_efectivo - 2000.0 / 0.55) < 1e-6      # help center: mejor día / 0.55
    d2 = _d([2000.0, 400.0, 400.0, 400.0, 900.0])   # total 4100 ≥ 3636
    assert simulate(d2, r).dia_aprobacion == 5
    assert r.verificada


def test_mffu_consistencia_30pct_bloquea_paso():
    r = PropRules.from_config("mffu_50k_rapid_eod")
    d = _d([1200.0, 600.0, 600.0, 600.0, 100.0])   # total 3100, mejor 1200 = 39% > 30%
    res = simulate(d, r)
    assert res.sobrevivio and res.dia_aprobacion is None
    d2 = _d([1200.0, 600.0, 600.0, 600.0, 600.0, 500.0])   # total 4100, 1200/4100 = 29%
    assert simulate(d2, r).dia_aprobacion == 6


def test_mffu_eod_puro_ignora_excursion_intradia():
    r = PropRules.from_config("mffu_50k_rapid_eod")
    res = simulate(_d([100.0], peaks=[3000.0], lows=[-2400.0]), r)
    assert res.sobrevivio


def test_apex_trailing_intradia_y_lock():
    r = PropRules.from_config("apex_50k_intraday")
    assert r.max_loss_limit == 2000 and r.trail_mode == "intraday_peak"
    # pico no realizado de 2.600 sube el piso a 50.600; cierre en 0 con valle −50 lo toca
    res = simulate(_d([0.0], peaks=[2600.0], lows=[-50.0]), r)
    assert not res.sobrevivio
    # el umbral deja de subir en 53.000 (evaluación Rithmic/WealthCharts)
    res2 = simulate(_d([6000.0, 0.0, 0.0], peaks=[6000.0, 0.0, 0.0], lows=[0.0, 0.0, 0.0]), r)
    assert res2.curva["floor"].max() <= 53000 + 1e-9


def test_apex_sin_consistencia_ni_dias_minimos_en_evaluacion():
    r = PropRules.from_config("apex_50k_intraday")
    assert r.consistency_pct is None and r.min_trading_days == 0
    res = simulate(_d([1600.0, 1600.0]), r)
    assert res.sobrevivio and res.dia_aprobacion == 2


def test_bootstrap_incluye_dias_sin_operar_y_escala():
    t = pd.DataFrame({"exit_time": pd.to_datetime(["2025-01-02 10:00", "2025-01-06 10:00"]).tz_localize("America/New_York"),
                      "pnl": [100.0, -50.0], "mfe_usd": [120.0, 10.0], "mae_usd": [-10.0, -80.0]})
    cal = pd.to_datetime(["2025-01-02", "2025-01-03", "2025-01-06"]).date
    d = daily_from_trades(t, cal)
    assert len(d) == 3 and d.loc[1, "pnl"] == 0.0
    fab = sampler_bloques(d, base=4, horizonte=10, bloque=2)
    x1, x2 = fab(4, 0), fab(8, 0)
    assert len(x1) == 10 and (x2["pnl"].to_numpy() == 2 * x1["pnl"].to_numpy()).all()
    st = montecarlo(lambda s: fab(4, s), PropRules.from_config("mffu_50k_rapid_eod"), 20)
    assert set(st) >= {"aprob_%", "muere_antes_%", "superv_%"}
