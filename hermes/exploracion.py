"""
Hermes — hermes/exploracion.py
Fase 1b: mapa de anomalías sobre el tramo de EXPLORACIÓN (pre-registrado en
state/edge-log.md, 2026-10-08). No produce veredictos: produce hipótesis.

Reglas del diseño:
  - Solo se usan barras hasta `hasta` (por defecto 2022-12-30). El tramo de
    confirmación (2023 →) no se toca acá.
  - La lista de pruebas es cerrada (7 ítems, 199 pruebas con MES y MNQ) y cada
    estadístico cuenta como una prueba en `resumen.csv`. Las versiones "operables"
    de los ítems 1, 3, 6 y 7 valoran la entrada al cierre de la barra de señal
    (no a la apertura siguiente como el motor): sesgo a favor; sirven para
    descartar, no para confirmar.
  - Cada efecto se reporta con su t robusto por clúster de día y un IC bootstrap
    por bloques de días. El umbral para "merece pre-registro" es |t| ≥ 3.5 y
    efecto neto ≥ 1 tick por operación equivalente (costo RT base de 1 contrato).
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
from .core.prop_sim import contratos_desde_config
from .log import get

log = get("exploracion")
HASTA_EXPLORACION = "2022-12-30"
T_UMBRAL = 3.5
TICKS_UMBRAL = 1.0


# ------------------------------------------------------------- estadística --
def _efecto(valores: np.ndarray, dias: np.ndarray, n_boot: int = 300, bloque: int = 5, seed: int = 0) -> dict:
    """Media, t robusto por clúster (día) e IC95% bootstrap por bloques de días."""
    v = np.asarray(valores, float)
    d = np.asarray(dias)
    ok = ~np.isnan(v)
    v, d = v[ok], d[ok]
    n = len(v)
    if n < 20:
        return {"n": n, "efecto": np.nan, "t": np.nan, "ic_lo": np.nan, "ic_hi": np.nan}
    media = v.mean()
    codes, uniq = pd.factorize(d)
    S = np.bincount(codes, weights=v)
    N = np.bincount(codes)
    se = np.sqrt(((S - media * N) ** 2).sum()) / n
    t = media / se if se > 0 else np.nan
    rng = np.random.default_rng(seed)
    nd = len(uniq)
    boots = np.empty(n_boot)
    for b in range(n_boot):
        idx = []
        while len(idx) < nd:
            s = int(rng.integers(0, max(1, nd - bloque + 1)))
            idx.extend(range(s, min(nd, s + bloque)))
        idx = np.array(idx[:nd])
        boots[b] = S[idx].sum() / max(1, N[idx].sum())
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"n": int(n), "efecto": float(media), "t": float(t), "ic_lo": float(lo), "ic_hi": float(hi)}


def _corr_t(x: np.ndarray, y: np.ndarray) -> tuple[float, float, int]:
    ok = ~(np.isnan(x) | np.isnan(y))
    x, y = x[ok], y[ok]
    n = len(x)
    if n < 20 or x.std() == 0 or y.std() == 0:
        return np.nan, np.nan, n
    r = float(np.corrcoef(x, y)[0, 1])
    t = r * np.sqrt((n - 2) / max(1e-12, 1 - r * r))
    return r, float(t), n


class Mapa:
    """Acumula las pruebas del mapa de anomalías."""

    def __init__(self, c: Config):
        self.c = c
        self.filas: list[dict] = []
        self.tablas: dict[str, pd.DataFrame] = {}
        specs = contratos_desde_config(c.contratos)
        slip = float(c.costos["slippage_base"])
        # costo RT de 1 contrato en ticks (comisión + slippage por lado)
        self.costo_ticks = {k: v.round_turn_cost / v.tick_value + 2 * slip for k, v in specs.items()}
        self.tick = {k: v.tick_size for k, v in specs.items()}

    def registrar(self, item: str, contrato: str, prueba: str, est: dict, unidad: str,
                  operable: bool, nota: str = "") -> None:
        costo = self.costo_ticks[contrato] if operable else 0.0
        neto = est["efecto"] - costo if (operable and not np.isnan(est["efecto"])) else np.nan
        cand = (operable and abs(est["t"]) >= T_UMBRAL and neto >= TICKS_UMBRAL) if not np.isnan(est["t"]) else False
        self.filas.append({"item": item, "contrato": contrato, "prueba": prueba, "n": est["n"],
                           "efecto": est["efecto"], "unidad": unidad, "t": est["t"],
                           "ic_lo": est["ic_lo"], "ic_hi": est["ic_hi"], "operable": operable,
                           "costo_ticks": costo if operable else np.nan, "efecto_neto_ticks": neto,
                           "candidata": cand, "nota": nota})


# ------------------------------------------------------------------ ítems --
def _dia(bars: pd.DataFrame) -> np.ndarray:
    return pd.factorize(pd.DatetimeIndex(bars.index).normalize())[0]


def item1_autocorrelacion(m: Mapa, sym: str, b: pd.DataFrame) -> None:
    c = b["close"].to_numpy(float)
    dia = _dia(b)
    bar = b["bar_del_dia"].to_numpy(int)
    tick = m.tick[sym]
    filas = []
    r1 = np.diff(c, prepend=np.nan)
    r1[np.r_[True, dia[1:] != dia[:-1]]] = np.nan
    var1 = np.nanvar(r1)
    for h in (1, 5, 15, 30, 60):
        sel = bar % h == 0
        cs, ds = c[sel], dia[sel]
        r = np.diff(cs, prepend=np.nan)
        r[np.r_[True, ds[1:] != ds[:-1]]] = np.nan
        r_prev = np.r_[np.nan, r[:-1]]
        mismo = np.r_[False, ds[1:] == ds[:-1]]
        ok = mismo & ~np.isnan(r) & ~np.isnan(r_prev)
        rho, t_rho, n = _corr_t(r_prev[ok], r[ok])
        # versión operable: retorno siguiente en la dirección del anterior (ticks)
        cont = (r[ok] * np.sign(r_prev[ok])) / tick
        est = _efecto(cont, ds[ok])
        vr = float(np.nanvar(r) / (h * var1)) if var1 > 0 else np.nan
        m.registrar("1_autocorr", sym, f"rho_h{h}", {"n": n, "efecto": rho, "t": t_rho, "ic_lo": np.nan, "ic_hi": np.nan},
                    "corr", False, f"variance_ratio={vr:.3f}")
        m.registrar("1_autocorr", sym, f"continuacion_h{h}", est, "ticks", True,
                    "ret siguiente × signo del anterior; >0 continuación, <0 reversión")
        filas.append({"h": h, "rho": rho, "t_rho": t_rho, "n": n, "variance_ratio": vr,
                      "continuacion_ticks": est["efecto"], "t_cont": est["t"]})
    m.tablas[f"autocorr_{sym}"] = pd.DataFrame(filas)


def item2_hora_dia_semana(m: Mapa, sym: str, b: pd.DataFrame) -> None:
    idx = pd.DatetimeIndex(b.index)
    df = pd.DataFrame({"dia": idx.normalize(), "hora": idx.hour, "dow": idx.dayofweek,
                       "o": b["open"].to_numpy(float), "c": b["close"].to_numpy(float)})
    g = df[df.hora.between(9, 15)].groupby(["dia", "dow", "hora"])
    hr = (g["c"].last() - g["o"].first()).reset_index().rename(columns={0: "ret"})
    hr["ret_ticks"] = hr["ret"] / m.tick[sym]
    filas = []
    for (dow, hora), gg in hr.groupby(["dow", "hora"]):
        est = _efecto(gg["ret_ticks"].to_numpy(), gg["dia"].to_numpy())
        # operable solo en valor absoluto (se opera en la dirección del signo medio)
        est_abs = dict(est, efecto=abs(est["efecto"]), t=abs(est["t"]) if not np.isnan(est["t"]) else np.nan)
        # operable=False: la dirección se elige después de ver el signo (igual que los deciles del ítem 3)
        m.registrar("2_hora_dow", sym, f"dow{dow}_h{hora}", est_abs, "ticks", False,
                    f"signo medio {'+' if est['efecto'] >= 0 else '-'}; retorno cierre−apertura de la hora; signo ex post")
        filas.append({"dow": dow, "hora_et": hora, "n_dias": est["n"], "ret_medio_ticks": est["efecto"],
                      "t": est["t"], "ic_lo": est["ic_lo"], "ic_hi": est["ic_hi"]})
    m.tablas[f"hora_dow_{sym}"] = pd.DataFrame(filas)


def item3_condicionado(m: Mapa, sym: str, b: pd.DataFrame) -> None:
    c = b["close"].to_numpy(float)
    dia = _dia(b)
    bar = b["bar_del_dia"].to_numpy(int)
    n = len(b)
    tick = m.tick[sym]
    with np.errstate(invalid="ignore", divide="ignore"):
        dist = (c - b["vwap"].to_numpy(float)) / b["vwap_sd"].to_numpy(float)
        # percentil expansivo (causal): cada barra se compara solo con su pasado
        atr_pct = pd.Series(b["atr"].to_numpy(float) / c).expanding(min_periods=200).rank(pct=True).to_numpy()
    ret15 = np.full(n, np.nan)
    ret15[15:] = c[15:] - c[:-15]
    ret15[np.r_[np.zeros(15, bool), dia[15:] != dia[:-15]]] = np.nan
    fut30 = np.full(n, np.nan)
    fut30[:-30] = c[30:] - c[:-30]
    fut30[np.r_[dia[:-30] != dia[30:], np.ones(30, bool)]] = np.nan
    sel = (bar % 30 == 0) & (bar >= 30) & ~np.isnan(fut30)
    variables = {"dist_vwap_sd": dist, "vol_rel": b["vol_rel"].to_numpy(float), "atr_pct": atr_pct, "ret_15m_prev": ret15}
    filas = []
    for nombre, x in variables.items():
        ok = sel & ~np.isnan(x)
        xs, ys, ds = x[ok], fut30[ok] / tick, dia[ok]
        if len(xs) < 50:
            continue
        dec = pd.qcut(pd.Series(xs), 10, labels=False, duplicates="drop").to_numpy()
        for q in range(int(np.nanmax(dec)) + 1):
            mk = dec == q
            est = _efecto(ys[mk], ds[mk])
            est_abs = dict(est, efecto=abs(est["efecto"]), t=abs(est["t"]) if not np.isnan(est["t"]) else np.nan)
            # operable=False: los cortes de decil son ex post (qcut sobre todo el tramo) y el
            # signo se elige después de ver el resultado; sirve para generar hipótesis, no para operar
            m.registrar("3_condicionado", sym, f"{nombre}_decil{q}", est_abs, "ticks", False,
                        f"signo {'+' if est['efecto'] >= 0 else '-'}; ret 30 min siguientes; x medio {xs[mk].mean():.3f}; "
                        "deciles ex post")
            filas.append({"variable": nombre, "decil": q, "x_medio": float(xs[mk].mean()), "n": est["n"],
                          "ret30_ticks": est["efecto"], "t": est["t"], "ic_lo": est["ic_lo"], "ic_hi": est["ic_hi"]})
    m.tablas[f"condicionado_{sym}"] = pd.DataFrame(filas)


def item4_gap(m: Mapa, sym: str, b: pd.DataFrame) -> None:
    idx = pd.DatetimeIndex(b.index)
    df = pd.DataFrame({"dia": idx.normalize(), "m": idx.hour * 60 + idx.minute, "o": b["open"].to_numpy(float),
                       "c": b["close"].to_numpy(float), "pc": b["prev_close"].to_numpy(float)})
    ap = df[df.m == 570].groupby("dia").first()
    c1030 = df[df.m == 629].groupby("dia")["c"].last()
    d = pd.DataFrame({"gap": ap["o"] - ap["pc"], "ret": c1030 - ap["o"]}).dropna()
    tick = m.tick[sym]
    r, t, n = _corr_t(d["gap"].to_numpy(), d["ret"].to_numpy())
    m.registrar("4_gap", sym, "corr_gap_ret1h", {"n": n, "efecto": r, "t": t, "ic_lo": np.nan, "ic_hi": np.nan}, "corr", False)
    est = _efecto((d["ret"] * np.sign(d["gap"])).to_numpy() / tick, d.index.to_numpy())
    m.registrar("4_gap", sym, "ret1h_en_direccion_del_gap", est, "ticks", True, ">0 continuación del gap, <0 cierre del gap")
    for s, nombre in ((1, "gap_up"), (-1, "gap_down")):
        dd = d[np.sign(d["gap"]) == s]
        est = _efecto((dd["ret"] * s).to_numpy() / tick, dd.index.to_numpy())
        m.registrar("4_gap", sym, f"ret1h_{nombre}_en_direccion", est, "ticks", True)
    m.tablas[f"gap_{sym}"] = d.reset_index()


def item5_primera_ultima(m: Mapa, sym: str, b: pd.DataFrame) -> None:
    idx = pd.DatetimeIndex(b.index)
    df = pd.DataFrame({"dia": idx.normalize(), "m": idx.hour * 60 + idx.minute, "o": b["open"].to_numpy(float),
                       "c": b["close"].to_numpy(float)})
    o930 = df[df.m == 570].groupby("dia")["o"].first()
    c959 = df[df.m == 599].groupby("dia")["c"].last()
    o1530 = df[df.m == 930].groupby("dia")["o"].first()
    c1600 = df[df.m >= 959].groupby("dia")["c"].last()
    d = pd.DataFrame({"primera": c959 - o930, "ultima": c1600 - o1530}).dropna()
    r, t, n = _corr_t(d["primera"].to_numpy(), d["ultima"].to_numpy())
    m.registrar("5_primera_ultima", sym, "corr", {"n": n, "efecto": r, "t": t, "ic_lo": np.nan, "ic_hi": np.nan}, "corr", False)
    est = _efecto((d["ultima"] * np.sign(d["primera"])).to_numpy() / m.tick[sym], d.index.to_numpy())
    m.registrar("5_primera_ultima", sym, "ultima_en_direccion_primera", est, "ticks", True)
    m.tablas[f"primera_ultima_{sym}"] = d.reset_index()


def item6_lead_lag(m: Mapa, bars: dict[str, pd.DataFrame]) -> None:
    a, bb = bars["MES"], bars["MNQ"]
    comun = a.index.intersection(bb.index)
    ca, cb = a.loc[comun, "close"].to_numpy(float), bb.loc[comun, "close"].to_numpy(float)
    dia = pd.factorize(pd.DatetimeIndex(comun).normalize())[0]
    ra, rb = np.diff(np.log(ca), prepend=np.nan), np.diff(np.log(cb), prepend=np.nan)
    corte = np.r_[True, dia[1:] != dia[:-1]]
    ra[corte], rb[corte] = np.nan, np.nan
    filas = []
    for k in range(-5, 6):
        # corr(r_MES_t, r_MNQ_{t+k}); k>0: MES adelanta a MNQ
        if k >= 0:
            x, y = ra[:len(ra) - k] if k else ra, rb[k:]
            mismo = dia[:len(dia) - k] == dia[k:] if k else np.ones(len(dia), bool)
        else:
            kk = -k
            x, y = ra[kk:], rb[:len(rb) - kk]
            mismo = dia[kk:] == dia[:len(dia) - kk]
        ok = mismo & ~np.isnan(x) & ~np.isnan(y)
        r, t, n = _corr_t(x[ok], y[ok])
        m.registrar("6_lead_lag", "MES→MNQ" if k >= 0 else "MNQ→MES", f"corr_k{k:+d}",
                    {"n": n, "efecto": r, "t": t, "ic_lo": np.nan, "ic_hi": np.nan}, "corr", False)
        filas.append({"k": k, "corr": r, "t": t, "n": n})
    # versiones operables a k=1: ret 1 min siguiente del otro contrato en la dirección de este (ticks)
    for sym_x, sym_y, rx, ry, cy in (("MES", "MNQ", ra, rb, cb), ("MNQ", "MES", rb, ra, ca)):
        y_pts = np.r_[np.diff(cy), np.nan]           # c_{t+1} − c_t
        mismo = np.r_[dia[1:] == dia[:-1], False]
        ok = mismo & ~np.isnan(rx) & ~np.isnan(y_pts) & (rx != 0)
        est = _efecto((y_pts[ok] * np.sign(rx[ok])) / m.tick[sym_y], dia[ok])
        m.registrar("6_lead_lag", sym_y, f"ret1m_{sym_y}_en_direccion_{sym_x}_k1", est, "ticks", True,
                    f"señal: retorno de 1 min de {sym_x}; se opera {sym_y} el minuto siguiente")
    m.tablas["lead_lag"] = pd.DataFrame(filas)


def item7_extremos(m: Mapa, sym: str, b: pd.DataFrame) -> None:
    c = b["close"].to_numpy(float)
    dia = _dia(b)
    n = len(b)
    r5 = np.full(n, np.nan)
    r5[5:] = c[5:] - c[:-5]
    r5[np.r_[np.zeros(5, bool), dia[5:] != dia[:-5]]] = np.nan
    sigma = pd.Series(r5).groupby(dia).transform(lambda s: s.rolling(60, min_periods=30).std().shift(1)).to_numpy()
    fut15 = np.full(n, np.nan)
    fut15[:-15] = c[15:] - c[:-15]
    fut15[np.r_[dia[:-15] != dia[15:], np.ones(15, bool)]] = np.nan
    with np.errstate(invalid="ignore"):
        ext = (np.abs(r5) > 2 * sigma) & ~np.isnan(fut15)
    # evitar solapamiento: un evento cada 15 barras como mucho
    pos = np.flatnonzero(ext)
    keep, ultimo = [], -100
    for p in pos:
        if p - ultimo >= 15:
            keep.append(p)
            ultimo = p
    keep = np.array(keep, dtype=int)
    for s, nombre in ((1, "subida"), (-1, "bajada")):
        k = keep[np.sign(r5[keep]) == s]
        est = _efecto((fut15[k] * s) / m.tick[sym], dia[k])
        m.registrar("7_extremos", sym, f"ret15_tras_{nombre}_2sigma_en_direccion", est, "ticks", True,
                    ">0 continuación, <0 reversión")
    m.tablas[f"extremos_{sym}"] = pd.DataFrame({"idx": keep, "r5": r5[keep], "fut15": fut15[keep]})


# ------------------------------------------------------------------ main --
def correr(archivos: dict[str, str | Path], out: str | Path, c: Config | None = None,
           hasta: str = HASTA_EXPLORACION, comando: str = "hermes explorar",
           forzar_holdout: bool = False) -> pd.DataFrame:
    c = c or cfg()
    if pd.Timestamp(hasta) > pd.Timestamp(HASTA_EXPLORACION) and not forzar_holdout:
        raise ValueError(f"--hasta {hasta} invade el tramo de confirmación (> {HASTA_EXPLORACION}), que es "
                         "intocable por pre-registro. Si de verdad corresponde, usa --forzar-holdout y "
                         "regístralo en state/edge-log.md.")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    m = Mapa(c)
    bars = {}
    info = {}
    rth = (c.hermes["rth_inicio"], c.hermes["rth_fin"])
    for sym, path in archivos.items():
        exclus = D.leer_exclusiones(c.ruta("exclusiones"), path)
        b = D.preparar(path, exclus, c.ruta("cache"), rth=rth)
        b = b.loc[: pd.Timestamp(hasta, tz=D.TZ) + pd.Timedelta(days=1)]
        if len(b) == 0:
            raise ValueError(f"[{sym}] no hay barras hasta {hasta}")
        bars[sym] = b
        info[sym] = {"barras": int(len(b)), "desde": str(b.index[0].date()), "hasta": str(b.index[-1].date()),
                     "dias": int(pd.DatetimeIndex(b.index).normalize().nunique())}
        log.info(f"[{sym}] exploración {info[sym]}")
        item1_autocorrelacion(m, sym, b)
        item2_hora_dia_semana(m, sym, b)
        item3_condicionado(m, sym, b)
        item4_gap(m, sym, b)
        item5_primera_ultima(m, sym, b)
        item7_extremos(m, sym, b)
        log.info(f"[{sym}] ítems 1-5,7 listos ({time.time()-t0:.0f}s)")
    if {"MES", "MNQ"} <= set(bars):
        item6_lead_lag(m, bars)

    for k, t in m.tablas.items():
        t.to_csv(out / f"{k}.csv", index=False)
    res = pd.DataFrame(m.filas)
    res["abs_t"] = res["t"].abs()
    res = res.sort_values("abs_t", ascending=False).drop(columns="abs_t")
    res.to_csv(out / "resumen.csv", index=False)
    n_pruebas = len(res)
    cand = res[res.candidata]
    extra = {"tramo_exploracion_hasta": hasta, "holdout_forzado": bool(forzar_holdout), "datos": info, "n_pruebas": n_pruebas,
             "umbral_t": T_UMBRAL, "umbral_ticks_neto": TICKS_UMBRAL,
             "costo_rt_ticks_1_contrato": m.costo_ticks, "candidatas": int(len(cand)),
             "duracion_s": round(time.time() - t0, 1)}
    (out / "resumen.json").write_text(json.dumps(extra, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    manifiesto.escribir(out, comando, {"archivos": {k: str(v) for k, v in archivos.items()}, "hasta": hasta},
                        datos=archivos, semillas={"bootstrap": 0}, extra=extra)
    pd.set_option("display.width", 220)
    print(f"\n=== MAPA DE ANOMALÍAS (exploración hasta {hasta}) · {n_pruebas} pruebas ===")
    print(res.head(25)[["item", "contrato", "prueba", "n", "efecto", "unidad", "t", "efecto_neto_ticks", "candidata"]]
          .to_string(index=False, float_format=lambda x: f"{x:,.3f}"))
    print(f"\nCandidatas (|t| ≥ {T_UMBRAL} y neto ≥ {TICKS_UMBRAL} tick): {len(cand)}")
    if len(cand):
        print(cand[["item", "contrato", "prueba", "n", "efecto", "t", "efecto_neto_ticks", "nota"]].to_string(index=False, float_format=lambda x: f"{x:,.3f}"))
    print(f"\nTodo en {out}/  ({time.time()-t0:.0f}s)")
    return res
