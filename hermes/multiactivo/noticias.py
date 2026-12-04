"""
Hermes — multiactivo/noticias.py
Fase 3 (state/edge-log.md, PRE-REGISTRO 2026-10-28, commit 85e7e34): cómo se mueven NQ, ES, XAU y EUR con los datos
de impacto alto y medio, y las pruebas H23–H27.

  E1  estudio de eventos por código × instrumento (contrato C.3 → estudio_eventos.json, lo lee hermes/conocimiento.py)
  E2  mapas de calor (contrato C.4, hermes/multiactivo/noticias_mapas.py)
  E3  bots en días de evento: operaciones archivadas de la exploración (descriptivo)
  H23 riesgo: H18 abierta al FOMC (dispersión de ΔR después de las 13:45, Brown-Forsythe de una cola)
  H24 ejecución: entrar a las 10:02 en vez de las 10:00 en días de dato a las 10:00 (TOST ±0,03 R)
  H25 deriva previa al ISM (binomial de una cola, Šidák sobre 2)
  H26 ventaja: H18 rr 2,0 solo en días con CPI, NFP, RETAIL o GDP_ADV a las 08:30 (precondición de rango y costo)
  H27 ventaja: continuación de la reacción a los datos de EE. UU. de las 08:30 y las 10:00 (precondición de persistencia)

Lo descriptivo y los pilotos usan SOLO la exploración. El holdout se abre solo para H23 si se confirma en la
exploración y para las celdas de ventaja que pasan su piloto (Šidák sobre las candidatas). Spread del CFD: todo su
histórico, porque es costo y no retorno (regla B.2 de la especificación v2.1).

Precio en el instante t: cierre de la última barra que termina a más tardar en t (1 minuto en NQ/ES, con hasta 10 min
de tolerancia; M15 exacto en XAU/EUR). Salidas en output/multiactivo/noticias/.
"""

from __future__ import annotations

import hashlib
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
from .estrategias import Entrada, dia_operativo, senales

log = get("multiactivo.noticias")

ET = MD.ET
SALIDA = RAIZ / "output" / "multiactivo" / "noticias"
CALENDARIO = RAIZ / "datos" / "calendario" / "eventos_macro.csv"
FASE2 = RAIZ / "output" / "multiactivo" / "fase2"
INSTRUMENTOS = ("NQ", "ES", "XAU", "EUR")
DESDE = {"NQ": "2019-05-06", "ES": "2019-05-06", "XAU": "2022-08-15", "EUR": "2022-10-31"}   # EUR M15 real: 2022-10-31
FUENTE = {"NQ": "MNQ 1m (Databento)", "ES": "MES 1m (Databento)", "XAU": "CFD XAUUSD M15", "EUR": "CFD EURUSD M15"}
BOTS = {"nq_orb": ("H18", "NQ", "rr2p0", "H18 rr2.0"), "es_orb": ("H18", "ES", "rr2p0", "H18 rr2.0"),
        "xau_asia": ("H20", "XAU", "base", "H20"), "eur_orb": ("H18", "EUR", "rr2p0", "H18 rr2.0")}
V_VENTAJA = 6                       # H26 (NQ, ES) + H27 (NQ, ES, XAU, EUR); se cuentan aunque falle una precondición
LIBRE_MIN = 60                      # día "normal" a la hora T: ningún evento del calendario a ±60 min de T ese día
H24_EVENTOS = {"ISM_MFG", "ISM_SRV", "JOLTS", "UMICH", "PCE"}
H25_EVENTOS = {"ISM_MFG", "ISM_SRV"}
H26_EVENTOS = {"CPI", "NFP", "RETAIL", "GDP_ADV"}
H27_HORAS = ("08:30", "10:00")
TOST = 0.03
MAX_MUESTRAS = 400
SEMILLA = 20261028
M1, M15 = pd.Timedelta(minutes=1), pd.Timedelta(minutes=15)


# ---------------------------------------------------------------- calendario --
def _localizar(fechas, hhmm) -> pd.DatetimeIndex:
    """'YYYY-MM-DD' + 'HH:MM' (una hora o una por fecha) → instantes ET (NaT si la hora no existe ese día)."""
    horas = [hhmm] * len(fechas) if isinstance(hhmm, str) else list(hhmm)
    if not len(fechas):
        return pd.DatetimeIndex([], tz=ET)
    crudo = pd.DatetimeIndex(pd.to_datetime([f"{f} {h}" for f, h in zip(fechas, horas)]))
    return crudo.tz_localize(ET, ambiguous="NaT", nonexistent="NaT")


def calendario(p: Path | None = None, todo: bool = False) -> pd.DataFrame:
    """datos/calendario/eventos_macro.csv con ts (ET) y minuto del día. Sin las filas "no programada" salvo `todo`
    (que sirve para marcar días ocupados: un día con una reunión de emergencia tampoco es normal)."""
    d = pd.read_csv(p or CALENDARIO, dtype=str, keep_default_na=False)
    if not todo:
        d = d[~d["nota"].str.contains("no programada", case=False)]
    d = d.reset_index(drop=True)
    d["ts"] = _localizar(d["fecha"].tolist(), d["hora_et"].tolist())
    d = d[d["ts"].notna()].reset_index(drop=True)
    d["minuto"] = d["ts"].dt.hour * 60 + d["ts"].dt.minute
    return d


def ocupados(cal_todo: pd.DataFrame) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for f, m in zip(cal_todo["fecha"], cal_todo["minuto"]):
        out.setdefault(str(f), []).append(int(m))
    return out


def _libre(fecha: str, minuto: int, ocup: dict, ventana: int = LIBRE_MIN) -> bool:
    return not any(abs(m - minuto) <= ventana for m in ocup.get(fecha, ()))


def _mueve(cal: pd.DataFrame, ins: str) -> pd.Series:
    return cal["instrumentos"].str.split(";").apply(lambda xs: ins in xs)


# --------------------------------------------------------------------- datos --
def exploracion_15m(ins: str) -> pd.DataFrame:
    """Exploración a 15 min con spread (futuros agregados en NQ/ES, CFD en XAU/EUR)."""
    df = MD.exploracion(ins)
    return df[df.index >= pd.Timestamp(DESDE[ins], tz=ET)]


def exploracion_1m(ins: str) -> pd.DataFrame | None:
    """Futuros de 1 minuto de la exploración (solo NQ, ES)."""
    i = MD.INSTRUMENTOS[ins]
    if not i.futuro:
        return None
    from ..core import data as D
    df = D.cargar_csv(RAIZ / i.futuro)
    fin = pd.Timestamp(i.exploracion_hasta, tz=ET) + pd.Timedelta(days=1)
    return df[(df.index >= pd.Timestamp(DESDE[ins], tz=ET)) & (df.index < fin)]


def spread_cfd(ins: str) -> pd.Series:
    """Spread de las barras M15 del CFD en todo su histórico (costo, no retorno)."""
    s = MD.cfd(ins)["spread"]
    return s[s > 0]


