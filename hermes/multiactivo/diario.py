"""
Hermes — multiactivo/diario.py
Fase 2 ronda 2 (pre-registrada 2026-10-27): horizonte diario, cierre a las 16:00 ET.

  H21 momentum de serie de tiempo (signo del retorno de L días, L ∈ {20, 60}) en NQ, ES, XAU, EUR
  H22 retroceso con RSI(2) en tendencia (Connors) en NQ, ES

Costos: medio spread por lado (spread mediano de la hora 15:00 ET) × 1,2 base / × 2,0 estrés, y swap por noche
con las tasas actuales del broker (triple el día que marca el broker), × 1,5 en estrés. 1 R = ATR(20) diario.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from ..config import RAIZ
from ..log import get
from . import datos as MD

log = get("multiactivo.diario")
ET = "America/New_York"
COSTO_BASE, COSTO_ESTRES, SWAP_ESTRES = 1.2, 2.0, 1.5
PILOTO = {"n_min": 100, "p_max": 0.05}
PUERTA = {"n_min": 200, "p_max": 0.05}


# ------------------------------------------------------------------ datos --
def descargar_h1(mt5=None) -> dict:
    """H1 del broker para los cuatro y las tasas de swap actuales (solo lectura)."""
    if mt5 is None:
        import MetaTrader5 as mt5  # type: ignore
        if not mt5.initialize():
            raise RuntimeError(f"MT5 no inicializa: {mt5.last_error()}")
    swaps = {}
    for k, ins in MD.INSTRUMENTOS.items():
        df = MD.descargar_mt5(ins.simbolo_mt5, "H1", mt5=mt5)
        MD.guardar(df, k, "h1")
        i = mt5.symbol_info(ins.simbolo_mt5)
        swaps[k] = {"modo": int(i.swap_mode), "largo": float(i.swap_long) * float(i.point) if i.swap_mode == 1 else 0.0,
                    "corto": float(i.swap_short) * float(i.point) if i.swap_mode == 1 else 0.0,
                    "triple_dia": int(i.swap_rollover3days)}
    (MD.CARPETA / "swaps.json").write_text(json.dumps(swaps, indent=1), encoding="utf-8")
    return swaps


def _diario(barras: pd.DataFrame) -> pd.DataFrame:
    """Barras intradía (inicio de barra, ET) → velas de 16:00 a 16:00 ET."""
    clave = (barras.index + pd.Timedelta(hours=8)).date
    g = barras.groupby(clave)
    d = pd.DataFrame({"high": g["high"].max(), "low": g["low"].min(), "close": g["close"].last(), "n": g.size()})
    d.index = pd.DatetimeIndex(pd.to_datetime(d.index)).tz_localize(ET) + pd.Timedelta(hours=16)
    d = d[d.index.dayofweek < 5]
    return d[d["n"] >= 5]


def serie(clave: str, tramo: str) -> pd.DataFrame:
    ins = MD.INSTRUMENTOS[clave]
    if tramo == "exploracion" and ins.futuro:
        from ..core import data as D
        b = D.cargar_csv(RAIZ / ins.futuro)
    else:
        b = pd.read_parquet(MD.CARPETA / f"{clave.lower()}_h1.parquet")
        b.index = pd.DatetimeIndex(b.index).tz_convert(ET)
    d = _diario(b)
    corte_exp = pd.Timestamp(ins.exploracion_hasta, tz=ET) + pd.Timedelta(hours=23)
    corte_hold = pd.Timestamp(ins.holdout_desde, tz=ET)
    d = d[d.index <= corte_exp] if tramo == "exploracion" else d[d.index >= corte_hold - pd.Timedelta(days=400)]
    pc = d["close"].shift(1)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - pc).abs(), (d["low"] - pc).abs()], axis=1).max(axis=1)
    d["atr"] = tr.rolling(20, min_periods=20).mean()
    d["en_tramo"] = d.index >= corte_hold if tramo == "holdout" else True
    return d


def _swaps(clave: str) -> dict:
    p = MD.CARPETA / "swaps.json"
    s = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return s.get(clave, {"largo": 0.0, "corto": 0.0, "triple_dia": 3})


def _swap_noche(clave: str, idx: pd.DatetimeIndex, pos: np.ndarray, factor: float) -> np.ndarray:
    s = _swaps(clave)
    mult = np.where(idx.dayofweek == int(s.get("triple_dia", 3)) % 7, 3.0, 1.0)
    val = np.where(pos > 0, s["largo"], np.where(pos < 0, s["corto"], 0.0)) * mult
    return np.where(val < 0, val * factor, val)        # en estrés solo empeora lo que cuesta


# ------------------------------------------------------------------ H21 --
def h21(d: pd.DataFrame, clave: str, L: int) -> pd.DataFrame:
    c = d["close"].to_numpy()
    pos = np.sign(d["close"] - d["close"].shift(L)).fillna(0).to_numpy()
    spread = MD.tabla_spread(clave).get(15, np.nan)
    fut = np.append(c[1:] - c[:-1], np.nan)            # movimiento del día siguiente
    dpos = np.abs(np.diff(np.append(0, pos)))
    out = pd.DataFrame(index=d.index)
    for nombre, fc, fs in (("base", COSTO_BASE, 1.0), ("estres", COSTO_ESTRES, SWAP_ESTRES)):
        costo = 0.5 * dpos * spread * fc
        swap = _swap_noche(clave, d.index, pos, fs)
        out[f"r_{nombre}"] = (pos * fut - costo + swap) / d["atr"].to_numpy()
    out["pos"] = pos
    out["en_tramo"] = d["en_tramo"].to_numpy()
    return out[(out["pos"] != 0) & out["r_base"].notna() & out["en_tramo"]]


# ------------------------------------------------------------------ H22 --
def rsi2(c: pd.Series) -> pd.Series:
    dlt = c.diff()
    up = dlt.clip(lower=0).ewm(alpha=1 / 2, adjust=False).mean()
    dn = (-dlt.clip(upper=0)).ewm(alpha=1 / 2, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def h22(d: pd.DataFrame, clave: str, u: float) -> pd.DataFrame:
    c = d["close"]
    r, s200, s5 = rsi2(c).to_numpy(), c.rolling(200).mean().to_numpy(), c.rolling(5).mean().to_numpy()
    cv, atr_, tramo = c.to_numpy(), d["atr"].to_numpy(), d["en_tramo"].to_numpy()
    spread = MD.tabla_spread(clave).get(15, np.nan)
    filas, i = [], 0
    while i < len(d) - 1:
        if np.isnan(s200[i]) or np.isnan(atr_[i]) or not (r[i] < u and cv[i] > s200[i]):
            i += 1
            continue
        j = i + 1
        while j < len(d) - 1 and not (cv[j] > s5[j]) and j - i < 10:
            j += 1
        pnl = cv[j] - cv[i]
        if tramo[i]:
            filas.append({"entrada": d.index[i], "salida": d.index[j], "dias": j - i, "pnl": pnl,
                          "r_base": (pnl - spread * COSTO_BASE) / atr_[i], "r_estres": (pnl - spread * COSTO_ESTRES) / atr_[i]})
        i = j + 1
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ corrida --
VARIANTES = ([("H21", k, {"L": L}) for k in ("NQ", "ES", "XAU", "EUR") for L in (20, 60)]
             + [("H22", k, {"u": u}) for k in ("NQ", "ES") for u in (5, 10)])


def _m(t: pd.DataFrame, v: int) -> dict:
    if t.empty:
        return {"n": 0, "exp_base": None, "exp_estres": None, "p": None, "p_sidak": None}
    rb = t["r_base"].to_numpy()
    p = float(stats.ttest_1samp(rb, 0.0, alternative="greater").pvalue) if len(rb) > 2 and rb.std() > 0 else 1.0
    return {"n": int(len(rb)), "exp_base": float(rb.mean()), "exp_estres": float(t["r_estres"].mean()), "p": p,
            "p_sidak": float(1 - (1 - p) ** v), "acierto": float((rb > 0).mean())}


def _correr_tramo(h, k, prm, tramo):
    d = serie(k, tramo)
    t = h21(d, k, prm["L"]) if h == "H21" else h22(d, k, prm["u"])
    return d, t


def correr(carpeta: Path | None = None) -> dict:
    carpeta = Path(carpeta) if carpeta else RAIZ / "output" / "multiactivo" / "fase2_diario"
    carpeta.mkdir(parents=True, exist_ok=True)
    V = len(VARIANTES)
    filas, cands = [], []
    for h, k, prm in VARIANTES:
        d, t = _correr_tramo(h, k, prm, "exploracion")
        m = _m(t, V)
        pas = bool(m["n"] >= PILOTO["n_min"] and m["exp_base"] > 0 and m["exp_estres"] > 0 and m["p"] < PILOTO["p_max"]) if m["n"] else False
        filas.append({"hipotesis": h, "instrumento": k, "params": prm, "desde": str(d.index[0])[:10],
                      "hasta": str(d.index[-1])[:10], **m, "piloto": pas})
        t.to_csv(carpeta / f"exploracion_{h}_{k}_{'_'.join(f'{a}{b}' for a, b in prm.items())}.csv")
        if pas:
            cands.append((h, k, prm))
        log.info(f"{h} {k} {prm}: {m}")
    hold = []
    for h, k, prm in cands:
        d, t = _correr_tramo(h, k, prm, "holdout")
        m = _m(t, len(cands))
        pasa = bool(m["n"] >= PUERTA["n_min"] and (m["exp_base"] or 0) > 0 and (m["exp_estres"] or 0) > 0
                    and m["p_sidak"] is not None and m["p_sidak"] < PUERTA["p_max"])
        hold.append({"hipotesis": h, "instrumento": k, "params": prm, **m, "candidatas_k": len(cands),
                     "veredicto": "PASA" if pasa else "NO PASA"})
        t.to_csv(carpeta / f"holdout_{h}_{k}_{'_'.join(f'{a}{b}' for a, b in prm.items())}.csv")
    res = {"variantes": V, "exploracion": filas, "candidatas": [list(c) for c in cands], "holdout": hold, "swaps": {k: _swaps(k) for k in MD.INSTRUMENTOS}}
    (carpeta / "resultados.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return res
