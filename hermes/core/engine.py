"""
Hermes — core/engine.py
Motor de backtesting intradía, modelo de costos y métricas.

Decisiones de diseño, y el porqué de cada una:

1. La señal se decide con el CIERRE de la barra i y se entra en la APERTURA de
   la barra i+1. Sin esto hay lookahead y todo backtest se ve genial.

2. Si una barra toca stop y objetivo, se asume STOP. Es el supuesto conservador
   y sin datos de tick no hay forma de saber el orden real.

3. Los costos se modelan siempre: comisión round-turn más slippage en ticks a la
   entrada y a la salida. En scalping el costo suele ser la mitad del resultado
   bruto — un backtest sin costos no es optimista, es inservible.

4. Una posición a la vez. Cierre forzado al final del día (nunca overnight).

v1.3: el motor se divide en dos pasos para poder reutilizar el recorrido de
precios entre escenarios de costo:
   simular_salidas()  recorre las barras y resuelve entrada/salida en PUNTOS
   aplicar_costos()   convierte a USD y R-múltiplos con un CostModel
backtest() = aplicar_costos(simular_salidas(...)). Los resultados son
idénticos a v1.2 (tests/test_regresion_v12.py lo verifica).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats as sps

from .prop_sim import MES, Contract

COLUMNAS_TRADES = ["entry_time", "exit_time", "direccion", "entrada", "salida", "stop",
                   "target", "motivo", "pnl", "r_multiplo", "setup", "regimen", "bars_held",
                   "mfe_usd", "mae_usd"]
COLUMNAS_BRUTO = ["i", "j", "direccion", "entrada", "salida", "stop", "target", "motivo",
                  "fav", "adv", "setup", "regimen"]


# --------------------------------------------------------------- costos --
@dataclass(frozen=True)
class CostModel:
    contract: Contract
    slippage_ticks_entrada: float = 0.5
    slippage_ticks_salida: float = 0.5

    def costo_total(self, contratos: int) -> float:
        slip = (self.slippage_ticks_entrada + self.slippage_ticks_salida)
        return contratos * (self.contract.round_turn_cost
                            + slip * self.contract.tick_value)

    def pnl(self, entrada: float, salida: float, direccion: int, contratos: int) -> float:
        bruto = (salida - entrada) * direccion * self.contract.point_value * contratos
        return bruto - self.costo_total(contratos)


# ---------------------------------------------------------------- señales --
@dataclass
class Signal:
    """Decidida al cierre de la barra `idx`; se ejecuta en la apertura de idx+1."""
    idx: int
    direccion: int          # +1 long, -1 short
    stop: float
    target: float
    setup: str
    regimen: str = ""


def _arrays_de_senales(signals) -> dict[str, np.ndarray]:
    """Lista de Signal (o DataFrame/dict de arrays) → dict de arrays ordenados por idx."""
    if isinstance(signals, dict):
        d = {k: np.asarray(v) for k, v in signals.items()}
    elif isinstance(signals, pd.DataFrame):
        d = {k: signals[k].to_numpy() for k in signals.columns}
    else:
        d = {"idx": np.array([s.idx for s in signals], dtype=int),
             "direccion": np.array([s.direccion for s in signals], dtype=int),
             "stop": np.array([s.stop for s in signals], dtype=float),
             "target": np.array([s.target for s in signals], dtype=float),
             "setup": np.array([s.setup for s in signals], dtype=object),
             "regimen": np.array([s.regimen for s in signals], dtype=object)}
    if len(d["idx"]) == 0:
        return d
    orden = np.argsort(d["idx"], kind="stable")
    return {k: v[orden] for k, v in d.items()}


# ------------------------------------------------------------- backtester --
def simular_salidas(bars: pd.DataFrame, signals, max_bars: int = 60,
                    session_end: str | None = None) -> pd.DataFrame:
    """
    Recorre las barras y resuelve cada señal en PUNTOS (sin costos).
    Devuelve columnas COLUMNAS_BRUTO; `fav`/`adv` son la excursión favorable y
    adversa en puntos (aproximación OHLC conservadora).
    """
    s = _arrays_de_senales(signals)
    if len(s.get("idx", ())) == 0:
        return pd.DataFrame(columns=COLUMNAS_BRUTO)

    o = bars["open"].to_numpy(float)
    h = bars["high"].to_numpy(float)
    lo = bars["low"].to_numpy(float)
    c = bars["close"].to_numpy(float)
    idx = pd.DatetimeIndex(bars.index)
    n = len(bars)
    dia = pd.factorize(idx.normalize())[0]
    minutos = (idx.hour * 60 + idx.minute).to_numpy()
    fin_min = None
    if session_end:
        t = pd.to_datetime(session_end).time()
        fin_min = t.hour * 60 + t.minute

    filas = []
    ocupado_hasta = -1
    for k in range(len(s["idx"])):
        si = int(s["idx"][k])
        i = si + 1
        if i >= n or si <= ocupado_hasta:
            continue
        d = int(s["direccion"][k])
        stop, target = float(s["stop"][k]), float(s["target"][k])
        entrada = o[i]
        if abs(entrada - stop) <= 0:
            continue

        salida = motivo = None
        j = i
        limite = min(n - 1, i + max_bars)
        d_i = dia[i]
        while j <= limite:
            if dia[j] != d_i:
                # cerrar al cierre de la última barra del día de entrada (nunca overnight)
                j -= 1
                salida, motivo = c[j], "fin_dia"
                break
            if d > 0:
                golpe_stop, golpe_tgt = lo[j] <= stop, h[j] >= target
            else:
                golpe_stop, golpe_tgt = h[j] >= stop, lo[j] <= target
            if golpe_stop:                    # conservador: stop primero
                # si la barra abre más allá del stop (gap), se llena a la apertura
                if j > i and ((d > 0 and o[j] < stop) or (d < 0 and o[j] > stop)):
                    salida = o[j]
                else:
                    salida = stop
                motivo = "stop"
                break
            if golpe_tgt:
                salida, motivo = target, "target"
                break
            if fin_min is not None and minutos[j] >= fin_min:
                salida, motivo = c[j], "cierre_sesion"
                break
            j += 1
        if salida is None:
            j = min(limite, n - 1)
            salida, motivo = c[j], "max_bars"

        hh, ll = float(h[i:j + 1].max()), float(lo[i:j + 1].min())
        if d > 0:
            fav, adv = hh - entrada, ll - entrada
            if motivo == "target":
                fav = min(fav, target - entrada)
        else:
            fav, adv = entrada - ll, entrada - hh
            if motivo == "target":
                fav = min(fav, entrada - target)
        filas.append((i, j, d, float(entrada), float(salida), stop, target, motivo,
                      fav, adv, s["setup"][k], s["regimen"][k]))
        ocupado_hasta = j

    return pd.DataFrame(filas, columns=COLUMNAS_BRUTO)


def aplicar_costos(bruto: pd.DataFrame, bars: pd.DataFrame, costs: CostModel,
                   contratos: int = 1) -> pd.DataFrame:
    """Convierte el recorrido en puntos a USD, R-múltiplos y excursiones en USD."""
    if bruto is None or len(bruto) == 0:
        return pd.DataFrame(columns=COLUMNAS_TRADES)
    pv_c = costs.contract.point_value * contratos
    costo = costs.costo_total(contratos)
    d = bruto["direccion"].to_numpy(float)
    entrada, salida = bruto["entrada"].to_numpy(float), bruto["salida"].to_numpy(float)
    riesgo_usd = np.abs(entrada - bruto["stop"].to_numpy(float)) * pv_c
    pnl = (salida - entrada) * d * pv_c - costo
    mfe = np.maximum(0.0, bruto["fav"].to_numpy(float)) * pv_c - costo
    mae = np.minimum(0.0, bruto["adv"].to_numpy(float)) * pv_c - costo
    idx = bars.index
    i, j = bruto["i"].to_numpy(int), bruto["j"].to_numpy(int)
    return pd.DataFrame({
        "entry_time": idx[i], "exit_time": idx[j], "direccion": bruto["direccion"].to_numpy(int),
        "entrada": entrada, "salida": salida, "stop": bruto["stop"].to_numpy(float),
        "target": bruto["target"].to_numpy(float), "motivo": bruto["motivo"].to_numpy(),
        "pnl": pnl, "r_multiplo": np.where(riesgo_usd > 0, pnl / np.where(riesgo_usd > 0, riesgo_usd, 1), 0.0),
        "setup": bruto["setup"].to_numpy(), "regimen": bruto["regimen"].to_numpy(),
        "bars_held": j - i, "mfe_usd": mfe, "mae_usd": np.minimum(mae, pnl),
    })


def backtest(
    bars: pd.DataFrame,
    signals,
    costs: CostModel,
    contratos: int = 1,
    max_bars: int = 60,
    session_end: str | None = None,
) -> pd.DataFrame:
    """
    bars: DatetimeIndex tz-aware, columnas open/high/low/close.
    signals: lista de Signal (o arrays). Devuelve DataFrame de operaciones.
    """
    return aplicar_costos(simular_salidas(bars, signals, max_bars, session_end), bars, costs, contratos)


# --------------------------------------------------------------- métricas --
def metricas(trades: pd.DataFrame, n_variantes: int = 1) -> dict:
    """
    Métricas de desempeño con evaluación de significancia.

    `n_variantes` es el número de configuraciones probadas para llegar acá.
    Se usa para corregir el p-valor por búsqueda múltiple (Šidák). Reportarlo
    honestamente es la diferencia entre investigación y autoengaño: con 50
    variantes probadas, un p=0.03 sin corregir no significa nada.
    """
    if trades is None or len(trades) == 0:
        return {"n": 0, "nota": "sin operaciones"}

    r = trades["r_multiplo"].to_numpy(float)
    pnl = trades["pnl"].to_numpy(float)
    gan, per = r[r > 0], r[r <= 0]

    eq = np.cumsum(pnl)
    dd = eq - np.maximum.accumulate(eq)

    t_stat, p_raw = (sps.ttest_1samp(r, 0.0) if len(r) > 1 else (np.nan, np.nan))
    # H1 es expectancy > 0. Con media negativa el p de una cola es 1 - p_2colas/2
    if np.isnan(p_raw):
        p_1cola = p_raw
    else:
        p_1cola = p_raw / 2 if np.mean(r) > 0 else 1 - p_raw / 2
    p_corr = 1 - (1 - p_1cola) ** n_variantes if not np.isnan(p_1cola) else np.nan

    bruto_g = pnl[pnl > 0].sum()
    bruto_p = -pnl[pnl <= 0].sum()

    return {
        "n": len(r),
        "win_rate": float(len(gan) / len(r)),
        "expectancy_R": float(np.mean(r)),
        "expectancy_usd": float(np.mean(pnl)),
        "pnl_total": float(pnl.sum()),
        "R_medio_gan": float(np.mean(gan)) if len(gan) else 0.0,
        "R_medio_per": float(np.mean(per)) if len(per) else 0.0,
        "profit_factor": float(bruto_g / bruto_p) if bruto_p > 0 else np.inf,
        "max_dd_usd": float(-dd.min()) if len(dd) else 0.0,
        "sharpe_trade": float(np.mean(r) / np.std(r, ddof=1)) if len(r) > 1 and np.std(r, ddof=1) > 0 else 0.0,
        "t_stat": float(t_stat) if not np.isnan(t_stat) else np.nan,
        "p_1cola": float(p_1cola) if not np.isnan(p_1cola) else np.nan,
        "p_corregido": float(p_corr) if not np.isnan(p_corr) else np.nan,
        "n_variantes": n_variantes,
    }


def test_permutacion(trades: pd.DataFrame, n_perm: int = 2000, seed: int = 0) -> float:
    """
    p-valor empírico permutando los signos de los R-múltiplos.

    Complementa al t-test porque no supone normalidad, y las distribuciones de
    R en scalping son marcadamente asimétricas.
    """
    if trades is None or len(trades) < 10:
        return float("nan")
    r = trades["r_multiplo"].to_numpy(float)
    obs = r.mean()
    rng = np.random.default_rng(seed)
    signos = rng.choice([-1.0, 1.0], size=(n_perm, len(r)))
    nulos = (signos * np.abs(r)).mean(axis=1)
    return float((nulos >= obs).mean())


def resumen(m: dict, min_n: int = 200, max_p: float = 0.05) -> str:
    if m.get("n", 0) == 0:
        return "  (sin operaciones)"
    veredicto = "PASA" if (m["expectancy_R"] > 0 and m["n"] >= min_n
                           and m.get("p_corregido", 1) < max_p) else "NO PASA"
    return "\n".join([
        f"  n operaciones ....... {m['n']}",
        f"  win rate ............ {m['win_rate']:.1%}",
        f"  expectancy .......... {m['expectancy_R']:+.4f} R  (${m['expectancy_usd']:+,.2f})",
        f"  P&L total ........... ${m['pnl_total']:,.2f}",
        f"  profit factor ....... {m['profit_factor']:.2f}",
        f"  max drawdown ........ ${m['max_dd_usd']:,.2f}",
        f"  sharpe por trade .... {m['sharpe_trade']:.3f}",
        f"  t-stat .............. {m['t_stat']:.2f}",
        f"  p (1 cola) .......... {m['p_1cola']:.4f}",
        f"  p corregido ......... {m['p_corregido']:.4f}  ({m['n_variantes']} variantes)",
        f"  VEREDICTO ........... {veredicto}",
    ])


__all__ = ["CostModel", "Signal", "MES", "backtest", "simular_salidas", "aplicar_costos",
           "metricas", "test_permutacion", "resumen", "COLUMNAS_TRADES", "COLUMNAS_BRUTO"]