def resolucion(df: pd.DataFrame) -> tuple[pd.Timedelta, pd.Timedelta]:
    """(paso, tolerancia) del precio en un instante: 1 minuto con 10 min de tolerancia, o M15 exacto."""
    paso = pd.Series(df.index[:2000]).diff().median() if len(df) > 1 else M15
    return (M1, pd.Timedelta(minutes=10)) if paso <= pd.Timedelta(minutes=2) else (M15, pd.Timedelta(0))


def precios_en(df: pd.DataFrame, ts, paso: pd.Timedelta, tol: pd.Timedelta) -> np.ndarray:
    """Precio en cada instante: cierre de la última barra que empieza ≤ t − paso (es decir, que ya terminó en t),
    si empezó a más tardar `tol` antes de lo esperado; si no, NaN."""
    ts = pd.DatetimeIndex(ts)
    out = np.full(len(ts), np.nan)
    if not len(df) or not len(ts):
        return out
    q = ts - paso
    k = df.index.searchsorted(q, side="right") - 1
    kk = np.clip(k, 0, None)
    ok = (k >= 0) & np.asarray(df.index[kk] >= (q - tol)) & np.asarray(~ts.isna())
    out[ok] = df["close"].to_numpy()[kk[ok]]
    return out


def medidas(df: pd.DataFrame, ts) -> pd.DataFrame:
    """Para cada instante t: |mov| % a 15 y 60 min, reacción 0→15, tramo 15→60 y deriva previa −30→0."""
    ts = pd.DatetimeIndex(ts)
    paso, tol = resolucion(df)
    p0, p15, p60, pm30 = (precios_en(df, ts + pd.Timedelta(minutes=m), paso, tol) for m in (0, 15, 60, -30))
    with np.errstate(invalid="ignore", divide="ignore"):
        return pd.DataFrame({"mov15": np.abs(p15 / p0 - 1) * 100, "mov60": np.abs(p60 / p0 - 1) * 100,
                             "r015": p15 - p0, "r1560": p60 - p15, "pre": p0 - pm30}, index=ts)


def fechas_habiles(df: pd.DataFrame) -> list[str]:
    d = pd.DatetimeIndex(df.index)
    f = pd.unique(d[d.dayofweek < 5].strftime("%Y-%m-%d"))
    return sorted(f)


# ------------------------------------------------------------ estadística --
def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if n <= 0:
        return None
    p = k / n
    c = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    m = (p + z * z / (2 * n)) / (1 + z * z / n)
    return [round(m - c, 4), round(m + c, 4)]


def _q(x) -> dict:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if not len(x):
        return {"p50": None, "p80": None, "p90": None}
    return {k: round(float(np.percentile(x, q)), 4) for k, q in (("p50", 50), ("p80", 80), ("p90", 90))}


def _mediana(x) -> float | None:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    return float(np.median(x)) if len(x) else None


def _ratio(a, b) -> float | None:
    return round(a / b, 3) if a is not None and b not in (None, 0) else None


def _ic_ratio(ev, base_mediana, n_boot: int = 1000) -> list[float] | None:
    """IC 95 % bootstrap del cociente mediana(evento) / mediana(normal); la mediana normal (n grande) queda fija."""
    ev = np.asarray(ev, dtype=float)
    ev = ev[~np.isnan(ev)]
    if len(ev) < 5 or not base_mediana:
        return None
    rng = np.random.default_rng(SEMILLA)
    meds = np.median(rng.choice(ev, size=(n_boot, len(ev)), replace=True), axis=1) / base_mediana
    return [round(float(np.percentile(meds, 2.5)), 3), round(float(np.percentile(meds, 97.5)), 3)]


