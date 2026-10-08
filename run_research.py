#!/usr/bin/env python3
"""
Hermes — run_research.py
Pipeline completo de Fase 1.

Uso:
    python run_research.py --sintetico            # prueba del motor
    python run_research.py --csv datos/mes_1m.csv # investigación real
    python run_research.py --csv d.csv --gmm --contratos 4

Qué hace, en orden:
  1. Carga datos y calcula indicadores
  2. Clasifica régimen intradía
  3. Walk-forward de las tres familias de estrategia
  4. Métricas OOS con corrección por búsqueda múltiple
  5. Desempeño por régimen y por hora
  6. Simulación bajo las reglas de las tres prop firms
  7. Barrido de sizing sobre la mejor estrategia
  8. Veredicto de puerta de Fase 1
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hermes.core import data as D
from hermes.core.engine import CostModel, resumen
from hermes.core.prop_sim import CONTRACTS, PropRules, daily_from_trades, simulate
from hermes.core.regime import RegimeGMM, desempeño_por_regimen, regimen_reglas
from hermes.core.walkforward import tabla_pliegues, walk_forward

FIRMAS = ["topstep_50k_combine", "apex_50k_intraday", "mffu_50k_rapid_eod"]
MIN_TRADES_OOS = 200
MAX_P = 0.05


def titulo(t: str, ch: str = "=") -> None:
    print(f"\n{ch * 72}\n  {t}\n{ch * 72}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=str, default=None)
    ap.add_argument("--sintetico", action="store_true")
    ap.add_argument("--dias", type=int, default=400)
    ap.add_argument("--contrato", default=None, choices=list(CONTRACTS),
                    help="Si se omite, se infiere del nombre del CSV (mnq→MNQ, mgc→MGC, resto MES)")
    ap.add_argument("--etiqueta", default=None, help="Subcarpeta de output/ para esta corrida")
    ap.add_argument("--contratos", type=int, default=4)
    ap.add_argument("--gmm", action="store_true")
    ap.add_argument("--slippage", type=float, default=0.5)
    ap.add_argument("--dias-is", type=int, default=120)
    ap.add_argument("--dias-oos", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--demo-prop", action="store_true",
                    help="Corre la sección prop firm aunque ninguna estrategia pase la puerta")
    a = ap.parse_args()

    if not a.csv and not a.sintetico:
        ap.error("Indica --csv <archivo> o --sintetico")
    if a.contrato is None:   # v1.1: evitar valorar MNQ con el point value de MES
        nom = Path(a.csv).name.lower() if a.csv else ""
        a.contrato = "MNQ" if "mnq" in nom else "MGC" if "mgc" in nom else "MES"

    # ------------------------------------------------------------ 1. datos --
    titulo("HERMES — INVESTIGACIÓN FASE 1")
    if a.sintetico:
        print("\n  ⚠  DATOS SINTÉTICOS. Esto valida que el motor corre, NO valida")
        print("     ninguna estrategia. Cualquier edge que aparezca es artefacto")
        print("     del generador. Para investigación real usa --csv.\n")
        bars = D.sintetico(n_dias=a.dias, seed=a.seed)
    else:
        bars = D.cargar_csv(a.csv)
        print(f"\n  Datos: {a.csv}")

    bars = D.filtrar_rth(bars)
    bars = D.añadir_indicadores(bars)
    print(f"  Barras: {len(bars):,}  |  {bars.index[0].date()} → {bars.index[-1].date()}")
    print(f"  Días: {len(pd.DatetimeIndex(bars.index).normalize().unique())}")

    contrato = CONTRACTS[a.contrato]
    costs = CostModel(contrato, a.slippage, a.slippage)
    print(f"  Contrato: {contrato.symbol}  |  tick ${contrato.tick_value:.2f}  |  "
          f"costo round-turn ${costs.costo_total(1):.2f}/contrato")

    # ---------------------------------------------------------- 2. régimen --
    reg = RegimeGMM(seed=a.seed).fit(bars).predict(bars) if a.gmm else regimen_reglas(bars)
    dist = reg.value_counts(normalize=True)
    print(f"\n  Régimen ({'GMM' if a.gmm else 'reglas'}): "
          + "  ".join(f"{k} {v:.0%}" for k, v in dist.items()))

    # ---------------------------------------------------- 3. walk-forward --
    resultados = {}
    for est in ("vwap_reversion", "opening_range", "liquidity_sweep"):
        titulo(f"WALK-FORWARD — {est}", "-")
        r = walk_forward(bars, est, costs, contratos=a.contratos,
                         dias_is=a.dias_is, dias_oos=a.dias_oos, usar_gmm=a.gmm)
        resultados[est] = r
        print(f"\n  OOS concatenado ({r['n_pruebas']} variantes probadas):")
        print(resumen(r["metricas"]))
        if "p_permutacion" in r["metricas"]:
            print(f"  p permutación ....... {r['metricas']['p_permutacion']:.4f}")
        deg = r["degradacion"]
        if not np.isnan(deg):
            print(f"  degradación IS→OOS .. {deg:.1%}")

        tr = r["trades_oos"]
        if len(tr):
            pr = desempeño_por_regimen(tr)
            if len(pr):
                print("\n  Por régimen:")
                print(pr.to_string(float_format=lambda x: f"{x:,.4f}"))
            tr = tr.copy()
            tr["hora"] = pd.DatetimeIndex(tr["entry_time"]).hour
            ph = tr.groupby("hora").agg(n=("r_multiplo", "size"),
                                        exp_R=("r_multiplo", "mean"),
                                        pnl=("pnl", "sum"))
            print("\n  Por hora de entrada (ET):")
            print(ph.to_string(float_format=lambda x: f"{x:,.4f}"))

    # ------------------------------------------------- 4. mejor estrategia --
    titulo("COMPARACIÓN")
    comp = pd.DataFrame([{
        "estrategia": k,
        "n_oos": v["metricas"].get("n", 0),
        "exp_R": v["metricas"].get("expectancy_R", np.nan),
        "exp_usd": v["metricas"].get("expectancy_usd", np.nan),
        "pnl": v["metricas"].get("pnl_total", np.nan),
        "PF": v["metricas"].get("profit_factor", np.nan),
        "p_corr": v["metricas"].get("p_corregido", np.nan),
    } for k, v in resultados.items()])
    print("\n" + comp.to_string(index=False, float_format=lambda x: f"{x:,.4f}"))

    out = Path(__file__).resolve().parent / "output"
    if a.etiqueta:
        out = out / a.etiqueta
    out.mkdir(parents=True, exist_ok=True)
    import json as _json
    (out / "validaciones.json").write_text(_json.dumps(
        {k: {**{kk: (None if isinstance(vv, float) and np.isnan(vv) else vv)
                for kk, vv in v["metricas"].items()},
             "degradacion": None if np.isnan(v["degradacion"]) else v["degradacion"]}
         for k, v in resultados.items()}, indent=2, default=str))
    for k, v in resultados.items():
        if len(v["trades_oos"]):
            v["trades_oos"].to_csv(out / f"trades_oos_{k}.csv", index=False)
        tabla_pliegues(v["pliegues"]).to_csv(out / f"pliegues_{k}.csv", index=False)
    print(f"\n  Métricas y trades OOS de las 3 estrategias → {out}/")

    validas = comp[(comp["n_oos"] >= MIN_TRADES_OOS) & (comp["exp_R"] > 0)
                   & (comp["p_corr"] < MAX_P)]

    # ------------------------------------------------- 5. veredicto puerta --
    titulo("PUERTA DE FASE 1")
    print(f"\n  Criterio: n_oos >= {MIN_TRADES_OOS}, expectancy > 0, "
          f"p corregido < {MAX_P}\n")
    for _, row in comp.iterrows():
        chk = [f"n={int(row['n_oos'])}{'✓' if row['n_oos'] >= MIN_TRADES_OOS else '✗'}",
               f"exp={row['exp_R']:+.4f}R{'✓' if row['exp_R'] > 0 else '✗'}",
               f"p={row['p_corr']:.4f}{'✓' if row['p_corr'] < MAX_P else '✗'}"]
        estado = "PASA" if row["estrategia"] in set(validas["estrategia"]) else "NO PASA"
        print(f"  {row['estrategia']:<20} {'  '.join(chk):<48} → {estado}")

    if not len(validas):
        print("\n  ✗ Ninguna estrategia pasa la puerta.")
        print("    Resultado válido: volver a Fase 1 con hipótesis nuevas.")
        print("    NO es 'pasemos igual con la mejor de las tres'.")
        candidatas = comp[comp["exp_R"] > 0].sort_values("exp_R", ascending=False)
        if not (a.demo_prop and len(candidatas)):
            return 0
        mejor = candidatas.iloc[0]["estrategia"]
        print(f"\n  ⚠  MODO DEMOSTRACIÓN: sigo con '{mejor}' solo para mostrar el")
        print("     resto del pipeline. Estos números NO autorizan nada.")
    else:
        mejor = validas.sort_values("exp_R", ascending=False).iloc[0]["estrategia"]
        print(f"\n  ✓ Mejor candidata: {mejor}")

    trades = resultados[mejor]["trades_oos"]

    # -------------------------------------------------- 6. reglas prop firm --
    titulo(f"SUPERVIVENCIA BAJO REGLAS PROP — {mejor}")
    diario = daily_from_trades(trades, resultados[mejor]["calendario_oos"])
    print(f"\n  {len(diario)} días hábiles OOS (incluye días sin operar)  |  "
          f"P&L diario medio ${diario['pnl'].mean():,.2f}  |  "
          f"mejor día ${diario['pnl'].max():,.2f}\n")

    for f in FIRMAS:
        r = PropRules.from_config(f)
        print(simulate(diario, r).report())

    # ------------------------------------------------- 7. barrido de sizing --
    titulo("BARRIDO DE SIZING")
    print("\n  Reescala el P&L diario por contratos y evalúa supervivencia.\n")
    base = a.contratos
    filas = []
    for size in (1, 2, 4, 6, 8, 10, 14):
        esc = diario.copy()
        for c in ("pnl", "intraday_peak", "intraday_low"):
            esc[c] = esc[c] * size / base
        fila = {"contratos": size}
        for f in FIRMAS:
            res = simulate(esc, PropRules.from_config(f))
            fila[f.split("_")[0]] = ("vivo" if res.sobrevivio else f"muere d{res.dia_muerte}") \
                + ("+aprob" if res.dia_aprobacion else "")
        fila["pnl"] = esc["pnl"].sum()
        filas.append(fila)
    print(pd.DataFrame(filas).to_string(index=False, float_format=lambda x: f"{x:,.0f}"))

    print(f"\n  Validaciones → {out}/validaciones.json (las lee senal.py)")

    titulo("SIGUIENTE PASO")
    print("\n  Si esto corrió con --sintetico, el único resultado válido es que")
    print("  el motor funciona. Consigue datos reales de MES 1m y vuelve a correr.")
    print("  Recién ahí los números significan algo.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
