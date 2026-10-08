"""
Hermes — core/prop_sim.py
Simulador de reglas de cuentas prop firm.

v2: reescrito tras verificar reglas reales. Los tres modos de trailing que
importan son estructuralmente distintos y confundirlos cuesta la cuenta:

  intraday_peak        El umbral sigue el pico de equity NO REALIZADO en tiempo
                       real. Ganancia abierta que se devuelve = colchón perdido
                       sin haber cerrado nada. (Apex intradía)

  eod_realtime_breach  El piso se mueve solo al cierre, pero el incumplimiento
                       se evalúa intradía contra equity incluyendo no realizado.
                       Más indulgente: devolver ganancia abierta no mata, pero
                       atravesar el piso vigente sí. (Topstep)

  eod_balance          Piso y evaluación ambos al cierre. El más indulgente.
                       (MyFundedFutures Rapid EOD)

Las reglas de consistencia también difieren en EFECTO, no solo en porcentaje:
sube_target (Topstep), bloquea_paso (MFFU), bloquea_retiro (Apex).

v1.3: `simulate` y `_aprobacion` trabajan sobre arrays numpy (misma lógica,
sin iterrows). El bootstrap de 1000 trayectorias × 7 tamaños × 3 firmas pasa
de minutos a segundos.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

TrailMode = Literal["intraday_peak", "eod_realtime_breach", "eod_balance", "static"]
ConsistencyEffect = Literal["sube_target", "bloquea_paso", "bloquea_retiro"]

CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "propfirms.json"


# ---------------------------------------------------------------- contratos --
@dataclass(frozen=True)
class Contract:
    symbol: str
    point_value: float
    tick_size: float
    round_turn_cost: float

    @property
    def tick_value(self) -> float:
        return self.point_value * self.tick_size


MES = Contract("MES", 5.0, 0.25, 1.24)
MNQ = Contract("MNQ", 2.0, 0.25, 1.24)
MGC = Contract("MGC", 10.0, 0.10, 1.34)
CONTRACTS = {"MES": MES, "MNQ": MNQ, "MGC": MGC}


def contratos_desde_config(cfg_contratos) -> dict[str, Contract]:
    """Construye los contratos desde la sección [contratos] de hermes.toml."""
    return {k: Contract(k, float(v["point_value"]), float(v["tick_size"]), float(v["round_turn_cost"]))
            for k, v in cfg_contratos.items()}


# ------------------------------------------------------------------ reglas --
@dataclass
class PropRules:
    nombre: str
    account_size: float
    max_loss_limit: float
    trail_mode: TrailMode = "eod_balance"

    lock_floor_at: float | None = None      # el piso deja de subir acá
    lock_at_balance: float | None = None    # balance que dispara el lock

    daily_loss_limit: float | None = None
    profit_target: float | None = None

    consistency_pct: float | None = None
    consistency_base: str = "total_profit"     # total_profit | profit_target
    consistency_efecto: ConsistencyEffect = "bloquea_paso"

    min_winning_days: int = 0
    min_winning_day_amount: float = 0.0
    min_trading_days: int = 0
    payout_buffer: float = 0.0

    costo_total: float = 0.0
    verificada: bool = False                   # True solo si todos los campos clave tienen confianza alta

    @classmethod
    def from_config(cls, key: str, path: Path = CONFIG_PATH) -> PropRules:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))[key]
        # verificada = todos los campos de reglas (no los de costo) con confianza alta
        conf = {k: v for k, v in cfg.get("confianza", {}).items() if not k.startswith("costo")}
        verificada = bool(conf) and all(str(v).lower().startswith("alta") for v in conf.values())
        return cls(
            nombre=cfg["nombre"],
            account_size=cfg["account_size"],
            max_loss_limit=cfg["max_loss_limit"],
            trail_mode=cfg["trail_mode"],
            lock_floor_at=cfg.get("lock_floor_at"),
            lock_at_balance=cfg.get("lock_at_balance"),
            daily_loss_limit=cfg.get("daily_loss_limit"),
            profit_target=cfg.get("profit_target"),
            consistency_pct=cfg.get("consistency_pct"),
            consistency_base=cfg.get("consistency_base", "total_profit"),
            consistency_efecto=cfg.get("consistency_efecto", "bloquea_paso"),
            min_winning_days=cfg.get("min_winning_days", 0),
            min_winning_day_amount=cfg.get("min_winning_day_amount", 0.0),
            min_trading_days=cfg.get("min_trading_days", 0),
            payout_buffer=cfg.get("payout_buffer", 0.0),
            costo_total=cfg.get("costo_total_1_mes", cfg.get("costo_promocional_tipico", 0.0)),
            verificada=verificada,
        )

    def floor_inicial(self) -> float:
        return self.account_size - self.max_loss_limit


# ------------------------------------------------------------- resultados --
@dataclass
class SimResult:
    reglas: str
    sobrevivio: bool
    causa: str | None
    dia_muerte: int | None
    dias: int
    balance_final: float
    pnl_neto: float
    dia_objetivo: int | None
    objetivo_efectivo: float
    dia_aprobacion: int | None
    bloqueos: list[str] = field(default_factory=list)
    curva: pd.DataFrame = field(default_factory=pd.DataFrame)

    def report(self) -> str:
        L = [f"┌─ {self.reglas}",
             f"│  Sobrevivió ......... {'SÍ' if self.sobrevivio else 'NO'}"]
        if not self.sobrevivio:
            L.append(f"│  Causa .............. {self.causa} (día {self.dia_muerte})")
        L += [f"│  Días ............... {self.dias}",
              f"│  P&L neto ........... ${self.pnl_neto:,.2f}",
              f"│  Balance final ...... ${self.balance_final:,.2f}"]
        if self.objetivo_efectivo:
            L.append(f"│  Objetivo efectivo .. ${self.objetivo_efectivo:,.2f}")
        L.append("│  Aprobación ......... "
                 + (f"día {self.dia_aprobacion}" if self.dia_aprobacion else "NO"))
        for b in self.bloqueos:
            L.append(f"│     └─ {b}")
        L.append("└" + "─" * 44)
        return "\n".join(L)


# ------------------------------------------------------------- simulación --
def _curva(daily: pd.DataFrame, r: PropRules):
    """Recorre los días y devuelve (balances, floors, pnls, causa, dia_muerte)."""
    pnl_a = daily["pnl"].to_numpy(float)
    if "intraday_peak" in daily.columns:
        peak_a = daily["intraday_peak"].to_numpy(float)
    else:
        peak_a = np.clip(pnl_a, 0, None)
    if "intraday_low" in daily.columns:
        low_a = daily["intraday_low"].to_numpy(float)
    else:
        low_a = np.clip(pnl_a, None, 0)

    balance = r.account_size
    floor = r.floor_inicial()
    pico_eod = balance
    causa = dia_muerte = None
    bal_out, fl_out, pnl_out = [], [], []
    rt = r.trail_mode
    dll = r.daily_loss_limit

    for i in range(len(pnl_a)):
        dia = i + 1
        pnl = pnl_a[i]
        peak_eq = balance + peak_a[i]
        low_eq = balance + low_a[i]

        # 1. límite diario (si existe) — se evalúa contra el peor punto. Al tocarlo la
        #    firma aplana y bloquea el día: el P&L del día queda en −DLL aunque el
        #    mercado luego se recupere (v1.4; antes se conservaba la recuperación)
        if dll is not None:
            peor = float(np.nanmin([low_a[i], pnl]))
            if peor <= -dll:
                pnl = -dll
                low_eq = balance - dll

        # 2. trailing intradía: el piso sube con el pico NO realizado
        if rt == "intraday_peak":
            cand = peak_eq - r.max_loss_limit
            if r.lock_floor_at is not None:
                cand = min(cand, r.lock_floor_at)
            floor = max(floor, cand)

        # 3. breach intradía (modos que evalúan en tiempo real)
        if rt in ("intraday_peak", "eod_realtime_breach") and low_eq <= floor:
            causa, dia_muerte, balance = f"piso atravesado intradía ({rt})", dia, floor
            bal_out.append(balance)
            fl_out.append(floor)
            pnl_out.append(pnl)
            break

        balance += pnl
        pico_eod = max(pico_eod, balance)

        # 4. el piso sube al cierre (modos EOD)
        if rt in ("eod_balance", "eod_realtime_breach"):
            cand = pico_eod - r.max_loss_limit
            if r.lock_at_balance is not None and pico_eod >= r.lock_at_balance:
                cand = r.lock_floor_at if r.lock_floor_at else cand
            elif r.lock_floor_at is not None:
                cand = min(cand, r.lock_floor_at)
            floor = max(floor, cand)

        bal_out.append(balance)
        fl_out.append(floor)
        pnl_out.append(pnl)
        # 5. breach al cierre
        if balance <= floor:
            causa, dia_muerte = f"piso atravesado al cierre ({rt})", dia
            break

    return (np.array(bal_out), np.array(fl_out), np.array(pnl_out), causa, dia_muerte)


def simulate(daily: pd.DataFrame, r: PropRules) -> SimResult:
    """
    daily: DataFrame con columnas
        pnl            P&L neto de cierre del día
        intraday_peak  máximo P&L no realizado del día (>= 0)
        intraday_low   mínimo P&L no realizado del día (<= 0)
    """
    d0 = daily.reset_index(drop=True)
    bal, fl, pnl, causa, dia_muerte = _curva(d0, r)
    n = len(bal)
    dias = np.arange(1, n + 1)
    # días operados (las firmas cuentan días con operaciones, no días de calendario)
    operado = (d0["n_trades"].to_numpy(int)[:n] > 0) if "n_trades" in d0.columns else np.ones(n, bool)
    sobrevivio = causa is None

    obj_efectivo = float(r.profit_target or 0)
    dia_aprob, bloqueos, dia_objetivo = None, ["cuenta incumplida"], None
    if sobrevivio and n:
        dia_aprob, bloqueos, obj_efectivo = _aprobacion(bal, fl, pnl, dias, r, operado)
    elif n > 1:
        # una evaluación que se aprobó ANTES de incumplir cuenta como aprobada
        if (bal[:-1] > fl[:-1]).all():
            da, _, oe = _aprobacion(bal[:-1], fl[:-1], pnl[:-1], dias[:-1], r, operado[:-1])
            if da is not None:
                dia_aprob, bloqueos, obj_efectivo = da, [f"aprobó día {da}; luego incumplió día {dia_muerte}"], oe
        acum = np.cumsum(pnl)
        hit = np.flatnonzero(acum >= obj_efectivo)
        dia_objetivo = int(dias[hit[0]]) if len(hit) else None

    curva = pd.DataFrame({"dia": dias, "balance": bal, "floor": fl, "pnl": pnl})
    return SimResult(
        reglas=r.nombre, sobrevivio=sobrevivio, causa=causa, dia_muerte=dia_muerte,
        dias=n,
        balance_final=float(bal[-1]) if n else r.account_size,
        pnl_neto=float(pnl.sum()) if n else 0.0,
        dia_objetivo=dia_objetivo, objetivo_efectivo=obj_efectivo,
        dia_aprobacion=dia_aprob, bloqueos=bloqueos, curva=curva,
    )


def _aprobacion(bal: np.ndarray, fl: np.ndarray, pnls: np.ndarray, dias: np.ndarray, r: PropRules,
                operado: np.ndarray | None = None):
    """Primer día en que se cumplen todas las condiciones de aprobación/retiro."""
    obj_efectivo = float(r.profit_target or 0)
    total_c = np.cumsum(pnls)
    mejor_c = np.maximum.accumulate(pnls)
    wins_c = np.cumsum((pnls > 0) & (pnls >= r.min_winning_day_amount))
    operados_c = np.cumsum(operado if operado is not None else np.ones(len(pnls), bool))

    for k in range(len(pnls)):
        n = int(operados_c[k])
        total = float(total_c[k])
        if total <= 0:
            continue
        mejor = float(mejor_c[k])
        obj = float(r.profit_target or 0)

        # --- consistencia, según su efecto ---
        if r.consistency_pct is not None and mejor > 0:
            if r.consistency_efecto == "sube_target":
                # Topstep: no reprueba, sube el objetivo
                base = obj if r.consistency_base == "profit_target" else total
                if mejor > r.consistency_pct * base:
                    obj = max(obj, mejor / r.consistency_pct)
            else:
                # MFFU / Apex: bloquea hasta que el total suba lo suficiente
                if mejor > r.consistency_pct * total:
                    continue

        obj_efectivo = obj
        if r.profit_target is not None and total < obj:
            continue
        if n < r.min_trading_days:
            continue
        if wins_c[k] < r.min_winning_days:
            continue
        if float(bal[k]) - float(fl[k]) <= r.payout_buffer:
            continue
        return int(dias[k]), [], obj

    # diagnóstico al final
    total = float(pnls.sum())
    mejor = float(pnls.max()) if len(pnls) else 0.0
    bl = []
    if total <= 0:
        bl.append("P&L acumulado no positivo")
    if r.consistency_pct is not None and total > 0 and mejor > 0:
        share = mejor / total
        if r.consistency_efecto == "sube_target":
            base = float(r.profit_target or total)
            if mejor > r.consistency_pct * base:
                obj_efectivo = mejor / r.consistency_pct
                bl.append(f"consistencia: mejor día ${mejor:,.0f} sube el objetivo "
                          f"a ${obj_efectivo:,.0f}")
        elif share > r.consistency_pct:
            bl.append(f"consistencia: mejor día = {share:.0%} del total "
                      f"(máx {r.consistency_pct:.0%}); se requieren "
                      f"${mejor/r.consistency_pct:,.0f} de profit total")
    if r.profit_target is not None and total < obj_efectivo:
        bl.append(f"objetivo no alcanzado (${total:,.0f} de ${obj_efectivo:,.0f})")
    n_op = int(operados_c[-1]) if len(pnls) else 0
    if n_op < r.min_trading_days:
        bl.append(f"días mínimos: {n_op}/{r.min_trading_days}")
    return None, bl, obj_efectivo


# ------------------------------------------------------- utilidades varias --
def montecarlo(daily_sampler, r: PropRules, n_paths: int = 400) -> dict:
    """daily_sampler(seed) -> DataFrame diario. Devuelve tasas agregadas."""
    viv = aprob = muere = 0
    pnls, dias = [], []
    for s in range(n_paths):
        res = simulate(daily_sampler(s), r)
        viv += res.sobrevivio
        if res.dia_aprobacion:
            aprob += 1
            dias.append(res.dia_aprobacion)
        elif not res.sobrevivio:
            muere += 1          # incumplió antes de aprobar
        pnls.append(res.pnl_neto)
    return {
        "reglas": r.nombre,
        "superv_%": 100 * viv / n_paths,
        "muere_antes_%": 100 * muere / n_paths,
        "aprob_%": 100 * aprob / n_paths,
        "dias_medianos": float(np.median(dias)) if dias else float("nan"),
        "pnl_medio": float(np.mean(pnls)),
        "pnl_p10": float(np.percentile(pnls, 10)),
    }


def daily_from_trades(trades: pd.DataFrame, calendario=None) -> pd.DataFrame:
    """
    Convierte operaciones del backtest en resultados diarios con picos intradía.
    `trades` necesita exit_time y pnl (USD). Si trae mfe_usd/mae_usd (motor
    v1.2+), el pico y el valle incluyen la excursión NO realizada de cada trade:
    sin eso se subestima el riesgo con trailing intradía (Apex).
    """
    t = trades.copy()
    t["fecha"] = pd.to_datetime(t["exit_time"], utc=True).dt.tz_convert("America/New_York").dt.date
    tiene_exc = {"mfe_usd", "mae_usd"} <= set(t.columns)
    out = []
    for fecha, g in t.groupby("fecha", sort=True):
        cum = g["pnl"].cumsum()
        antes = cum.shift(1, fill_value=0.0)
        if tiene_exc:
            pico = max(0.0, float((antes + g["mfe_usd"]).max()), float(cum.max()))
            valle = min(0.0, float((antes + g["mae_usd"]).min()), float(cum.min()))
        else:
            pico, valle = max(0.0, float(cum.max())), min(0.0, float(cum.min()))
        out.append({
            "fecha": fecha,
            "pnl": float(cum.iloc[-1]),
            "intraday_peak": pico,
            "intraday_low": valle,
            "n_trades": int(len(g)),
        })
    df = pd.DataFrame(out, columns=["fecha", "pnl", "intraday_peak", "intraday_low", "n_trades"])
    if calendario is not None:
        # incluir los días hábiles SIN operaciones (P&L 0). Sin esto, un
        # bootstrap de "60 días" con una estrategia que opera 1 de cada 5 días
        # equivale a 300 días reales y la supervivencia sale inflada.
        cal = pd.DataFrame({"fecha": sorted(set(calendario))})
        df = cal.merge(df, on="fecha", how="left").fillna(
            {"pnl": 0.0, "intraday_peak": 0.0, "intraday_low": 0.0, "n_trades": 0})
        df["n_trades"] = df["n_trades"].astype(int)
    return df


def sampler_bloques(diario: pd.DataFrame, base: int, horizonte: int, bloque: int = 5):
    """Bootstrap por bloques de días consecutivos (preserva rachas). Devuelve fab(size, seed)."""
    arr = diario[["pnl", "intraday_peak", "intraday_low"]].to_numpy(float)
    nt = diario["n_trades"].to_numpy(int) if "n_trades" in diario.columns else np.ones(len(arr), int)
    n = len(arr)

    def fab(size: int, seed: int) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        idx: list[int] = []
        while len(idx) < horizonte:
            s = int(rng.integers(0, max(1, n - bloque + 1)))
            idx.extend(range(s, min(n, s + bloque)))
        sel = idx[:horizonte]
        x = arr[sel] * size / base
        return pd.DataFrame({"fecha": pd.RangeIndex(horizonte), "pnl": x[:, 0],
                             "intraday_peak": x[:, 1], "intraday_low": x[:, 2],
                             "n_trades": nt[sel]})
    return fab


def sizing_optimo(daily_sampler_factory, r: PropRules,
                  sizes=(1, 2, 4, 6, 8, 10, 14, 20), n_paths: int = 300) -> pd.DataFrame:
    """
    Barrido de sizing. El óptimo NO es el que maximiza P&L esperado: es el que
    maximiza la probabilidad de aprobar. Suelen ser puntos muy distintos.
    (Legado: `fase1.barrido_prop` hace lo mismo con bloques de días; se conserva
    para uso interactivo.)
    """
    rows = []
    for size in sizes:
        stats = montecarlo(lambda s, k=size: daily_sampler_factory(k, s), r, n_paths)
        stats["contratos"] = size
        rows.append(stats)
    df = pd.DataFrame(rows)
    return df[["contratos", "superv_%", "aprob_%", "dias_medianos", "pnl_medio", "pnl_p10"]]