def coincidencia(a, b) -> dict:
    """P(signo(a) = signo(b)) sin ceros, con Wilson y binomial de una cola (> 0,5)."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    ok = ~np.isnan(a) & ~np.isnan(b) & (a != 0) & (b != 0)
    n = int(ok.sum())
    if not n:
        return {"n": 0, "p": None, "ic95": None, "p_binomial": None}
    k = int((np.sign(a[ok]) == np.sign(b[ok])).sum())
    return {"n": n, "p": round(k / n, 4), "ic95": wilson(k, n),
            "p_binomial": float(stats.binomtest(k, n, 0.5, alternative="greater").pvalue)}


def stats_r(rb, re=None) -> dict:
    rb = np.asarray(rb, dtype=float)
    n = len(rb)
    if not n:
        return {"n": 0, "exp_base": None, "exp_estres": None, "acierto": None, "ic95_base": None}
    se = rb.std(ddof=1) / math.sqrt(n) if n > 1 else float("nan")
    t = stats.t.ppf(0.975, n - 1) if n > 1 else float("nan")
    return {"n": n, "exp_base": round(float(rb.mean()), 4),
            "exp_estres": None if re is None else round(float(np.mean(re)), 4),
            "acierto": round(float((rb > 0).mean()), 4),
            "ic95_base": None if n < 3 else [round(float(rb.mean() - t * se), 4), round(float(rb.mean() + t * se), 4)]}


# ------------------------------------------------------------- E1 estudio --
class Normales:
    """Distribución "normal" por instrumento y hora: misma hora, días hábiles sin ningún evento a ±60 min."""

    def __init__(self, df: pd.DataFrame, ocup: dict):
        self.df, self.ocup, self.fechas, self._cache = df, ocup, fechas_habiles(df), {}

    def a_las(self, hhmm: str) -> pd.DataFrame:
        if hhmm not in self._cache:
            h, m = (int(x) for x in hhmm.split(":"))
            dias = [f for f in self.fechas if _libre(f, h * 60 + m, self.ocup)]
            ts = _localizar(dias, hhmm)
            self._cache[hhmm] = medidas(self.df, ts[ts.notna()]).dropna(subset=["mov15"])
        return self._cache[hhmm]


def _spread_ratio(sp: pd.Series | None, ts: pd.DatetimeIndex, horas: list[str], ocup: dict) -> float | None:
    """Spread de la barra M15 que empieza a la hora del evento / spread de esa barra en días normales (CFD)."""
    if sp is None or not len(sp) or not len(ts):
        return None
    ev = sp.reindex(ts).dropna()
    if len(ev) < 5:
        return None
    base = []
    fechas = pd.unique(pd.DatetimeIndex(sp.index).strftime("%Y-%m-%d"))
    for hhmm in sorted(set(horas)):
        h, m = (int(x) for x in hhmm.split(":"))
        dias = [f for f in fechas if pd.Timestamp(f).dayofweek < 5 and _libre(f, h * 60 + m, ocup)]
        t = _localizar(dias, hhmm)
        base.append(sp.reindex(t[t.notna()]).dropna().to_numpy())
    base = np.concatenate(base) if base else np.array([])
    return _ratio(float(ev.median()), float(np.median(base)) if len(base) else None)


def rangos_dia(df15: pd.DataFrame) -> pd.Series:
    """Rango del día operativo de Globex (18:00 → 17:00) en % de la apertura; sin días cortos."""
    dop = pd.Index(dia_operativo(df15.index)).astype(str)
    g = df15.groupby(dop)
    r = (g["high"].max() - g["low"].min()) / g["open"].first() * 100
    n = g.size()
    return r[n >= 0.5 * n.median()]


def _bloque(ev: pd.DataFrame, horas: list[str], norm: Normales, rangos: pd.Series, dias_sin: set,
            sp: pd.Series | None, ts_sp: pd.DatetimeIndex, ocup: dict) -> dict:
    base = pd.concat([norm.a_las(h) for h in sorted(set(horas))]) if horas else pd.DataFrame()
    b15, b60 = _mediana(base["mov15"]) if len(base) else None, _mediana(base["mov60"]) if len(base) else None
    e15, e60 = _mediana(ev["mov15"]), _mediana(ev["mov60"])
    per = coincidencia(ev["r015"], ev["r1560"])
    pre = coincidencia(ev["pre"], ev["r015"])
    r015 = ev["r015"].dropna()
    r015 = r015[r015 != 0]
    dias_ev = {str(d) for d in dia_operativo(pd.DatetimeIndex(ev.index))}
    rd_ev = _mediana(rangos.reindex(sorted(dias_ev)).dropna())
    rd_sin = _mediana(rangos.reindex(sorted(dias_sin & set(rangos.index))).dropna())
    m15, m60 = ev["mov15"].dropna(), ev["mov60"].dropna()
    return {"n": int(len(m15)), "hora_et": pd.Series(horas).mode().iloc[0] if horas else None,
            "mov_abs_pct": {"15m": _q(m15), "60m": _q(m60)},
            "mov_abs_pct_normal": {"15m": _q(base["mov15"]) if len(base) else _q([]),
                                   "60m": _q(base["mov60"]) if len(base) else _q([])},
            "n_normal": int(len(base)),
            "ratio_15m": _ratio(e15, b15), "ratio_15m_ic95": _ic_ratio(m15, b15),
            "ratio_60m": _ratio(e60, b60), "ratio_60m_ic95": _ic_ratio(m60, b60),
            "persistencia": per["p"], "persistencia_ic95": per["ic95"], "persistencia_n": per["n"],
            "persistencia_p": per["p_binomial"],
            "prederiva": pre["p"], "prederiva_ic95": pre["ic95"], "prederiva_n": pre["n"],
            "sube_15m": round(float((r015 > 0).mean()), 4) if len(r015) else None,
            "sube_15m_ic95": wilson(int((r015 > 0).sum()), int(len(r015))),
            "rango_dia_ratio": _ratio(rd_ev, rd_sin),
            # el campo spread de la barra M15 del bróker es un valor por barra y no ve el pico del minuto del dato:
            # se guarda aparte y spread_ratio (lo que ven los prompts) queda en null para no sugerir lo contrario
            "spread_ratio": None, "spread_barra_ratio": _spread_ratio(sp, ts_sp, horas, ocup),
            "spread_nota": "spread registrado en la barra M15 del bróker; no ve el pico del minuto del dato",
            "muestras_15m": [round(float(x), 4) for x in m15.to_numpy()[-MAX_MUESTRAS:]],
            "muestras_60m": [round(float(x), 4) for x in m60.to_numpy()[-MAX_MUESTRAS:]]}


def estudio_eventos(cal: pd.DataFrame, ocup: dict, datos: dict, spreads: dict) -> dict:
    """E1: por código × instrumento, y por impacto (alto / medio) agrupado por instrumento.

    datos: {ins: (df15, df1 | None)} SOLO exploración. spreads: {ins: Series del spread del CFD (costo)}."""
    eventos: dict = {}
    por_impacto: dict = {}
    periodos: dict = {}
    for ins, (df15, df1) in datos.items():
        if df15 is None or not len(df15):
            continue
        fino = df1 if df1 is not None and len(df1) else df15
        desde, hasta = df15.index[0].strftime("%Y-%m-%d"), df15.index[-1].strftime("%Y-%m-%d")
        periodos[ins] = {"desde": desde, "hasta": hasta, "fuente": FUENTE.get(ins, "")}
        norm = Normales(fino, ocup)
        rangos = rangos_dia(df15)
        dias_sin = {d for d in rangos.index if d not in ocup}
        sp = spreads.get(ins)
        c = cal[(cal["fecha"] >= desde) & (cal["fecha"] <= hasta)]
        por_hora = c.groupby(["fecha", "hora_et"]).size()
        for cod, g in c.groupby("evento"):
            ev = medidas(fino, pd.DatetimeIndex(g["ts"]))
            if not ev["mov15"].notna().any():
                continue
            todos = cal[cal["evento"] == cod]
            ts_sp = pd.DatetimeIndex(todos["ts"])
            b = _bloque(ev, g["hora_et"].tolist(), norm, rangos, dias_sin, sp, ts_sp, ocup)
            b["impacto"] = str(g["impacto"].iloc[0])
            b["pais"] = str(g["pais"].iloc[0])
            b["en_calendario"] = bool(_mueve(g.head(1), ins).iloc[0])
            # el mismo dato cuando sale solo (sin otro evento a la misma hora): CLAIMS, p. ej., casi siempre coincide
            solo = np.asarray(por_hora.reindex(list(zip(g["fecha"], g["hora_et"]))).to_numpy() == 1)
            m15s = ev["mov15"].to_numpy()[solo]
            m15s = m15s[~np.isnan(m15s)]
            base = pd.concat([norm.a_las(h) for h in sorted(set(g["hora_et"]))])
            b["solo"] = {"n": int(len(m15s)), "p50_15m": _q(m15s)["p50"],
                         "ratio_15m": _ratio(_mediana(m15s), _mediana(base["mov15"])) if len(m15s) >= 5 else None}
            eventos.setdefault(str(cod), {})[ins] = b
        # alto contra medio: unidades (fecha, hora) con el impacto máximo de lo que el calendario dice que mueve
        cm = c[_mueve(c, ins)]
        if len(cm):
            u = cm.groupby(["fecha", "hora_et"]).agg(ts=("ts", "first"), alto=("impacto", lambda s: (s == "alto").any()))
            por_impacto[ins] = {}
            for nivel, sel in (("alto", u["alto"]), ("medio", ~u["alto"])):
                uu = u[sel]
                if not len(uu):
                    continue
                ev = medidas(fino, pd.DatetimeIndex(uu["ts"]))
                horas = [h for _, h in uu.index]
                norm15 = np.array([_mediana(norm.a_las(h)["mov15"]) or np.nan for h in horas])
                norm60 = np.array([_mediana(norm.a_las(h)["mov60"]) or np.nan for h in horas])
                with np.errstate(invalid="ignore", divide="ignore"):
                    rel15, rel60 = ev["mov15"].to_numpy() / norm15, ev["mov60"].to_numpy() / norm60
                per = coincidencia(ev["r015"], ev["r1560"])
                por_impacto[ins][nivel] = {
                    "n": int(ev["mov15"].notna().sum()), "mov_abs_pct": {"15m": _q(ev["mov15"]), "60m": _q(ev["mov60"])},
                    "ratio_mediano_15m": round(float(np.nanmedian(rel15)), 3) if np.isfinite(rel15).any() else None,
                    "ratio_mediano_60m": round(float(np.nanmedian(rel60)), 3) if np.isfinite(rel60).any() else None,
                    "p_ratio15_mayor_1p5": round(float(np.nanmean(rel15 > 1.5)), 4) if np.isfinite(rel15).any() else None,
                    "p_ratio15_mayor_2": round(float(np.nanmean(rel15 > 2.0)), 4) if np.isfinite(rel15).any() else None,
                    "persistencia": per["p"], "persistencia_ic95": per["ic95"], "persistencia_n": per["n"],
                    "persistencia_p": per["p_binomial"]}
    return {"periodos": periodos, "eventos": eventos, "por_impacto": por_impacto}


# --------------------------------------------------------------- E3 bots --
def ops_archivadas(h: str, ins: str, tag: str, carpeta: Path | None = None) -> pd.DataFrame:
    p = (carpeta or FASE2) / f"ops_exploracion_{h}_{ins}_{tag}.csv"
    d = pd.read_csv(p)
    for c in ("entrada_t", "salida_t"):
        d[c] = pd.to_datetime(d[c], utc=True).dt.tz_convert(ET)
    return d


def _ops_df(ops) -> pd.DataFrame:
    d = pd.DataFrame([asdict(o) for o in ops])
    if not len(d):
        return pd.DataFrame(columns=["entrada_t", "salida_t", "direccion", "entrada", "riesgo_pts", "pnl_pts", "r_base",
                                     "r_estres", "stop", "objetivo"])
    for c in ("entrada_t", "salida_t"):
        d[c] = pd.to_datetime(d[c], utc=True).dt.tz_convert(ET)
    return d


def salida_planeada(h: str, entrada: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Fin de la ventana que la estrategia planea al entrar: H18 cierre de la barra 15:30 del día; H20 cierre de la
    barra 02:30 (8 h 30 después de la apertura de las 18:15)."""
    if h == "H20":
        return entrada.floor("D") + pd.Timedelta(days=1, hours=2, minutes=45)
    return entrada.floor("D") + pd.Timedelta(hours=15, minutes=45)


