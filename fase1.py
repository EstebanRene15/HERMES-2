#!/usr/bin/env python3
"""
Hermes — fase1.py
Orquestador de la Fase 1: corre TODA la matriz de escenarios y deja tablas
listas para el edge-log y el REPORTE_FASE1.

Matriz:  {MES, MNQ} × {reglas, GMM} × {slippage 0.5 base, 1.0 estrés}
         × {vwap_reversion, opening_range, liquidity_sweep}

Veredicto por estrategia/contrato/clasificador:
  PASA solo si cumple la puerta (n_oos ≥ 200, exp > 0, p corregido < 0.05)
  en el escenario BASE **y** en el de ESTRÉS. Si solo funciona con slippage
  bajo, no funciona.

Supervivencia prop: para toda celda con expectancy OOS > 0 (pase o no la
puerta), bootstrap por bloques de días del P&L OOS y barrido de sizing bajo
las tres firmas. Lo que no pasa la puerta se marca "solo informativo".

Uso:
  python fase1.py --mes datos/mes_1m.csv --mnq datos/mnq_1m.csv
  python fase1.py --mes a.csv --mnq b.csv --rapido     # prueba: sin GMM
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import data as D
from core.engine import CostModel
from core.prop_sim import CONTRACTS, PropRules, daily_from_trades, montecarlo
from core.walkforward import tabla_pliegues, walk_forward

ESTRATEGIAS = ("vwap_reversion", "opening_range", "liquidity_sweep")
FIRMAS = ["topstep_50k_combine", "apex_50k_intraday", "mffu_50k_rapid_eod"]
MIN_N, MAX_P = 200, 0.05
MIN_TRADES_PROP = 100      # con menos, el bootstrap remuestrea ruido
SLIP_BASE, SLIP_ESTRES = 0.5, 1.0
OUT = Path(__file__).resolve().parent / "output" / "fase1"


def pasa(m: dict) -> bool:
    return (m.get("n", 0) >= MIN_N and m.get("expectancy_R", -1) > 0
            and (m.get("p_corregido") if m.get("p_corregido") is not None else 1) < MAX_P)


def _f(x):
    return None if (x is None or (isinstance(x, float) and np.isnan(x))) else x


# ----------------------------------------------------------- análisis --
def por_regimen(tr: pd.DataFrame) -> pd.DataFrame:
    if not len(tr):
        return pd.DataFrame()
    g = tr.groupby("regimen")
    return pd.DataFrame({"n": g.size(), "exp_R": g["r_multiplo"].mean(),
                         "win": g["r_multiplo"].apply(lambda s: (s > 0).mean()),
                         "pnl": g["pnl"].sum()})


def por_hora(tr: pd.DataFrame) -> pd.DataFrame:
    if not len(tr):
        return pd.DataFrame()
    t = tr.copy()
    et = pd.DatetimeIndex(pd.to_datetime(t["entry_time"]))
    if et.tz is None:
        et = et.tz_localize("UTC")
    t["hora_et"] = et.tz_convert("America/New_York").hour
    t["hora_col"] = et.tz_convert("America/Bogota").hour
    g = t.groupby("hora_et")
    return pd.DataFrame({"hora_col_moda": g["hora_col"].agg(lambda s: s.mode().iloc[0]),
                         "n": g.size(), "exp_R": g["r_multiplo"].mean(),
                         "pnl": g["pnl"].sum()})


def por_anio(tr: pd.DataFrame) -> pd.DataFrame:
    if not len(tr):
        return pd.DataFrame()
    y = pd.DatetimeIndex(pd.to_datetime(tr["entry_time"], utc=True)).year
    g = tr.groupby(y)
    return pd.DataFrame({"n": g.size(), "exp_R": g["r_multiplo"].mean(), "pnl": g["pnl"].sum()})


# -------------------------------------------------------- prop / sizing --
def sampler_factory(diario: pd.DataFrame, base: int, horizonte: int, bloque: int = 5):
    """Bootstrap por bloques de días consecutivos (preserva rachas)."""
    arr = diario[["pnl", "intraday_peak", "intraday_low"]].to_numpy(float)
    n = len(arr)

    def fab(size: int, seed: int) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        idx = []
        while len(idx) < horizonte:
            s = rng.integers(0, max(1, n - bloque + 1))
            idx.extend(range(s, min(n, s + bloque)))
        x = arr[idx[:horizonte]] * size / base
        return pd.DataFrame({"fecha": pd.RangeIndex(horizonte), "pnl": x[:, 0],
                             "intraday_peak": x[:, 1], "intraday_low": x[:, 2],
                             "n_trades": 1})
    return fab


def barrido_prop(trades: pd.DataFrame, base: int, n_paths: int, horizonte: int,
                 calendario=None) -> pd.DataFrame:
    diario = daily_from_trades(trades, calendario)
    fab = sampler_factory(diario, base, horizonte)
    filas = []
    for f in FIRMAS:
        r = PropRules.from_config(f)
        for size in (1, 2, 3, 4, 6, 8, 10):
            st = montecarlo(lambda s, k=size: fab(k, s), r, n_paths)
            filas.append({"firma": f, "contratos": size, **{k: st[k] for k in
                          ("aprob_%", "muere_antes_%", "superv_%", "dias_medianos", "pnl_medio", "pnl_p10")}})
    return pd.DataFrame(filas)


# -------------------------------------------------------------- main --
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mes", required=True)
    ap.add_argument("--mnq", required=True)
    ap.add_argument("--contratos", type=int, default=4)
    ap.add_argument("--dias-is", type=int, default=120)
    ap.add_argument("--dias-oos", type=int, default=30)
    ap.add_argument("--rapido", action="store_true", help="Omite GMM (para pruebas)")
    ap.add_argument("--paths", type=int, default=1000)
    ap.add_argument("--horizonte", type=int, default=60, help="Días por trayectoria prop")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    clasif = ["reglas"] if a.rapido else ["reglas", "gmm"]
    filas, extra, mem = [], {}, {}
    t0 = time.time()

    for sym, path in (("MES", a.mes), ("MNQ", a.mnq)):
        bars = D.añadir_indicadores(D.filtrar_rth(D.cargar_csv(path)))
        info = {"barras": len(bars), "desde": str(bars.index[0].date()),
                "hasta": str(bars.index[-1].date()),
                "dias": int(pd.DatetimeIndex(bars.index).normalize().nunique())}
        extra[f"datos_{sym}"] = info
        print(f"\n[{sym}] {info}", flush=True)
        for cl in clasif:
            for esc, slip in (("base", SLIP_BASE), ("estres", SLIP_ESTRES)):
                costs = CostModel(CONTRACTS[sym], slip, slip)
                for est in ESTRATEGIAS:
                    r = walk_forward(bars, est, costs, contratos=a.contratos,
                                     dias_is=a.dias_is, dias_oos=a.dias_oos,
                                     usar_gmm=(cl == "gmm"), verbose=False)
                    m, tr = r["metricas"], r["trades_oos"]
                    clave = f"{sym}_{cl}_{esc}_{est}"
                    if len(tr):
                        tr.to_csv(out / f"trades_{clave}.csv", index=False)
                        mem[clave] = (tr, r["calendario_oos"])
                    tabla_pliegues(r["pliegues"]).to_csv(out / f"pliegues_{clave}.csv", index=False)
                    fila = {"contrato": sym, "clasif": cl, "escenario": esc, "estrategia": est,
                            "n_oos": m.get("n", 0), "exp_R": _f(m.get("expectancy_R")),
                            "exp_usd": _f(m.get("expectancy_usd")), "pnl": _f(m.get("pnl_total")),
                            "PF": _f(m.get("profit_factor")), "win": _f(m.get("win_rate")),
                            "max_dd": _f(m.get("max_dd_usd")), "p_1cola": _f(m.get("p_1cola")),
                            "p_corr": _f(m.get("p_corregido")), "p_perm": _f(m.get("p_permutacion")),
                            "variantes": r["n_pruebas"], "pliegues": len(r["pliegues"]),
                            "degradacion": _f(r["degradacion"]),
                            "exp_is_medio": _f(r["exp_is_medio"]), "exp_oos_medio": _f(r["exp_oos_medio"]),
                            "puerta": pasa(m)}
                    filas.append(fila)
                    print(f"  {clave:<42} n={fila['n_oos']:>4}  exp={fila['exp_R'] if fila['exp_R'] is not None else float('nan'):+.4f}R  "
                          f"p_corr={fila['p_corr'] if fila['p_corr'] is not None else float('nan'):.4f}  "
                          f"{'PASA' if fila['puerta'] else 'no'}  ({time.time()-t0:.0f}s)", flush=True)
                    if esc == "base" and len(tr):
                        por_regimen(tr).to_csv(out / f"regimen_{clave}.csv")
                        por_hora(tr).to_csv(out / f"hora_{clave}.csv")
                        por_anio(tr).to_csv(out / f"anio_{clave}.csv")

    tabla = pd.DataFrame(filas)
    tabla.to_csv(out / "matriz.csv", index=False)

    # veredicto: base Y estrés con el mismo clasificador
    ver = []
    for (sym, cl, est), g in tabla.groupby(["contrato", "clasif", "estrategia"], sort=False):
        b = g[g.escenario == "base"].iloc[0]
        e = g[g.escenario == "estres"].iloc[0]
        ver.append({"contrato": sym, "clasif": cl, "estrategia": est,
                    "n_oos": int(b.n_oos), "exp_R_base": b.exp_R, "p_corr_base": b.p_corr,
                    "exp_R_estres": e.exp_R, "p_corr_estres": e.p_corr,
                    "degradacion": b.degradacion,
                    "exp_is_medio": b.exp_is_medio, "exp_oos_medio": b.exp_oos_medio,
                    "veredicto": "PASA" if (b.puerta and e.puerta) else "NO PASA"})
    ver = pd.DataFrame(ver)
    ver.to_csv(out / "veredictos.csv", index=False)

    total_variantes = int(tabla["variantes"].sum())
    celdas_seleccion = len(ver)   # estrategia × contrato × clasificador
    extra.update({"total_variantes_backtest": total_variantes,
                  "celdas_seleccion": celdas_seleccion,
                  "nota_multiplicidad": "p_corr ya es Šidák sobre grilla×pliegues de cada celda. "
                  "Capa global adicional: Bonferroni × celdas_seleccion (el estrés es chequeo de "
                  "robustez, no selección)."})
    ver["p_global_base"] = (ver["p_corr_base"].astype(float) * celdas_seleccion).clip(upper=1)

    # supervivencia prop sobre toda celda base con expectancy OOS > 0
    prop_rows = []
    for _, row in tabla[(tabla.escenario == "base") & (tabla.exp_R.astype(float) > 0)].iterrows():
        clave = f"{row.contrato}_{row.clasif}_base_{row.estrategia}"
        if clave not in mem or len(mem[clave][0]) < MIN_TRADES_PROP:
            continue
        tr, cal = mem[clave]
        print(f"  prop: {clave}", flush=True)
        bp = barrido_prop(tr, a.contratos, a.paths, a.horizonte, cal)
        bp.insert(0, "celda", clave)
        bp.insert(1, "pasa_puerta", bool(ver[(ver.contrato == row.contrato) & (ver.clasif == row.clasif)
                                             & (ver.estrategia == row.estrategia)].veredicto.iloc[0] == "PASA"))
        prop_rows.append(bp)
    prop = pd.concat(prop_rows, ignore_index=True) if prop_rows else pd.DataFrame()
    prop.to_csv(out / "prop_sizing.csv", index=False)

    (out / "resumen.json").write_text(json.dumps(extra, indent=2, default=str))
    ver.to_csv(out / "veredictos.csv", index=False)

    pd.set_option("display.width", 200)
    print("\n=== VEREDICTOS (base y estrés) ===")
    print(ver.to_string(index=False, float_format=lambda x: f"{x:,.4f}"))
    print(f"\nVariantes totales evaluadas: {total_variantes}  |  celdas de selección: {celdas_seleccion}")
    if len(prop):
        mejor = prop.sort_values(["aprob_%", "muere_antes_%"], ascending=[False, True]).head(10)
        print("\n=== PROP (top 10 por % aprobación) ===")
        print(mejor.to_string(index=False, float_format=lambda x: f"{x:,.1f}"))
    print(f"\nTodo en {out}/  ({time.time()-t0:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
