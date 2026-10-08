"""Walk-forward: escenarios, modos global/por pliegue, conteo de variantes, lookahead."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.core.engine import CostModel  # noqa: E402
from hermes.core.prop_sim import MES  # noqa: E402
from hermes.core.walkforward import (  # noqa: E402
    RegimenPorPliegue,
    fechas_pliegues,
    walk_forward,
    walk_forward_escenarios,
)

BARS = D.añadir_indicadores(D.filtrar_rth(D.sintetico(n_dias=200, seed=21)))
BASE, ESTRES = CostModel(MES, 0.5, 0.5), CostModel(MES, 1.0, 1.0)


def test_fechas_pliegues_rodantes():
    pl = fechas_pliegues(BARS, 60, 20)
    fechas = sorted(set(pd.DatetimeIndex(BARS.index).normalize()))
    assert len(pl) == 7                       # (200 − 60) // 20
    assert pl[0][1] == fechas[59] and pl[0][2] == fechas[60] and pl[0][3] == fechas[79]
    for is0, is1, oo0, oo1 in pl:
        assert is0 < is1 < oo0 <= oo1
    # OOS consecutivos no se solapan
    for a, b in zip(pl, pl[1:]):
        assert b[2] > a[3]


def test_escenarios_vs_unico_identicos():
    r_multi = walk_forward_escenarios(BARS, "opening_range", {"base": BASE, "estres": ESTRES}, 4, 60, 20)
    r_base = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, verbose=False)
    r_est = walk_forward(BARS, "opening_range", ESTRES, 4, 60, 20, verbose=False)
    for k in ("n", "expectancy_R", "p_corregido"):
        assert r_multi["base"]["metricas"].get(k) == r_base["metricas"].get(k)
        assert r_multi["estres"]["metricas"].get(k) == r_est["metricas"].get(k)
    assert r_multi["base"]["n_pruebas"] == r_base["n_pruebas"]


def test_conteo_variantes_es_combos_por_pliegues():
    r = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, verbose=False)
    combos = int(np.prod([len(v) for v in cfg().grilla("opening_range").values()]))
    assert r["n_combos"] == combos
    assert r["n_pruebas"] == combos * len(fechas_pliegues(BARS, 60, 20))
    assert r["metricas"]["n_variantes"] == r["n_pruebas"]


def test_estres_nunca_mejor_que_base():
    r = walk_forward_escenarios(BARS, "vwap_reversion", {"base": BASE, "estres": ESTRES}, 4, 60, 20)
    # mismo recorrido de precios: con más slippage el P&L por trade solo puede bajar
    tb, te = r["base"]["trades_oos"], r["estres"]["trades_oos"]
    assert len(tb) > 0 and len(te) > 0
    assert te["pnl"].mean() <= tb["pnl"].mean() + 1e-9


def test_modo_global_equivale_a_recortar_por_pliegue():
    """Con reglas, calcular señales en la serie completa y recortar ≈ calcular en cada ventana."""
    r_g = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, verbose=False)
    pl = fechas_pliegues(BARS, 60, 20)
    from hermes.core.engine import backtest
    from hermes.core.regime import regimen_reglas
    from hermes.core.strategies import opening_range
    reg = regimen_reglas(BARS)
    n_tot = 0
    for (is0, is1, oo0, oo1), p in zip(pl, r_g["pliegues"]):
        b_oo = BARS.loc[oo0:oo1 + pd.Timedelta(days=1)]
        t = backtest(b_oo, opening_range(b_oo, reg.loc[b_oo.index], **p.params), BASE, 4)
        n_tot += len(t)
    assert abs(n_tot - r_g["metricas"]["n"]) <= len(pl)   # a lo sumo 1 trade de borde por pliegue


def test_gmm_cache_compartido_entre_estrategias():
    rc = RegimenPorPliegue(BARS, True, 60, 20, seed=0)
    r1 = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, usar_gmm=True, verbose=False, regimen_cache=rc)
    n_fits = len(rc._mem)
    r2 = walk_forward(BARS, "liquidity_sweep", BASE, 4, 60, 20, usar_gmm=True, verbose=False, regimen_cache=rc)
    assert len(rc._mem) == n_fits == len(fechas_pliegues(BARS, 60, 20))   # un ajuste por pliegue, compartido
    assert r1["n_pruebas"] == 6 * n_fits and r2["n_pruebas"] == 4 * n_fits


def test_gmm_cache_parquet_roundtrip(tmp_path):
    p = tmp_path / "gmm.parquet"
    rc = RegimenPorPliegue(BARS, True, 60, 20, seed=0, cache_path=p)
    r1 = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, usar_gmm=True, verbose=False, regimen_cache=rc)
    rc.guardar_cache()
    assert p.exists()
    rc2 = RegimenPorPliegue(BARS, True, 60, 20, seed=0, cache_path=p)
    assert set(rc2._mem) == set(rc._mem)
    r2 = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, usar_gmm=True, verbose=False, regimen_cache=rc2)
    assert r1["metricas"].get("n") == r2["metricas"].get("n")


def test_sin_lookahead_oos():
    """Los trades OOS del pliegue k no cambian si se borran los datos posteriores a su OOS."""
    r = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, verbose=False)
    k = 2
    p = r["pliegues"][k]
    corte = BARS.loc[:p.oos_fin + pd.Timedelta(days=1)]
    r2 = walk_forward(corte, "opening_range", BASE, 4, 60, 20, verbose=False)
    a = r["trades_oos"][r["trades_oos"].pliegue == k + 1]
    b = r2["trades_oos"][r2["trades_oos"].pliegue == k + 1]
    assert list(a["entry_time"]) == list(b["entry_time"])
    assert np.allclose(a["pnl"].to_numpy(), b["pnl"].to_numpy())