def bots_en_eventos(cal: pd.DataFrame, carpeta: Path | None = None) -> dict:
    """E3: R de cada bot en días de dato alto, medio y sin dato (día operativo de la entrada), por código y con el
    evento dentro de la operación. Solo lo que el calendario dice que mueve el instrumento del bot."""
    out = {}
    for bid, (h, ins, tag, nombre) in BOTS.items():
        try:
            o = ops_archivadas(h, ins, tag, carpeta)
        except FileNotFoundError:
            continue
        rel = cal[_mueve(cal, ins)]
        alto = set(rel.loc[rel["impacto"] == "alto", "fecha"])
        medio = set(rel.loc[rel["impacto"] == "medio", "fecha"]) - alto
        dia = pd.Series([str(d) for d in dia_operativo(pd.DatetimeIndex(o["entrada_t"]))], index=o.index)
        rb, re = o["r_base"], o["r_estres"]

        def g(mask):
            return stats_r(rb[mask], re[mask])
        es_alto, es_medio = dia.isin(alto), dia.isin(medio)
        normal = ~es_alto & ~es_medio
        # ventana PLANEADA (no la salida real: una operación que no toca el stop dura más y "contiene" más eventos,
        # lo que sesgaría el grupo hacia las ganadoras)
        ts_ev = np.sort(pd.DatetimeIndex(rel["ts"]).asi8)
        e_ns, s_ns = pd.DatetimeIndex(o["entrada_t"]).asi8, salida_planeada(h, pd.DatetimeIndex(o["entrada_t"])).asi8
        dentro = np.searchsorted(ts_ev, s_ns, side="right") > np.searchsorted(ts_ev, e_ns, side="left")
        b = {"estrategia": nombre, "instrumento": ins, "dias_evento_alto": g(es_alto), "dias_evento_medio": g(es_medio),
             "dias_normales": g(normal), "evento_en_operacion": g(dentro), "sin_evento_en_operacion": g(~dentro),
             "por_evento": {}}
        if b["dias_evento_alto"]["n"] > 2 and b["dias_normales"]["n"] > 2:
            b["dif_alto_vs_normal_p"] = float(stats.ttest_ind(rb[es_alto], rb[normal], equal_var=False).pvalue)
        for cod, gg in rel.groupby("evento"):
            m = dia.isin(set(gg["fecha"]))
            if m.sum():
                b["por_evento"][str(cod)] = g(m)
        out[bid] = b
    return out


# ------------------------------------------------------------- H23 riesgo --
def delta_post(ops: pd.DataFrame, df15: pd.DataFrame, bot: str = "") -> pd.DataFrame:
    """Operaciones abiertas al cierre de la barra 13:30 (13:45 ET): ΔR_post = R bruto final − R a mercado a las 13:45."""
    close = df15["close"]
    filas = []
    for o in ops.itertuples():
        marca = pd.Timestamp(f"{o.entrada_t.date()} 13:30", tz=ET)
        if not (o.entrada_t <= marca and o.salida_t >= marca + M15):
            continue
        px = close.get(marca)
        if px is None or not np.isfinite(px) or not o.riesgo_pts > 0:
            continue
        r_marca = (float(px) - o.entrada) * o.direccion / o.riesgo_pts
        r_fin = o.pnl_pts / o.riesgo_pts
        filas.append({"bot": bot, "fecha": str(o.entrada_t.date()), "r_marca": r_marca, "r_final": r_fin,
                      "delta": r_fin - r_marca})
    return pd.DataFrame(filas, columns=["bot", "fecha", "r_marca", "r_final", "delta"])


def prueba_h23(filas: pd.DataFrame, fomc: set) -> dict:
    """Brown-Forsythe de una cola (t de Welch sobre |ΔR − mediana del grupo|) y razón de desviaciones."""
    f = filas[filas["fecha"].isin(fomc)]["delta"].to_numpy()
    o = filas[~filas["fecha"].isin(fomc)]["delta"].to_numpy()
    res = {"n_fomc": int(len(f)), "n_otros": int(len(o))}
    if len(f) < 3 or len(o) < 3:
        return res | {"veredicto": "sin muestra", "confirmada": False}
    zf, zo = np.abs(f - np.median(f)), np.abs(o - np.median(o))
    p = float(stats.ttest_ind(zf, zo, equal_var=False, alternative="greater").pvalue)
    razon = float(np.std(f, ddof=1) / np.std(o, ddof=1)) if np.std(o, ddof=1) > 0 else None
    ok = bool(p < 0.05 and razon is not None and razon >= 1.5)
    por_bot = {}
    for b, g in filas.groupby("bot"):
        gf, go = g[g["fecha"].isin(fomc)]["delta"], g[~g["fecha"].isin(fomc)]["delta"]
        por_bot[b] = {"n_fomc": int(len(gf)), "sd_fomc": round(float(gf.std(ddof=1)), 4) if len(gf) > 1 else None,
                      "n_otros": int(len(go)), "sd_otros": round(float(go.std(ddof=1)), 4) if len(go) > 1 else None}
    return res | {"sd_fomc": round(float(np.std(f, ddof=1)), 4), "sd_otros": round(float(np.std(o, ddof=1)), 4),
                  "razon_sd": None if razon is None else round(razon, 3), "p_brown_forsythe": p,
                  "media_delta_fomc": round(float(f.mean()), 4), "media_delta_otros": round(float(o.mean()), 4),
                  "ee_media_fomc": round(float(np.std(f, ddof=1) / math.sqrt(len(f))), 4),
                  "por_bot": por_bot, "confirmada": ok, "veredicto": "CONFIRMADA" if ok else "NO CONFIRMADA"}


