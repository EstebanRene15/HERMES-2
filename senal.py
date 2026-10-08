#!/usr/bin/env python3
"""
Hermes — senal.py
Emite señales operativas con entrada, stop, objetivo y tamaño.

Uso:
    # Última señal disponible, cuenta Apex, balance y piso reales
    python senal.py --csv datos/mes_1m.csv --firma apex_50k_intraday \\
        --balance 51200 --piso 50100

    # Revisar qué habría emitido Hermes en las últimas 500 barras
    python senal.py --csv datos/mes_1m.csv --ultimas 500 --json

    # Prueba con datos sintéticos
    python senal.py --sintetico --ultimas 2000
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import data as D
from core.prop_sim import CONTRACTS, PropRules
from core.regime import regimen_reglas
from core.signal import (EstadoCuenta, PresupuestoRiesgo, Validacion,
                         escanear, resumen_sesion)
from core.strategies import ESTRATEGIAS, GRILLAS

VALIDACIONES = Path(__file__).resolve().parent / "output" / "validaciones.json"


def cargar_validacion(setup: str) -> Validacion:
    """
    Lee el estado de validación producido por run_research.py. Si no existe,
    devuelve una validación vacía — que la tarjeta mostrará como NO VALIDADA.
    Esa es la conducta correcta: sin evidencia archivada, no hay aprobación.
    """
    if VALIDACIONES.exists():
        d = json.loads(VALIDACIONES.read_text()).get(setup)
        if d:
            return Validacion.desde_metricas(setup, d)
    return Validacion(setup=setup)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--sintetico", action="store_true")
    ap.add_argument("--dias", type=int, default=60)
    ap.add_argument("--estrategia", default="opening_range", choices=list(ESTRATEGIAS))
    ap.add_argument("--contrato", default="MES", choices=list(CONTRACTS))
    ap.add_argument("--firma", default="apex_50k_intraday")
    ap.add_argument("--balance", type=float, default=50000)
    ap.add_argument("--piso", type=float, default=None)
    ap.add_argument("--pnl-dia", type=float, default=0.0)
    ap.add_argument("--ops-dia", type=int, default=0)
    ap.add_argument("--riesgo-max", type=float, default=150.0)
    ap.add_argument("--ultimas", type=int, default=1)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if not a.csv and not a.sintetico:
        ap.error("Indica --csv <archivo> o --sintetico")

    bars = D.sintetico(n_dias=a.dias, seed=7) if a.sintetico else D.cargar_csv(a.csv)
    bars = D.añadir_indicadores(D.filtrar_rth(bars))
    reg = regimen_reglas(bars)

    reglas = PropRules.from_config(a.firma)
    cuenta = EstadoCuenta(reglas=reglas, balance=a.balance, piso=a.piso,
                          pnl_dia=a.pnl_dia, operaciones_dia=a.ops_dia)
    pres = PresupuestoRiesgo(max_usd=a.riesgo_max)

    params = {k: v[0] for k, v in GRILLAS[a.estrategia].items()}
    senales = escanear(bars, reg, ESTRATEGIAS[a.estrategia], params, cuenta,
                       cargar_validacion(a.estrategia), CONTRACTS[a.contrato],
                       pres, ultimas_n=a.ultimas)

    if a.json:
        print(json.dumps([s.__dict__ for s in senales], ensure_ascii=False,
                         indent=2, default=str))
        return 0

    print(f"\n  Firma: {reglas.nombre}")
    print(f"  Estrategia: {a.estrategia}  ·  params {params}")
    print(f"  {resumen_sesion(senales)}\n")
    for s in senales[-10:]:
        print(s.tarjeta())
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
