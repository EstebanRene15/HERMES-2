#!/usr/bin/env python3
"""
Hermes — calibracion.py
Prueba del propio Hermes: ¿qué hace la puerta de Fase 1 cuando NO hay edge?

Genera mercados nulos (paseo aleatorio con perfil de volatilidad intradía en U,
sin días de tendencia ni reversión: ningún patrón explotable) y corre el
walk-forward completo de las tres familias. Bajo la hipótesis nula:

  - la expectancy OOS debe ser ≈ −costos (nunca positiva de forma sistemática)
  - la tasa de falsos positivos de la puerta debe ser ≤ 5%

Además compara tres formas de contar la multiplicidad:
  engine   Šidák con V = combinaciones × pliegues (lo que usa el motor hoy)
  grilla   Šidák con V = combinaciones de la grilla
  celdas   Bonferroni con V = 12 celdas (3 estrategias × 2 contratos × 2 clasificadores)

Uso: python calibracion.py --seeds 0 1 2 --dias 1300 --out output/calibracion/nulo_a.csv
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import data as D
from core.engine import CostModel
from core.prop_sim import MES
from core.strategies import GRILLAS
from core.walkforward import walk_forward


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", required=True)
    ap.add_argument("--dias", type=int, default=1300)
    ap.add_argument("--slippage", type=float, default=0.5)
    ap.add_argument("--out", required=True)
    ap.add_argument("--sin-costos", action="store_true",
                    help="Comisión y slippage cero: aísla la calibración estadística")
    a = ap.parse_args()
    if a.sin_costos:
        from core.prop_sim import Contract
        costs = CostModel(Contract("MES0", 5.0, 0.25, 0.0), 0.0, 0.0)
    else:
        costs = CostModel(MES, a.slippage, a.slippage)
    filas = []
    t0 = time.time()
    for s in a.seeds:
        bars = D.sintetico(n_dias=a.dias, seed=1000 + s, prob_dia_tendencia=0.0, reversion=0.0)
        bars = D.añadir_indicadores(D.filtrar_rth(bars))
        for est in ("vwap_reversion", "opening_range", "liquidity_sweep"):
            r = walk_forward(bars, est, costs, contratos=4, verbose=False)
            m = r["metricas"]
            combos = int(np.prod([len(v) for v in GRILLAS[est].values()]))
            p1 = m.get("p_1cola", np.nan)
            filas.append({
                "seed": s, "estrategia": est, "n_oos": m.get("n", 0),
                "exp_R": m.get("expectancy_R", np.nan), "exp_usd": m.get("expectancy_usd", np.nan),
                "p_1cola": p1, "p_engine": m.get("p_corregido", np.nan),
                "p_grilla": 1 - (1 - p1) ** combos if not np.isnan(p1) else np.nan,
                "p_celdas": min(1.0, p1 * 12) if not np.isnan(p1) else np.nan,
                "variantes": r["n_pruebas"], "pliegues": len(r["pliegues"]),
                "costo_rt_usd": costs.costo_total(4),
            })
            f = filas[-1]
            print(f"seed {s} {est:<16} n={f['n_oos']:>4} exp={f['exp_R']:+.4f}R "
                  f"p1={f['p_1cola']:.4f} p_eng={f['p_engine']:.4f}  ({time.time()-t0:.0f}s)", flush=True)
        pd.DataFrame(filas).to_csv(a.out, index=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
