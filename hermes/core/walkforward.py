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

v1.3 (rendimiento, sin cambiar la hipótesis ni la puerta):
  - El recorrido de precios de cada combinación se simula UNA vez en puntos y
    los costos se aplican después: base y estrés comparten el recorrido.
  - Con el clasificador por reglas (o sin régimen) las señales se calculan una
    vez sobre la serie completa y se recortan por fecha en cada pliegue.
  - El GMM se ajusta una vez por pliegue y se comparte entre estrategias y
    escenarios (RegimenPorPliegue), con caché opcional en Parquet.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .engine import CostModel, aplicar_costos, metricas, simular_salidas, test_permutacion
from .regime import RegimeGMM, regimen_reglas
from .strategies import ESTRATEGIAS, GRILLAS, MAX_BARS, SIN_REGIMEN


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


def fechas_pliegues(bars: pd.DataFrame, dias_is: int, dias_oos: int) -> list[tuple]:
    """Límites (is0, is1, oos0, oos1) de cada pliegue, en días de sesión."""
    fechas = pd.Series(pd.DatetimeIndex(bars.index).normalize().unique()).sort_values().reset_index(drop=True)
    out = []
    inicio = 0
    while inicio + dias_is + dias_oos <= len(fechas):
        out.append((fechas.iloc[inicio], fechas.iloc[inicio + dias_is - 1],
                    fechas.iloc[inicio + dias_is], fechas.iloc[inicio + dias_is + dias_oos - 1]))
        inicio += dias_oos
    return out


def _rebanada(bars: pd.DataFrame, f0, f1) -> pd.DataFrame:
    return bars.loc[f0:f1 + pd.Timedelta(days=1)]


