"""
Hermes — hermes/fase1.py
Orquestador de la Fase 1: corre TODA la matriz de escenarios y deja tablas
listas para el edge-log y el REPORTE_FASE1.

Matriz:  {MES, MNQ} × {reglas, GMM} × {slippage base, estrés}
         × estrategias (las que no usan régimen se corren una sola vez por contrato)

Veredicto por estrategia/contrato/clasificador:
  PASA solo si cumple la puerta (n_oos ≥ 200, exp > 0, p corregido < 0.05)
  en el escenario BASE **y** en el de ESTRÉS. Si solo funciona con slippage
  bajo, no funciona.

Multiplicidad: `p_corr` es la corrección del motor (Šidák, grilla × pliegues)
y es la que manda. `p_global_V` = Bonferroni adicional sobre las celdas de
selección de la corrida (propuesta NO aplicada; se muestra como referencia).

Supervivencia prop: para toda celda con expectancy OOS > 0 (pase o no la
puerta), bootstrap por bloques de días del P&L OOS y barrido de sizing bajo
las tres firmas. Lo que no pasa la puerta se marca "solo informativo".

Cada corrida escribe manifiesto.json (commit, hash de datos, parámetros,
semillas, versión del motor) y, salvo --no-vigente, apunta output/vigente.json
a su carpeta para que `hermes senal` lea esa validación y no otra.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import manifiesto
from .config import RAIZ, Config, cfg
from .core import data as D
from .core.engine import CostModel
from .core.prop_sim import PropRules, contratos_desde_config, daily_from_trades, montecarlo, sampler_bloques
from .core.strategies import SIN_REGIMEN
from .core.walkforward import RegimenPorPliegue, tabla_pliegues, walk_forward_escenarios
from .log import get

log = get("fase1")


def pasa(m: dict, c: Config) -> bool:
    p = m.get("p_corregido")
    return (m.get("n", 0) >= int(c.puerta["min_n_oos"]) and m.get("expectancy_R", -1) > 0
            and (p if p is not None and not np.isnan(p) else 1) < float(c.puerta["max_p"]))


def _f(x):
    return None if (x is None or (isinstance(x, float) and np.isnan(x))) else x


# ----------------------------------------------------------- análisis --
def por_regimen(tr: pd.DataFrame) -> pd.DataFrame:
    if not len(tr):
        return pd.DataFrame()
    g = tr.groupby("regimen")
    return pd.DataFrame({"n": g.size(), "exp_R": g["r_multiplo"].mean(),
                         "win": g["r_multiplo"].apply(lambda s: (s > 0).mean()),
                         "pnl": g["pnl"].sum()})


def por_hora(tr: pd.DataFrame) -> pd.DataFrame:
    if not len(tr):
        return pd.DataFrame()
    t = tr.copy()
    et = pd.DatetimeIndex(pd.to_datetime(t["entry_time"], utc=True))
    t["hora_et"] = et.tz_convert("America/New_York").hour
    t["hora_col"] = et.tz_convert("America/Bogota").hour
    g = t.groupby("hora_et")
    return pd.DataFrame({"hora_col_moda": g["hora_col"].agg(lambda s: s.mode().iloc[0]),
                         "n": g.size(), "exp_R": g["r_multiplo"].mean(),
                         "pnl": g["pnl"].sum()})


def por_anio(tr: pd.DataFrame) -> pd.DataFrame:
    if not len(tr):
        return pd.DataFrame()
    y = pd.DatetimeIndex(pd.to_datetime(tr["entry_time"], utc=True)).tz_convert("America/New_York").year
    g = tr.groupby(y)
    return pd.DataFrame({"n": g.size(), "exp_R": g["r_multiplo"].mean(), "pnl": g["pnl"].sum()})


# -------------------------------------------------------- prop / sizing --
def barrido_prop(trades: pd.DataFrame, base: int, c: Config, calendario=None,
                 n_paths: int | None = None, horizonte: int | None = None) -> pd.DataFrame:
    diario = daily_from_trades(trades, calendario)
    fab = sampler_bloques(diario, base, horizonte or int(c.prop["horizonte_dias"]), int(c.prop["bloque_dias"]))
    filas = []
    for f in c.prop["firmas"]:
        r = PropRules.from_config(f)
        for size in c.prop["tamanos"]:
            st = montecarlo(lambda s, k=size: fab(k, s), r, n_paths or int(c.prop["paths"]))
            filas.append({"firma": f, "firma_verificada": r.verificada, "contratos": size,
                          **{k: st[k] for k in ("aprob_%", "muere_antes_%", "superv_%",
                                                "dias_medianos", "pnl_medio", "pnl_p10")}})
    return pd.DataFrame(filas)


# ------------------------------------------------------------ tramos --
def recortar_tramo(bars: pd.DataFrame, desde: str | None, hasta: str | None,
                   dias_is: int) -> tuple[pd.DataFrame, dict]:
    """
    Recorta `bars` a las sesiones [desde − dias_is, hasta] (en sesiones, no en
    días de calendario) para que el primer OOS del walk-forward empiece
    exactamente en `desde`. Si no hay `dias_is` sesiones antes de `desde`, se usa
    lo que haya y `oos_desde_efectivo` lo delata. Sin `desde` ni `hasta` devuelve
    los datos intactos. Lanza ValueError si no queda ninguna sesión.
    """
    fechas = np.array(sorted(set(pd.DatetimeIndex(bars.index).date)))
    info = {"desde": desde, "hasta": hasta, "sesiones_antes": int(len(fechas)),
            "oos_desde_efectivo": None, "sesiones": int(len(fechas))}
    if desde is None and hasta is None:
        return bars, info
    ini, fin = 0, len(fechas)
    if desde is not None:
        pos = int(np.searchsorted(fechas, pd.Timestamp(desde).date()))
        if pos >= len(fechas):
            raise ValueError(f"--desde {desde} es posterior a la última sesión ({fechas[-1]})")
        ini = max(0, pos - int(dias_is))
    if hasta is not None:
        fin = int(np.searchsorted(fechas, pd.Timestamp(hasta).date(), side="right"))
    if fin <= ini:
        raise ValueError(f"el tramo [{desde}, {hasta}] no contiene sesiones")
    sel = fechas[ini:fin]
    norm = pd.DatetimeIndex(bars.index).normalize()
    tz = bars.index.tz
    keep = (norm >= pd.Timestamp(sel[0], tz=tz)) & (norm <= pd.Timestamp(sel[-1], tz=tz))
    out = bars[np.asarray(keep)]
    k = ini + int(dias_is) if desde is not None else int(dias_is)
    info.update({"sesiones": int(len(sel)), "primera_sesion": str(sel[0]), "ultima_sesion": str(sel[-1]),
                 "oos_desde_efectivo": str(fechas[k]) if k < fin else None})
    return out, info


# -------------------------------------------------------------- main --
def correr(archivos: dict[str, str | Path], out: str | Path, c: Config | None = None,
           rapido: bool = False, estrategias: list[str] | None = None, contratos: int | None = None,
           dias_is: int | None = None, dias_oos: int | None = None, paths: int | None = None,
           horizonte: int | None = None, vigente: bool = True, usar_cache: bool = True,
           comando: str = "hermes fase1", seed: int | None = None,
           desde: str | None = None, hasta: str | None = None,
           min_trades_is: int | None = None, sesion: str | None = None) -> pd.DataFrame:
    """
    archivos: {"MES": ruta, "MNQ": ruta}. La clave fija las specs del contrato
    con que se valora (ES/NQ se valoran como MES/MNQ: historia larga).
    `desde`/`hasta` recortan el tramo (ver recortar_tramo). Devuelve la tabla de veredictos.
    """
    c = c or cfg()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    contratos = contratos or int(c.walkforward["contratos"])
    dias_is = dias_is or int(c.walkforward["dias_is"])
    dias_oos = dias_oos or int(c.walkforward["dias_oos"])
    seed = int(c.walkforward["seed"]) if seed is None else seed
    min_trades_is = int(c.walkforward["min_trades_is"]) if min_trades_is is None else int(min_trades_is)
    # Las estrategias con `requiere_tramo` (ronda 3) solo corren con --desde/--hasta: sin tramo
    # se excluyen del default (con aviso) y, pedidas por nombre, se rechazan. Evita quemar el
    # holdout 2023→ al re-correr la matriz completa.
    con_tramo = bool(desde or hasta)
    if estrategias:
        sin_tramo = [e for e in estrategias if c.estrategias[e].get("requiere_tramo") and not con_tramo]
        if sin_tramo:
            raise ValueError(f"{sin_tramo} requieren --desde/--hasta (tramo pre-registrado); no se corren sobre toda la muestra")
        estrategias = list(estrategias)
    else:
        todas = c.nombres_estrategias()
        estrategias = [e for e in todas if con_tramo or not c.estrategias[e].get("requiere_tramo")]
        for e in set(todas) - set(estrategias):
            log.info(f"{e}: excluida del default (requiere --desde/--hasta)")
    specs = contratos_desde_config(c.contratos)
    clasifs = ["reglas"] if rapido else ["reglas", "gmm"]
    cache_dir = c.ruta("cache") if usar_cache else None
    slip = {"base": float(c.costos["slippage_base"]), "estres": float(c.costos["slippage_estres"])}

    params = {"archivos": {k: str(v) for k, v in archivos.items()}, "contratos": contratos,
              "dias_is": dias_is, "dias_oos": dias_oos, "estrategias": estrategias, "clasificadores": clasifs,
              "slippage": slip, "paths": paths or int(c.prop["paths"]),
              "horizonte": horizonte or int(c.prop["horizonte_dias"]), "desde": desde, "hasta": hasta,
              "min_trades_is": min_trades_is, "sesion": sesion or "ny",
              "config": c.como_dict()}
    filas, extra, mem = [], {}, {}
    t0 = time.time()
    exclus_aplicadas = {}

    rth = (c.hermes["rth_inicio"], c.hermes["rth_fin"])
    for sym, path in archivos.items():
        path = Path(path)
        exclus = D.leer_exclusiones(c.ruta("exclusiones"), path)
        exclus_aplicadas[sym] = exclus
        if sesion and sesion != "ny":
            # Fase 1d: sesión de Globex con el reloj desplazado (ver core/data.desplazar_sesion)
            bars = D.preparar_sesion(path, exclus, cache_dir, sesion=sesion, usar_cache=usar_cache)
        else:
            bars = D.preparar(path, exclus, cache_dir, rth=rth)
        bars, tramo = recortar_tramo(bars, desde, hasta, dias_is)
        extra[f"tramo_{sym}"] = tramo
        if desde or hasta:
            log.info(f"[{sym}] tramo {tramo}")
        info = {"archivo": str(path), "barras": int(len(bars)), "desde": str(bars.index[0].date()),
                "hasta": str(bars.index[-1].date()),
                "dias": int(pd.DatetimeIndex(bars.index).normalize().nunique()),
                "dias_excluidos": len(exclus)}
        extra[f"datos_{sym}"] = info
        log.info(f"[{sym}] {info}")
        escenarios = {e: CostModel(specs[sym], s, s) for e, s in slip.items()}

        # la clave del caché GMM incluye datos, exclusiones, ventana RTH, versión de indicadores,
        # versión del clasificador y versión de scikit-learn (mismo índice ≠ mismas etiquetas)
        import sklearn

        from .core.regime import REGIME_VERSION
        firma = hashlib.sha256((D.hash_archivo(path) + json.dumps(sorted(exclus)) + f"{rth[0]}-{rth[1]}"
                                + f"v{D.VERSION_INDICADORES}r{REGIME_VERSION}sk{sklearn.__version__}").encode()).hexdigest()[:16]
        caches = {}
        for cl in clasifs:
            cp = (cache_dir / f"gmm_{path.stem}_{firma}_{dias_is}_{dias_oos}_s{seed}.parquet") if (cache_dir and cl == "gmm") else None
            caches[cl] = RegimenPorPliegue(bars, cl == "gmm", dias_is, dias_oos, seed=seed, cache_path=cp)

        for est in estrategias:
            usa_reg = est not in SIN_REGIMEN
            for cl in (clasifs if usa_reg else ["ninguno"]):
                rc = caches[cl if usa_reg else "reglas"]
                res = walk_forward_escenarios(bars, est, escenarios, contratos=contratos, dias_is=dias_is,
                                              dias_oos=dias_oos, min_trades_is=min_trades_is,
                                              usar_gmm=(cl == "gmm"), grilla=c.grilla(est), regimen_cache=rc,
                                              max_bars=int(c.estrategias[est]["max_bars"]),
                                              ejecucion=dict(c.raw.get("ejecucion", {})))
                for esc, r in res.items():
                    m, tr = r["metricas"], r["trades_oos"]
                    clave = f"{sym}_{cl}_{esc}_{est}"
                    if len(tr):
                        tr.to_csv(out / f"trades_{clave}.csv", index=False)
                        mem[clave] = (tr, r["calendario_oos"])
                    tabla_pliegues(r["pliegues"]).to_csv(out / f"pliegues_{clave}.csv", index=False)
                    ult = r["pliegues"][-1].params if r["pliegues"] else {}
                    fila = {"contrato": sym, "clasif": cl, "escenario": esc, "estrategia": est,
                            "familia": c.estrategias[est]["familia"],
                            "n_oos": m.get("n", 0), "exp_R": _f(m.get("expectancy_R")),
                            "exp_usd": _f(m.get("expectancy_usd")), "pnl": _f(m.get("pnl_total")),
                            "PF": _f(m.get("profit_factor")), "win": _f(m.get("win_rate")),
                            "max_dd": _f(m.get("max_dd_usd")), "t_stat": _f(m.get("t_stat")),
                            "p_1cola": _f(m.get("p_1cola")), "p_corr": _f(m.get("p_corregido")),
                            "p_perm": _f(m.get("p_permutacion")),
                            "variantes": r["n_pruebas"], "combos": r["n_combos"], "pliegues": len(r["pliegues"]),
                            "degradacion": _f(r["degradacion"]),
                            "exp_is_medio": _f(r["exp_is_medio"]), "exp_oos_medio": _f(r["exp_oos_medio"]),
                            "params_ultimo_pliegue": json.dumps(ult), "puerta": pasa(m, c)}
                    filas.append(fila)
                    e_ = fila["exp_R"] if fila["exp_R"] is not None else float("nan")
                    p_ = fila["p_corr"] if fila["p_corr"] is not None else float("nan")
                    log.info(f"{clave:<44} n={fila['n_oos']:>5} exp={e_:+.4f}R p_corr={p_:.4f} "
                             f"{'PASA' if fila['puerta'] else 'no'} ({time.time()-t0:.0f}s)")
                    if esc == "base" and len(tr):
                        por_regimen(tr).to_csv(out / f"regimen_{clave}.csv")
                        por_hora(tr).to_csv(out / f"hora_{clave}.csv")
                        por_anio(tr).to_csv(out / f"anio_{clave}.csv")
            caches["gmm"].guardar_cache() if "gmm" in caches else None

    tabla = pd.DataFrame(filas)
    tabla.to_csv(out / "matriz.csv", index=False)

    # veredicto: base Y estrés con el mismo clasificador
    ver = []
    for (sym, cl, est), g in tabla.groupby(["contrato", "clasif", "estrategia"], sort=False):
        b = g[g.escenario == "base"].iloc[0]
        e = g[g.escenario == "estres"].iloc[0]
        ok = bool(b.puerta and (e.puerta or not c.puerta["exigir_estres"]))
        ver.append({"contrato": sym, "clasif": cl, "estrategia": est, "familia": b.familia,
                    "n_oos": int(b.n_oos), "exp_R_base": b.exp_R, "exp_usd_base": b.exp_usd,
                    "p_corr_base": b.p_corr, "n_oos_estres": int(e.n_oos),
                    "exp_R_estres": e.exp_R, "p_corr_estres": e.p_corr,
                    "variantes": int(b.variantes), "pliegues": int(b.pliegues),
                    "degradacion": b.degradacion, "exp_is_medio": b.exp_is_medio, "exp_oos_medio": b.exp_oos_medio,
                    "params_ultimo_pliegue": b.params_ultimo_pliegue,
                    "puerta_base": bool(b.puerta), "puerta_estres": bool(e.puerta),
                    "veredicto": "PASA" if ok else "NO PASA"})
    ver = pd.DataFrame(ver)
    celdas = len(ver)
    ver[f"p_global_V{celdas}_base"] = (ver["p_corr_base"].astype(float) * celdas).clip(upper=1)
    ver[f"p_global_V{celdas}_estres"] = (ver["p_corr_estres"].astype(float) * celdas).clip(upper=1)
    ver.to_csv(out / "veredictos.csv", index=False)

    total_variantes = int(tabla.loc[tabla.escenario == "base", "variantes"].sum())
    extra.update({"total_variantes_backtest": total_variantes,
                  "total_variantes_con_estres": int(tabla["variantes"].sum()),
                  "celdas_seleccion": celdas,
                  "nota_multiplicidad": "p_corr = Šidák sobre grilla×pliegues de cada celda (manda). "
                  f"p_global_V{celdas} = Bonferroni adicional × celdas de selección (referencia, NO aplicada). "
                  "El estrés es chequeo de robustez, no selección.",
                  "exclusiones_aplicadas": exclus_aplicadas,
                  "duracion_s": round(time.time() - t0, 1)})

    # supervivencia prop sobre toda celda base con expectancy OOS > 0
    prop_rows = []
    for _, row in tabla[(tabla.escenario == "base") & (tabla.exp_R.astype(float) > 0)].iterrows():
        clave = f"{row.contrato}_{row.clasif}_base_{row.estrategia}"
        if clave not in mem or len(mem[clave][0]) < int(c.prop["min_trades"]):
            continue
        tr, cal = mem[clave]
        log.info(f"prop: {clave}")
        bp = barrido_prop(tr, contratos, c, cal, paths, horizonte)
        bp.insert(0, "celda", clave)
        vrow = ver[(ver.contrato == row.contrato) & (ver.clasif == row.clasif) & (ver.estrategia == row.estrategia)]
        bp.insert(1, "pasa_puerta", bool(vrow.veredicto.iloc[0] == "PASA"))
        bp.insert(2, "uso", "decision" if bp["pasa_puerta"].iloc[0] else "solo informativo")
        prop_rows.append(bp)
    prop = pd.concat(prop_rows, ignore_index=True) if prop_rows else pd.DataFrame(
        columns=["celda", "pasa_puerta", "uso", "firma", "firma_verificada", "contratos", "aprob_%",
                 "muere_antes_%", "superv_%", "dias_medianos", "pnl_medio", "pnl_p10"])
    prop.to_csv(out / "prop_sizing.csv", index=False)
    extra["duracion_total_s"] = round(time.time() - t0, 1)

    # validaciones para `hermes senal`: una entrada por celda de selección
    validaciones = {}
    for _, v in ver.iterrows():
        validaciones[f"{v.contrato}_{v.clasif}_{v.estrategia}"] = {
            "contrato": v.contrato, "clasif": v.clasif, "estrategia": v.estrategia,
            "n": int(v.n_oos), "expectancy_R": _f(v.exp_R_base), "p_corregido": _f(v.p_corr_base),
            "exp_R_estres": _f(v.exp_R_estres), "p_corr_estres": _f(v.p_corr_estres),
            "veredicto": v.veredicto, "params": json.loads(v.params_ultimo_pliegue or "{}"),
            "corrida": str(out), "sesion": sesion or "ny"}
    (out / "validaciones.json").write_text(json.dumps(validaciones, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    (out / "resumen.json").write_text(json.dumps(extra, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    manifiesto.escribir(out, comando, params, datos={k: v for k, v in archivos.items()},
                        semillas={"walkforward": seed, "gmm": seed, "bootstrap_prop": "0..paths-1", "permutacion": 0},
                        extra={"resumen": extra})
    if vigente:
        marcar_vigente(out)

    pd.set_option("display.width", 220)
    print("\n=== VEREDICTOS (base y estrés) ===")
    cols = ["contrato", "clasif", "estrategia", "n_oos", "exp_R_base", "p_corr_base", "exp_R_estres",
            "p_corr_estres", f"p_global_V{celdas}_base", "veredicto"]
    print(ver[cols].to_string(index=False, float_format=lambda x: f"{x:,.4f}"))
    print(f"\nVariantes totales evaluadas (base): {total_variantes}  |  celdas de selección: {celdas}")
    if len(prop):
        mejor = prop.sort_values(["aprob_%", "muere_antes_%"], ascending=[False, True]).head(10)
        print("\n=== PROP (top 10 por % aprobación) ===")
        print(mejor.to_string(index=False, float_format=lambda x: f"{x:,.1f}"))
    print(f"\nTodo en {out}/  ({time.time()-t0:.0f}s)")
    return ver


def marcar_vigente(out: Path) -> Path:
    p = RAIZ / "output" / "vigente.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"carpeta": str(Path(out).resolve()),
                             "fecha": pd.Timestamp.now(tz="America/New_York").isoformat(timespec="minutes")},
                            indent=2), encoding="utf-8")
    return p


def corrida_vigente() -> Path | None:
    p = RAIZ / "output" / "vigente.json"
    if not p.exists():
        return None
    carpeta = Path(json.loads(p.read_text(encoding="utf-8"))["carpeta"])
    return carpeta if carpeta.exists() else None
