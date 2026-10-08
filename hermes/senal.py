"""
Hermes — hermes/senal.py
Emite señales operativas con entrada, stop, objetivo y tamaño, y el estado de
la puerta de Fase 1 de esa estrategia en la corrida VIGENTE.

Hermes NO ejecuta nada: la tarjeta es para Esteban. Si la celda
(contrato × clasificador × estrategia) no pasó la puerta, la señal sale
marcada NO EJECUTABLE y con tamaño 0. Sin validación archivada, igual.

Uso:
    hermes senal --contrato MES --estrategia opening_range --firma apex_50k_intraday \\
        --balance 51200 --piso 50100
    hermes senal --csv datos/mes_1m.parquet --ultimas 500 --json
    hermes senal --sintetico --ultimas 2000
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import cfg
from .core import data as D
from .core.prop_sim import PropRules, contratos_desde_config
from .core.regime import regimen_reglas
from .core.signal import EstadoCuenta, PresupuestoRiesgo, Validacion, escanear, resumen_sesion
from .core.strategies import ESTRATEGIAS, SIN_REGIMEN
from .fase1 import corrida_vigente
from .log import get

log = get("senal")


def cargar_validacion(contrato: str, clasif: str, estrategia: str, corrida: Path | None = None) -> tuple[Validacion, dict]:
    """
    Lee validaciones.json de la corrida vigente (output/vigente.json) o de la
    carpeta indicada. Si no existe, devuelve una validación vacía — que la
    tarjeta mostrará como NO VALIDADA / NO EJECUTABLE. Esa es la conducta
    correcta: sin evidencia archivada, no hay aprobación.
    """
    carpeta = Path(corrida) if corrida else corrida_vigente()
    clave = f"{contrato}_{clasif}_{estrategia}"
    if carpeta is None or not (carpeta / "validaciones.json").exists():
        log.warning("no hay corrida vigente con validaciones.json: todas las señales salen NO EJECUTABLES")
        return Validacion(setup=estrategia), {}
    d = json.loads((carpeta / "validaciones.json").read_text(encoding="utf-8"))
    ent = d.get(clave)
    if not ent:
        log.warning(f"la corrida vigente ({carpeta}) no tiene la celda {clave}")
        return Validacion(setup=estrategia), {}
    v = Validacion.desde_metricas(estrategia, {"n": ent["n"], "expectancy_R": ent["expectancy_R"] or 0.0,
                                               "p_corregido": ent["p_corregido"] if ent["p_corregido"] is not None else 1.0})
    v.veredicto = ent.get("veredicto", "NO PASA")
    v.corrida = str(carpeta)
    v.MIN_N = int(cfg().puerta["min_n_oos"])
    v.MAX_P = float(cfg().puerta["max_p"])
    return v, ent


def main_senal(a) -> int:
    c = cfg()
    specs = contratos_desde_config(c.contratos)
    if a.contrato not in specs:
        raise SystemExit(f"Contrato desconocido: {a.contrato}. Opciones: {list(specs)}")
    if a.estrategia not in ESTRATEGIAS:
        raise SystemExit(f"Estrategia desconocida: {a.estrategia}. Opciones: {list(ESTRATEGIAS)}")
    clasif = "ninguno" if a.estrategia in SIN_REGIMEN else a.clasif

    if a.sintetico:
        bars = D.sintetico(n_dias=a.dias, seed=7)
        bars = D.añadir_indicadores(D.filtrar_rth(bars))
    else:
        path = Path(a.csv) if a.csv else c.ruta("carpeta") / f"{a.contrato.lower()}_1m.parquet"
        if not path.exists() and path.suffix == ".parquet":
            path = path.with_suffix(".csv")
        exclus = D.leer_exclusiones(c.ruta("exclusiones"), path)
        bars = D.preparar(path, exclus, c.ruta("cache"), rth=(c.hermes["rth_inicio"], c.hermes["rth_fin"]))
    reg = regimen_reglas(bars)

    reglas = PropRules.from_config(a.firma)
    cuenta = EstadoCuenta(reglas=reglas, balance=a.balance, piso=a.piso,
                          pnl_dia=a.pnl_dia, operaciones_dia=a.ops_dia)
    pres = PresupuestoRiesgo(max_usd=a.riesgo_max)

    val, ent = cargar_validacion(a.contrato, clasif, a.estrategia, Path(a.corrida) if a.corrida else None)
    params = ent.get("params") or {k: v[0] for k, v in c.grilla(a.estrategia).items()}
    params = {k: v for k, v in params.items() if k != "dummy"}
    senales = escanear(bars, reg, ESTRATEGIAS[a.estrategia], params, cuenta, val,
                       specs[a.contrato], pres, ultimas_n=a.ultimas)

    if a.json:
        print(json.dumps([s.__dict__ for s in senales], ensure_ascii=False, indent=2, default=str))
        return 0

    print(f"\n  Firma: {reglas.nombre}" + ("" if reglas.verificada else "   (reglas NO verificadas contra help center)"))
    print(f"  Estrategia: {a.estrategia}  ·  clasificador {clasif}  ·  params {params}")
    print(f"  Puerta Fase 1: {val.veredicto}  ·  corrida {val.corrida or 'ninguna'}")
    print(f"  {resumen_sesion(senales)}\n")
    for s in senales[-10:]:
        print(s.tarjeta())
        print()
    return 0
