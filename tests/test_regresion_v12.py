"""
Regresión v1.2 → v1.3: el motor vectorizado debe producir EXACTAMENTE las mismas
señales, operaciones y resultados prop que la implementación por bucles de v1.2
(copiada en tests/referencia_v12/). Si esta prueba falla, la optimización cambió
la hipótesis y no solo la velocidad.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from referencia_v12 import data as D0  # noqa: E402
from referencia_v12 import engine as E0  # noqa: E402
from referencia_v12 import prop_sim as P0  # noqa: E402
from referencia_v12 import strategies as S0  # noqa: E402

from hermes.core import data as D  # noqa: E402
from hermes.core import strategies as S  # noqa: E402
from hermes.core.engine import CostModel, backtest  # noqa: E402
from hermes.core.prop_sim import MES, PropRules, daily_from_trades, simulate  # noqa: E402
from hermes.core.regime import regimen_reglas  # noqa: E402

SEEDS = [3, 11]
GRID = {
    "vwap_reversion": [dict(atr_stop=1.0, rr=1.5, banda_sd=2.0), dict(atr_stop=1.5, rr=2.0, banda_sd=2.5)],
    "opening_range": [dict(atr_stop=1.0, rr=2.0), dict(atr_stop=1.5, rr=3.0)],
    "liquidity_sweep": [dict(atr_stop=1.0, rr=2.0), dict(atr_stop=1.5, rr=3.0)],
}


def _bars(seed, dias=60):
    raw = D0.sintetico(n_dias=dias, seed=seed)
    b0 = D0.añadir_indicadores(D0.filtrar_rth(raw))
    b1 = D.añadir_indicadores(D.filtrar_rth(raw, fin="16:00"))   # v1.2 incluía la barra 16:00
    # las columnas que comparten deben ser idénticas
    for c in ("vwap", "vwap_sd", "atr", "or_high", "or_low", "or_listo", "prev_high", "prev_low"):
        pd.testing.assert_series_equal(b0[c], b1[c], check_names=False)
    return b0, b1


def _sig_tuplas(sigs):
    return [(s.idx, s.direccion, round(s.stop, 8), round(s.target, 8), s.setup, s.regimen) for s in sigs]


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("est", list(GRID))
def test_senales_identicas(seed, est):
    b0, b1 = _bars(seed)
    reg = regimen_reglas(b1)
    for p in GRID[est]:
        a = _sig_tuplas(getattr(S0, est)(b0, reg, **p))
        b = _sig_tuplas(getattr(S, est)(b1, reg, **p))
        assert a == b, (est, p, len(a), len(b))


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("est", list(GRID))
def test_trades_identicos(seed, est):
    b0, b1 = _bars(seed)
    reg = regimen_reglas(b1)
    for slip in (0.5, 1.0):
        c0, c1 = E0.CostModel(P0.MES, slip, slip), CostModel(MES, slip, slip)
        for p in GRID[est]:
            t0 = E0.backtest(b0, getattr(S0, est)(b0, reg, **p), c0, 4)
            t1 = backtest(b1, getattr(S, est)(b1, reg, **p), c1, 4, compat_v12=True)
            assert len(t0) == len(t1), (est, p)
            if len(t0) == 0:
                continue
            for col in ("entrada", "salida", "stop", "target", "pnl", "r_multiplo", "mfe_usd", "mae_usd", "bars_held"):
                np.testing.assert_allclose(t0[col].to_numpy(float), t1[col].to_numpy(float), rtol=0, atol=1e-9, err_msg=col)
            assert list(t0["motivo"]) == list(t1["motivo"])
            assert list(t0["entry_time"]) == list(t1["entry_time"])
            assert list(t0["exit_time"]) == list(t1["exit_time"])


def test_prop_simulate_identico():
    rng = np.random.default_rng(0)
    for firma in ("topstep_50k_combine", "apex_50k_intraday", "mffu_50k_rapid_eod"):
        r0, r1 = P0.PropRules.from_config(firma), PropRules.from_config(firma)
        # v1.4 cambió a propósito el corte del límite diario (ver test_motor_v14): se compara sin DLL
        r0.daily_loss_limit = r1.daily_loss_limit = None
        for _ in range(40):
            pnl = rng.normal(80, 600, 60)
            d = pd.DataFrame({"pnl": pnl, "intraday_peak": np.clip(pnl, 0, None) + rng.uniform(0, 900, 60),
                              "intraday_low": np.clip(pnl, None, 0) - rng.uniform(0, 900, 60)})
            a, b = P0.simulate(d, r0), simulate(d, r1)
            assert (a.sobrevivio, a.causa, a.dia_muerte, a.dia_aprobacion, a.dia_objetivo, a.bloqueos) == \
                   (b.sobrevivio, b.causa, b.dia_muerte, b.dia_aprobacion, b.dia_objetivo, b.bloqueos)
            assert abs(a.pnl_neto - b.pnl_neto) < 1e-9 and abs(a.balance_final - b.balance_final) < 1e-9
            assert abs(a.objetivo_efectivo - b.objetivo_efectivo) < 1e-9


def test_daily_from_trades_identico():
    b0, b1 = _bars(5)
    reg = regimen_reglas(b1)
    t1 = backtest(b1, S.opening_range(b1, reg), CostModel(MES, 0.5, 0.5), 4)
    cal = sorted(set(pd.DatetimeIndex(b1.index).date))
    d0, d1 = P0.daily_from_trades(t1, cal), daily_from_trades(t1, cal)
    pd.testing.assert_frame_equal(d0, d1)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
