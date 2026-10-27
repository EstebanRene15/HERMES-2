"""
Hermes — hermes/sesiones.py
Fase 1d (pre-registro 2026-10-26): mapa de calor del movimiento por sesión de Globex.
Descriptivo: no produce veredictos ni elige estrategias. Solo tramo de exploración (≤ 2022-12-30).

Por hora ET × día de la semana y por sesión (Asia 18:00–02:59, Londres 03:00–09:29, NY 09:30–15:59):
  |retorno 1 min| medio (ticks) · rango medio por barra (ticks) · volumen medio · retorno medio con
  signo (ticks) y t por clúster de día · fracción de barras con |retorno| > costo RT (1 contrato).
Salida: output/sesiones/<SYM>_hora_dia.csv, <SYM>_sesiones.csv, PNG con los mapas, resumen.json.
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
from .core.data import SESIONES
from .core.prop_sim import contratos_desde_config
from .exploracion import HASTA_EXPLORACION, _efecto
from .log import get

log = get("sesiones")
DIAS = ["lun", "mar", "mié", "jue", "vie", "dom"]


def etiqueta_sesion(minuto: np.ndarray) -> np.ndarray:
    out = np.full(len(minuto), "otro", dtype=object)
    for nombre, (ini, fin) in SESIONES.items():
        a, b = D._minutos(ini), D._minutos(fin)
        m = (minuto >= a) & (minuto <= b) if a <= b else (minuto >= a) | (minuto <= b)
        out[m] = nombre
    return out


def tablas(sym: str, raw: pd.DataFrame, tick: float, costo_ticks: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    b = raw.sort_index()
    c = b["close"].to_numpy(float)
    r = np.diff(c, prepend=np.nan)
    gap = np.diff(b.index.asi8, prepend=b.index.asi8[0]) > 90 * 1e9       # hueco > 90 s: no es un retorno de 1 min
    r[gap] = np.nan
    r_t = r / tick
    rango = (b["high"] - b["low"]).to_numpy(float) / tick
    vol = b["volume"].to_numpy(float)
    idx = pd.DatetimeIndex(b.index)
    hora, dow = idx.hour.to_numpy(), idx.dayofweek.to_numpy()
    minuto = (idx.hour * 60 + idx.minute).to_numpy()
    ses = etiqueta_sesion(minuto)
    # "día de sesión": para Asia (empieza 18:00) el día es el de la fecha siguiente, así el clúster es la sesión
    dia_ses = np.where(minuto >= D._minutos("18:00"), (idx + pd.Timedelta(hours=7)).normalize().asi8, idx.normalize().asi8)

    filas = []
    for h in range(24):
        for d in range(7):
            m = (hora == h) & (dow == d) & ~np.isnan(r_t)
            if m.sum() < 200:
                continue
            v = r_t[m]
            codes = pd.factorize(dia_ses[m])[0]
            S, N = np.bincount(codes, weights=v), np.bincount(codes)
            media = v.mean()
            se = np.sqrt(((S - media * N) ** 2).sum()) / len(v)
            filas.append({"hora_et": h, "dia": DIAS[d] if d < 5 else ("sáb" if d == 5 else "dom"), "dow": d, "n": int(m.sum()),
                          "abs_ret_ticks": float(np.abs(v).mean()), "rango_ticks": float(rango[m].mean()),
                          "volumen": float(vol[m].mean()), "ret_ticks": float(media), "t_ret": float(media / se) if se > 0 else np.nan,
                          "share_gt_costo": float((np.abs(v) > costo_ticks).mean()), "sesion": etiqueta_sesion(np.array([h * 60 + 30]))[0]})
    hora_dia = pd.DataFrame(filas)

    fs = []
    for nombre in list(SESIONES) + ["otro"]:
        m = (ses == nombre) & ~np.isnan(r_t)
        if m.sum() < 200:
            continue
        v = r_t[m]
        e = _efecto(v, dia_ses[m], n_boot=200)
        fs.append({"sesion": nombre, "n_barras": int(m.sum()), "abs_ret_ticks": float(np.abs(v).mean()),
                   "rango_ticks": float(rango[m].mean()), "volumen_medio": float(vol[m].mean()),
                   "volumen_share": float(vol[m].sum() / vol[~np.isnan(r_t)].sum()),
                   "ret_ticks": e["efecto"], "t_ret": e["t"], "ic_lo": e["ic_lo"], "ic_hi": e["ic_hi"],
                   "share_gt_costo": float((np.abs(v) > costo_ticks).mean()),
                   "rango_sesion_ticks": float(pd.Series(c[m]).groupby(dia_ses[m]).agg(lambda s: s.max() - s.min()).mean() / tick)})
    return hora_dia, pd.DataFrame(fs)


def graficar(sym: str, hora_dia: pd.DataFrame, out: Path) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    hechos = []
    for col, titulo in (("abs_ret_ticks", "|retorno 1 min| medio (ticks)"), ("volumen", "volumen medio por barra"),
                        ("share_gt_costo", "fracción de barras con |retorno| > costo RT")):
        piv = hora_dia[hora_dia.dow < 5].pivot(index="hora_et", columns="dow", values=col).reindex(range(24))
        fig, ax = plt.subplots(figsize=(6.5, 8))
        im = ax.imshow(piv.to_numpy(), aspect="auto", cmap="magma", origin="upper")
        ax.set_xticks(range(5), DIAS[:5])
        ax.set_yticks(range(24), [f"{h:02d}:00" for h in range(24)])
        ax.set_title(f"{sym} · {titulo}\nhora ET; Asia 18–03, Londres 03–09:30, NY 09:30–16 (exploración 2019–2022)")
        for y in (3, 9.5, 16, 18):
            ax.axhline(y - 0.5, color="cyan", lw=0.8, ls="--")
        fig.colorbar(im, ax=ax, shrink=0.6)
        fig.tight_layout()
        p = out / f"{sym}_mapa_{col}.png"
        fig.savefig(p, dpi=130)
        plt.close(fig)
        hechos.append(p)
    return hechos


def correr(archivos: dict[str, str | Path], out: str | Path, c: Config | None = None,
           hasta: str = HASTA_EXPLORACION, comando: str = "hermes sesiones") -> dict:
    c = c or cfg()
    if pd.Timestamp(hasta) > pd.Timestamp(HASTA_EXPLORACION):
        raise ValueError(f"--hasta {hasta} invade el tramo de confirmación (> {HASTA_EXPLORACION}), intocable.")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    specs = contratos_desde_config(c.contratos)
    slip = float(c.costos["slippage_base"])
    resumen = {}
    for sym, path in archivos.items():
        raw = D.cargar_csv(path)
        raw = raw.loc[: pd.Timestamp(hasta, tz=D.TZ) + pd.Timedelta(days=1)]
        spec = specs[sym]
        costo = spec.round_turn_cost / spec.tick_value + 2 * slip
        hd, fs = tablas(sym, raw, spec.tick_size, costo)
        hd.to_csv(out / f"{sym}_hora_dia.csv", index=False)
        fs.to_csv(out / f"{sym}_sesiones.csv", index=False)
        pngs = graficar(sym, hd, out)
        resumen[sym] = {"barras": int(len(raw)), "desde": str(raw.index[0].date()), "hasta": str(raw.index[-1].date()),
                        "costo_rt_ticks": costo, "sesiones": fs.to_dict(orient="records"), "png": [str(p) for p in pngs]}
        log.info(f"[{sym}] sesiones listas ({time.time()-t0:.0f}s)")
        print(f"\n[{sym}] costo RT {costo:.2f} ticks · exploración {resumen[sym]['desde']} → {resumen[sym]['hasta']}")
        print(fs[["sesion", "n_barras", "abs_ret_ticks", "rango_ticks", "volumen_medio", "volumen_share", "ret_ticks", "t_ret",
                  "share_gt_costo", "rango_sesion_ticks"]].to_string(index=False, float_format=lambda x: f"{x:,.3f}"))
    (out / "resumen.json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    manifiesto.escribir(out, comando, {"archivos": {k: str(v) for k, v in archivos.items()}, "hasta": hasta},
                        datos=archivos, semillas={"bootstrap": 0}, extra={"duracion_s": round(time.time() - t0, 1)})
    print(f"\nTodo en {out}/  ({time.time()-t0:.0f}s)")
    return resumen
