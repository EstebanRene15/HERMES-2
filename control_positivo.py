#!/usr/bin/env python3
"""Control positivo: mercados sintéticos con un edge de tendencia de magnitud
controlada (drift_mult). ¿Lo detecta la puerta? Mide potencia real del pipeline."""
import sys, time
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import data as D
from core.engine import CostModel
from core.prop_sim import MES
from core.walkforward import walk_forward
filas = []
t0 = time.time()
for dm in [float(x) for x in sys.argv[1].split(",")]:
    for s in range(int(sys.argv[2])):
        b = D.añadir_indicadores(D.filtrar_rth(D.sintetico(n_dias=1300, seed=500 + s, drift_mult=dm, reversion=0.0)))
        r = walk_forward(b, "opening_range", CostModel(MES, 0.5, 0.5), contratos=4, verbose=False)
        m = r["metricas"]
        filas.append({"drift_mult": dm, "seed": s, "n": m["n"], "exp_R": m["expectancy_R"],
                      "p_1cola": m["p_1cola"], "p_engine": m["p_corregido"], "var": r["n_pruebas"],
                      "pasa": m["n"] >= 200 and m["expectancy_R"] > 0 and m["p_corregido"] < 0.05})
        print(filas[-1], f"{time.time()-t0:.0f}s", flush=True)
pd.DataFrame(filas).to_csv(sys.argv[3], index=False)
