"""
Hermes — core/data.py
Carga de datos, exclusiones, indicadores de sesión y caché en Parquet.

Caminos de entrada:

  cargar_csv()     CSV o Parquet con columnas datetime/open/high/low/close/volume
                   (Databento, NinjaTrader, Tradovate...). Convierte a ET.
  preparar()       cargar + filtrar RTH + excluir días + indicadores, con caché
                   en Parquet keyed por hash del archivo y versión del motor.
  sintetico()      Generador con estructura de sesión realista, para probar el
                   motor. NO sirve para validar una estrategia.

Zona horaria de referencia: America/New_York. Bogotá = ET - 1 en horario de
verano, ET en invierno. Colombia no aplica DST, así que la ventana en hora
local se corre una hora dos veces al año. El código trabaja en ET siempre.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

TZ = "America/New_York"
RTH_INICIO = "09:30"
# v1.4: la barra 16:00 (16:00:00–16:00:59) es posterior al cierre del contado;
# RTH = 390 barras 09:30–15:59, como en `validar`. Decisión registrada en rules-changed.
RTH_FIN = "15:59"
VERSION_INDICADORES = 6   # subir cuando cambie añadir_indicadores (invalida caché)


# ---------------------------------------------------------------- carga --
def cargar_csv(path: str | Path, tz_origen: str = "UTC") -> pd.DataFrame:
    """
    Carga OHLCV de un CSV o Parquet. Espera columnas datetime/timestamp,
    open, high, low, close y opcionalmente volume. Devuelve índice tz ET.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"No existe el archivo de datos: {path}. "
            "Descarga con `hermes datos --simbolos MES MNQ` (vista previa) y luego `--confirmar`.")
    df = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
    cols = {c.lower().strip(): c for c in df.columns}
    tcol = next((cols[k] for k in ("datetime", "timestamp", "time", "date", "ts_event") if k in cols), None)
    if tcol is None:
        raise ValueError(f"No encuentro columna de tiempo en {list(df.columns)}")

    df = df.rename(columns={tcol: "dt", **{cols[k]: k for k in
                   ("open", "high", "low", "close", "volume") if k in cols}})
    df["dt"] = pd.to_datetime(df["dt"], utc=(tz_origen == "UTC"))
    if tz_origen != "UTC":
        df["dt"] = df["dt"].dt.tz_localize(tz_origen)
    df = df.set_index("dt").tz_convert(TZ).sort_index()
    if "volume" not in df.columns:
        df["volume"] = np.nan
    return df[["open", "high", "low", "close", "volume"]].astype(float)


def filtrar_rth(bars: pd.DataFrame, inicio=RTH_INICIO, fin=RTH_FIN) -> pd.DataFrame:
    return bars.between_time(inicio, fin)


def excluir_dias(bars: pd.DataFrame, dias) -> pd.DataFrame:
    """Elimina del DataFrame las fechas (date o 'YYYY-MM-DD') indicadas."""
    if not dias:
        return bars
    fechas = {pd.Timestamp(d).date() for d in dias}
    mask = np.isin(bars.index.date, list(fechas))
    return bars[~mask]


def leer_exclusiones(path: Path | str, archivo_datos: str | Path | None = None) -> list[str]:
    """
    Lee datos/exclusiones.json. Formato:
      {"<nombre_archivo>": {"dias": ["YYYY-MM-DD", ...], "motivos": {...}}}
    Si `archivo_datos` es None devuelve la unión de todos.
    """
    p = Path(path)
    if not p.exists():
        return []
    d = json.loads(p.read_text(encoding="utf-8"))
    if archivo_datos is not None:
        ent = d.get(Path(archivo_datos).stem.replace("_1m", ""), {}) or d.get(Path(archivo_datos).name, {})
        return sorted(ent.get("dias", []))
    return sorted({x for v in d.values() for x in v.get("dias", [])})


