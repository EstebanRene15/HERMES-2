"""
Hermes — multiactivo/indicadores.py
Fase 4 (state/edge-log.md, PRE-REGISTRO 2026-10-29, commit 799c8e2): filtros de indicadores H28–H37 sobre las
señales de los 4 bots, con el mismo código de señales (estrategias.py), el mismo simulador y los mismos costos de la
Fase 2 (backtest.py).

  F1 EMA50 · F2 EMA200 · F3 SMA20 diaria · F4 RSI a favor · F5 RSI sin agotamiento · F6 ADX > 20 · F7 MACD
  F8 rango estrecho · F9 rango amplio · F10 VWAP (solo ORB)      →  V = 39 celdas (F1–F9 × 4 bots + F10 × 3)

Definiciones = las del MT5, para que el gráfico muestre lo que se probó: EMA α = 2/(n+1); RSI y ADX de Wilder
(suavizado 1/n; el "ADX Wilder" del MT5); MACD = EMA12 − EMA26 con señal SMA9; ATR = media simple del rango
verdadero. Todo se calcula con barras cerradas hasta la barra de señal (sin mirar adelante).

El piloto usa SOLO la exploración. El holdout se abre solo para las candidatas del piloto (Šidák sobre ellas).
`lectura()` es lo que usan los bots en vivo: valores de los indicadores y si cada filtro habría dejado operar.
Salidas en output/multiactivo/indicadores/ (mt5.json lo lee el panel del indicador Hermes del MT5).
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from ..config import RAIZ
from ..log import get
from . import datos as MD
from .backtest import PUERTA, metricas, piloto_pasa, simular
from .estrategias import atr, dia_operativo, dias_fomc, senales

log = get("multiactivo.indicadores")

ET = MD.ET
SALIDA = RAIZ / "output" / "multiactivo" / "indicadores"
DESDE = {"NQ": "2019-05-06", "ES": "2019-05-06", "XAU": "2022-08-15", "EUR": "2022-10-31"}
BOTS = {"nq_orb": ("H18", "NQ", {"rr": 2.0}), "es_orb": ("H18", "ES", {"rr": 2.0}),
        "xau_asia": ("H20", "XAU", {}), "eur_orb": ("H18", "EUR", {"rr": 2.0})}


# --------------------------------------------------------- indicadores --
def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    sube, baja = _wilder(d.clip(lower=0), n), _wilder(-d.clip(upper=0), n)
    return 100 - 100 / (1 + sube / baja.replace(0.0, np.nan))


def adx_wilder(df: pd.DataFrame, n: int = 14) -> pd.Series:
    hi, lo, cl = df["high"], df["low"], df["close"]
    pc = cl.shift(1)
    sube, baja = hi.diff().clip(lower=0), (-lo.diff()).clip(lower=0)
    pdm = sube.where(sube > baja, 0.0)
    ndm = baja.where(baja > sube, 0.0)
    tr = pd.concat([hi - lo, (hi - pc).abs(), (lo - pc).abs()], axis=1).max(axis=1)
    rtr = _wilder(tr, n).replace(0.0, np.nan)
    pdi, ndi = 100 * _wilder(pdm, n) / rtr, 100 * _wilder(ndm, n) / rtr
    dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0.0, np.nan)
    return _wilder(dx, n)


def macd(close: pd.Series, rapida: int = 12, lenta: int = 26, senal: int = 9) -> tuple[pd.Series, pd.Series]:
    principal = ema(close, rapida) - ema(close, lenta)
    return principal, principal.rolling(senal, min_periods=senal).mean()


def sma_diaria(df: pd.DataFrame, n: int = 20) -> pd.Series:
    """Media de los cierres de los n últimos días operativos completos (18:00 → 17:00 ET), por barra."""
    dop = pd.Series(dia_operativo(df.index), index=df.index)
    diario = df["close"].groupby(dop.to_numpy()).last()
    media = diario.rolling(n, min_periods=n).mean().shift(1)
    return pd.Series(media.reindex(dop.to_numpy()).to_numpy(), index=df.index)


def vwap_sesion(df: pd.DataFrame) -> pd.Series:
    """VWAP anclado a las 18:00 ET (inicio del día operativo), precio típico por volumen."""
    dop = dia_operativo(df.index)
    v = df["volume"].astype(float).where(df["volume"] > 0)
    tp = (df["high"] + df["low"] + df["close"]) / 3
    num = (tp * v).fillna(0.0).groupby(dop).cumsum()
    den = v.fillna(0.0).groupby(dop).cumsum()
    return num / den.replace(0.0, np.nan)


def rango_referencia(df: pd.DataFrame, hipotesis: str, n: int = 20) -> tuple[pd.Series, pd.Series]:
    """H18: rango de la barra 09:30 del día (en todas las barras de ese día desde que existe).
    H20: ATR(14) en la barra 18:00. Mediana de los n días anteriores (solo pasado)."""
    m = df.index.hour * 60 + df.index.minute
    if hipotesis == "H18":
        sel = m == 9 * 60 + 30
        clave = pd.Series(df.index.date, index=df.index)
        valor = (df["high"] - df["low"])[sel]
    else:
        sel = m == 18 * 60
        clave = pd.Series(dia_operativo(df.index), index=df.index)
        valor = atr(df)[sel]
    porfecha = pd.Series(valor.to_numpy(), index=clave[sel].to_numpy())
    porfecha = porfecha[~porfecha.index.duplicated(keep="last")]
    mediana = porfecha.shift(1).rolling(n, min_periods=n).median()
    ref = pd.Series(porfecha.reindex(clave.to_numpy()).to_numpy(), index=df.index)
    med = pd.Series(mediana.reindex(clave.to_numpy()).to_numpy(), index=df.index)
    if hipotesis == "H18":                   # el rango de las 09:30 se conoce al cierre de esa barra, no antes
        antes = m < 9 * 60 + 30
        ref[antes], med[antes] = np.nan, np.nan
    else:
        ref[~sel], med[~sel] = np.nan, np.nan
    return ref, med


def tabla(df: pd.DataFrame, hipotesis: str) -> pd.DataFrame:
    c = df["close"]
    t = pd.DataFrame(index=df.index)
    t["cierre"] = c
    t["ema50"], t["ema200"] = ema(c, 50), ema(c, 200)
    t["sma20d"] = sma_diaria(df)
    t["rsi"] = rsi(c)
    t["adx"] = adx_wilder(df)
    t["macd"], t["macd_senal"] = macd(c)
    t["vwap"] = vwap_sesion(df) if "volume" in df else np.nan
    t["rango"], t["rango_mediana"] = rango_referencia(df, hipotesis)
    return t


# --------------------------------------------------------------- filtros --
def _pos(x: float) -> bool:
    return bool(x > 0) if not (x is None or math.isnan(x)) else False


def _no_mayor(a: float, b: float) -> bool:
    return bool(a <= b) if not (math.isnan(a) or math.isnan(b)) else False


FILTROS = {
    "F1": ("H28", "EMA50 a favor", lambda f, d: _pos(d * (f["cierre"] - f["ema50"]))),
    "F2": ("H29", "EMA200 a favor", lambda f, d: _pos(d * (f["cierre"] - f["ema200"]))),
    "F3": ("H30", "tendencia diaria (SMA20) a favor", lambda f, d: _pos(d * (f["cierre"] - f["sma20d"]))),
    "F4": ("H31", "RSI14 a favor (> 50 largo, < 50 corto)", lambda f, d: _pos(d * (f["rsi"] - 50))),
    "F5": ("H32", "RSI14 sin agotamiento (< 70 largo, > 30 corto)",
           lambda f, d: _pos(70 - f["rsi"]) if d > 0 else _pos(f["rsi"] - 30)),
    "F6": ("H33", "ADX14 Wilder > 20", lambda f, d: _pos(f["adx"] - 20)),
    "F7": ("H34", "MACD 12/26/9 a favor", lambda f, d: _pos(d * (f["macd"] - f["macd_senal"]))),
    "F8": ("H35", "rango estrecho (≤ mediana 20 días)", lambda f, d: _no_mayor(f["rango"], f["rango_mediana"])),
    "F9": ("H36", "rango amplio (> mediana 20 días)", lambda f, d: _pos(f["rango"] - f["rango_mediana"])),
    "F10": ("H37", "VWAP de sesión a favor", lambda f, d: _pos(d * (f["cierre"] - f["vwap"]))),
}


def filtros_de(hipotesis: str) -> list[str]:
    return [k for k in FILTROS if not (k == "F10" and hipotesis != "H18")]


def celdas() -> list[tuple[str, str]]:
    """[(bot, filtro)] — exactamente las 39 pre-registradas."""
    return [(b, f) for b, (h, _, _) in BOTS.items() for f in filtros_de(h)]


V = len(celdas())


def lectura(df: pd.DataFrame, hipotesis: str, i: int = -1, direccion: int | None = None) -> dict:
    """Indicadores en la barra i (cerrada) y, con dirección, si cada filtro habría dejado operar. Lo usan los bots."""
    t = tabla(df, hipotesis)
    f = t.iloc[i]
    out = {"barra_et": str(t.index[i]), **{k: (None if pd.isna(v) else round(float(v), 6)) for k, v in f.items()}}
    if direccion:
        out["filtros"] = {k: {"hipotesis": FILTROS[k][0], "nombre": FILTROS[k][1], "deja": bool(FILTROS[k][2](f, direccion))}
                          for k in filtros_de(hipotesis)}
    return out


def estado_vivo(df: pd.DataFrame, hipotesis: str) -> dict:
    """Última barra cerrada: valores y qué filtros dejarían operar en largo y en corto (H20 solo es largo)."""
    t = tabla(df, hipotesis)
    f = t.iloc[-1]
    out = {"barra_et": str(t.index[-1]), **{k: (None if pd.isna(v) else round(float(v), 6)) for k, v in f.items()}}
    for nombre, d in (("largo", +1), ("corto", -1)):
        if d < 0 and hipotesis == "H20":
            continue
        out[nombre] = {k: bool(FILTROS[k][2](f, d)) for k in filtros_de(hipotesis)}
    return out


# ----------------------------------------------------------- evaluación --
def _params(hipotesis: str, params: dict) -> dict:
    p = dict(params)
    if hipotesis == "H18":
        p["fomc"] = dias_fomc(RAIZ)          # la operativa vigente: H18 sale 13:45 los días de FOMC (rules-changed 2026-10-28)
    return p


def evaluar(df: pd.DataFrame, bot: str, desde: str, hasta: str | None = None, filtros: list[str] | None = None,
            v_total: int = V) -> dict:
    """Señales del bot en [desde, hasta] (indicadores con todo el histórico previo como calentamiento), base y
    cada filtro: operaciones que deja y que quita."""
    h, ins, params = BOTS[bot]
    t = tabla(df, h)
    ini = pd.Timestamp(desde, tz=ET)
    fin = pd.Timestamp(hasta, tz=ET) + pd.Timedelta(days=1) if hasta else None
    ents = [e for e in senales(h, df, _params(h, params))
            if df.index[e.i] >= ini and (fin is None or df.index[e.i] < fin)]
    filas = t.iloc[[e.i for e in ents]]
    base = simular(df, ents)
    out = {"bot": bot, "hipotesis": h, "instrumento": ins, "desde": desde, "hasta": hasta or str(df.index[-1])[:10],
           "senales": len(ents), "base": _limpio(metricas(base, 1)), "filtros": {}, "_ops": {"base": base}}
    for k in filtros or filtros_de(h):
        deja = [bool(FILTROS[k][2](filas.iloc[j], e.direccion)) for j, e in enumerate(ents)]
        si = simular(df, [e for e, ok in zip(ents, deja) if ok])
        no = simular(df, [e for e, ok in zip(ents, deja) if not ok])
        m = metricas(si, v_total)
        rs, rn = np.array([o.r_base for o in si]), np.array([o.r_base for o in no])
        dif = {"dif_R": None, "p_dif": None}
        if len(rs) > 2 and len(rn) > 2:
            dif = {"dif_R": float(rs.mean() - rn.mean()),
                   "p_dif": float(stats.ttest_ind(rs, rn, equal_var=False).pvalue)}
        out["filtros"][k] = {"hipotesis": FILTROS[k][0], "nombre": FILTROS[k][1], **_limpio(m),
                             "n_quitadas": len(no), "exp_quitadas": float(rn.mean()) if len(rn) else None, **dif,
                             "piloto": bool(m["n"] and piloto_pasa(m))}
        out["_ops"][k] = si
    return out


def _limpio(m: dict) -> dict:
    return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in m.items()}


def _exploracion(ins: str) -> pd.DataFrame:
    return MD.exploracion(ins)


def _holdout_completo(ins: str) -> pd.DataFrame:
    """CFD completo con spread: el tramo previo al holdout solo calienta los indicadores, no da resultados."""
    return MD.con_spread(MD.cfd(ins), ins)


def correr(carpeta: Path | None = None, abrir_holdout: bool = True, exploracion_fn=None, holdout_fn=None) -> dict:
    carpeta = Path(carpeta) if carpeta else SALIDA
    carpeta.mkdir(parents=True, exist_ok=True)
    exploracion_fn = exploracion_fn or _exploracion
    holdout_fn = holdout_fn or _holdout_completo
    res = {"fase": "Fase 4 indicadores (pre-registro 2026-10-29, commit 799c8e2)", "variantes": V,
           "costos": {"base_x_spread": 1.2, "estres_x_spread": 2.0}, "fomc_1345": True, "bots": {}, "candidatas": [],
           "holdout": []}
    for bot, (h, ins, _) in BOTS.items():
        df = exploracion_fn(ins)
        r = evaluar(df, bot, DESDE[ins], MD.INSTRUMENTOS[ins].exploracion_hasta)
        ops = r.pop("_ops")
        res["bots"][bot] = r
        for k, f in r["filtros"].items():
            log.info(f"{bot} {k}: n={f['n']} exp={f['exp_base']} estrés={f['exp_estres']} p={f['p']} piloto={f['piloto']}")
            if f["piloto"]:
                res["candidatas"].append([bot, k])
        pd.DataFrame([asdict(o) for o in ops["base"]]).to_csv(carpeta / f"ops_exploracion_{bot}_base.csv", index=False)
    k_cand = len(res["candidatas"])
    if abrir_holdout and k_cand:
        cache: dict[str, pd.DataFrame] = {}
        for bot, k in res["candidatas"]:
            h, ins, _ = BOTS[bot]
            if ins not in cache:
                cache[ins] = holdout_fn(ins)
            r = evaluar(cache[ins], bot, MD.INSTRUMENTOS[ins].holdout_desde, None, [k], v_total=k_cand)
            f = r["filtros"][k]
            pasa = bool(f["n"] >= PUERTA["n_min"] and (f["exp_base"] or 0) > 0 and (f["exp_estres"] or 0) > 0
                        and f["p_sidak"] is not None and f["p_sidak"] < PUERTA["p_max"])
            res["holdout"].append({"bot": bot, "filtro": k, "desde": r["desde"], "hasta": r["hasta"], "base_holdout": r["base"],
                                   **{x: f[x] for x in ("n", "exp_base", "exp_estres", "p", "p_sidak", "acierto")},
                                   "candidatas_k": k_cand, "veredicto": "PASA" if pasa else "NO PASA"})
            pd.DataFrame([asdict(o) for o in r["_ops"][k]]).to_csv(carpeta / f"ops_holdout_{bot}_{k}.csv", index=False)
    res["aplicar"] = aplicar(res)
    (carpeta / "resultados.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    filas = [{"bot": b, "filtro": k, **{x: f.get(x) for x in ("hipotesis", "nombre", "n", "exp_base", "exp_estres", "p",
                                                             "p_sidak", "acierto", "dif_R", "p_dif", "piloto")}}
             for b, r in res["bots"].items() for k, f in r["filtros"].items()]
    pd.DataFrame(filas).to_csv(carpeta / "exploracion.csv", index=False)
    (carpeta / "mt5.json").write_text(json.dumps(para_mt5(res), ensure_ascii=False, indent=1), encoding="utf-8")
    (carpeta / "resumen.md").write_text(resumen_md(res), encoding="utf-8")
    return res


def aplicar(res: dict) -> dict:
    """Regla fijada antes de correr: por bot, el filtro que pasó la puerta (si varios, el de mayor expectancy en
    estrés en exploración). Sin filtros aprobados → {} y los bots no cambian."""
    out = {}
    for bot in BOTS:
        ok = [x["filtro"] for x in res["holdout"] if x["bot"] == bot and x["veredicto"] == "PASA"]
        if ok:
            out[bot] = max(ok, key=lambda k: res["bots"][bot]["filtros"][k]["exp_estres"])
    return out


def mejor_exploracion(r: dict) -> str | None:
    fs = {k: f for k, f in r["filtros"].items() if f["n"] and f["exp_estres"] is not None}
    return max(fs, key=lambda k: fs[k]["exp_estres"]) if fs else None


def para_mt5(res: dict) -> dict:
    """Lo que muestra el panel del indicador Hermes en cada gráfico del MT5."""
    out = {"fase": res["fase"], "variantes": res["variantes"], "aplicados": res["aplicar"], "bots": {}}
    for bot, r in res["bots"].items():
        mejor = mejor_exploracion(r)
        ho = {x["filtro"]: x for x in res["holdout"] if x["bot"] == bot}
        out["bots"][bot] = {
            "simbolo": MD.INSTRUMENTOS[r["instrumento"]].simbolo_mt5, "hipotesis": r["hipotesis"],
            "base": {k: r["base"].get(k) for k in ("n", "exp_base", "exp_estres", "p")},
            "mejor": mejor, "aplicado": res["aplicar"].get(bot),
            "filtros": {k: {"nombre": f["nombre"], "n": f["n"], "exp_estres": f["exp_estres"], "p_sidak": f["p_sidak"],
                            "piloto": f["piloto"], "holdout": ho.get(k, {}).get("veredicto")}
                        for k, f in r["filtros"].items()}}
    return out


def _fmt(x, d=3):
    return "—" if x is None else f"{x:+.{d}f}"


def _p(x, d=3):
    return "—" if x is None else f"{x:.{d}f}"


def resumen_md(res: dict) -> str:
    L = [f"# Fase 4 — filtros de indicadores sobre los 4 bots ({res['variantes']} variantes)", "",
         "Pre-registro: state/edge-log.md 2026-10-29 (commit 799c8e2). Exploración solamente salvo candidatas.",
         "H18 con la salida de las 13:45 los días de FOMC (operativa vigente). Costos base 1,2 × spread, estrés 2,0 ×.", ""]
    for bot, r in res["bots"].items():
        b = r["base"]
        L += [f"## {bot} ({r['hipotesis']} · {r['instrumento']} · {r['desde']} → {r['hasta']})", "",
              f"Sin filtro: n {b['n']}, R base {_fmt(b['exp_base'])}, estrés {_fmt(b['exp_estres'])}, p {_p(b['p'])}.", "",
              "| Filtro | n | R base | R estrés | p | p Šidák | dejadas − quitadas (p) | piloto |",
              "|---|---|---|---|---|---|---|---|"]
        for k, f in r["filtros"].items():
            L.append(f"| {k} {f['nombre']} | {f['n']} | {_fmt(f['exp_base'])} | {_fmt(f['exp_estres'])} | {_p(f['p'])} | "
                     f"{_p(f['p_sidak'])} | {_fmt(f['dif_R'])} ({_p(f['p_dif'], 2)}) | {'sí' if f['piloto'] else 'no'} |")
        L += ["", f"Mejor en exploración (mayor R en estrés): {mejor_exploracion(r)}. Sin puerta no es evidencia.", ""]
    L += [f"## Holdout ({len(res['candidatas'])} candidatas)", ""]
    if res["holdout"]:
        for x in res["holdout"]:
            L.append(f"- {x['bot']} {x['filtro']}: n {x['n']}, R base {_fmt(x['exp_base'])}, estrés {_fmt(x['exp_estres'])}, "
                     f"p Šidák {x['p_sidak']}: **{x['veredicto']}**")
    else:
        L.append("- Ninguna candidata: el holdout no se abrió.")
    L += ["", f"## Aplicación: {res['aplicar'] or 'ningún filtro pasa: los bots no cambian su decisión (regla 5).'}", ""]
    return "\n".join(L)