def _fomc(cal: pd.DataFrame) -> set:
    return set(cal.loc[(cal["evento"] == "FOMC") & (cal["hora_et"] == "14:00"), "fecha"])


# ---------------------------------------------------------- H24 ejecución --
def _toca(lo, hi, j, d, stop, obj) -> tuple[bool, bool]:
    ts = lo[j] <= stop if d > 0 else hi[j] >= stop
    to = obj is not None and np.isfinite(obj) and (hi[j] >= obj if d > 0 else lo[j] <= obj)
    return bool(ts), bool(to)


def _recorrer(op_, hi, lo, cl, desde: int, hasta: int, d: int, stop: float, obj) -> float:
    """Precio de salida en barras de 1 minuto [desde, hasta): stop primero (con gap a la apertura), objetivo, o el
    cierre de la última barra (las mismas reglas que backtest.simular)."""
    for j in range(desde, hasta):
        ts, to = _toca(lo, hi, j, d, stop, obj)
        if ts:
            return stop if (op_[j] - stop) * d > 0 else op_[j]
        if to:
            return obj if (obj - op_[j]) * d > 0 else op_[j]
    return cl[hasta - 1]


def delta_entrada(ops: pd.DataFrame, df1: pd.DataFrame, retraso_min: int = 2) -> pd.DataFrame:
    """Entradas H18 a las 10:00: R bruto entrando a las 10:00 frente a 10:00 + retraso, misma señal, stop y objetivo,
    en unidades del riesgo original. Si stop u objetivo se tocan antes de entrar, la retrasada vale 0."""
    idx = df1.index
    op_, hi, lo, cl = (df1[c].to_numpy() for c in ("open", "high", "low", "close"))
    filas = []
    for o in ops.itertuples():
        if (o.entrada_t.hour, o.entrada_t.minute) != (10, 0) or not o.riesgo_pts > 0:
            continue
        f = o.entrada_t.date()
        t0 = pd.Timestamp(f"{f} 10:00", tz=ET)
        t2 = t0 + pd.Timedelta(minutes=retraso_min)
        fin = pd.Timestamp(f"{f} 15:45", tz=ET)
        a, k2, b = idx.searchsorted(t0), idx.searchsorted(t2), idx.searchsorted(fin)
        if a >= len(idx) or idx[a] != t0 or k2 >= len(idx) or idx[k2] != t2 or b <= k2:
            continue
        d, stop = int(o.direccion), float(o.stop)
        obj = float(o.objetivo) if pd.notna(o.objetivo) else None
        r0 = (_recorrer(op_, hi, lo, cl, a, b, d, stop, obj) - op_[a]) * d / o.riesgo_pts
        antes = any(any(_toca(lo, hi, j, d, stop, obj)) for j in range(a, k2))
        r2 = 0.0 if antes else (_recorrer(op_, hi, lo, cl, k2, b, d, stop, obj) - op_[k2]) * d / o.riesgo_pts
        filas.append({"fecha": str(f), "r_1000": r0, "r_retrasada": r2, "delta": r2 - r0, "tocado_antes": antes})
    return pd.DataFrame(filas, columns=["fecha", "r_1000", "r_retrasada", "delta", "tocado_antes"])


def tost(delta, margen: float = TOST) -> dict:
    x = np.asarray(delta, dtype=float)
    n = len(x)
    if n < 3:
        return {"n": n, "veredicto": "sin muestra"}
    m, se = float(x.mean()), float(x.std(ddof=1) / math.sqrt(n))
    t = stats.t.ppf(0.95, n - 1)
    lo, hi = m - t * se, m + t * se
    if lo > -margen and hi < margen:
        v = "EQUIVALENTE"
    elif hi < -margen or lo > margen:
        v = "DISTINTO"
    else:
        v = "INCONCLUSO"
    p2 = float(stats.ttest_1samp(x, 0.0).pvalue) if x.std() > 0 else 1.0
    return {"n": n, "media": round(m, 4), "ee": round(se, 4), "ic90": [round(float(lo), 4), round(float(hi), 4)], "margen": margen,
            "p_dif_cero": p2, "veredicto": v}


# ------------------------------------------------------ H25 deriva previa --
def prueba_h25(df1: pd.DataFrame, fechas: list[str]) -> dict:
    ts = _localizar(fechas, "10:00")
    ts = ts[ts.notna()]
    paso, tol = resolucion(df1)
    p0930, p1000, p1005 = (precios_en(df1, ts + pd.Timedelta(minutes=m), paso, tol) for m in (-30, 0, 5))
    return coincidencia(p1000 - p0930, p1005 - p1000)


# ------------------------------------------------------------ H26 ventaja --
def precondicion_h26(df15: pd.DataFrame, fechas_ev: set, ocup: dict) -> dict:
    """Rango de la barra 09:30 en días de dato a las 08:30 contra días sin evento de EE. UU. de 08:00 a 10:30, y el
    costo en R (spread de la barra 10:00 / rango)."""
    m = df15.index.hour * 60 + df15.index.minute
    b0930 = df15[m == 9 * 60 + 30]
    b1000 = df15[m == 10 * 60]
    f0930 = b0930.index.strftime("%Y-%m-%d")
    rango = pd.Series((b0930["high"] - b0930["low"]).to_numpy(), index=f0930)
    sp = pd.Series(b1000["spread"].to_numpy(), index=b1000.index.strftime("%Y-%m-%d"))
    rango = rango[rango > 0]
    costo = (sp.reindex(rango.index) / rango).dropna()
    libres = {f for f in rango.index if not any(8 * 60 <= x <= 10 * 60 + 30 for x in ocup.get(f, ()))}
    ev_r, base_r = rango[rango.index.isin(fechas_ev)], rango[rango.index.isin(libres)]
    ev_c, base_c = costo[costo.index.isin(fechas_ev)], costo[costo.index.isin(libres)]
    if len(ev_r) < 5 or len(base_r) < 5:
        return {"pasa": False, "motivo": "sin muestra", "n_evento": int(len(ev_r)), "n_base": int(len(base_r))}
    rr = float(ev_r.median() / base_r.median())
    rc = float(ev_c.median() / base_c.median()) if len(ev_c) and len(base_c) else None
    pr = float(stats.mannwhitneyu(ev_r, base_r, alternative="greater").pvalue)
    pc = float(stats.mannwhitneyu(ev_c, base_c, alternative="less").pvalue) if rc is not None else 1.0
    ok = bool(rr >= 1.25 and pr < 0.05 and rc is not None and rc <= 0.80 and pc < 0.05)
    return {"n_evento": int(len(ev_r)), "n_base": int(len(base_r)), "ratio_rango": round(rr, 3), "p_rango": pr,
            "ratio_costo": None if rc is None else round(rc, 3), "p_costo": pc, "pasa": ok}