# ------------------------------------------------------- régimen por pliegue --
class RegimenPorPliegue:
    """
    Régimen para cada pliegue, calculado una vez y compartido.

    reglas: serie causal completa (misma para todos los pliegues).
    gmm:    ajustado en el IS de cada pliegue y aplicado congelado a su OOS.
            Caché en memoria y, si se da `cache_path`, en Parquet.
    """

    def __init__(self, bars: pd.DataFrame, usar_gmm: bool, dias_is: int, dias_oos: int,
                 seed: int = 0, cache_path: Path | None = None, verbose: bool = False):
        self.bars = bars
        self.usar_gmm = usar_gmm
        self.seed = seed
        self.pliegues = fechas_pliegues(bars, dias_is, dias_oos)
        self._mem: dict[int, tuple[pd.Series, pd.Series]] = {}
        self._reg_full = None if usar_gmm else regimen_reglas(bars)
        self.cache_path = Path(cache_path) if cache_path else None
        self.verbose = verbose
        if self.cache_path and self.cache_path.exists():
            self._cargar_cache()

    def _cargar_cache(self) -> None:
        df = pd.read_parquet(self.cache_path)
        for k, g in df.groupby("pliegue"):
            is_ = g[g.parte == "is"].set_index("ts")["regimen"]
            oo = g[g.parte == "oos"].set_index("ts")["regimen"]
            is_.index = pd.DatetimeIndex(is_.index).tz_convert(self.bars.index.tz)
            oo.index = pd.DatetimeIndex(oo.index).tz_convert(self.bars.index.tz)
            self._mem[int(k)] = (is_.astype(object), oo.astype(object))

    def guardar_cache(self) -> None:
        if not self.cache_path or not self.usar_gmm or not self._mem:
            return
        partes = []
        for k, (is_, oo) in self._mem.items():
            partes.append(pd.DataFrame({"pliegue": k, "parte": "is", "ts": is_.index, "regimen": is_.to_numpy()}))
            partes.append(pd.DataFrame({"pliegue": k, "parte": "oos", "ts": oo.index, "regimen": oo.to_numpy()}))
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        df = pd.concat(partes, ignore_index=True)
        df["regimen"] = df["regimen"].astype("category")
        from .data import escribir_parquet_atomico
        escribir_parquet_atomico(df, self.cache_path)

    def regimen(self, k: int, b_is: pd.DataFrame, b_oo: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
        if not self.usar_gmm:
            return self._reg_full.loc[b_is.index], self._reg_full.loc[b_oo.index]
        if k in self._mem and not (self._mem[k][0].index.equals(b_is.index) and self._mem[k][1].index.equals(b_oo.index)):
            del self._mem[k]          # caché de otra partición de datos: reajustar
        if k not in self._mem:
            modelo = RegimeGMM(seed=self.seed).fit(b_is)
            self._mem[k] = (modelo.predict(b_is), modelo.predict(b_oo))
            if self.verbose:
                print(f"    gmm pliegue {k}: ajustado", flush=True)
        return self._mem[k]

    def completo(self) -> pd.Series | None:
        """Serie completa de régimen (solo reglas)."""
        return self._reg_full


# --------------------------------------------------------------- walk-forward --
def walk_forward_escenarios(
    bars: pd.DataFrame,
    estrategia: str,
    escenarios: dict[str, CostModel],
    contratos: int = 1,
    dias_is: int = 120,
    dias_oos: int = 30,
    min_trades_is: int = 30,
    usar_gmm: bool = False,
    grilla: dict | None = None,
    verbose: bool = False,
    regimen_cache: RegimenPorPliegue | None = None,
    max_bars: int | None = None,
    ejecucion: dict | None = None,
) -> dict[str, dict]:
    """
    Walk-forward de una estrategia bajo varios escenarios de costo a la vez.
    Devuelve {nombre_escenario: resultado} con el mismo formato de walk_forward().
    """
    fn = ESTRATEGIAS[estrategia]
    grilla = grilla or GRILLAS[estrategia]
    combos = _combinaciones(grilla)
    max_bars = max_bars or MAX_BARS.get(estrategia, 60)
    usa_regimen = estrategia not in SIN_REGIMEN
    modo_global = (not usar_gmm) or (not usa_regimen)

    rc = regimen_cache or RegimenPorPliegue(bars, usar_gmm and usa_regimen, dias_is, dias_oos)
    reg_full = rc.completo() if modo_global else None
    if modo_global and reg_full is None and usa_regimen:
        reg_full = regimen_reglas(bars)
    # reglas de ejecución v1.4: redondeo al tick del contrato y trade-through en objetivos
    tick = next(iter(escenarios.values())).contract.tick_size if (ejecucion is None or ejecucion.get("redondeo_tick", True)) else None
    tt = True if ejecucion is None else bool(ejecucion.get("trade_through", True))

    def _sim(b, sigs):
        return simular_salidas(b, sigs, max_bars, tick=tick, trade_through=tt)

    # señales + recorrido en puntos sobre la serie completa (modo global)
    bruto_global: dict[int, pd.DataFrame] = {}
    if modo_global:
        for ci, p in enumerate(combos):
            bruto_global[ci] = _sim(bars, fn(bars, reg_full, **p))
    # ronda 3: el índice vacío lleva la tz de las barras (sin ella, una estrategia sin
    # señales en toda la serie rompía la comparación con los límites del pliegue)
    dia_entrada = {ci: pd.DatetimeIndex(bars.index[b["i"].to_numpy(int)]).normalize()
                   if len(b) else pd.DatetimeIndex([], tz=bars.index.tz) for ci, b in bruto_global.items()}

    nombres = list(escenarios)
    pliegues: dict[str, list[Pliegue]] = {e: [] for e in nombres}
    trades_oos: dict[str, list[pd.DataFrame]] = {e: [] for e in nombres}
    n_pruebas = 0
    calendario: dict[str, set] = {e: set() for e in nombres}

    for k, (f_is0, f_is1, f_oo0, f_oo1) in enumerate(rc.pliegues):
        b_is, b_oo = _rebanada(bars, f_is0, f_is1), _rebanada(bars, f_oo0, f_oo1)
        if len(b_is) < 500 or len(b_oo) < 100:
            continue
        dias_oo = set(pd.DatetimeIndex(b_oo.index).date)

        # recorrido en puntos de cada combinación, IS y OOS
        if modo_global:
            def _sel(ci, f0, f1):
                d = dia_entrada[ci]
                m = (d >= f0) & (d <= f1)
                return bruto_global[ci][np.asarray(m)]
            bruto_is = {ci: _sel(ci, f_is0, f_is1) for ci in range(len(combos))}
            bruto_oo = {ci: _sel(ci, f_oo0, f_oo1) for ci in range(len(combos))}
            base_is = base_oo = bars
        else:
            reg_is, reg_oo = rc.regimen(k, b_is, b_oo)
            bruto_is = {ci: _sim(b_is, fn(b_is, reg_is, **p)) for ci, p in enumerate(combos)}
            bruto_oo = {}
            base_is, base_oo = b_is, b_oo
        n_pruebas += len(combos)

        for e in nombres:
            costs = escenarios[e]
            # los días OOS cuentan en el calendario aunque el pliegue no opere
            # (sin esto el bootstrap prop muestrea solo días "activos")
            calendario[e].update(dias_oo)
            mejor, mejor_exp, mejor_n = None, -np.inf, 0
            for ci, p in enumerate(combos):
                tr = aplicar_costos(bruto_is[ci], base_is, costs, contratos)
                if len(tr) < min_trades_is:
                    continue
                ex = float(tr["r_multiplo"].mean())
                if ex > mejor_exp:
                    mejor, mejor_exp, mejor_n = ci, ex, len(tr)
            if mejor is None:
                continue
            if mejor not in bruto_oo:
                bruto_oo[mejor] = _sim(b_oo, fn(b_oo, reg_oo, **combos[mejor]))
            tr_oo = aplicar_costos(bruto_oo[mejor], base_oo, costs, contratos)
            if len(tr_oo):
                tr_oo = tr_oo.copy()
                tr_oo["pliegue"] = len(pliegues[e]) + 1
                trades_oos[e].append(tr_oo)
            pliegues[e].append(Pliegue(
                n=len(pliegues[e]) + 1, is_inicio=f_is0, is_fin=f_is1,
                oos_inicio=f_oo0, oos_fin=f_oo1, params=combos[mejor],
                n_is=mejor_n, n_oos=len(tr_oo), exp_is=mejor_exp,
                exp_oos=float(tr_oo["r_multiplo"].mean()) if len(tr_oo) else np.nan))
            if verbose:
                pl = pliegues[e][-1]
                print(f"    [{e}] pliegue {pl.n}: IS {pl.n_is:4d} exp {pl.exp_is:+.3f}R | "
                      f"OOS {pl.n_oos:4d} exp {pl.exp_oos:+.3f}R | {combos[mejor]}")

    out = {}
    for e in nombres:
        todos = pd.concat(trades_oos[e], ignore_index=True) if trades_oos[e] else pd.DataFrame()
        m = metricas(todos, n_variantes=max(1, n_pruebas))
        if len(todos) >= 10:
            m["p_permutacion"] = test_permutacion(todos)
        pl = pliegues[e]
        out[e] = {
            "estrategia": estrategia,
            "trades_oos": todos,
            "pliegues": pl,
            "n_pruebas": n_pruebas,
            "n_combos": len(combos),
            "metricas": m,
            "degradacion": _degradacion(pl),
            "exp_is_medio": float(np.nanmean([p.exp_is for p in pl])) if pl else float("nan"),
            "exp_oos_medio": float(np.nanmean([p.exp_oos for p in pl])) if pl else float("nan"),
            "calendario_oos": sorted(calendario[e]),
        }
    return out


def walk_forward(
    bars: pd.DataFrame,
    estrategia: str,
    costs: CostModel,
    contratos: int = 1,
    dias_is: int = 120,
    dias_oos: int = 30,
    min_trades_is: int = 30,
    usar_gmm: bool = False,
    grilla: dict | None = None,
    verbose: bool = True,
    regimen_cache: RegimenPorPliegue | None = None,
    max_bars: int | None = None,
    ejecucion: dict | None = None,
) -> dict:
    """Walk-forward con un solo escenario de costos. Devuelve trades OOS, pliegues y conteo."""
    return walk_forward_escenarios(bars, estrategia, {"unico": costs}, contratos, dias_is, dias_oos,
                                   min_trades_is, usar_gmm, grilla, verbose, regimen_cache, max_bars, ejecucion)["unico"]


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
