"""
Hermes — hermes/calibracion.py
Hermes probándose a sí mismo. No son hipótesis de mercado: son pruebas de que
la medición funciona.

  nulo       Mercados sin edge (paseo aleatorio con perfil en U). La puerta no
             debe pasar más del 5% de las veces; con costos, la expectancy OOS
             debe ser ≈ −costos.
  positivo   Edge de tendencia sembrado (drift_mult). ¿Lo detecta la puerta?
  potencia   Potencia analítica vs n y multiplicidad (estrategia binaria 2:1).

Uso: hermes calibrar nulo --seeds 0 1 2 --out output/calibracion/nulo.csv
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .config import RAIZ, cfg
from .core import data as D
from .core.engine import CostModel
from .core.prop_sim import Contract, contratos_desde_config
from .core.walkforward import walk_forward
from .log import get

log = get("calibracion")
ORIGINALES = ("vwap_reversion", "opening_range", "liquidity_sweep")


def nulo(seeds: list[int], dias: int, out: Path, sin_costos: bool = False, slippage: float = 0.5) -> pd.DataFrame:
    c = cfg()
    mes = contratos_desde_config(c.contratos)["MES"]
    costs = CostModel(Contract("MES0", 5.0, 0.25, 0.0), 0.0, 0.0) if sin_costos else CostModel(mes, slippage, slippage)
    filas, t0 = [], time.time()
    for s in seeds:
        bars = D.sintetico(n_dias=dias, seed=1000 + s, prob_dia_tendencia=0.0, reversion=0.0)
        bars = D.añadir_indicadores(D.filtrar_rth(bars))
        for est in ORIGINALES:
            r = walk_forward(bars, est, costs, contratos=4, verbose=False, grilla=c.grilla(est),
                             ejecucion=dict(c.raw.get("ejecucion", {})))
            m = r["metricas"]
            combos = r["n_combos"]
            p1 = m.get("p_1cola", np.nan)
            filas.append({"seed": s, "estrategia": est, "n_oos": m.get("n", 0),
                          "exp_R": m.get("expectancy_R", np.nan), "exp_usd": m.get("expectancy_usd", np.nan),
                          "p_1cola": p1, "p_engine": m.get("p_corregido", np.nan),
                          "p_grilla": 1 - (1 - p1) ** combos if not np.isnan(p1) else np.nan,
                          "p_celdas": min(1.0, p1 * 12) if not np.isnan(p1) else np.nan,
                          "variantes": r["n_pruebas"], "pliegues": len(r["pliegues"]),
                          "costo_rt_usd": costs.costo_total(4)})
            f = filas[-1]
            log.info(f"seed {s} {est:<16} n={f['n_oos']:>4} exp={f['exp_R']:+.4f}R p1={f['p_1cola']:.4f} "
                     f"p_eng={f['p_engine']:.4f} ({time.time()-t0:.0f}s)")
        pd.DataFrame(filas).to_csv(out, index=False)
    return pd.DataFrame(filas)


def positivo(drifts: list[float], n_seeds: int, out: Path) -> pd.DataFrame:
    c = cfg()
    mes = contratos_desde_config(c.contratos)["MES"]
    filas, t0 = [], time.time()
    for dm in drifts:
        for s in range(n_seeds):
            b = D.añadir_indicadores(D.filtrar_rth(D.sintetico(n_dias=1300, seed=500 + s, drift_mult=dm, reversion=0.0)))
            r = walk_forward(b, "opening_range", CostModel(mes, 0.5, 0.5), contratos=4, verbose=False,
                             grilla=c.grilla("opening_range"), ejecucion=dict(c.raw.get("ejecucion", {})))
            m = r["metricas"]
            filas.append({"drift_mult": dm, "seed": s, "n": m["n"], "exp_R": m["expectancy_R"],
                          "p_1cola": m["p_1cola"], "p_engine": m["p_corregido"], "var": r["n_pruebas"],
                          "pasa": m["n"] >= int(c.puerta["min_n_oos"]) and m["expectancy_R"] > 0
                          and m["p_corregido"] < float(c.puerta["max_p"])})
            log.info(f"{filas[-1]} ({time.time()-t0:.0f}s)")
        pd.DataFrame(filas).to_csv(out, index=False)
    return pd.DataFrame(filas)


def potencia_binaria(exp: float, n: int, V: int, sims: int = 2000, seed: int = 0) -> float:
    """Potencia de la puerta para una estrategia 2:1 con expectancy neta `exp`."""
    rng = np.random.default_rng(seed)
    p = (exp + 1) / 3
    preq = 1 - (1 - 0.05) ** (1 / V)
    ok = 0
    for _ in range(sims):
        r = np.where(rng.random(n) < p, 2.0, -1.0)
        _, pp = stats.ttest_1samp(r, 0)
        p1 = pp / 2 if r.mean() > 0 else 1 - pp / 2
        ok += p1 < preq
    return ok / sims


def potencia(out: Path | None = None) -> pd.DataFrame:
    print("V = variantes en la corrección Šidák (motor ≈ 180–370 con 5 años; 12 = celdas)")
    for V in (12, 72, 276):
        z = stats.norm.isf(1 - (1 - 0.05) ** (1 / V))
        print(f"V={V:4d}: t requerido ≈ {z:.2f}")
    filas = []
    for e in (0.05, 0.10, 0.15, 0.20, 0.30):
        for n in (200, 400, 700, 1500):
            for V in (12, 276):
                filas.append({"exp_neta": e, "n": n, "V": V, "potencia": potencia_binaria(e, n, V)})
    df = pd.DataFrame(filas)
    print(df.pivot_table(index="exp_neta", columns=["n", "V"], values="potencia").to_string(float_format=lambda x: f"{x:.0%}"))
    if out:
        df.to_csv(out, index=False)
    return df


def main_calibrar(a) -> int:
    base = RAIZ / "output" / "calibracion"
    base.mkdir(parents=True, exist_ok=True)
    if a.modo == "nulo":
        out = Path(a.out) if a.out else base / ("nulo0.csv" if a.sin_costos else "nulo.csv")
        nulo(a.seeds, a.dias, out, a.sin_costos)
    elif a.modo == "positivo":
        out = Path(a.out) if a.out else base / "positivo.csv"
        positivo([float(x) for x in a.drift.split(",")], len(a.seeds), out)
    else:
        potencia(Path(a.out) if a.out else base / "potencia.csv")
    return 0