def entradas_h26(df: pd.DataFrame, fechas_ev: set) -> list[Entrada]:
    return [e for e in senales("H18", df, {"rr": 2.0}) if df.index[e.i].strftime("%Y-%m-%d") in fechas_ev]


# ------------------------------------------------------------ H27 ventaja --
def unidades_h27(cal: pd.DataFrame, desde: str, hasta: str) -> list[pd.Timestamp]:
    c = cal[(cal["pais"] == "US") & cal["hora_et"].isin(H27_HORAS) & cal["impacto"].isin(["alto", "medio"])
            & (cal["fecha"] >= desde) & (cal["fecha"] <= hasta)]
    return sorted(pd.DatetimeIndex(c["ts"]).unique())


def entradas_h27(df: pd.DataFrame, unidades) -> tuple[list[Entrada], dict]:
    """Señal al cierre de la barra M15 que empieza en t0: dirección de esa barra, stop en su extremo opuesto, sin
    objetivo, salida al cierre de la barra de t0+45. Devuelve también la precondición (persistencia a M15)."""
    idx = df.index
    op_, hi, lo, cl = (df[c].to_numpy() for c in ("open", "high", "low", "close"))
    pos = idx.get_indexer(pd.DatetimeIndex(unidades))
    out, r1s, r2s = [], [], []
    for t0, i0 in zip(unidades, pos):
        if i0 < 0 or i0 + 1 >= len(idx) or idx[i0 + 1] != t0 + M15:
            continue
        i3 = idx.get_indexer([t0 + 3 * M15])[0]
        if i3 < 0:
            continue
        r1 = cl[i0] - op_[i0]
        r1s.append(r1)
        r2s.append(cl[i3] - cl[i0])
        if r1 == 0:
            continue
        d = 1 if r1 > 0 else -1
        out.append(Entrada(int(i0), d, float(lo[i0] if d > 0 else hi[i0]), None, t0 + 3 * M15, "H27"))
    pre = coincidencia(r1s, r2s)
    pre["pasa"] = bool(pre["n"] and pre["p"] > 0.5 and pre["p_binomial"] < 0.05)
    return out, pre


# ------------------------------------------------------------ las pruebas --
def _fila_piloto(h: str, ins: str, df: pd.DataFrame, ops, extra: dict) -> dict:
    m = metricas(ops, V_VENTAJA)
    return {"hipotesis": h, "instrumento": ins, "tramo": "exploracion", "desde": str(df.index[0])[:10],
            "hasta": str(df.index[-1])[:10], **m, "piloto": piloto_pasa(m) if m["n"] else False, **extra}


