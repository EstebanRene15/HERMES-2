"""
Hermes — core/walkforward.py
Análisis walk-forward.

El único resultado que cuenta es el out-of-sample concatenado. El in-sample
sirve exclusivamente para elegir parámetros; su expectancy no se reporta como
resultado porque está contaminada por la selección.

Estructura: ventana rodante. Para cada pliegue,
  1. ajustar el clasificador de régimen SOLO con datos in-sample
  2. hacer grid search en in-sample, elegir por expectancy con mínimo de n
  3. aplicar los parámetros congelados al out-of-sample
  4. concatenar los trades OOS de todos los pliegues

El conteo de variantes probadas se propaga hasta la corrección del p-valor. Si
se prueban 12 combinaciones × 5 pliegues, eso es información que debe llegar a
la decisión final, no perderse en el camino.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
import pandas as pd

from .engine import CostModel, backtest, metricas, test_permutacion
from .regime import RegimeGMM, regimen_reglas
from .strategies import ESTRATEGIAS, GRILLAS


@dataclass
class Pliegue:
    n: int
    is_inicio: pd.Timestamp
    is_fin: pd.Timestamp
    oos_inicio: pd.Timestamp
    oos_fin: pd.Timestamp
    params: dict
    n_is: int
    n_oos: int
    exp_is: float
    exp_oos: float


def _combinaciones(grilla: dict) -> list[dict]:
    claves = list(grilla)
    return [dict(zip(claves, v)) for v in itertools.product(*(grilla[k] for k in claves))]


def walk_forward(
    bars: pd.DataFrame,
    estrategia: str,
    costs: CostModel,
    contratos: int = 1,
    dias_is: int = 120,
    dias_oos: int = 30,
    min_trades_is: int = 30,
    usar_gmm: bool = False,
    grilla: Optional[dict] = None,
    verbose: bool = True,
) -> dict:
    """Devuelve trades OOS concatenados, pliegues y conteo de variantes."""
    fn = ESTRATEGIAS[estrategia]
    grilla = grilla or GRILLAS[estrategia]
    combos = _combinaciones(grilla)

    fechas = pd.Series(pd.DatetimeIndex(bars.index).normalize().unique()).sort_values()
    pliegues: list[Pliegue] = []
    trades_oos = []
    n_pruebas = 0

    # v1.1: el régimen por reglas es causal; se calcula una vez sobre toda la
    # serie para que cada ventana OOS no arranque con 200 barras sin percentil
    reg_full = None if usar_gmm else regimen_reglas(bars)

    inicio = 0
    while inicio + dias_is + dias_oos <= len(fechas):
        f_is0, f_is1 = fechas.iloc[inicio], fechas.iloc[inicio + dias_is - 1]
        f_oo0, f_oo1 = fechas.iloc[inicio + dias_is], fechas.iloc[inicio + dias_is + dias_oos - 1]

        b_is = bars.loc[f_is0:f_is1 + pd.Timedelta(days=1)]
        b_oo = bars.loc[f_oo0:f_oo1 + pd.Timedelta(days=1)]
        if len(b_is) < 500 or len(b_oo) < 100:
            inicio += dias_oos
            continue

        # régimen: ajustado solo con in-sample, aplicado congelado a OOS
        if usar_gmm:
            modelo = RegimeGMM().fit(b_is)
            reg_is, reg_oo = modelo.predict(b_is), modelo.predict(b_oo)
        else:
            reg_is, reg_oo = reg_full.loc[b_is.index], reg_full.loc[b_oo.index]

        mejor, mejor_exp, mejor_n = None, -np.inf, 0
        for p in combos:
            n_pruebas += 1
            tr = backtest(b_is, fn(b_is, reg_is, **p), costs, contratos)
            if len(tr) < min_trades_is:
                continue
            e = float(tr["r_multiplo"].mean())
            if e > mejor_exp:
                mejor, mejor_exp, mejor_n = p, e, len(tr)

        if mejor is None:
            inicio += dias_oos
            continue

        tr_oo = backtest(b_oo, fn(b_oo, reg_oo, **mejor), costs, contratos)
        if len(tr_oo):
            tr_oo = tr_oo.copy()
            tr_oo["pliegue"] = len(pliegues) + 1
            trades_oos.append(tr_oo)

        pliegues.append(Pliegue(
            n=len(pliegues) + 1, is_inicio=f_is0, is_fin=f_is1,
            oos_inicio=f_oo0, oos_fin=f_oo1, params=mejor,
            n_is=mejor_n, n_oos=len(tr_oo),
            exp_is=mejor_exp,
            exp_oos=float(tr_oo["r_multiplo"].mean()) if len(tr_oo) else np.nan,
        ))
        if verbose:
            p = pliegues[-1]
            print(f"    pliegue {p.n}: IS {p.n_is:4d} trades exp {p.exp_is:+.3f}R  |  "
                  f"OOS {p.n_oos:4d} trades exp {p.exp_oos:+.3f}R  |  {mejor}")

        inicio += dias_oos

    todos = pd.concat(trades_oos, ignore_index=True) if trades_oos else pd.DataFrame()
    m = metricas(todos, n_variantes=max(1, n_pruebas))
    if len(todos) >= 10:
        m["p_permutacion"] = test_permutacion(todos)

    return {
        "estrategia": estrategia,
        "trades_oos": todos,
        "pliegues": pliegues,
        "n_pruebas": n_pruebas,
        "metricas": m,
        "degradacion": _degradacion(pliegues),
        "exp_is_medio": float(np.nanmean([p.exp_is for p in pliegues])) if pliegues else float("nan"),
        "exp_oos_medio": float(np.nanmean([p.exp_oos for p in pliegues])) if pliegues else float("nan"),
        "calendario_oos": sorted({d for p in pliegues for d in
                                  pd.DatetimeIndex(bars.loc[p.oos_inicio:p.oos_fin + pd.Timedelta(days=1)].index).date}),
    }


def _degradacion(pliegues: list[Pliegue]) -> float:
    """
    Cuánto se pierde del in-sample al out-of-sample, en promedio.

    Alguna degradación siempre existe y es sana. Degradación total (OOS <= 0
    con IS claramente positivo) significa que el grid search estuvo ajustando
    ruido, no midiendo un edge.
    """
    v = [(p.exp_is, p.exp_oos) for p in pliegues if not np.isnan(p.exp_oos)]
    if not v:
        return float("nan")
    is_, oo = np.array([a for a, _ in v]), np.array([b for _, b in v])
    return float(1 - oo.mean() / is_.mean()) if is_.mean() != 0 else float("nan")


def tabla_pliegues(pliegues: list[Pliegue]) -> pd.DataFrame:
    return pd.DataFrame([{
        "pliegue": p.n,
        "oos_desde": p.oos_inicio.date(), "oos_hasta": p.oos_fin.date(),
        "n_is": p.n_is, "exp_is": round(p.exp_is, 4),
        "n_oos": p.n_oos, "exp_oos": round(p.exp_oos, 4) if not np.isnan(p.exp_oos) else None,
        "params": str(p.params),
    } for p in pliegues])
