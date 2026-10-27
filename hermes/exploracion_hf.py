"""
Hermes — hermes/exploracion_hf.py
Fase 1c (pre-registro 2026-10-26, state/edge-log.md): ¿hay predictibilidad explotable
a 1–5 minutos neta de costos? Lista cerrada de 72 pruebas sobre el tramo de
EXPLORACIÓN (≤ 2022-12-30). No produce veredictos de puerta: produce, como mucho, un
candidato a piloto.

Cada prueba es la versión OPERABLE de la continuación: entrar al cierre de la barra t
en la dirección de su retorno, salir al cierre de t+h (eventos no solapados), medida
en ticks y neta del costo RT de 1 contrato. Signo negativo = reversión (igual de
operable: se lee con el signo cambiado). Condiciones (9): incondicional; |r_t| ≥ 2σ;
|r_t| ≥ 3σ; volumen relativo ≥ 2; primeros 30 min; últimos 30 min; régimen tendencia /
rango / expansión. Horizontes h ∈ {1, 2, 3, 5}. 4 × 9 × 2 contratos = 72.

Bloque descriptivo (sin pruebas): distribución del |retorno| a 1 min, costo RT en
ticks (futuro y proxy CFD) y la tasa de acierto mínima p* = ½ + costo/(2k) que exige
un objetivo/stop simétrico de k ticks.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import manifiesto
from .config import Config, cfg
from .core import data as D
from .core.regime import regimen_reglas
from .exploracion import HASTA_EXPLORACION, T_UMBRAL, TICKS_UMBRAL, Mapa, _dia, _efecto
from .log import get

log = get("exploracion_hf")
HORIZONTES = (1, 2, 3, 5)
# proxies CFD de la cuenta MetaQuotes-Demo (sonda 2026-10-26): spread en puntos, pagado una vez por RT
SPREAD_CFD_PTS = {"MES": 0.30, "MNQ": 0.90}


def _condiciones(b: pd.DataFrame, r1: np.ndarray, dia: np.ndarray) -> dict[str, np.ndarray]:
    """Máscaras booleanas por barra (todas causales: solo usan información hasta el cierre de t)."""
    sigma = pd.Series(r1).rolling(60, min_periods=30).std().shift(1).to_numpy()
    minuto = (b.index.hour * 60 + b.index.minute).to_numpy()
    vol_rel = b["vol_rel"].to_numpy(float) if "vol_rel" in b else np.full(len(b), np.nan)
    reg = regimen_reglas(b).to_numpy()
    with np.errstate(invalid="ignore"):
        cond = {
            "incondicional": np.ones(len(b), bool),
            "barra_2sigma": np.abs(r1) >= 2 * sigma,
            "barra_3sigma": np.abs(r1) >= 3 * sigma,
            "volumen_rel_2": vol_rel >= 2.0,
            "primeros_30min": minuto < 9 * 60 + 60,
            "ultimos_30min": minuto >= 15 * 60 + 30,
            "regimen_tendencia": reg == "tendencia",
            "regimen_rango": reg == "rango",
            "regimen_expansion": reg == "expansion",
        }
    return {k: v & ~np.isnan(r1) for k, v in cond.items()}


def _no_solapados(pos: np.ndarray, h: int) -> np.ndarray:
    keep, ultimo = [], -10**9
    for p in pos:
        if p - ultimo >= h:
            keep.append(p)
            ultimo = p
    return np.array(keep, dtype=int)


def item8_continuacion_condicionada(m: Mapa, sym: str, b: pd.DataFrame) -> None:
    c = b["close"].to_numpy(float)
    dia = _dia(b)
    n = len(b)
    tick = m.tick[sym]
    r1 = np.diff(c, prepend=np.nan)
    r1[np.r_[True, dia[1:] != dia[:-1]]] = np.nan
    cond = _condiciones(b, r1, dia)
    filas = []
    for h in HORIZONTES:
        fut = np.full(n, np.nan)
        fut[:-h] = c[h:] - c[:-h]
        fut[np.r_[dia[:-h] != dia[h:], np.ones(h, bool)]] = np.nan      # no cruzar el cierre
        for nombre, mask in cond.items():
            pos = np.flatnonzero(mask & ~np.isnan(fut) & (r1 != 0))
            keep = _no_solapados(pos, h)
            valores = (fut[keep] * np.sign(r1[keep])) / tick
            est = _efecto(valores, dia[keep])
            m.registrar("8_hf_continuacion", sym, f"{nombre}_h{h}", est, "ticks", True,
                        ">0 continuación, <0 reversión; entrada cierre t, salida cierre t+h")
            filas.append({"condicion": nombre, "h": h, **est, "neto_ticks": est["efecto"] - m.costo_ticks[sym]
                          if not np.isnan(est["efecto"]) else np.nan})
    m.tablas[f"hf_continuacion_{sym}"] = pd.DataFrame(filas)


def descriptivo(m: Mapa, sym: str, b: pd.DataFrame) -> dict:
    c = b["close"].to_numpy(float)
    dia = _dia(b)
    tick = m.tick[sym]
    r1 = np.diff(c, prepend=np.nan)
    r1[np.r_[True, dia[1:] != dia[:-1]]] = np.nan
    a = np.abs(r1[~np.isnan(r1)]) / tick
    costo = m.costo_ticks[sym]
    cfd_ticks = SPREAD_CFD_PTS[sym] / tick
    pct = {f"p{q}": float(np.percentile(a, q)) for q in (50, 75, 90, 95, 99)}
    return {
        "barras": int(len(a)),
        "abs_ret_1m_ticks": {"media": float(a.mean()), **pct},
        "share_barras_abs_ret_gt_costo": float((a > costo).mean()),
        "costo_rt_ticks_futuro": float(costo),
        "costo_rt_ticks_cfd_spread": float(cfd_ticks),
        "p_minima_objetivo_simetrico": {f"k{k}": {"futuro": 0.5 + costo / (2 * k), "cfd": 0.5 + cfd_ticks / (2 * k)}
                                        for k in (2, 4, 8, 16, 32)},
    }


def correr(archivos: dict[str, str | Path], out: str | Path, c: Config | None = None,
           hasta: str = HASTA_EXPLORACION, comando: str = "hermes explorar --hf") -> pd.DataFrame:
    c = c or cfg()
    if pd.Timestamp(hasta) > pd.Timestamp(HASTA_EXPLORACION):
        raise ValueError(f"--hasta {hasta} invade el tramo de confirmación (> {HASTA_EXPLORACION}), intocable.")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    m = Mapa(c)
    info, desc = {}, {}
    rth = (c.hermes["rth_inicio"], c.hermes["rth_fin"])
    for sym, path in archivos.items():
        exclus = D.leer_exclusiones(c.ruta("exclusiones"), path)
        b = D.preparar(path, exclus, c.ruta("cache"), rth=rth)
        b = b.loc[: pd.Timestamp(hasta, tz=D.TZ) + pd.Timedelta(days=1)]
        if len(b) == 0:
            raise ValueError(f"[{sym}] no hay barras hasta {hasta}")
        info[sym] = {"barras": int(len(b)), "desde": str(b.index[0].date()), "hasta": str(b.index[-1].date()),
                     "dias": int(pd.DatetimeIndex(b.index).normalize().nunique())}
        log.info(f"[{sym}] exploración HF {info[sym]}")
        desc[sym] = descriptivo(m, sym, b)
        item8_continuacion_condicionada(m, sym, b)
        log.info(f"[{sym}] ítem 8 listo ({time.time()-t0:.0f}s)")

    for k, t in m.tablas.items():
        t.to_csv(out / f"{k}.csv", index=False)
    res = pd.DataFrame(m.filas)
    res["abs_t"] = res["t"].abs()
    res = res.sort_values("abs_t", ascending=False).drop(columns="abs_t")
    res.to_csv(out / "resumen.csv", index=False)
    cand = res[res.candidata]
    extra = {"tramo_exploracion_hasta": hasta, "datos": info, "n_pruebas": int(len(res)), "umbral_t": T_UMBRAL,
             "umbral_ticks_neto": TICKS_UMBRAL, "costo_rt_ticks_1_contrato": m.costo_ticks,
             "descriptivo": desc, "candidatas": int(len(cand)), "duracion_s": round(time.time() - t0, 1)}
    (out / "resumen.json").write_text(json.dumps(extra, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    manifiesto.escribir(out, comando, {"archivos": {k: str(v) for k, v in archivos.items()}, "hasta": hasta},
                        datos=archivos, semillas={"bootstrap": 0}, extra=extra)
    pd.set_option("display.width", 220)
    print(f"\n=== EXPLORACIÓN HF (≤ {hasta}) · {len(res)} pruebas ===")
    print(res.head(20)[["contrato", "prueba", "n", "efecto", "t", "costo_ticks", "efecto_neto_ticks", "candidata"]]
          .to_string(index=False, float_format=lambda x: f"{x:,.3f}"))
    print(f"\nCandidatas (|t| ≥ {T_UMBRAL} y neto ≥ {TICKS_UMBRAL} tick): {len(cand)}")
    for sym, d in desc.items():
        print(f"\n[{sym}] |ret 1m| mediana {d['abs_ret_1m_ticks']['p50']:.1f} ticks · p90 {d['abs_ret_1m_ticks']['p90']:.1f} · "
              f"costo RT futuro {d['costo_rt_ticks_futuro']:.2f} ticks · spread CFD {d['costo_rt_ticks_cfd_spread']:.2f} ticks · "
              f"barras con |ret| > costo: {d['share_barras_abs_ret_gt_costo']:.0%}")
        print("   acierto mínimo con objetivo/stop simétrico de k ticks (futuro / CFD): " +
              " · ".join(f"k={k[1:]}: {v['futuro']:.0%}/{v['cfd']:.0%}" for k, v in d["p_minima_objetivo_simetrico"].items()))
    print(f"\nTodo en {out}/  ({time.time()-t0:.0f}s)")
    return res
