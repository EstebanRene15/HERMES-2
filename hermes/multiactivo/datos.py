"""
Hermes — multiactivo/datos.py
Datos de 15 minutos para los cuatro instrumentos y partición exploración / holdout.

Fuentes (sin compras):
  - CFD del broker (BlackBull, MT5): `copy_rates_from_pos` M15, tope del terminal 100.000 barras ≈ desde
    agosto 2022. Trae el spread de cada barra (puntos). Hora del servidor = Nueva York + 7 h todo el año
    (pausa diaria a las 00:00 del servidor = 17:00 ET en enero y en julio, verificado 2026-10-27).
  - Futuros CME micro (MES, MNQ, Databento, comprados el 2026-10-08): 1 minuto desde 2019-05, se
    agregan a 15 minutos. Se usan para EXPLORAR Nasdaq y S&P hasta 2022-12-30, porque 2023→ es el
    holdout intocable del proyecto (CLAUDE.md, rules-changed 2026-10-08).

Partición (pre-registrada en state/edge-log.md, 2026-10-27):
  NQ, ES   exploración = futuros 2019-05-06 → 2022-12-30 · holdout = CFD 2023-01-03 → hoy
  XAU, EUR exploración = CFD 2022-08-15 → 2025-06-30   · holdout = CFD 2025-07-01 → hoy
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import RAIZ
from ..log import get

log = get("multiactivo.datos")
ET = "America/New_York"
CARPETA = RAIZ / "datos" / "mt5"
DESFASE_SERVIDOR_H = 7          # servidor BlackBull = NY + 7 h (todo el año)


@dataclass(frozen=True)
class Instrumento:
    clave: str                  # NQ | ES | XAU | EUR
    nombre: str
    simbolo_mt5: str
    futuro: str | None          # archivo 1m de futuros para explorar (solo NQ, ES)
    usd_por_punto_lote: float   # valor de 1 punto de precio por 1 lote en el broker
    paso_precio: float          # tick del broker (redondeo de precios)
    exploracion_hasta: str
    holdout_desde: str
    exploracion_desde: str = "2019-05-06"


INSTRUMENTOS: dict[str, Instrumento] = {
    "NQ": Instrumento("NQ", "Nasdaq 100", "USTEC.f", "datos/mnq_1m.parquet", 20.0, 0.01, "2022-12-30", "2023-01-03"),
    "ES": Instrumento("ES", "S&P 500", "US500.f", "datos/mes_1m.parquet", 50.0, 0.01, "2022-12-30", "2023-01-03"),
    "XAU": Instrumento("XAU", "Oro", "XAUUSD", None, 100.0, 0.01, "2025-06-30", "2025-07-01", "2022-08-15"),
    "EUR": Instrumento("EUR", "Euro-dólar", "EURUSD", None, 100_000.0, 0.00001, "2025-06-30", "2025-07-01", "2022-08-15"),
}


# ------------------------------------------------------------------ MT5 --
def servidor_a_et(segundos: np.ndarray) -> pd.DatetimeIndex:
    """Epoch del servidor (reloj de pared NY+7) → índice tz America/New_York."""
    pared = pd.to_datetime(segundos, unit="s") - pd.Timedelta(hours=DESFASE_SERVIDOR_H)
    return pd.DatetimeIndex(pared).tz_localize(ET, ambiguous="NaT", nonexistent="shift_forward")


def descargar_mt5(simbolo: str, timeframe: str = "M15", n: int = 99_000, mt5=None) -> pd.DataFrame:
    """Barras del broker con spread en unidades de precio. Solo lectura; no envía nada."""
    if mt5 is None:
        import MetaTrader5 as mt5  # type: ignore
        if not mt5.initialize():
            raise RuntimeError(f"MT5 no inicializa: {mt5.last_error()}")
    mt5.symbol_select(simbolo, True)
    info = mt5.symbol_info(simbolo)
    tf = getattr(mt5, f"TIMEFRAME_{timeframe}")
    r = mt5.copy_rates_from_pos(simbolo, tf, 0, n)
    if r is None or not len(r):
        raise RuntimeError(f"sin barras de {simbolo} {timeframe}: {mt5.last_error()}")
    df = pd.DataFrame(r)
    idx = servidor_a_et(df["time"].to_numpy())
    out = pd.DataFrame({"open": df["open"].to_numpy(), "high": df["high"].to_numpy(), "low": df["low"].to_numpy(),
                        "close": df["close"].to_numpy(), "volume": df["tick_volume"].to_numpy(dtype=float),
                        "spread": df["spread"].to_numpy(dtype=float) * float(info.point)}, index=idx)
    out = out[out.index.notna()]
    return out[~out.index.duplicated(keep="last")].sort_index()


def guardar(df: pd.DataFrame, clave: str, timeframe: str = "m15") -> Path:
    CARPETA.mkdir(parents=True, exist_ok=True)
    p = CARPETA / f"{clave.lower()}_{timeframe}.parquet"
    df.to_parquet(p)
    meta = {"clave": clave, "filas": int(len(df)), "desde": str(df.index[0]), "hasta": str(df.index[-1]),
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "fuente": "MT5 BlackBullMarkets-Demo copy_rates_from_pos",
            "zona": f"servidor NY+{DESFASE_SERVIDOR_H}h → America/New_York"}
    p.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def actualizar_todo(mt5=None) -> dict[str, Path]:
    out = {}
    for k, ins in INSTRUMENTOS.items():
        df = descargar_mt5(ins.simbolo_mt5, "M15", mt5=mt5)
        out[k] = guardar(df, k)
        log.info(f"{k}: {len(df)} barras M15 {df.index[0]:%Y-%m-%d} → {df.index[-1]:%Y-%m-%d}")
    return out


def cfd(clave: str) -> pd.DataFrame:
    p = CARPETA / f"{clave.lower()}_m15.parquet"
    if not p.exists():
        raise FileNotFoundError(f"falta {p}: corre `hermes multiactivo --datos` con el MT5 abierto")
    df = pd.read_parquet(p)
    df.index = pd.DatetimeIndex(df.index).tz_convert(ET)
    return df


# --------------------------------------------------------------- futuros --
def futuro_15m(clave: str) -> pd.DataFrame:
    """Futuros 1m (Databento) agregados a 15 minutos, índice ET. Spread = NaN (se modela con el del CFD)."""
    from ..core import data as D
    ins = INSTRUMENTOS[clave]
    cache = RAIZ / "datos" / "cache" / f"multi_{clave.lower()}_15m.parquet"
    if cache.exists():
        df = pd.read_parquet(cache)
        df.index = pd.DatetimeIndex(df.index).tz_convert(ET)
        return df
    raw = D.cargar_csv(RAIZ / ins.futuro)
    g = raw.resample("15min", label="left", closed="left")
    df = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                       "close": g["close"].last(), "volume": g["volume"].sum() if "volume" in raw else 0.0}).dropna()
    df["spread"] = np.nan
    cache.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cache)
    return df


# --------------------------------------------------------------- spreads --
def tabla_spread(clave: str) -> pd.Series:
    """Spread mediano del CFD por hora ET (unidades de precio). Es costo, no retorno: se usa todo el CFD."""
    df = cfd(clave)
    s = df["spread"][df["spread"] > 0]
    return s.groupby(s.index.hour).median().reindex(range(24)).ffill().bfill()


def con_spread(df: pd.DataFrame, clave: str) -> pd.DataFrame:
    """Rellena el spread que falte (futuros) con la mediana del CFD a esa hora."""
    t = tabla_spread(clave)
    out = df.copy()
    falta = out["spread"].isna() | (out["spread"] <= 0)
    out.loc[falta, "spread"] = t.reindex(out.index.hour[falta]).to_numpy()
    return out


# ------------------------------------------------------------ particiones --
def exploracion(clave: str) -> pd.DataFrame:
    ins = INSTRUMENTOS[clave]
    df = futuro_15m(clave) if ins.futuro else cfd(clave)
    df = df[(df.index >= pd.Timestamp(ins.exploracion_desde, tz=ET)) &
            (df.index < pd.Timestamp(ins.exploracion_hasta, tz=ET) + pd.Timedelta(days=1))]
    return con_spread(df, clave)


def holdout(clave: str) -> pd.DataFrame:
    """Solo para hipótesis pre-registradas que pasaron su piloto (CLAUDE.md, regla 4 y partición fija)."""
    ins = INSTRUMENTOS[clave]
    df = cfd(clave)
    return con_spread(df[df.index >= pd.Timestamp(ins.holdout_desde, tz=ET)], clave)
