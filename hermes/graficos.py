"""
Hermes — hermes/graficos.py
Gráficos estáticos (PNG) de lo que ya está en output/: para que Esteban vea lo
mismo que Hermes mide. Ningún número nace acá: todo sale de los CSV.

  exploracion   lead-lag MES↔MNQ, autocorrelación por horizonte, mapa hora×día,
                retorno condicionado por decil.
  fase1         expectancy OOS por celda (base vs estrés) y curvas de equity OOS.

Paleta: referencia validada del método de visualización (categórica en orden
fijo, divergente azul↔rojo con gris neutro, tinta y rejilla recesivas).
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402

SERIE = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
SUPERFICIE, TINTA, TINTA2, APAGADO, REJILLA, EJE = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
DIVERGENTE = LinearSegmentedColormap.from_list("hermes_div", ["#1c5cab", "#86b6ef", "#f0efec", "#ec9a9a", "#d03b3b"])


def _estilo():
    plt.rcParams.update({
        "figure.facecolor": SUPERFICIE, "axes.facecolor": SUPERFICIE, "savefig.facecolor": SUPERFICIE,
        "axes.edgecolor": EJE, "axes.labelcolor": TINTA2, "xtick.color": APAGADO, "ytick.color": APAGADO,
        "text.color": TINTA, "grid.color": REJILLA, "grid.linewidth": 0.6, "axes.grid": True,
        "axes.spines.top": False, "axes.spines.right": False, "font.family": "sans-serif",
        "font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold", "legend.frameon": False,
        "lines.linewidth": 2, "lines.markersize": 5,
    })


def _guardar(fig, path: Path, nota: str = "") -> Path:
    if nota:
        fig.text(0.01, 0.005, nota, fontsize=7, color=APAGADO, ha="left", va="bottom")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


# ------------------------------------------------------------ exploración --
def nota_puerta_de(ver: pd.DataFrame) -> str:
    n_pasa = int((ver.veredicto == "PASA").sum())
    return "ninguna celda pasa la puerta" if n_pasa == 0 else f"{n_pasa} celda(s) pasan la puerta"


def graficos_exploracion(carpeta: Path, out: Path) -> list[Path]:
    _estilo()
    carpeta = Path(carpeta)
    if not carpeta.exists() or not any(carpeta.glob("*.csv")):
        return []
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    hechos = []
    fuente = f"Fuente: {carpeta.name}/ · tramo de exploración (sin veredictos)"

    resumen = {}
    if (carpeta / "resumen.json").exists():
        resumen = json.loads((carpeta / "resumen.json").read_text(encoding="utf-8"))
    costos = resumen.get("costo_rt_ticks_1_contrato", {})
    nota_costo = (" · costo RT 1 contrato ≈ " + " / ".join(f"{v:.1f} ticks {k}" for k, v in costos.items())) if costos else ""
    nota_umbral = (f" · umbral |t| ≥ {resumen['umbral_t']}: {resumen['candidatas']} candidata(s)"
                   if "umbral_t" in resumen else "")

    ll = carpeta / "lead_lag.csv"
    if ll.exists():
        d = pd.read_csv(ll)
        k0 = float(d.loc[d.k == 0, "corr"].iloc[0]) if (d.k == 0).any() else float("nan")
        resto = d[d.k != 0]
        lim = max(0.01, float(np.nanmax(np.abs(resto["corr"]))) * 1.4) if len(resto) else 0.03
        fig, ax = plt.subplots(figsize=(7, 3.6))
        ax.axhline(0, color=EJE, linewidth=1)
        ax.bar(d.k, d["corr"], color=[SERIE[0] if k >= 0 else SERIE[1] for k in d.k], width=0.7)
        for k, v in zip(d.k, d["corr"]):
            if abs(k) <= 2 and k != 0:
                ax.annotate(f"{v:+.3f}", (k, v), textcoords="offset points", xytext=(0, 4 if v >= 0 else -10),
                            ha="center", fontsize=7, color=TINTA2)
        ax.set_ylim(-lim, lim)
        ax.set_xlabel("retardo k (min)  ·  azul: MES adelanta a MNQ  ·  naranja: MNQ adelanta a MES")
        ax.set_ylabel("corr(r_MES_t, r_MNQ_t+k)")
        ax.set_title(f"Lead-lag MES ↔ MNQ, retornos de 1 min (k=0 fuera de escala: {k0:.3f})")
        hechos.append(_guardar(fig, out / "exploracion_lead_lag.png", fuente))

    autos = [(i, sym) for i, sym in enumerate(("MES", "MNQ")) if (carpeta / f"autocorr_{sym}.csv").exists()]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=False)
    for i, sym in autos:
        d = pd.read_csv(carpeta / f"autocorr_{sym}.csv")
        axes[0].plot(d.h, d.rho, marker="o", color=SERIE[i], label=sym)
        axes[1].plot(d.h, d.continuacion_ticks, marker="o", color=SERIE[i], label=sym)
    if not autos:
        plt.close(fig)
    axes[0].axhline(0, color=EJE, linewidth=1)
    axes[0].set_title("Autocorrelación de retornos por horizonte")
    axes[0].set_xlabel("h (min)")
    axes[0].set_ylabel("ρ(r_k, r_k+1)")
    axes[0].legend()
    axes[1].axhline(0, color=EJE, linewidth=1)
    axes[1].set_title("Continuación operable (ticks, bruto)")
    axes[1].set_xlabel("h (min)")
    axes[1].set_ylabel("ret siguiente × signo del anterior")
    axes[1].legend()
    if autos:
        hechos.append(_guardar(fig, out / "exploracion_autocorrelacion.png", fuente + nota_costo))

    for sym in ("MES", "MNQ"):
        p = carpeta / f"hora_dow_{sym}.csv"
        if not p.exists():
            continue
        d = pd.read_csv(p)
        piv = d.pivot(index="hora_et", columns="dow", values="ret_medio_ticks")
        tpv = d.pivot(index="hora_et", columns="dow", values="t")
        vals = np.abs(piv.to_numpy(dtype=float))
        lim = float(np.nanmax(vals)) if np.isfinite(vals).any() and np.nanmax(vals) > 0 else 1.0
        fig, ax = plt.subplots(figsize=(6.2, 3.8))
        im = ax.imshow(piv.to_numpy(), cmap=DIVERGENTE, norm=TwoSlopeNorm(0, -lim, lim), aspect="auto")
        ax.set_xticks(range(piv.shape[1]), ["lun", "mar", "mié", "jue", "vie"][: piv.shape[1]])
        # la "hora 9" es solo 09:30–09:59 (media hora); el resto son horas completas
        ax.set_yticks(range(piv.shape[0]), [("09:30–09:59" if h == 9 else f"{h:02d}:00") for h in piv.index])
        ax.grid(False)
        for r in range(piv.shape[0]):
            for cc in range(piv.shape[1]):
                v, t = piv.iat[r, cc], tpv.iat[r, cc]
                if np.isnan(v):
                    continue
                ax.text(cc, r, f"{v:+.0f}\n(t {t:.1f})", ha="center", va="center", fontsize=7,
                        color=TINTA if abs(v) < lim * 0.6 else SUPERFICIE)
        fig.colorbar(im, ax=ax, shrink=0.8, label="retorno medio de la hora (ticks)")
        ax.set_title(f"{sym}: retorno medio por hora ET × día de semana")
        hechos.append(_guardar(fig, out / f"exploracion_hora_dow_{sym}.png", fuente + nota_umbral))

    for sym in ("MES", "MNQ"):
        p = carpeta / f"condicionado_{sym}.csv"
        if not p.exists():
            continue
        d = pd.read_csv(p)
        vars_ = list(d.variable.unique())
        fig, axes = plt.subplots(1, len(vars_), figsize=(2.6 * len(vars_), 3.4), sharey=True)
        for ax, v in zip(np.atleast_1d(axes), vars_):
            g = d[d.variable == v]
            ax.axhline(0, color=EJE, linewidth=1)
            ax.bar(g.decil, g.ret30_ticks, color=SERIE[0], width=0.7)
            ax.errorbar(g.decil, g.ret30_ticks, yerr=[g.ret30_ticks - g.ic_lo, g.ic_hi - g.ret30_ticks],
                        fmt="none", ecolor=TINTA2, elinewidth=0.8, capsize=2)
            ax.set_title(v, fontsize=9)
            ax.set_xlabel("decil")
        np.atleast_1d(axes)[0].set_ylabel("ret 30 min siguientes (ticks)")
        fig.suptitle(f"{sym}: retorno condicionado por decil (IC95% bootstrap por días)", fontsize=10, fontweight="bold")
        hechos.append(_guardar(fig, out / f"exploracion_condicionado_{sym}.png", fuente))
    return hechos


# ----------------------------------------------------------------- fase 1 --
def graficos_fase1(carpeta: Path, out: Path) -> list[Path]:
    _estilo()
    carpeta, out = Path(carpeta), Path(out)
    if not (carpeta / "veredictos.csv").exists():
        return []
    out.mkdir(parents=True, exist_ok=True)
    hechos = []
    ver = pd.read_csv(carpeta / "veredictos.csv")
    ver["celda"] = ver.estrategia + " / " + ver.contrato + " / " + ver.clasif
    ver = ver.sort_values("exp_R_base")
    fig, ax = plt.subplots(figsize=(8, 0.32 * len(ver) + 1.5))
    y = np.arange(len(ver))
    ax.axvline(0, color=EJE, linewidth=1)
    ax.barh(y + 0.18, ver.exp_R_base, height=0.34, color=SERIE[0], label="base (0.5 tick/lado)")
    ax.barh(y - 0.18, ver.exp_R_estres, height=0.34, color=SERIE[1], label="estrés (1.0 tick/lado)")
    ax.set_yticks(y, ver.celda, fontsize=7)
    ax.set_xlabel("expectancy OOS (R por operación)")
    ax.set_title(f"Fase 1 — expectancy OOS por celda · {int((ver.veredicto == 'PASA').sum())} de {len(ver)} pasan la puerta")
    ax.legend(loc="upper left")
    for yi, (n, v) in enumerate(zip(ver.n_oos, ver.exp_R_base)):
        ax.text(max(v, 0) + 0.004, yi + 0.18, f"n={n}", va="center", fontsize=6.5, color=TINTA2)
    hechos.append(_guardar(fig, out / "fase1_expectancy_celdas.png", f"Fuente: {carpeta.name}/veredictos.csv"))

    # curvas de equity OOS (base, reglas/ninguno) por contrato
    nota_puerta = nota_puerta_de(ver)
    for sym in ver.contrato.unique():
        fig, ax = plt.subplots(figsize=(8, 3.8))
        k = 0
        for _, r in ver[(ver.contrato == sym) & (ver.clasif.isin(["reglas", "ninguno"]))].iterrows():
            p = carpeta / f"trades_{sym}_{r.clasif}_base_{r.estrategia}.csv"
            if not p.exists():
                continue
            t = pd.read_csv(p)
            t["exit_time"] = pd.to_datetime(t["exit_time"], utc=True).dt.tz_convert("America/New_York")
            eq = t.sort_values("exit_time")
            ax.plot(eq.exit_time.dt.tz_localize(None), eq.pnl.cumsum(), color=SERIE[k % len(SERIE)],
                    label=f"{r.estrategia} (n={len(t)})")
            k += 1
        ax.axhline(0, color=EJE, linewidth=1)
        ax.set_title(f"{sym}: equity OOS acumulada, escenario base (clasificador por reglas o sin régimen)")
        ax.set_ylabel("P&L neto acumulado (USD)")
        ax.legend(fontsize=7, ncol=2)
        hechos.append(_guardar(fig, out / f"fase1_equity_oos_{sym}.png",
                               f"Fuente: {carpeta.name}/trades_*.csv · solo OOS, con costos · {nota_puerta}"))
    return hechos
