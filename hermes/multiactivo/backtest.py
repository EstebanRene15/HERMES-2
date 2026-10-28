"""
Hermes — multiactivo/backtest.py
Simulación de las 31 variantes pre-registradas (H16–H20) con el spread real por hora, piloto en el tramo de
exploración y confirmación en el holdout solo para las candidatas (state/edge-log.md, 2026-10-27).

Reglas de simulación:
  - entrada a la apertura de la barra siguiente a la señal; el riesgo se mide desde ese precio.
  - stop y objetivo dentro de la barra: si ambos caben, cuenta el stop (conservador).
  - salida por tiempo al cierre de la barra que empieza a la hora fijada (o la última anterior disponible).
  - una posición a la vez por variante.
  - costo por operación: base 1,2 × spread de la barra de entrada; estrés 2,0 × spread.
  - R = (pnl en puntos − costo) / riesgo inicial en puntos.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from ..config import RAIZ
from ..log import get
from . import datos as MD
from .estrategias import Entrada, senales, variantes

log = get("multiactivo.backtest")

COSTO_BASE = 1.2
COSTO_ESTRES = 2.0
PILOTO = {"n_min": 100, "p_max": 0.05}
PUERTA = {"n_min": 200, "p_max": 0.05}


@dataclass
class Operacion:
    entrada_t: str
    salida_t: str
    direccion: int
    entrada: float
    salida: float
    stop: float
    objetivo: float | None
    riesgo_pts: float
    pnl_pts: float
    spread: float
    motivo: str
    r_base: float
    r_estres: float


def simular(df: pd.DataFrame, entradas: list[Entrada]) -> list[Operacion]:
    op_, hi, lo, cl, sp = (df[c].to_numpy() for c in ("open", "high", "low", "close", "spread"))
    idx = df.index
    n = len(df)
    ops: list[Operacion] = []
    libre_desde = -1
    for e in sorted(entradas, key=lambda x: x.i):
        j0 = e.i + 1
        if j0 >= n or j0 <= libre_desde:
            continue
        precio = op_[j0]
        d = e.direccion
        riesgo = (precio - e.stop) * d
        if not (riesgo > 0) or math.isnan(riesgo):
            continue
        objetivo = precio + d * e.rr * riesgo if e.rr else e.objetivo
        fin = int(idx.searchsorted(e.salida, side="right")) - 1          # última barra que empieza ≤ salida
        if fin < j0:
            continue
        salida, motivo, j_fin = cl[fin], "tiempo", fin
        for j in range(j0, fin + 1):
            toca_stop = lo[j] <= e.stop if d > 0 else hi[j] >= e.stop
            toca_obj = objetivo is not None and (hi[j] >= objetivo if d > 0 else lo[j] <= objetivo)
            if toca_stop:
                salida = e.stop if (op_[j] - e.stop) * d > 0 else op_[j]       # gap a través del stop: precio de apertura
                motivo, j_fin = "stop", j
                break
            if toca_obj:
                salida = objetivo if (objetivo - op_[j]) * d > 0 else op_[j]
                motivo, j_fin = "objetivo", j
                break
        pnl = (salida - precio) * d
        s = float(sp[j0]) if not math.isnan(sp[j0]) else 0.0
        ops.append(Operacion(str(idx[j0]), str(idx[j_fin]), d, float(precio), float(salida), float(e.stop),
                             None if objetivo is None else float(objetivo), float(riesgo), float(pnl), s, motivo,
                             float((pnl - COSTO_BASE * s) / riesgo), float((pnl - COSTO_ESTRES * s) / riesgo)))
        libre_desde = j_fin
    return ops


def metricas(ops: list[Operacion], v_total: int = 1) -> dict:
    if not ops:
        return {"n": 0, "exp_base": None, "exp_estres": None, "p": None, "p_sidak": None}
    rb = np.array([o.r_base for o in ops])
    re = np.array([o.r_estres for o in ops])
    n = len(rb)
    p = float(stats.ttest_1samp(rb, 0.0, alternative="greater").pvalue) if n > 2 and rb.std() > 0 else 1.0
    curva = np.cumsum(rb)
    dd = float((np.maximum.accumulate(curva) - curva).max()) if n else 0.0
    gan, per = rb[rb > 0].sum(), -rb[rb < 0].sum()
    anios = pd.Series(rb, index=pd.to_datetime([o.entrada_t for o in ops], utc=True)).groupby(lambda t: t.year).agg(["count", "mean"])
    return {"n": n, "exp_base": float(rb.mean()), "exp_estres": float(re.mean()), "p": p,
            "p_sidak": float(1 - (1 - p) ** v_total), "acierto": float((rb > 0).mean()),
            "profit_factor": float(gan / per) if per > 0 else None, "max_dd_R": dd,
            "spread_medio_R": float(np.mean([o.spread / o.riesgo_pts for o in ops])),
            "por_anio": {int(a): {"n": int(r["count"]), "exp": round(float(r["mean"]), 4)} for a, r in anios.iterrows()}}


def piloto_pasa(m: dict) -> bool:
    return bool(m["n"] >= PILOTO["n_min"] and m["exp_base"] > 0 and m["exp_estres"] > 0 and m["p"] < PILOTO["p_max"])


def correr(carpeta: Path | None = None, abrir_holdout: bool = True) -> dict:
    carpeta = Path(carpeta) if carpeta else RAIZ / "output" / "multiactivo" / "fase2"
    carpeta.mkdir(parents=True, exist_ok=True)
    vs = variantes()
    V = len(vs)
    cache_exp: dict[str, pd.DataFrame] = {}
    filas, candidatas = [], []
    for h, ins, params in vs:
        if ins not in cache_exp:
            cache_exp[ins] = MD.exploracion(ins)
        df = cache_exp[ins]
        ops = simular(df, senales(h, df, params))
        m = metricas(ops, V)
        fila = {"hipotesis": h, "instrumento": ins, "params": params, "tramo": "exploracion",
                "desde": str(df.index[0])[:10], "hasta": str(df.index[-1])[:10], **m, "piloto": piloto_pasa(m) if m["n"] else False}
        filas.append(fila)
        if fila["piloto"]:
            candidatas.append((h, ins, params))
        log.info(f"{h} {ins} {params}: n={m['n']} exp={m['exp_base']} estrés={m['exp_estres']} p={m['p']}")
        pd.DataFrame([asdict(o) for o in ops]).to_csv(carpeta / f"ops_exploracion_{h}_{ins}_{_tag(params)}.csv", index=False)

    confirmacion = []
    if abrir_holdout and candidatas:
        k = len(candidatas)
        cache_h: dict[str, pd.DataFrame] = {}
        for h, ins, params in candidatas:
            if ins not in cache_h:
                cache_h[ins] = MD.holdout(ins)
            df = cache_h[ins]
            ops = simular(df, senales(h, df, params))
            m = metricas(ops, k)
            pasa = bool(m["n"] >= PUERTA["n_min"] and (m["exp_base"] or 0) > 0 and (m["exp_estres"] or 0) > 0
                        and m["p_sidak"] is not None and m["p_sidak"] < PUERTA["p_max"])
            confirmacion.append({"hipotesis": h, "instrumento": ins, "params": params, "tramo": "holdout",
                                 "desde": str(df.index[0])[:10], "hasta": str(df.index[-1])[:10], **m,
                                 "candidatas_k": k, "veredicto": "PASA" if pasa else "NO PASA"})
            pd.DataFrame([asdict(o) for o in ops]).to_csv(carpeta / f"ops_holdout_{h}_{ins}_{_tag(params)}.csv", index=False)
    res = {"variantes": V, "exploracion": filas, "candidatas": [list(c) for c in candidatas], "holdout": confirmacion,
           "costos": {"base_x_spread": COSTO_BASE, "estres_x_spread": COSTO_ESTRES}, "piloto": PILOTO, "puerta": PUERTA}
    (carpeta / "resultados.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    pd.DataFrame(filas).drop(columns=["por_anio"]).to_csv(carpeta / "exploracion.csv", index=False)
    if confirmacion:
        pd.DataFrame(confirmacion).drop(columns=["por_anio"]).to_csv(carpeta / "holdout.csv", index=False)
    return res


def _tag(params: dict) -> str:
    return "_".join(f"{k}{str(v).replace(':', '').replace('.', 'p')}" for k, v in params.items()) or "base"
