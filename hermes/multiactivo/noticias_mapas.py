"""
Hermes — multiactivo/noticias_mapas.py
Mapas de la Fase 3 (contrato C.4 de la especificación v2.1), SOLO con el tramo de exploración:

  mapa_eventos_<ins>.csv/.png      filas = tipo de evento del día (+ "sin evento"), columnas = franjas de 15 min del día
                                   de Globex (18:00 → 16:45 ET), valor = mediana de |retorno| de la barra en pb
  mapa_minuto_<evento>_<ins>.png   NQ y ES, eventos de impacto alto: mediana de |retorno| de 1 minuto de −30 a +120 min
                                   alrededor del dato, contra la misma hora en días sin ningún evento en esa ventana

Magnitud = escala secuencial de un solo tono (azul claro → oscuro). El perfil por minuto: dos series en un solo eje
(evento azul, normal naranja; par validado con el validador de paletas), leyenda y etiqueta directa.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .estrategias import dia_operativo

ET = "America/New_York"
AZULES = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]   # pasos 100 → 700
EVENTO, NORMAL = "#2a78d6", "#eb6834"
TINTA, TINTA_2, MUDA, FONDO = "#0b0b0b", "#52514e", "#898781", "#fcfcfb"
FRANJAS = [f"{h:02d}:{m:02d}" for h in list(range(18, 24)) + list(range(0, 17)) for m in (0, 15, 30, 45)]
ALTO = ("CPI", "NFP", "FOMC", "FOMC_PC", "ECB", "ECB_PC")


def tabla_eventos(df15: pd.DataFrame, cal: pd.DataFrame, ocup: dict, ins: str) -> pd.DataFrame:
    """Mediana de |retorno| (pb) por tipo de evento del día × franja de 15 min. El día operativo de una barra es el
    de Globex (18:00 abre el siguiente); los datos del calendario caen de día, en su misma fecha."""
    ret = (df15["close"] / df15["open"] - 1).abs() * 1e4
    t = pd.DataFrame({"r": ret.to_numpy(), "dia": [str(d) for d in dia_operativo(df15.index)],
                      "franja": df15.index.strftime("%H:%M")})
    mueve = cal[cal["instrumentos"].str.split(";").apply(lambda xs: ins in xs)]
    filas = {}
    for cod in sorted(mueve["evento"].unique()):
        dias = set(mueve.loc[mueve["evento"] == cod, "fecha"])
        g = t[t["dia"].isin(dias)]
        if g["dia"].nunique() >= 5:
            filas[f"{cod} (n {g['dia'].nunique()})"] = g.groupby("franja")["r"].median()
    sin = t[~t["dia"].isin(set(ocup))]
    filas[f"sin evento (n {sin['dia'].nunique()})"] = sin.groupby("franja")["r"].median()
    return pd.DataFrame(filas).T.reindex(columns=FRANJAS).round(2)


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def dibujar_mapa(tabla: pd.DataFrame, titulo: str, destino: Path) -> None:
    plt = _plt()
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("azul", AZULES)
    cmap.set_bad(FONDO)
    v = tabla.to_numpy(dtype=float)
    vmax = float(np.nanpercentile(v, 98)) if np.isfinite(v).any() else 1.0
    fig, ax = plt.subplots(figsize=(16, 0.42 * len(tabla) + 1.8), facecolor=FONDO)
    ax.set_facecolor(FONDO)
    im = ax.imshow(np.ma.masked_invalid(v), aspect="auto", cmap=cmap, vmin=0, vmax=vmax, interpolation="nearest")
    ax.set_yticks(range(len(tabla)), tabla.index, color=TINTA, fontsize=9)
    horas = [i for i, f in enumerate(FRANJAS) if f.endswith(":00")]
    ax.set_xticks(horas, [FRANJAS[i][:2] for i in horas], color=TINTA_2, fontsize=8)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xlabel("hora ET (día de Globex: 18:00 → 17:00)", color=TINTA_2, fontsize=9)
    ax.set_title(titulo, color=TINTA, fontsize=11, loc="left")
    cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
    cb.set_label("mediana de |retorno| de la barra (pb)", color=TINTA_2, fontsize=8)
    cb.outline.set_visible(False)
    cb.ax.tick_params(colors=TINTA_2, labelsize=8, length=0)
    fig.tight_layout()
    fig.savefig(destino, dpi=110, facecolor=FONDO)
    plt.close(fig)


def perfil_minuto(df1: pd.DataFrame, cal: pd.DataFrame, ocup: dict, evento: str,
                  antes: int = 30, despues: int = 120) -> tuple[pd.Series, pd.Series, int] | None:
    """Mediana de |retorno| de 1 minuto (pb) por minuto relativo al dato, y la de días sin eventos en esa ventana."""
    off = np.arange(-antes, despues)
    ret = (df1["close"] / df1["open"] - 1).abs() * 1e4
    occ = cal[cal["evento"] == evento]
    occ = occ[(occ["ts"] >= df1.index[0]) & (occ["ts"] <= df1.index[-1])]
    if len(occ) < 5:
        return None

    def matriz(ts) -> np.ndarray:
        q = pd.DatetimeIndex(ts).repeat(len(off)) + pd.to_timedelta(np.tile(off, len(ts)), unit="min")
        return ret.reindex(q).to_numpy().reshape(len(ts), len(off))
    ev = np.nanmedian(matriz(occ["ts"]), axis=0)
    hhmm = occ["hora_et"].mode().iloc[0]
    h, m = (int(x) for x in hhmm.split(":"))
    fechas = sorted(set(df1.index.strftime("%Y-%m-%d")))
    libres = [f for f in fechas if pd.Timestamp(f).dayofweek < 5
              and not any(-antes - 30 <= x - (h * 60 + m) <= despues + 30 for x in ocup.get(f, ()))][-300:]
    ts = pd.DatetimeIndex(pd.to_datetime([f"{f} {hhmm}" for f in libres])).tz_localize(ET, ambiguous="NaT",
                                                                                         nonexistent="NaT")
    base = np.nanmedian(matriz(ts[ts.notna()]), axis=0)
    return pd.Series(ev, index=off), pd.Series(base, index=off), int(len(occ))


def dibujar_perfil(ev: pd.Series, base: pd.Series, n: int, titulo: str, destino: Path) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(9, 4.2), facecolor=FONDO)
    ax.set_facecolor(FONDO)
    ax.plot(base.index, base.to_numpy(), color=NORMAL, lw=2, label="día normal, misma hora")
    ax.plot(ev.index, ev.to_numpy(), color=EVENTO, lw=2, label=f"con el dato (n {n})")
    ax.axvline(0, color=MUDA, lw=1, ls=(0, (2, 3)))
    x = ev.index[-1]
    ye, yb = float(ev.iloc[-1]), float(base.iloc[-1])
    sep = 0.07 * float(np.nanmax([ev.max(), base.max()]))           # etiquetas directas sin choque
    if abs(ye - yb) < sep:
        medio, signo = (ye + yb) / 2, 1 if ye >= yb else -1
        ye, yb = medio + signo * sep / 2, medio - signo * sep / 2
    ax.annotate("con el dato", (x, ye), xytext=(4, 0), textcoords="offset points", color=TINTA, fontsize=8, va="center")
    ax.annotate("normal", (x, yb), xytext=(4, 0), textcoords="offset points", color=TINTA, fontsize=8, va="center")
    ax.set_xlabel("minutos desde el dato", color=TINTA_2, fontsize=9)
    ax.set_ylabel("mediana de |retorno| de 1 min (pb)", color=TINTA_2, fontsize=9)
    ax.set_title(titulo, color=TINTA, fontsize=11, loc="left")
    ax.grid(axis="y", color="#e8e7e3", lw=0.8)
    ax.tick_params(colors=TINTA_2, labelsize=8, length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_ylim(bottom=0)
    ax.legend(loc="upper right", frameon=False, fontsize=8, labelcolor=TINTA)
    fig.tight_layout()
    fig.savefig(destino, dpi=110, facecolor=FONDO)
    plt.close(fig)


def correr(cal: pd.DataFrame, ocup: dict, datos: dict, carpeta: Path) -> list[str]:
    """datos = {ins: (df15, df1 | None)} de exploración. Devuelve los archivos escritos."""
    hechos = []
    for ins, (df15, df1) in datos.items():
        if df15 is None or not len(df15):
            continue
        t = tabla_eventos(df15, cal, ocup, ins)
        t.to_csv(carpeta / f"mapa_eventos_{ins.lower()}.csv")
        desde, hasta = df15.index[0].strftime("%Y-%m-%d"), df15.index[-1].strftime("%Y-%m-%d")
        dibujar_mapa(t, f"{ins}: |retorno| por franja de 15 min según el dato del día (exploración {desde} a {hasta})",
                     carpeta / f"mapa_eventos_{ins.lower()}.png")
        hechos += [f"mapa_eventos_{ins.lower()}.csv", f"mapa_eventos_{ins.lower()}.png"]
        if df1 is None:
            continue
        mueve = cal[cal["instrumentos"].str.split(";").apply(lambda xs: ins in xs)]
        for ev in ALTO:
            r = perfil_minuto(df1, mueve, ocup, ev)
            if r is None:
                continue
            nombre = f"mapa_minuto_{ev.lower()}_{ins.lower()}.png"
            dibujar_perfil(*r, f"{ins} · {ev}: |retorno| por minuto alrededor del dato ({desde[:4]} a {hasta[:4]})",
                           carpeta / nombre)
            hechos.append(nombre)
    return hechos