# ------------------------------------------------------------ indicadores --
def añadir_indicadores(bars: pd.DataFrame) -> pd.DataFrame:
    """
    VWAP de sesión con bandas, ATR, volumen relativo, rango de apertura,
    niveles del día previo y percentil del ATR diario previo. Todo calculado
    sin mirar al futuro.
    """
    b = bars.copy()
    b["fecha"] = b.index.date
    tp = (b["high"] + b["low"] + b["close"]) / 3
    vol = b["volume"].fillna(1.0).replace(0, 1.0)

    g = b.groupby("fecha", sort=False)
    cvol = vol.groupby(b["fecha"]).cumsum()
    b["vwap"] = (tp * vol).groupby(b["fecha"]).cumsum() / cvol
    dev2 = ((tp - b["vwap"]) ** 2 * vol).groupby(b["fecha"]).cumsum() / cvol
    b["vwap_sd"] = np.sqrt(dev2.clip(lower=0))
    b["vwap_up2"] = b["vwap"] + 2 * b["vwap_sd"]
    b["vwap_dn2"] = b["vwap"] - 2 * b["vwap_sd"]

    prev = b["close"].shift(1)
    tr = pd.concat([b["high"] - b["low"], (b["high"] - prev).abs(),
                    (b["low"] - prev).abs()], axis=1).max(axis=1)
    b["atr"] = tr.rolling(14, min_periods=5).mean()

    b["vol_rel"] = vol / vol.rolling(60, min_periods=20).mean()

    # rango de apertura: primeros 30 minutos de cada sesión
    b["bar_del_dia"] = g.cumcount()
    or_mask = b["bar_del_dia"] < 30
    b["or_high"] = b["high"].where(or_mask).groupby(b["fecha"]).cummax().ffill()
    b["or_low"] = b["low"].where(or_mask).groupby(b["fecha"]).cummin().ffill()
    b["or_listo"] = b["bar_del_dia"] >= 30

    # niveles del día previo (shift por fecha, sin lookahead)
    dia = g.agg(hi=("high", "max"), lo=("low", "min"), cl=("close", "last"), op=("open", "first"))
    dia_prev = dia.shift(1)
    b["prev_high"] = b["fecha"].map(dia_prev["hi"])
    b["prev_low"] = b["fecha"].map(dia_prev["lo"])
    b["prev_close"] = b["fecha"].map(dia_prev["cl"])

    # v1.3: percentil (expansivo, causal) del ATR diario del día PREVIO.
    # Sirve para clasificar "día de rango" con información disponible al abrir.
    rango_dia = (dia["hi"] - dia["lo"])
    atr_dia = rango_dia.rolling(14, min_periods=5).mean()
    pct = atr_dia.expanding(min_periods=20).rank(pct=True).shift(1)
    b["atr_dia_prev_pct"] = b["fecha"].map(pct)
    # ronda 3 (2026-10-08): el mismo ATR diario en PUNTOS, del día previo (shift 1, causal).
    # Lo usa momentum_cierre como unidad del umbral y del stop.
    b["atr_dia_prev"] = b["fecha"].map(atr_dia.shift(1))

    # v1.3: ATR de 5 minutos (barras de 5 min agregadas, causal) proyectado a 1 min.
    # El valor en la barra i es el ATR de los bloques de 5 min CERRADOS antes de i.
    minuto = b.index.hour * 60 + b.index.minute
    bloque = (minuto - (9 * 60 + 30)) // 5
    key = pd.MultiIndex.from_arrays([b["fecha"], bloque])
    b5 = pd.DataFrame({"high": b["high"].groupby(key).max(),
                       "low": b["low"].groupby(key).min(),
                       "close": b["close"].groupby(key).last()})
    prev5 = b5["close"].shift(1)
    tr5 = pd.concat([b5["high"] - b5["low"], (b5["high"] - prev5).abs(),
                     (b5["low"] - prev5).abs()], axis=1).max(axis=1)
    atr5 = tr5.rolling(14, min_periods=5).mean().shift(1)   # solo bloques cerrados
    b["atr_5m"] = atr5.reindex(key).to_numpy()
    b["cierre_5m"] = ((minuto + 1) % 5 == 0)                  # última barra del bloque

    # ronda 4 (2026-10-08): bloques de 15 min. En cada barra, el máximo/mínimo del bloque de
    # 15 min ANTERIOR del mismo día (cerrado: causal) y si ese bloque fue "inside" respecto al
    # que lo precede. NaN/False en los dos primeros bloques del día.
    b15 = (minuto - (9 * 60 + 30)) // 15
    k15 = [b["fecha"].to_numpy(), b15.to_numpy()]
    hi15 = b["high"].groupby(k15).max()
    lo15 = b["low"].groupby(k15).min()
    fechas15 = pd.Series(hi15.index.get_level_values(0))
    mismo = (fechas15.shift(1) == fechas15).to_numpy()
    hi_prev, lo_prev = hi15.shift(1).where(mismo), lo15.shift(1).where(mismo)
    mismo2 = (fechas15.shift(2) == fechas15).to_numpy()
    inside_prev = ((hi_prev <= hi15.shift(2).where(mismo2)) & (lo_prev >= lo15.shift(2).where(mismo2))).fillna(False)
    idx15 = pd.MultiIndex.from_arrays(k15)
    b["bloque_15m"] = b15.to_numpy()
    b["hi_15m_prev"] = hi_prev.reindex(idx15).to_numpy()
    b["lo_15m_prev"] = lo_prev.reindex(idx15).to_numpy()
    b["inside_15m_prev"] = inside_prev.reindex(idx15).to_numpy().astype(bool)
    return b