def pruebas(cal: pd.DataFrame, ocup: dict, datos: dict, carpeta: Path, abrir_holdout: bool = True,
            holdout_fn=None, fase2: Path | None = None) -> dict:
    """H23–H27. `datos` = {ins: (df15, df1)} de exploración; `holdout_fn(ins)` solo se llama para lo que lo amerita."""
    holdout_fn = holdout_fn or MD.holdout
    res: dict = {"pre_registro": "state/edge-log.md 2026-10-28 (commit 85e7e34)", "v_ventaja": V_VENTAJA,
                 "piloto": {"n_min": 100, "p_max": 0.05}, "puerta": PUERTA}
    fomc = _fomc(cal)

    # H23 — riesgo FOMC (NQ, ES, EUR agrupados)
    filas = []
    for bid in ("nq_orb", "es_orb", "eur_orb"):
        h, ins, tag, _ = BOTS[bid]
        if ins in datos and datos[ins][0] is not None:
            try:
                filas.append(delta_post(ops_archivadas(h, ins, tag, fase2), datos[ins][0], bid))
            except FileNotFoundError:
                log.warning(f"H23: faltan las operaciones archivadas de {bid}")
    filas = pd.concat(filas, ignore_index=True) if filas else pd.DataFrame(columns=["bot", "fecha", "delta"])
    filas.to_csv(carpeta / "h23_exploracion.csv", index=False)
    h23 = {"exploracion": prueba_h23(filas, fomc)}
    if abrir_holdout and h23["exploracion"].get("confirmada"):
        fh = []
        for bid in ("nq_orb", "es_orb", "eur_orb"):
            ins = BOTS[bid][1]
            hd = holdout_fn(ins)
            fh.append(delta_post(_ops_df(simular(hd, senales("H18", hd, {"rr": 2.0}))), hd, bid))
        fh = pd.concat(fh, ignore_index=True)
        fh.to_csv(carpeta / "h23_holdout.csv", index=False)
        h23["holdout"] = prueba_h23(fh, fomc)
        h23["veredicto"] = "CONFIRMADA" if h23["holdout"].get("confirmada") else "NO CONFIRMADA EN HOLDOUT"
    else:
        h23["veredicto"] = h23["exploracion"]["veredicto"]
    res["H23"] = h23

    # H24 — retrasar la entrada de las 10:00 (NQ, ES, 1 minuto)
    dias10 = set(cal.loc[(cal["pais"] == "US") & (cal["hora_et"] == "10:00") & cal["evento"].isin(H24_EVENTOS), "fecha"])
    sin10 = {f for f in ocup if not any(m == 10 * 60 for m in ocup[f])}
    res["H24"] = {}
    for ins in ("NQ", "ES"):
        df1 = datos.get(ins, (None, None))[1]
        if df1 is None:
            continue
        try:
            d = delta_entrada(ops_archivadas("H18", ins, "rr2p0", fase2), df1)
        except FileNotFoundError:
            log.warning(f"H24: faltan las operaciones archivadas de H18 {ins}")
            continue
        d.to_csv(carpeta / f"h24_{ins}.csv", index=False)
        dato = d[d["fecha"].isin(dias10)]
        control = d[~d["fecha"].isin(dias10) & ~d["fecha"].isin(set(ocup) - sin10)]
        res["H24"][ins] = {"dias_dato": tost(dato["delta"]), "control": tost(control["delta"]),
                           "tocado_antes_dato": int(dato["tocado_antes"].sum())}

    # H25 — deriva previa al ISM (NQ, ES, 1 minuto), Šidák sobre 2
    fechas25 = sorted(set(cal.loc[cal["evento"].isin(H25_EVENTOS) & (cal["hora_et"] == "10:00"), "fecha"]))
    res["H25"] = {}
    for ins in ("NQ", "ES"):
        df1 = datos.get(ins, (None, None))[1]
        if df1 is None:
            continue
        lim = (df1.index[0].strftime("%Y-%m-%d"), df1.index[-1].strftime("%Y-%m-%d"))
        r = prueba_h25(df1, [f for f in fechas25 if lim[0] <= f <= lim[1]])
        ps = None if r["p_binomial"] is None else float(1 - (1 - r["p_binomial"]) ** 2)
        res["H25"][ins] = r | {"p_sidak": ps, "veredicto": "CONFIRMADA" if ps is not None and ps < 0.05 and r["p"] > 0.5
                               else "NO CONFIRMADA"}

    # H26 y H27 — ventaja: precondición → piloto (exploración) → holdout solo para candidatas
    pil, candidatas = [], []
    f26 = set(cal.loc[cal["evento"].isin(H26_EVENTOS) & (cal["hora_et"] == "08:30"), "fecha"])
    for ins in ("NQ", "ES"):
        df15 = datos.get(ins, (None, None))[0]
        if df15 is None:
            continue
        pre = precondicion_h26(df15, f26, ocup)
        if not pre["pasa"]:
            pil.append({"hipotesis": "H26", "instrumento": ins, "precondicion": pre, "piloto": False, "corrida": False})
            continue
        ops = simular(df15, entradas_h26(df15, f26))
        _ops_df(ops).to_csv(carpeta / f"ops_exploracion_H26_{ins}.csv", index=False)
        pil.append(_fila_piloto("H26", ins, df15, ops, {"precondicion": pre, "corrida": True}))
    for ins in INSTRUMENTOS:
        df15 = datos.get(ins, (None, None))[0]
        if df15 is None:
            continue
        uni = unidades_h27(cal, df15.index[0].strftime("%Y-%m-%d"), df15.index[-1].strftime("%Y-%m-%d"))
        ents, pre = entradas_h27(df15, uni)
        if not pre["pasa"]:
            pil.append({"hipotesis": "H27", "instrumento": ins, "precondicion": pre, "piloto": False, "corrida": False})
            continue
        ops = simular(df15, ents)
        _ops_df(ops).to_csv(carpeta / f"ops_exploracion_H27_{ins}.csv", index=False)
        pil.append(_fila_piloto("H27", ins, df15, ops, {"precondicion": pre, "corrida": True}))
    candidatas = [(p["hipotesis"], p["instrumento"]) for p in pil if p.get("piloto")]
    res["piloto_ventaja"] = pil
    res["candidatas"] = [list(c) for c in candidatas]
    conf = []
    if abrir_holdout and candidatas:
        k = len(candidatas)
        for h, ins in candidatas:
            hd = holdout_fn(ins)
            if h == "H26":
                ents = entradas_h26(hd, f26)
            else:
                ents, _ = entradas_h27(hd, unidades_h27(cal, hd.index[0].strftime("%Y-%m-%d"), hd.index[-1].strftime("%Y-%m-%d")))
            ops = simular(hd, ents)
            _ops_df(ops).to_csv(carpeta / f"ops_holdout_{h}_{ins}.csv", index=False)
            m = metricas(ops, k)
            pasa = bool(m["n"] >= PUERTA["n_min"] and (m["exp_base"] or 0) > 0 and (m["exp_estres"] or 0) > 0
                        and m["p_sidak"] is not None and m["p_sidak"] < PUERTA["p_max"])
            espera = bool(not pasa and m["n"] < PUERTA["n_min"] and (m["exp_base"] or 0) > 0 and (m["exp_estres"] or 0) > 0)
            conf.append({"hipotesis": h, "instrumento": ins, "tramo": "holdout", "desde": str(hd.index[0])[:10],
                         "hasta": str(hd.index[-1])[:10], **m, "candidatas_k": k,
                         "veredicto": "PASA" if pasa else ("EN ESPERA (n < 200)" if espera else "NO PASA")})
    res["holdout_ventaja"] = conf
    return res


# --------------------------------------------------------------- informe --
def _f(x, d=3, signo=False):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "—"
    return f"{x:+.{d}f}" if signo else f"{x:.{d}f}"


