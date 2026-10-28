"""
Hermes — multiactivo/mapas.py
Mapas de calor de movimientos grandes por hora ET × día y por sesión, SOLO sobre el tramo de exploración.

Definiciones (fijadas antes de mirar los resultados, 2026-10-27):
  movimiento   |close − open| de la barra de 15 min, dividido por la mediana móvil de 20 días de ese mismo
               valor (así 2019 y 2022 son comparables).
  grande       movimiento normalizado ≥ percentil 90 del instrumento en la exploración.
  continuación tras una barra grande, signo de (close[t+4] − close[t]) igual al de la barra: la siguiente
               hora sigue en la misma dirección. También el promedio de esa continuación neta de spread,
               en unidades del tamaño de la barra grande.
  eficiencia   |Δ15m| medio / spread mediano a esa hora: cuánto se mueve el precio por cada unidad de costo.

Esto es descriptivo: no es evidencia de edge. Sirve para elegir dónde buscar (hipótesis H15–H19).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import RAIZ
from ..log import get
from . import datos as MD

log = get("multiactivo.mapas")

SESIONES_H = {"asia": (18, 3), "londres": (3, 9.5), "ny": (9.5, 16)}
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def sesion_de_hora(h: float) -> str:
    if h >= 18 or h < 2:
        return "asia"
    if h < 3:
        return "preapertura Londres"
    if h < 8:
        return "londres"
    if h < 9.5:
        return "preapertura NY"
    if h < 16:
        return "ny"
    return "cierre/pausa"


def marcar(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["mov"] = (d["close"] - d["open"]).abs()
    base = d["mov"].rolling(20 * 92, min_periods=500).median()
    d["mov_n"] = d["mov"] / base
    umbral = d["mov_n"].quantile(0.90)
    d["grande"] = d["mov_n"] >= umbral
    signo = np.sign(d["close"] - d["open"])
    fut = d["close"].shift(-4) - d["close"]
    d["sigue"] = (np.sign(fut) == signo) & (signo != 0)
    d["cont_neta"] = (fut * signo - d["spread"]) / d["mov"].replace(0, np.nan)
    d["hora"] = d.index.hour + d.index.minute / 60.0
    d["h"] = d.index.hour
    d["dia"] = d.index.dayofweek
    d["sesion"] = [sesion_de_hora(x) for x in d["hora"]]
    return d.dropna(subset=["mov_n"])


def tablas(clave: str) -> dict[str, pd.DataFrame]:
    d = marcar(MD.exploracion(clave))
    g = d[d["grande"]]
    p_grande = d.pivot_table(index="h", columns="dia", values="grande", aggfunc="mean").reindex(range(24))
    por_hora = pd.DataFrame({
        "p_grande": d.groupby("h")["grande"].mean(),
        "mov_medio": d.groupby("h")["mov"].mean(),
        "spread": d.groupby("h")["spread"].median(),
        "eficiencia": d.groupby("h")["mov"].mean() / d.groupby("h")["spread"].median(),
        "p_sigue_tras_grande": g.groupby("h")["sigue"].mean(),
        "cont_neta_tras_grande": g.groupby("h")["cont_neta"].mean(),
        "n_grandes": g.groupby("h").size(),
    }).reindex(range(24))
    por_sesion = pd.DataFrame({
        "p_grande": d.groupby("sesion")["grande"].mean(),
        "eficiencia": d.groupby("sesion")["mov"].mean() / d.groupby("sesion")["spread"].median(),
        "p_sigue_tras_grande": g.groupby("sesion")["sigue"].mean(),
        "cont_neta_tras_grande": g.groupby("sesion")["cont_neta"].mean(),
        "n_grandes": g.groupby("sesion").size(),
    })
    return {"p_grande": p_grande, "por_hora": por_hora, "por_sesion": por_sesion,
            "meta": pd.DataFrame([{"clave": clave, "desde": str(d.index[0]), "hasta": str(d.index[-1]), "barras": len(d)}])}


def graficar(clave: str, t: dict, carpeta: Path) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ins = MD.INSTRUMENTOS[clave]
    fig, ax = plt.subplots(1, 3, figsize=(17, 6.2), gridspec_kw={"width_ratios": [1.15, 1, 1]})
    m = t["p_grande"]
    cols = [c for c in m.columns if c in range(7)]
    im = ax[0].imshow(m[cols].to_numpy() * 100, aspect="auto", cmap="magma", origin="lower")
    ax[0].set_xticks(range(len(cols)), [DIAS[c] for c in cols])
    ax[0].set_yticks(range(0, 24, 2), [f"{h:02d}" for h in range(0, 24, 2)])
    ax[0].set_ylabel("hora ET")
    ax[0].set_title("% de barras de 15 min con movimiento grande (≥ p90)")
    fig.colorbar(im, ax=ax[0], fraction=0.046, pad=0.04)
    ph = t["por_hora"]
    for a in ax[1:]:
        for ses, (i, f), color in (("asia", (18, 24), "#d8e6f3"), ("asia", (0, 2), "#d8e6f3"), ("londres", (3, 8), "#e6f0dc"),
                                   ("ny", (9.5, 16), "#f6e5d6")):
            a.axvspan(i - 0.5, f - 0.5, color=color, zorder=0)
    ax[1].bar(ph.index, ph["eficiencia"], color="#3b6ea5")
    ax[1].set_title("Eficiencia: |Δ15m| medio / spread")
    ax[1].set_xlabel("hora ET (azul Asia · verde Londres · naranja NY)")
    ax[2].bar(ph.index, ph["p_sigue_tras_grande"] * 100 - 50, color=np.where(ph["p_sigue_tras_grande"] >= 0.5, "#2e8b57", "#b03a2e"))
    ax[2].axhline(0, color="black", lw=0.8)
    ax[2].set_title("Tras un movimiento grande: % que sigue 1 h − 50")
    ax[2].set_xlabel("hora ET")
    fig.suptitle(f"{ins.nombre} ({ins.simbolo_mt5}) · exploración {t['meta'].desde[0][:10]} → {t['meta'].hasta[0][:10]} · descriptivo, no es edge")
    fig.tight_layout()
    p = carpeta / f"mapa_{clave.lower()}.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def correr(carpeta: Path | None = None) -> Path:
    carpeta = Path(carpeta) if carpeta else RAIZ / "output" / "multiactivo" / "mapas"
    carpeta.mkdir(parents=True, exist_ok=True)
    resumen = {}
    for k in MD.INSTRUMENTOS:
        t = tablas(k)
        graficar(k, t, carpeta)
        t["por_hora"].to_csv(carpeta / f"por_hora_{k.lower()}.csv", float_format="%.5f")
        t["por_sesion"].to_csv(carpeta / f"por_sesion_{k.lower()}.csv", float_format="%.5f")
        t["p_grande"].to_csv(carpeta / f"p_grande_hora_dia_{k.lower()}.csv", float_format="%.5f")
        ph = t["por_hora"]
        top = ph.sort_values("p_grande", ascending=False).head(4)
        resumen[k] = {"tramo": [t["meta"].desde[0], t["meta"].hasta[0]],
                      "horas_con_mas_movimientos_grandes": {int(h): round(float(v), 4) for h, v in top["p_grande"].items()},
                      "horas_mas_eficientes": {int(h): round(float(v), 2) for h, v in ph["eficiencia"].nlargest(4).items()},
                      "por_sesion": json.loads(t["por_sesion"].round(4).to_json(orient="index"))}
        log.info(f"mapa {k}: horas top {list(top.index)}")
    (carpeta / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=1), encoding="utf-8")
    return carpeta