# --------------------------------------------------------------- caché --
def hash_archivo(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def preparar(path: str | Path, exclusiones: list[str] | None = None,
             cache_dir: Path | str | None = None, usar_cache: bool = True,
             rth: tuple[str, str] = (RTH_INICIO, RTH_FIN)) -> pd.DataFrame:
    """
    cargar → filtrar RTH → indicadores → excluir días, con caché en Parquet.
    La clave de caché incluye el hash del archivo, las exclusiones, la ventana
    RTH y la versión de los indicadores: cambiar cualquiera invalida la caché.
    """
    path = Path(path)
    exclusiones = sorted(exclusiones or [])
    cache_dir = Path(cache_dir) if cache_dir else None
    clave = None
    if cache_dir is not None and usar_cache:
        firma = hashlib.sha256((hash_archivo(path) + json.dumps(exclusiones) + f"{rth[0]}-{rth[1]}"
                                + f"v{VERSION_INDICADORES}").encode()).hexdigest()[:16]
        clave = cache_dir / f"ind_{path.stem}_{firma}.parquet"
        if clave.exists():
            df = pd.read_parquet(clave)
            df.index = pd.DatetimeIndex(df.index).tz_convert(TZ)
            df.insert(5, "fecha", df.index.date)      # mismo orden de columnas que añadir_indicadores
            return df
    # v1.4: los indicadores se calculan sobre la serie completa y DESPUÉS se excluyen
    # los días. Antes, excluir el día D hacía que D+1 heredara los niveles de D−1
    # (otro contrato tras un roll; media sesión tras un cierre temprano).
    bars = excluir_dias(añadir_indicadores(filtrar_rth(cargar_csv(path), *rth)), exclusiones)
    if clave is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        escribir_parquet_atomico(bars.drop(columns=["fecha"]), clave)
    return bars


# ------------------------------------------------------------- sesiones --
# Fase 1d (pre-registro 2026-10-26): sesiones de Globex en hora ET. Las estrategias asumen que la
# sesión empieza a las 09:30 (ventanas "10:00–11:30", OR de los primeros 30 min, bloques de 5/15 min
# contados desde 09:30). Para reutilizarlas en otra sesión se DESPLAZA el reloj de modo que el inicio
# de la sesión caiga en 09:30 y toda la sesión quede en una misma fecha de calendario.
SESIONES = {"ny": ("09:30", "15:59"), "londres": ("03:00", "09:29"), "asia": ("18:00", "02:59")}


def _minutos(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def desplazar_sesion(bars: pd.DataFrame, sesion: str) -> tuple[pd.DataFrame, tuple[str, str]]:
    """Desplaza el índice para que la sesión empiece a las 09:30; devuelve (barras, ventana equivalente)."""
    ini, fin = SESIONES[sesion]
    desfase = (_minutos(RTH_INICIO) - _minutos(ini)) % (24 * 60)
    dur = (_minutos(fin) - _minutos(ini)) % (24 * 60)
    fin_eq = _minutos(RTH_INICIO) + dur
    ventana = (RTH_INICIO, f"{fin_eq // 60:02d}:{fin_eq % 60:02d}")
    b = bars.copy()
    b.index = b.index + pd.Timedelta(minutes=desfase)
    return b, ventana


def preparar_sesion(path: str | Path, exclusiones: list[str] | None = None, cache_dir: Path | str | None = None,
                    sesion: str = "ny", usar_cache: bool = True) -> pd.DataFrame:
    """Como `preparar`, pero sobre la sesión indicada con el reloj desplazado (ver desplazar_sesion)."""
    if sesion == "ny":
        return preparar(path, exclusiones, cache_dir, usar_cache)
    path = Path(path)
    exclusiones = sorted(exclusiones or [])
    cache_dir = Path(cache_dir) if cache_dir else None
    clave = None
    if cache_dir is not None and usar_cache:
        firma = hashlib.sha256((hash_archivo(path) + json.dumps(exclusiones) + f"sesion-{sesion}"
                                + f"v{VERSION_INDICADORES}").encode()).hexdigest()[:16]
        clave = cache_dir / f"ind_{path.stem}_{firma}.parquet"
        if clave.exists():
            df = pd.read_parquet(clave)
            df.index = pd.DatetimeIndex(df.index).tz_convert(TZ)
            df.insert(5, "fecha", df.index.date)
            return df
    raw, ventana = desplazar_sesion(cargar_csv(path), sesion)
    bars = excluir_dias(añadir_indicadores(filtrar_rth(raw, *ventana)), exclusiones)
    if clave is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        escribir_parquet_atomico(bars.drop(columns=["fecha"]), clave)
    return bars


def escribir_parquet_atomico(df: pd.DataFrame, destino: Path, **kw) -> None:
    """Escribe a un temporal y renombra: otro proceso nunca lee un Parquet a medias."""
    destino = Path(destino)
    tmp = destino.with_name(destino.name + f".tmp{os.getpid()}")
    df.to_parquet(tmp, **kw)
    os.replace(tmp, destino)


def contrato_desde_nombre(path: str | Path, default: str = "MES") -> str:
    """Infiere el contrato del nombre del archivo (mnq_1m.csv → MNQ)."""
    nom = Path(path).name.lower()
    for c in ("mnq", "mes", "mgc", "nq", "es"):
        if nom.startswith(c + "_") or nom == c + ".csv":
            return {"nq": "MNQ", "es": "MES"}.get(c, c.upper())
    return default


# ------------------------------------------------------------- sintético --
def sintetico(
    n_dias: int = 250,
    bars_por_dia: int = 390,
    precio0: float = 5000.0,
    vol_anual: float = 0.16,
    seed: int = 0,
    prob_dia_tendencia: float = 0.35,
    reversion: float = 0.02,
    drift_mult: float = 1.2,
) -> pd.DataFrame:
    """
    Barras de 1 minuto con estructura de sesión: apertura volátil, mediodía
    tranquilo, cierre activo. Alterna días de tendencia y de rango.

    Sirve para probar el motor. NO para validar una estrategia.
    """
    rng = np.random.default_rng(seed)
    sigma_min = vol_anual / np.sqrt(252 * bars_por_dia)

    # curva en U de volatilidad intradía
    x = np.linspace(0, 1, bars_por_dia)
    perfil = 0.6 + 1.8 * np.exp(-((x - 0.02) / 0.10) ** 2) + 0.9 * np.exp(-((x - 0.98) / 0.12) ** 2)

    filas, precio = [], precio0
    inicio = pd.Timestamp("2025-01-02 09:30", tz=TZ)
    d = 0
    while len(filas) < n_dias * bars_por_dia:
        ts0 = inicio + pd.Timedelta(days=d)
        d += 1
        if ts0.weekday() >= 5:
            continue

        tendencia = rng.random() < prob_dia_tendencia
        drift = rng.normal(0, sigma_min * drift_mult) if tendencia else 0.0
        gap = precio * rng.normal(0, sigma_min * np.sqrt(bars_por_dia) * 0.4)
        precio += gap
        ancla = precio

        for k in range(bars_por_dia):
            s = sigma_min * perfil[k]
            ruido = rng.normal(0, s)
            rev = 0.0 if tendencia else -reversion * (precio - ancla) / precio
            ret = drift + ruido + rev
            nuevo = precio * (1 + ret)
            rango = abs(nuevo - precio) + precio * s * abs(rng.normal(0, 0.8))
            o, c = precio, nuevo
            hi = max(o, c) + rango * rng.random() * 0.5
            lo = min(o, c) - rango * rng.random() * 0.5
            v = max(1.0, rng.lognormal(np.log(1500 * perfil[k]), 0.35))
            filas.append((ts0 + pd.Timedelta(minutes=k),
                          round(o * 4) / 4, round(hi * 4) / 4,
                          round(lo * 4) / 4, round(c * 4) / 4, v))
            precio = nuevo

    df = pd.DataFrame(filas, columns=["dt", "open", "high", "low", "close", "volume"])
    return df.set_index("dt").sort_index()


# ------------------------------------------------- sesiones en vivo (v1.8) --
# Día operativo de Globex: empieza a las 18:00 ET (apertura de Asia) y termina a las 17:00 ET.
INICIO_DIA_OPERATIVO = "18:00"


def desfase_sesion(sesion: str) -> int:
    """Minutos que hay que sumar al reloj para que la sesión empiece a las 09:30 (0 para ny)."""
    ini, _ = SESIONES[sesion]
    return (_minutos(RTH_INICIO) - _minutos(ini)) % (24 * 60)


def ventana_equivalente(sesion: str) -> tuple[str, str]:
    """Ventana de la sesión en el reloj desplazado (empieza 09:30)."""
    ini, fin = SESIONES[sesion]
    dur = (_minutos(fin) - _minutos(ini)) % (24 * 60)
    fin_eq = _minutos(RTH_INICIO) + dur
    return RTH_INICIO, f"{fin_eq // 60:02d}:{fin_eq % 60:02d}"


def minutos_en_sesion(hora: pd.Timestamp, sesion: str) -> int | None:
    """Minutos transcurridos desde el inicio de la sesión, o None si `hora` (ET) está fuera de ella."""
    ini, fin = SESIONES[sesion]
    m = hora.hour * 60 + hora.minute
    rel = (m - _minutos(ini)) % (24 * 60)
    dur = (_minutos(fin) - _minutos(ini)) % (24 * 60)
    return rel if rel <= dur else None


def sesion_de(hora: pd.Timestamp, activas=None) -> str | None:
    """Sesión (ny / londres / asia) a la que pertenece `hora` ET; None entre el cierre de NY y Asia."""
    for s in (activas or SESIONES):
        if s in SESIONES and minutos_en_sesion(hora, s) is not None:
            return s
    return None


def inicio_sesion(hora: pd.Timestamp, sesion: str) -> pd.Timestamp:
    """Timestamp ET del inicio de la sesión que contiene (o precede a) `hora`."""
    ini, _ = SESIONES[sesion]
    m = hora.hour * 60 + hora.minute
    rel = (m - _minutos(ini)) % (24 * 60)
    return (hora - pd.Timedelta(minutes=rel)).floor("min")


def inicio_dia_operativo(hora: pd.Timestamp) -> pd.Timestamp:
    """18:00 ET más reciente: los límites diarios cuentan desde ahí (día de Globex)."""
    base = hora.normalize() + pd.Timedelta(minutes=_minutos(INICIO_DIA_OPERATIVO))
    return base if hora >= base else base - pd.Timedelta(days=1)


def etiqueta_fase(hora: pd.Timestamp) -> str:
    """Nombre legible del tramo: preaperturas incluidas (solo informativo para el vigilante y el cerebro)."""
    m = hora.hour * 60 + hora.minute
    if 8 * 60 <= m < 9 * 60 + 30:
        return "preapertura NY"
    if 2 * 60 <= m < 3 * 60:
        return "preapertura Londres"
    if 17 * 60 <= m < 18 * 60:
        return "preapertura Asia (mercado cerrado)"
    s = sesion_de(hora)
    return {"ny": "NY", "londres": "Londres", "asia": "Asia"}.get(s or "", "entre sesiones")