def resumen_md(est: dict, pr: dict) -> str:
    L = ["# Fase 3 — noticias de impacto alto y medio", "",
         f"Generado {est.get('generado', '')}. Pre-registro: {pr.get('pre_registro', '')}. Solo exploración salvo lo que "
         "diga holdout. Movimientos en % del precio; R por operación neto de costos (base 1,2 × spread, estrés 2,0 ×).", "",
         "## E1. Cuánto mueve cada dato (mediana de |movimiento| a 15 y 60 min, contra la misma hora en días normales)", "",
         "| Evento | Inst. | n | p50 15m % | p80 15m % | × normal 15m (IC95) | p50 60m % | × normal 60m | persistencia (IC95) | rango del día × | spread × |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for cod in sorted(est.get("eventos", {})):
        for ins, b in est["eventos"][cod].items():
            if not b.get("en_calendario"):
                continue
            m15, m60 = b["mov_abs_pct"]["15m"], b["mov_abs_pct"]["60m"]
            ic = b.get("ratio_15m_ic95") or [None, None]
            pic = b.get("persistencia_ic95") or [None, None]
            L.append(f"| {cod} | {ins} | {b['n']} | {_f(m15['p50'])} | {_f(m15['p80'])} | {_f(b['ratio_15m'], 2)} "
                     f"({_f(ic[0], 2)}–{_f(ic[1], 2)}) | {_f(m60['p50'])} | {_f(b['ratio_60m'], 2)} | "
                     f"{_f(b['persistencia'], 2)} ({_f(pic[0], 2)}–{_f(pic[1], 2)}) | {_f(b['rango_dia_ratio'], 2)} | "
                     f"{_f(b['spread_ratio'], 2)} |")
    n_celdas = sum(1 for por in est.get("eventos", {}).values() for b in por.values() if b.get("en_calendario"))
    L += ["", f"Son {n_celdas} celdas descriptivas: al 5 % se esperan unas {round(0.05 * n_celdas)} persistencias "
          "\"significativas\" por puro azar. Una celda suelta no es evidencia; las pruebas con veredicto están abajo.",
          "", "## E1. Alto contra medio (unidades fecha-hora, cociente contra la normal de su hora)", "",
          "| Inst. | Impacto | n | p50 15m % | × normal 15m (mediana) | P(> 1,5 × normal) | P(> 2 × normal) | persistencia (IC95) |",
          "|---|---|---|---|---|---|---|---|"]
    for ins, niveles in est.get("por_impacto", {}).items():
        for nivel, b in niveles.items():
            pic = b.get("persistencia_ic95") or [None, None]
            L.append(f"| {ins} | {nivel} | {b['n']} | {_f(b['mov_abs_pct']['15m']['p50'])} | {_f(b['ratio_mediano_15m'], 2)} | "
                     f"{_f(b['p_ratio15_mayor_1p5'], 2)} | {_f(b['p_ratio15_mayor_2'], 2)} | {_f(b['persistencia'], 2)} "
                     f"({_f(pic[0], 2)}–{_f(pic[1], 2)}) |")
    L += ["", "## E3. Bots en días de evento (operaciones archivadas de la exploración, R neto base)", "",
          "Evento dentro de la operación = un dato que mueve el instrumento cae dentro de la ventana PLANEADA de la "
          "estrategia (H18 hasta las 15:45, H20 hasta las 02:45), no de la salida real.", "",
          "| Bot | Días de dato alto | Días de dato medio | Días sin dato | Evento dentro de la operación |", "|---|---|---|---|---|"]
    for bid, b in est.get("bots", {}).items():
        def c(s):
            ic = s.get("ic95_base") or [None, None]
            return f"n {s['n']}: {_f(s['exp_base'], 3, True)} ({_f(ic[0], 2, True)} a {_f(ic[1], 2, True)})"
        L.append(f"| {bid} | {c(b['dias_evento_alto'])} | {c(b['dias_evento_medio'])} | {c(b['dias_normales'])} | "
                 f"{c(b['evento_en_operacion'])} |")
    h23 = pr.get("H23", {})
    e = h23.get("exploracion", {})
    L += ["", "## Pruebas pre-registradas", "",
          f"**H23 (riesgo FOMC):** {h23.get('veredicto')}. Exploración: n FOMC {e.get('n_fomc')}, otros {e.get('n_otros')}; "
          f"DE de ΔR después de las 13:45 {_f(e.get('sd_fomc'))} contra {_f(e.get('sd_otros'))} (razón {_f(e.get('razon_sd'), 2)}, "
          f"p {_f(e.get('p_brown_forsythe'), 4)}). Media de ΔR el día de FOMC {_f(e.get('media_delta_fomc'), 3, True)} R "
          f"(EE {_f(e.get('ee_media_fomc'))})."]
    if "holdout" in h23:
        hh = h23["holdout"]
        L.append(f"Holdout: n FOMC {hh.get('n_fomc')}, razón {_f(hh.get('razon_sd'), 2)}, p {_f(hh.get('p_brown_forsythe'), 4)}.")
    for ins, r in pr.get("H24", {}).items():
        a, c = r["dias_dato"], r["control"]
        L.append(f"**H24 {ins} (entrar a las 10:02):** días de dato {a.get('veredicto')} (n {a.get('n')}, ΔR {_f(a.get('media'), 3, True)}, "
                 f"IC90 {a.get('ic90')}); control {c.get('veredicto')} (n {c.get('n')}, ΔR {_f(c.get('media'), 3, True)}).")
    for ins, r in pr.get("H25", {}).items():
        L.append(f"**H25 {ins} (deriva previa al ISM):** {r['veredicto']}. Coincide {_f(r['p'], 3)} (n {r['n']}, IC95 {r['ic95']}, "
                 f"p Šidák {_f(r.get('p_sidak'), 4)}).")
    L += ["", f"**Ventaja (V = {pr.get('v_ventaja')}):**", "", "| Hip. | Inst. | Precondición | n | Exp base | Exp estrés | p | p Šidák | Piloto |",
          "|---|---|---|---|---|---|---|---|---|"]
    for p in pr.get("piloto_ventaja", []):
        pre = p.get("precondicion") or {}
        txt = "pasa" if pre.get("pasa") else "no pasa"
        if p["hipotesis"] == "H26":
            txt += f" (rango × {_f(pre.get('ratio_rango'), 2)}, costo × {_f(pre.get('ratio_costo'), 2)})"
        else:
            txt += f" (persistencia {_f(pre.get('p'), 3)}, n {pre.get('n')}, p {_f(pre.get('p_binomial'), 4)})"
        if not p.get("corrida"):
            L.append(f"| {p['hipotesis']} | {p['instrumento']} | {txt} | — | — | — | — | — | no se corre |")
        else:
            L.append(f"| {p['hipotesis']} | {p['instrumento']} | {txt} | {p['n']} | {_f(p['exp_base'], 4, True)} | "
                     f"{_f(p['exp_estres'], 4, True)} | {_f(p['p'], 4)} | {_f(p['p_sidak'], 4)} | {'PASA' if p['piloto'] else 'no'} |")
    if pr.get("holdout_ventaja"):
        L += ["", "| Holdout | Inst. | n | Exp base | Exp estrés | p Šidák (k) | Veredicto |", "|---|---|---|---|---|---|---|"]
        for c in pr["holdout_ventaja"]:
            L.append(f"| {c['hipotesis']} | {c['instrumento']} | {c['n']} | {_f(c['exp_base'], 4, True)} | "
                     f"{_f(c['exp_estres'], 4, True)} | {_f(c['p_sidak'], 4)} ({c['candidatas_k']}) | {c['veredicto']} |")
    else:
        L += ["", "Holdout de ventaja: no se abrió (ninguna celda pasó su piloto)." if not pr.get("candidatas") else ""]
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ correr --
def correr(carpeta: Path | None = None, abrir_holdout: bool = True, con_mapas: bool = True) -> dict:
    carpeta = Path(carpeta) if carpeta else SALIDA
    carpeta.mkdir(parents=True, exist_ok=True)
    cal, cal_todo = calendario(), calendario(todo=True)
    ocup = ocupados(cal_todo)
    datos, spreads = {}, {}
    for ins in INSTRUMENTOS:
        datos[ins] = (exploracion_15m(ins), exploracion_1m(ins))
        try:
            spreads[ins] = spread_cfd(ins)
        except FileNotFoundError:
            spreads[ins] = None
        log.info(f"{ins}: exploración {datos[ins][0].index[0]:%Y-%m-%d} → {datos[ins][0].index[-1]:%Y-%m-%d}")
    est = estudio_eventos(cal, ocup, datos, spreads)
    est["bots"] = bots_en_eventos(cal)
    est = {"generado": pd.Timestamp.now(tz=ET).isoformat(timespec="seconds"),
           "calendario_sha256": hashlib.sha256(CALENDARIO.read_bytes()).hexdigest(),
           "definicion": "precio en t = cierre de la última barra terminada en t; 15m y 60m después; normal = misma hora "
                         "en días hábiles sin ningún evento del calendario a ±60 min; solo tramo de exploración",
           **est}
    (carpeta / "estudio_eventos.json").write_text(json.dumps(est, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    pr = pruebas(cal, ocup, datos, carpeta, abrir_holdout=abrir_holdout)
    (carpeta / "pruebas.json").write_text(json.dumps(pr, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (carpeta / "resumen.md").write_text(resumen_md(est, pr), encoding="utf-8")
    if con_mapas:
        from .noticias_mapas import correr as mapas
        try:
            mapas(cal, ocup, datos, carpeta)
        except Exception as e:  # noqa: BLE001 — los mapas no tumban el estudio
            log.warning(f"mapas: {type(e).__name__}: {e}")
    return {"estudio": str(carpeta / "estudio_eventos.json"), "pruebas": pr}
