"""
Hermes — core/engine.py
Motor de backtesting intradía, modelo de costos y métricas.

Decisiones de diseño, y el porqué de cada una:

1. La señal se decide con el CIERRE de la barra i y se entra al APERTURA de la
   barra i+1. Sin esto hay lookahead y todo backtest se ve genial.

2. Si una barra toca stop y objetivo, se asume STOP. Es el supuesto conservador
   y sin datos de tick no hay forma de saber el orden real.

3. Los costos se modelan siempre: comisión round-turn más slippage en ticks a la
   entrada y a la salida. En scalping el costo suele ser la mitad del resultado
   bruto — un backtest sin costos no es optimista, es inservible.

4. Una posición a la vez. Cierre forzado al final de la ventana de sesión.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
import pandas as pd
from scipy import stats as sps

from .prop_sim import Contract, MES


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


# ------------------------------------------------------------- backtester --
def backtest(
    bars: pd.DataFrame,
    signals: list[Signal],
    costs: CostModel,
    contratos: int = 1,
    max_bars: int = 60,
    session_end: Optional[str] = None,
) -> pd.DataFrame:
    """
    bars: DatetimeIndex tz-aware, columnas open/high/low/close.
    Devuelve DataFrame de operaciones.
    """
    if not signals:
        return pd.DataFrame(columns=[
            "entry_time", "exit_time", "direccion", "entrada", "salida", "stop",
            "target", "motivo", "pnl", "r_multiplo", "setup", "regimen", "bars_held"])

    o = bars["open"].to_numpy(float)
    h = bars["high"].to_numpy(float)
    lo = bars["low"].to_numpy(float)
    idx = bars.index
    n = len(bars)
    fechas = idx.date
    horas = idx.time
    fin_sesion = pd.to_datetime(session_end).time() if session_end else None

    trades = []
    ocupado_hasta = -1

    for sig in sorted(signals, key=lambda s: s.idx):
        i = sig.idx + 1                       # entrada en la siguiente apertura
        if i >= n or sig.idx <= ocupado_hasta:
            continue

        d = sig.direccion
        entrada = o[i]
        riesgo_pts = abs(entrada - sig.stop)
        if riesgo_pts <= 0:
            continue
        riesgo_usd = riesgo_pts * costs.contract.point_value * contratos

        salida = motivo = None
        j = i
        limite = min(n - 1, i + max_bars)

        while j <= limite:
            if fechas[j] != fechas[i]:
                # v1.1: cerrar al cierre de la última barra del día de entrada,
                # no en la apertura del día siguiente (eso era retener overnight)
                j -= 1
                salida, motivo = bars["close"].iloc[j], "fin_dia"
                break
            golpe_stop = (lo[j] <= sig.stop) if d > 0 else (h[j] >= sig.stop)
            golpe_tgt = (h[j] >= sig.target) if d > 0 else (lo[j] <= sig.target)
            if golpe_stop:                    # conservador: stop primero
                # v1.1: si la barra abre más allá del stop (gap), se llena a la
                # apertura, no al precio del stop
                if j > i and ((d > 0 and o[j] < sig.stop) or (d < 0 and o[j] > sig.stop)):
                    salida = o[j]
                else:
                    salida = sig.stop
                motivo = "stop"
                break
            if golpe_tgt:
                salida, motivo = sig.target, "target"
                break
            if fin_sesion is not None and horas[j] >= fin_sesion:
                salida, motivo = bars["close"].iloc[j], "cierre_sesion"
                break
            j += 1

        if salida is None:
            # v1.2: salir al cierre de la última barra revisada (antes podía ser
            # la primera barra del día siguiente si el día terminaba en `limite`)
            j = min(limite, n - 1)
            salida, motivo = bars["close"].iloc[j], "max_bars"

        pnl = costs.pnl(entrada, float(salida), d, contratos)

        # v1.2: excursiones no realizadas (MAE/MFE) para modelar trailing intradía.
        # Aproximación conservadora con OHLC: la barra de salida cuenta completa
        # salvo en la dirección ya acotada por stop/objetivo.
        hh, ll = float(h[i:j + 1].max()), float(lo[i:j + 1].min())
        if d > 0:
            fav, adv = hh - entrada, ll - entrada
            if motivo == "target":
                fav = min(fav, sig.target - entrada)
        else:
            fav, adv = entrada - ll, entrada - hh
            if motivo == "target":
                fav = min(fav, entrada - sig.target)
        pv_c = costs.contract.point_value * contratos
        mfe_usd = max(0.0, fav) * pv_c - costs.costo_total(contratos)
        mae_usd = min(0.0, adv) * pv_c - costs.costo_total(contratos)
        trades.append({
            "entry_time": idx[i], "exit_time": idx[j], "direccion": d,
            "entrada": entrada, "salida": float(salida), "stop": sig.stop,
            "target": sig.target, "motivo": motivo, "pnl": pnl,
            "r_multiplo": pnl / riesgo_usd if riesgo_usd else 0.0,
            "setup": sig.setup, "regimen": sig.regimen, "bars_held": j - i,
            "mfe_usd": mfe_usd, "mae_usd": min(mae_usd, pnl),
        })
        ocupado_hasta = j

    return pd.DataFrame(trades)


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
    # v1.1: H1 es expectancy > 0. Con media negativa el p de una cola es
    # 1 - p_2colas/2 (antes devolvía p_2colas y daba "significancia" a pérdidas)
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


def resumen(m: dict) -> str:
    if m.get("n", 0) == 0:
        return "  (sin operaciones)"
    veredicto = "PASA" if (m["expectancy_R"] > 0 and m["n"] >= 200
                           and m.get("p_corregido", 1) < 0.05) else "NO PASA"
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
