#!/usr/bin/env python3
"""
Hermes — descargar_datos.py
Descarga y validación de barras de 1 minuto para MES/MNQ.

Subcomandos:

  databento   Vista previa de costo (por defecto) o descarga real con --confirmar.
              La API key se lee SOLO de la variable de entorno DATABENTO_API_KEY.
              Nunca la escribas en archivos del repo.

  validar     Revisa un CSV ya descargado: huecos, duplicados, zona horaria,
              barras por día, días de roll y precios inválidos.

Ejemplos:

  # 1) Vista previa (no gasta créditos; la consulta de costo es gratuita)
  python descargar_datos.py databento --desde 2020-01-01

  # 2) Descarga real (SÍ gasta créditos — requiere aprobación de Esteban)
  python descargar_datos.py databento --desde 2020-01-01 --confirmar

  # 3) Validar
  python descargar_datos.py validar datos/mes_1m.csv

Windows (PowerShell):   $env:DATABENTO_API_KEY = "db-..."
Linux/macOS:            export DATABENTO_API_KEY=db-...

Notas de diseño:
  - Dataset GLBX.MDP3 (CME Globex), schema ohlcv-1m.
  - Serie continua por volumen ("MES.v.0"): sigue al contrato más líquido. NO
    está ajustada por roll; como las estrategias son intradía RTH, el roll solo
    afecta niveles del día previo y el ATR de apertura en el día del cambio.
    `validar` lista esos días para poder excluirlos o revisarlos.
  - Databento solo emite barra en minutos con operaciones. Un minuto sin barra
    en RTH es un hueco "real" de liquidez, no necesariamente un error.
  - Timestamps en UTC (ts_event = inicio de la barra). cargar_csv convierte a
    America/New_York.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DATASET = "GLBX.MDP3"
SCHEMA = "ohlcv-1m"
RAIZ = Path(__file__).resolve().parent
DATOS = RAIZ / "datos"


# ------------------------------------------------------------- databento --
def _cliente():
    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        sys.exit("Falta DATABENTO_API_KEY en el entorno. No la pegues en archivos del repo.")
    try:
        import databento as db
    except ImportError:
        sys.exit("Falta el paquete: pip install databento")
    return db.Historical(key)


def cmd_databento(a) -> int:
    cli = _cliente()
    hasta = a.hasta or pd.Timestamp.now(tz="UTC").normalize().strftime("%Y-%m-%d")
    total = 0.0
    print(f"\n  Dataset {DATASET} | schema {SCHEMA} | {a.desde} → {hasta}\n")
    planes = []
    for raiz in a.simbolos:
        sym = f"{raiz}.v.0"
        kw = dict(dataset=DATASET, symbols=[sym], stype_in="continuous",
                  schema=SCHEMA, start=a.desde, end=hasta)
        costo = float(cli.metadata.get_cost(**kw))
        n = int(cli.metadata.get_record_count(**kw))
        mb = cli.metadata.get_billable_size(**kw) / 1e6
        total += costo
        planes.append((raiz, sym, kw))
        print(f"  {sym:<10} registros {n:>12,}  |  tamaño facturable {mb:8.1f} MB  |  costo ${costo:,.2f}")
    print(f"\n  COSTO TOTAL ESTIMADO: ${total:,.2f} (se descuenta de créditos si hay saldo)\n")

    if not a.confirmar:
        print("  Modo VISTA PREVIA: no se descargó nada.")
        print("  Para descargar (gasta créditos): repetir con --confirmar")
        return 0

    DATOS.mkdir(exist_ok=True)
    for raiz, sym, kw in planes:
        print(f"  Descargando {sym} ...")
        store = cli.timeseries.get_range(**kw)
        df = store.to_df()
        df = df.reset_index().rename(columns={"ts_event": "datetime"})
        cols = ["datetime", "open", "high", "low", "close", "volume"]
        extra = [c for c in ("symbol", "instrument_id") if c in df.columns]
        out = DATOS / f"{raiz.lower()}_1m.csv"
        df[cols + extra].to_csv(out, index=False)
        print(f"    → {out}  ({len(df):,} barras)")
    print("\n  Siguiente: python descargar_datos.py validar datos/mes_1m.csv")
    return 0


# --------------------------------------------------------------- validar --
def validar(path: str | Path, reporte: bool = True) -> dict:
    raw = pd.read_csv(path)
    tcol = next(c for c in raw.columns if c.lower() in ("datetime", "timestamp", "time", "ts_event"))
    ts = pd.to_datetime(raw[tcol], utc=True)
    df = raw.assign(dt=ts).set_index("dt").sort_index()
    df.index = df.index.tz_convert("America/New_York")

    res: dict = {"archivo": str(path), "barras": len(df),
                 "desde": str(df.index[0]), "hasta": str(df.index[-1])}

    res["duplicados_ts"] = int(df.index.duplicated().sum())
    res["no_monotono"] = int((ts.diff().dt.total_seconds() < 0).sum())
    o, h, l, c = (df[k].astype(float) for k in ("open", "high", "low", "close"))
    res["ohlc_invalido"] = int(((h < np.maximum(o, c)) | (l > np.minimum(o, c)) | (h < l)).sum())
    res["precio_no_positivo"] = int(((o <= 0) | (h <= 0) | (l <= 0) | (c <= 0)).sum())
    res["nan"] = int(df[["open", "high", "low", "close"]].isna().sum().sum())
    res["fuera_de_tick_0.25"] = int((((c * 4) - (c * 4).round()).abs() > 1e-6).sum())

    rth = df.between_time("09:30", "15:59")
    por_dia = rth.groupby(rth.index.date).size()
    res["dias_rth"] = int(len(por_dia))
    res["barras_rth_por_dia"] = {
        "mediana": float(por_dia.median()), "p05": float(por_dia.quantile(0.05)),
        "min": int(por_dia.min()), "max": int(por_dia.max())}
    res["dias_rth_incompletos_<300"] = [str(d) for d in por_dia[por_dia < 300].index]
    res["dias_rth_incompletos_n"] = len(res["dias_rth_incompletos_<300"])

    # huecos intradía en RTH (minutos sin barra entre barras del mismo día)
    gaps = []
    for d, g in rth.groupby(rth.index.date):
        dif = g.index.to_series().diff().dt.total_seconds().div(60).iloc[1:]
        gaps.extend(dif[dif > 1].tolist())
    gaps = np.array(gaps) if gaps else np.array([0.0])
    res["huecos_rth"] = {"n": int((gaps > 1).sum()), "max_min": float(gaps.max()),
                         "huecos_>5min": int((gaps > 5).sum())}

    # zona horaria: la primera barra RTH debería ser 09:30 ET casi siempre
    primera = rth.groupby(rth.index.date).apply(lambda g: g.index[0].strftime("%H:%M"))
    res["primera_barra_rth_moda"] = primera.mode().iloc[0]
    res["pct_dias_abren_0930"] = float((primera == "09:30").mean())

    # rolls (cambio de contrato subyacente en la serie continua)
    if "symbol" in df.columns or "instrument_id" in df.columns:
        col = "instrument_id" if "instrument_id" in df.columns else "symbol"
        cambio = df[col].ne(df[col].shift())
        res["rolls"] = [str(t.date()) for t in df.index[cambio][1:]]
    if reporte:
        _imprimir(res)
    return res


def _imprimir(r: dict) -> None:
    print(f"\n  Validación: {r['archivo']}")
    for k, v in r.items():
        if k == "dias_rth_incompletos_<300":
            v = v[:15] + (["..."] if len(v) > 15 else [])
        if k == "rolls":
            v = f"{len(v)} rolls: " + ", ".join(v[:6]) + (" ..." if len(v) > 6 else "")
        print(f"   {k:<28} {v}")


# ------------------------------------------------------------------ main --
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("databento")
    p.add_argument("--desde", default="2020-01-01")
    p.add_argument("--hasta", default=None)
    p.add_argument("--simbolos", nargs="+", default=["MES", "MNQ"])
    p.add_argument("--confirmar", action="store_true",
                   help="Descarga real. Gasta créditos. Requiere aprobación explícita.")
    v = sub.add_parser("validar")
    v.add_argument("csv", nargs="+")
    a = ap.parse_args()
    if a.cmd == "databento":
        return cmd_databento(a)
    for f in a.csv:
        validar(f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
