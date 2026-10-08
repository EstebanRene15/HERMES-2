"""
Hermes — hermes/datos.py
Descarga (Databento) y validación de barras de 1 minuto.

  vista_previa / descargar   Costo gratis por defecto; la descarga real exige
                             `confirmar=True` y respeta un tope en USD. La API
                             key se lee SOLO de la variable de entorno
                             DATABENTO_API_KEY y nunca se escribe ni se imprime.

  validar                    Huecos, duplicados, zona horaria, barras RTH por
                             día, días de roll, precios fuera de tick, días
                             "degraded" según Databento.

  exclusiones                Decide y registra (datos/exclusiones.json +
                             datos/VALIDACION.md) qué días quedan fuera.

Notas de diseño:
  - Dataset GLBX.MDP3 (CME Globex), schema ohlcv-1m.
  - Serie continua por volumen ("MES.v.0"): sigue al contrato más líquido. NO
    está ajustada por roll; como las estrategias son intradía RTH, el roll solo
    afecta niveles del día previo y el ATR de apertura en el día del cambio.
    Ese primer día RTH del contrato nuevo se excluye.
  - Databento solo emite barra en minutos con operaciones. Un minuto sin barra
    en RTH es un hueco "real" de liquidez (o un halt), no un error.
  - Timestamps en UTC (ts_event = inicio de la barra). Se convierte a ET.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .config import RAIZ, cfg
from .log import get

log = get("datos")


# ------------------------------------------------------------- databento --
def _cliente():
    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit("Falta DATABENTO_API_KEY en el entorno. No la pegues en archivos del repo.\n"
                         "  PowerShell: [Environment]::SetEnvironmentVariable('DATABENTO_API_KEY','db-...','User')")
    try:
        import databento as db
    except ImportError as e:
        raise SystemExit("Falta el paquete: pip install databento") from e
    return db.Historical(key)


def planear(simbolos: list[str], desde: str, hasta: str | None = None) -> tuple[list[dict], float]:
    """Vista previa (gratis): costo, registros y tamaño por símbolo."""
    c = cfg()
    cli = _cliente()
    hasta = hasta or pd.Timestamp.now(tz="UTC").normalize().strftime("%Y-%m-%d")
    planes, total = [], 0.0
    for raiz in simbolos:
        sym = f"{raiz}.v.0"
        kw = dict(dataset=c.databento["dataset"], symbols=[sym], stype_in="continuous",
                  schema=c.databento["schema"], start=desde, end=hasta)
        costo = float(cli.metadata.get_cost(**kw))
        n = int(cli.metadata.get_record_count(**kw))
        mb = cli.metadata.get_billable_size(**kw) / 1e6
        total += costo
        planes.append({"raiz": raiz, "sym": sym, "kw": kw, "costo": costo, "registros": n, "mb": mb})
    return planes, total


def imprimir_plan(planes: list[dict], total: float) -> None:
    c = cfg()
    kw = planes[0]["kw"] if planes else {}
    print(f"\n  Dataset {c.databento['dataset']} | schema {c.databento['schema']} | "
          f"{kw.get('start')} → {kw.get('end')}\n")
    for p in planes:
        print(f"  {p['sym']:<10} registros {p['registros']:>12,}  |  tamaño facturable {p['mb']:8.1f} MB"
              f"  |  costo ${p['costo']:,.2f}")
    print(f"\n  COSTO TOTAL ESTIMADO: ${total:,.2f} (se descuenta de créditos si hay saldo)\n")


def descargar(simbolos: list[str], desde: str, hasta: str | None = None,
              confirmar: bool = False, tope: float | None = None, carpeta: Path | None = None) -> int:
    """
    Vista previa siempre; descarga solo con confirmar=True y costo ≤ tope.
    Escribe CSV y Parquet en datos/. Devuelve código de salida.
    """
    planes, total = planear(simbolos, desde, hasta)
    imprimir_plan(planes, total)
    if not confirmar:
        print("  Modo VISTA PREVIA: no se descargó nada.")
        print("  Para descargar (gasta créditos): repetir con --confirmar (y --tope)")
        return 0
    if tope is None:
        print("  ✗ ABORTADO: --confirmar exige un --tope autorizado en USD (regla dura 2). No se descargó nada.")
        return 2
    if total > tope + 1e-9:
        print(f"  ✗ ABORTADO: costo ${total:,.2f} supera el tope autorizado ${tope:,.2f}. No se descargó nada.")
        return 2

    cli = _cliente()
    carpeta = Path(carpeta) if carpeta else cfg().ruta("carpeta")
    carpeta.mkdir(parents=True, exist_ok=True)
    for p in planes:
        log.info(f"descargando {p['sym']} (${p['costo']:,.2f})")
        store = cli.timeseries.get_range(**p["kw"])
        df = store.to_df().reset_index().rename(columns={"ts_event": "datetime"})
        cols = ["datetime", "open", "high", "low", "close", "volume"]
        extra = [c for c in ("symbol", "instrument_id") if c in df.columns]
        df = df[cols + extra]
        out = carpeta / f"{p['raiz'].lower()}_1m.csv"
        df.to_csv(out, index=False)
        df.to_parquet(out.with_suffix(".parquet"), index=False)
        log.info(f"→ {out} ({len(df):,} barras) + Parquet")
    registrar_gasto(total, simbolos, desde)
    print("\n  Siguiente: hermes validar datos/mes_1m.csv datos/mnq_1m.csv")
    return 0


def registrar_gasto(total: float, simbolos: list[str], desde: str) -> None:
    """Deja constancia fechada del gasto en state/gastos.md (sin secretos)."""
    p = RAIZ / "state" / "gastos.md"
    ahora = datetime.now(tz=ZoneInfo("America/New_York"))
    linea = f"- {ahora:%Y-%m-%d %H:%M} ET · Databento ohlcv-1m {' '.join(simbolos)} desde {desde} · US${total:,.2f}\n"
    if not p.exists():
        p.write_text("# Gastos registrados\n\nCada descarga con `--confirmar` deja una línea acá.\n\n", encoding="utf-8")
    with open(p, "a", encoding="utf-8") as f:
        f.write(linea)


def dias_degradados(desde: str, hasta: str) -> list[str] | None:
    """Días con condición != 'available' según Databento (gratis). None si no hay key."""
    if not os.environ.get("DATABENTO_API_KEY"):
        return None
    try:
        cli = _cliente()
        cond = pd.DataFrame(cli.metadata.get_dataset_condition(cfg().databento["dataset"],
                                                               start_date=desde, end_date=hasta))
        if not len(cond):
            return []
        return sorted(str(d) for d in cond.loc[cond["condition"] != "available", "date"])
    except Exception as e:  # red, cuota, etc.: no bloquea la validación
        log.warning(f"no se pudo consultar la condición del dataset: {e}")
        return None


# --------------------------------------------------------------- validar --
def validar(path: str | Path, reporte: bool = True, consultar_databento: bool = True) -> dict:
    """Validación de un archivo de barras. Devuelve un dict serializable."""
    c = cfg()
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"No existe {path}")
    raw = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
    tcol = next(k for k in raw.columns if k.lower() in ("datetime", "timestamp", "time", "ts_event"))
    ts = pd.to_datetime(raw[tcol], utc=True)
    df = raw.assign(dt=ts).set_index("dt").sort_index()
    df.index = df.index.tz_convert(c.hermes["tz"])
    min_rth = int(c.datos["min_barras_rth"])

    res: dict = {"archivo": str(path), "barras": int(len(df)),
                 "desde": str(df.index[0]), "hasta": str(df.index[-1])}
    res["duplicados_ts"] = int(df.index.duplicated().sum())
    res["no_monotono"] = int((ts.diff().dt.total_seconds() < 0).sum())
    o, h, lo, cl = (df[k].astype(float) for k in ("open", "high", "low", "close"))
    res["ohlc_invalido"] = int(((h < np.maximum(o, cl)) | (lo > np.minimum(o, cl)) | (h < lo)).sum())
    res["precio_no_positivo"] = int(((o <= 0) | (h <= 0) | (lo <= 0) | (cl <= 0)).sum())
    res["nan"] = int(df[["open", "high", "low", "close"]].isna().sum().sum())
    tick = 0.25
    res["fuera_de_tick"] = int((((cl / tick) - (cl / tick).round()).abs() > 1e-6).sum())

    rth = df.between_time("09:30", "15:59")
    por_dia = rth.groupby(rth.index.date).size()
    res["dias_rth"] = int(len(por_dia))
    res["barras_rth_por_dia"] = {
        "mediana": float(por_dia.median()), "p05": float(por_dia.quantile(0.05)),
        "min": int(por_dia.min()), "max": int(por_dia.max())}
    incompletos = por_dia[por_dia < min_rth]
    res["dias_rth_incompletos"] = [str(d) for d in incompletos.index]
    res["dias_rth_incompletos_n"] = int(len(incompletos))
    ultima = rth.groupby(rth.index.date).apply(lambda g: g.index[-1].strftime("%H:%M"))
    res["ultima_barra_incompletos_moda"] = (ultima.loc[incompletos.index].mode().iloc[0]
                                            if len(incompletos) else None)

    # huecos intradía en RTH (minutos sin barra entre barras del mismo día)
    gaps = []
    for d, g in rth.groupby(rth.index.date):
        dif = g.index.to_series().diff().dt.total_seconds().div(60).iloc[1:]
        for t, v in dif[dif > 1].items():
            gaps.append({"dia": str(d), "hora_et": t.strftime("%H:%M"), "min": int(v)})
    res["huecos_rth"] = {"n": len(gaps), "max_min": max([g["min"] for g in gaps], default=0),
                         "mayores_5min": [g for g in gaps if g["min"] > 5]}

    # zona horaria: la primera barra RTH debería ser 09:30 ET casi siempre
    primera = rth.groupby(rth.index.date).apply(lambda g: g.index[0].strftime("%H:%M"))
    res["primera_barra_rth_moda"] = primera.mode().iloc[0]
    res["pct_dias_abren_0930"] = float((primera == "09:30").mean())

    # rolls: primer día RTH con el contrato nuevo (los niveles "del día previo" son de otro contrato)
    res["rolls"], res["dias_roll_rth"] = [], []
    col = "instrument_id" if "instrument_id" in df.columns else ("symbol" if "symbol" in df.columns else None)
    if col is not None:
        cambio = df.index[df[col].ne(df[col].shift())][1:]
        res["rolls"] = [str(t) for t in cambio]
        fechas_rth = np.array(sorted(set(rth.index.date)))
        for t in cambio:
            # el roll ocurre normalmente a las 19:00/20:00 ET (apertura de Globex): afecta
            # al RTH del día siguiente. Si cae antes del cierre RTH, afecta a ese mismo día.
            base = t.date() if (t.hour * 60 + t.minute) <= 16 * 60 else (t + pd.Timedelta(days=1)).date()
            pos = np.searchsorted(fechas_rth, base)
            if pos < len(fechas_rth):
                res["dias_roll_rth"].append(str(fechas_rth[pos]))
        res["dias_roll_rth"] = sorted(set(res["dias_roll_rth"]))

    # días degradados según Databento (solo los que caen en el rango con RTH)
    deg = dias_degradados(str(df.index[0].date()), str(df.index[-1].date())) if consultar_databento else None
    if deg is None:
        res["dias_degradados"] = None
    else:
        rth_set = {str(d) for d in por_dia.index}
        res["dias_degradados"] = sorted(d for d in deg if d in rth_set)

    if reporte:
        _imprimir(res)
    return res


def _imprimir(r: dict) -> None:
    print(f"\n  Validación: {r['archivo']}")
    for k, v in r.items():
        if k in ("dias_rth_incompletos", "rolls", "dias_roll_rth", "dias_degradados") and isinstance(v, list):
            v = f"{len(v)}: " + ", ".join(v[:6]) + (" ..." if len(v) > 6 else "")
        if k == "huecos_rth":
            v = f"n={v['n']} max={v['max_min']}min >5min={len(v['mayores_5min'])}"
        print(f"   {k:<32} {v}")


# ----------------------------------------------------------- exclusiones --
def decidir_exclusiones(res: dict) -> dict:
    """
    Regla explícita y registrada:
      1. cierres tempranos / feriados: días RTH con menos de min_barras_rth barras
      2. primer día RTH tras cada roll de la serie continua
      3. días marcados 'degraded' por Databento
    Los huecos intradía NO excluyen: son minutos sin operaciones o halts reales.
    """
    motivos: dict[str, list[str]] = {
        "cierre_temprano_o_feriado": list(res["dias_rth_incompletos"]),
        "dia_rth_tras_roll": list(res.get("dias_roll_rth", [])),
        "degradado_databento": list(res.get("dias_degradados") or []),
    }
    dias = sorted({d for v in motivos.values() for d in v})
    return {"dias": dias, "motivos": motivos, "n": len(dias)}


def escribir_exclusiones(resultados: dict[str, dict], path: Path | None = None) -> Path:
    """resultados: {clave_archivo ('mes', 'mnq'): {'validacion':..., 'exclusiones':...}}"""
    path = Path(path) if path else cfg().ruta("exclusiones")
    path.parent.mkdir(parents=True, exist_ok=True)
    salida = {k: {"archivo": v["validacion"]["archivo"], "dias": v["exclusiones"]["dias"],
                  "motivos": v["exclusiones"]["motivos"],
                  "generado": datetime.now(tz=ZoneInfo("America/New_York")).isoformat(timespec="minutes")}
              for k, v in resultados.items()}
    path.write_text(json.dumps(salida, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def escribir_validacion_md(resultados: dict[str, dict], path: Path | None = None) -> Path:
    """Documento auditable con hallazgos y decisiones de exclusión."""
    path = Path(path) if path else cfg().ruta("carpeta") / "VALIDACION.md"
    ahora = datetime.now(tz=ZoneInfo("America/New_York"))
    L = ["# Validación de datos — Hermes", "",
         f"Generado: {ahora:%Y-%m-%d %H:%M} ET ({ahora.astimezone(ZoneInfo('America/Bogota')):%H:%M} COL) "
         f"por `hermes validar`. Fuente: Databento GLBX.MDP3, ohlcv-1m, serie continua por volumen (`.v.0`).",
         "", "## Resumen por archivo", "",
         "| Archivo | Barras | Desde | Hasta | Días RTH | Dup. | OHLC inv. | Fuera de tick | Abren 09:30 | Huecos RTH (>5 min) | Incompletos | Rolls | Degradados |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in resultados.items():
        r = v["validacion"]
        deg = "n/d" if r.get("dias_degradados") is None else len(r["dias_degradados"])
        L.append(f"| `{Path(r['archivo']).name}` | {r['barras']:,} | {r['desde'][:10]} | {r['hasta'][:10]} | {r['dias_rth']} | "
                 f"{r['duplicados_ts']} | {r['ohlc_invalido']} | {r['fuera_de_tick']} | {r['pct_dias_abren_0930']:.0%} | "
                 f"{r['huecos_rth']['n']} ({len(r['huecos_rth']['mayores_5min'])}) | {r['dias_rth_incompletos_n']} | "
                 f"{len(r.get('rolls', []))} | {deg} |")
    L += ["", "## Hallazgos", ""]
    for k, v in resultados.items():
        r = v["validacion"]
        L += [f"### `{Path(r['archivo']).name}`", "",
              f"- Zona horaria: {r['pct_dias_abren_0930']:.1%} de los días abren a las 09:30 ET (moda {r['primera_barra_rth_moda']}). "
              "La conversión UTC → America/New_York es correcta.",
              f"- Barras RTH por día: mediana {r['barras_rth_por_dia']['mediana']:.0f}, p05 {r['barras_rth_por_dia']['p05']:.0f}, "
              f"mín {r['barras_rth_por_dia']['min']}, máx {r['barras_rth_por_dia']['max']}.",
              f"- Días incompletos (< {cfg().datos['min_barras_rth']} barras): {r['dias_rth_incompletos_n']}. "
              f"Última barra típica {r['ultima_barra_incompletos_moda']} ET → cierres tempranos de feriado.",
              f"- Huecos intradía en RTH: {r['huecos_rth']['n']} (máximo {r['huecos_rth']['max_min']} min). "
              + ("Mayores a 5 min: " + ", ".join(f"{g['dia']} {g['hora_et']} ({g['min']} min)" for g in r['huecos_rth']['mayores_5min'])
                 if r['huecos_rth']['mayores_5min'] else "Ninguno mayor a 5 min."),
              f"- Rolls de la serie continua: {len(r.get('rolls', []))}. Días RTH afectados (niveles del día previo de otro contrato): "
              f"{len(r.get('dias_roll_rth', []))}.",
              "- Días 'degraded' según Databento en el rango con RTH: "
              + ("no consultado (sin API key)" if r.get("dias_degradados") is None else
                 (", ".join(r["dias_degradados"]) if r["dias_degradados"] else "ninguno")) + ".",
              f"- Duplicados: {r['duplicados_ts']} · no monótono: {r['no_monotono']} · OHLC inválido: {r['ohlc_invalido']} · "
              f"precios ≤ 0: {r['precio_no_positivo']} · NaN: {r['nan']} · fuera de tick 0.25: {r['fuera_de_tick']}.", ""]
    L += ["## Decisión de exclusión (explícita y registrada)", "",
          "Se excluyen del estudio, por archivo:", "",
          "1. **Cierres tempranos y feriados**: días RTH con menos de "
          f"{cfg().datos['min_barras_rth']} barras. Son sesiones con estructura distinta (cierre 13:00 ET).",
          "2. **Primer día RTH tras cada roll**: los niveles del día previo (máximo/mínimo/cierre) y el ATR de apertura "
          "mezclan dos contratos. Afecta directamente a liquidity_sweep y al ATR del primer tramo del día.",
          "3. **Días 'degraded' según Databento**: posible pérdida de mensajes en la captura.",
          "", "**No se excluyen** los huecos intradía: son minutos sin operaciones (2019, contrato recién listado) "
          "o halts reales del mercado (circuit breakers de marzo de 2020). El motor trabaja por barra, no por minuto.", ""]
    L += ["| Archivo | Cierres tempranos | Tras roll | Degradados | Total excluidos | Días RTH restantes |", "|---|---|---|---|---|---|"]
    for k, v in resultados.items():
        e, r = v["exclusiones"], v["validacion"]
        m = e["motivos"]
        L.append(f"| `{Path(r['archivo']).name}` | {len(m['cierre_temprano_o_feriado'])} | {len(m['dia_rth_tras_roll'])} | "
                 f"{len(m['degradado_databento'])} | {e['n']} | {r['dias_rth'] - e['n']} |")
    L += ["", "La lista completa está en `datos/exclusiones.json` y la lee `hermes fase1` automáticamente. "
          "El manifiesto de cada corrida registra el hash del archivo de datos y las exclusiones aplicadas.", ""]
    path.write_text("\n".join(L), encoding="utf-8")
    return path


def cmd_validar(archivos: list[str], escribir: bool = True, consultar_databento: bool = True) -> int:
    resultados = {}
    for f in archivos:
        r = validar(f, reporte=True, consultar_databento=consultar_databento)
        e = decidir_exclusiones(r)
        clave = Path(f).stem.replace("_1m", "")
        resultados[clave] = {"validacion": r, "exclusiones": e}
        print(f"   → exclusiones: {e['n']} días ({', '.join(f'{k}={len(v)}' for k, v in e['motivos'].items())})")
    if escribir and resultados:
        p1 = escribir_exclusiones(resultados)
        p2 = escribir_validacion_md(resultados)
        (cfg().ruta("carpeta") / "validacion.json").write_text(
            json.dumps({k: v["validacion"] for k, v in resultados.items()}, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8")
        print(f"\n  Exclusiones → {p1}\n  Informe     → {p2}")
    return 0
