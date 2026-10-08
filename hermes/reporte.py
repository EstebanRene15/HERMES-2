"""
Hermes — hermes/reporte.py
Genera REPORTE_FASE1.md a partir de las carpetas de output/. Cada número del
reporte sale de un archivo (veredictos.csv, matriz.csv, prop_sizing.csv,
regimen_*.csv, hora_*.csv, anio_*.csv, resumen.json, manifiesto.json,
output/calibracion/*.csv). Si existe references/reporte_notas.md se incluye
como "Notas del analista".

Se habla en expectancy, distribuciones y probabilidad de supervivencia; nunca
en proyección de retornos (regla dura 3).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import MOTOR_VERSION, __version__
from .config import RAIZ, cfg
from .fase1 import corrida_vigente


def _num(x, fmt="{:+.4f}", nan="n/d"):
    try:
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return nan
        return fmt.format(float(x))
    except (TypeError, ValueError):
        return nan


def _carga(carpeta: Path) -> dict:
    d = {"carpeta": carpeta, "ver": pd.read_csv(carpeta / "veredictos.csv"),
         "matriz": pd.read_csv(carpeta / "matriz.csv"),
         "resumen": json.loads((carpeta / "resumen.json").read_text(encoding="utf-8"))}
    p = carpeta / "prop_sizing.csv"
    d["prop"] = pd.read_csv(p) if p.exists() and p.stat().st_size > 5 else pd.DataFrame()
    m = carpeta / "manifiesto.json"
    d["manifiesto"] = json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}
    return d


def _tabla_veredictos(ver: pd.DataFrame, min_n: int) -> list[str]:
    pg = [c for c in ver.columns if c.startswith("p_global_V") and c.endswith("_base")]
    pgn = pg[0] if pg else None
    L = [f"| Estrategia | Contrato | Clasif. | n_oos | exp base (R) | exp base (USD) | p_corr base | "
         f"{'p_global ' + pgn.replace('p_global_', '').replace('_base', '') + ' base' if pgn else 'p_global'} | "
         "exp estrés (R) | p_corr estrés | degr. IS→OOS | variantes | Veredicto |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in ver.iterrows():
        n_ok = "" if r.n_oos >= min_n else " ⚠n"
        L.append(f"| {r.estrategia} | {r.contrato} | {r.clasif} | {int(r.n_oos)}{n_ok} | {_num(r.exp_R_base)} | "
                 f"{_num(r.exp_usd_base, '{:+,.2f}')} | {_num(r.p_corr_base, '{:.4f}')} | "
                 f"{_num(r[pgn], '{:.4f}') if pgn else ''} | {_num(r.exp_R_estres)} | {_num(r.p_corr_estres, '{:.4f}')} | "
                 f"{_num(r.degradacion, '{:.0%}')} | {int(r.variantes)} | **{r.veredicto}** |")
    return L


def _tabla_cruzada(carpeta: Path, ver: pd.DataFrame, prefijo: str, indice: str, contrato: str,
                   clasif_pref=("reglas", "ninguno"), col_extra: str | None = None) -> list[str]:
    """Tabla hora/año/régimen × estrategia para un contrato: celdas 'exp (n)'."""
    cols, datos = [], {}
    for _, r in ver[ver.contrato == contrato].iterrows():
        if r.clasif not in clasif_pref:
            continue
        f = carpeta / f"{prefijo}_{contrato}_{r.clasif}_base_{r.estrategia}.csv"
        if not f.exists():
            continue
        t = pd.read_csv(f, index_col=0)
        if not len(t):
            continue
        nombre = r.estrategia if len(clasif_pref) <= 2 else f"{r.estrategia} ({r.clasif})"
        cols.append(nombre)
        datos[nombre] = t
    if not cols:
        return ["_(sin operaciones OOS)_"]
    idx = sorted(set().union(*[set(t.index) for t in datos.values()]))
    etiqueta_extra = {"hora_col_moda": "Hora COL"}.get(col_extra, col_extra)
    cab = f"| {indice} |" + ("" if col_extra is None else f" {etiqueta_extra} |") + "".join(f" {c} |" for c in cols)
    L = [cab, "|---|" + ("---|" if col_extra is not None else "") + "---|" * len(cols)]
    for i in idx:
        fila = f"| {i} |"
        if col_extra is not None:
            v = next((t.loc[i, col_extra] for t in datos.values() if i in t.index and col_extra in t.columns), "")
            fila += f" {int(v) if v != '' else ''} |"
        for cnm in cols:
            t = datos[cnm]
            fila += (f" {t.loc[i, 'exp_R']:+.3f} ({int(t.loc[i, 'n'])}) |" if i in t.index else " — |")
        L.append(fila)
    return L


def _seccion_prop(prop: pd.DataFrame, ver: pd.DataFrame) -> list[str]:
    if not len(prop):
        return ["Ninguna celda tuvo expectancy OOS > 0 con ≥ 100 operaciones, así que no hay "
                "simulación prop que mostrar. (Se simula solo lo que al menos gana en bruto.)"]
    L = ["Bootstrap por bloques de 5 días del P&L diario OOS (incluye días sin operar), 1.000 trayectorias "
         "de 60 días hábiles, 1–10 contratos, tres firmas. Métrica de decisión: `aprob_%` (aprueba antes de "
         "incumplir) contra `muere_antes_%`. **Solo cuenta como decisión lo que pasó la puerta; el resto es "
         "informativo.**", "",
         "| Celda | Uso | Firma | Verificada | Contratos | Aprueba % | Muere antes % | Días medianos | P&L medio | P&L p10 |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for celda, g in prop.groupby("celda", sort=False):
        mejor = g.sort_values(["aprob_%", "muere_antes_%"], ascending=[False, True]).iloc[0]
        for firma, gf in g.groupby("firma", sort=False):
            b = gf.sort_values(["aprob_%", "muere_antes_%"], ascending=[False, True]).iloc[0]
            marca = " ←" if (b.firma == mejor.firma and b.contratos == mejor.contratos) else ""
            L.append(f"| {celda} | {b.uso} | {firma}{marca} | {'sí' if b.firma_verificada else 'NO'} | {int(b.contratos)} | "
                     f"{b['aprob_%']:.1f} | {b['muere_antes_%']:.1f} | {_num(b.dias_medianos, '{:.0f}')} | "
                     f"{b.pnl_medio:,.0f} | {b.pnl_p10:,.0f} |")
    L += ["", "← = combinación firma/tamaño que maximiza la probabilidad de aprobar sin incumplir dentro de la celda. "
          "Tabla completa: `prop_sizing.csv`."]
    return L


def _calibracion() -> list[str]:
    base = RAIZ / "output" / "calibracion"
    L = []
    f0 = base / "nulo0_todo.csv"
    if f0.exists():
        d = pd.read_csv(f0)
        d = d[d.n_oos > 0]
        fpr = lambda col: float(((d.exp_R > 0) & (d[col] < 0.05)).mean())  # noqa: E731
        L.append(f"| Nulo sin costos ({len(d)} corridas) | FPR sin corregir {fpr('p_1cola'):.1%}; motor {fpr('p_engine'):.1%}; "
                 f"V=12 {fpr('p_celdas'):.1%} | exp OOS media {d.exp_R.mean():+.3f}R: la puerta no fabrica edges |")
    f1 = base / "nulo_todo.csv"
    if f1.exists():
        d = pd.read_csv(f1)
        d = d[d.n_oos > 0]
        fp = int(((d.exp_R > 0) & (d.p_engine < 0.05)).sum())
        L.append(f"| Nulo con costos ({len(d)} corridas) | exp OOS media {d.exp_R.mean():+.3f}R; falsos positivos {fp}/{len(d)} | "
                 "sin edge se pierde lo que cuestan los costos |")
    f2 = base / "positivo_todo.csv"
    if f2.exists():
        d = pd.read_csv(f2)
        for dm, g in d.groupby("drift_mult"):
            L.append(f"| Control positivo drift {dm} ({len(g)} semillas) | exp media {g.exp_R.mean():+.3f}R, n≈{int(g.n.mean())}, "
                     f"pasa {int(g.pasa.sum())}/{len(g)} | potencia del pipeline |")
    if not L:
        return ["_(sin archivos de calibración en output/calibracion/)_"]
    return ["| Prueba | Resultado | Lectura |", "|---|---|---|"] + L


TITULOS = {"micro": "micro (MES/MNQ reales)", "largo": "historia larga (ES/NQ valorados como MES/MNQ)"}
CORTO = {"micro": "micro", "largo": "historia larga"}


def _letra(i: int) -> str:
    return chr(ord("a") + i)


def generar(micro: str | Path | None = None, largo: str | Path | None = None, out: str | Path | None = None,
            tramos: list[str | Path] | None = None) -> Path:
    c = cfg()
    min_n = int(c.puerta["min_n_oos"])
    carpeta_micro = Path(micro) if micro else corrida_vigente()
    if carpeta_micro is None or not (carpeta_micro / "veredictos.csv").exists():
        raise FileNotFoundError("No hay corrida vigente con veredictos.csv. Corre `hermes fase1` primero.")
    corridas = {"micro": _carga(carpeta_micro)}
    if largo and Path(largo).exists() and (Path(largo) / "veredictos.csv").exists():
        corridas["largo"] = _carga(Path(largo))
    # corridas con tramo (--desde/--hasta): pilotos o confirmaciones de rondas ≥ 3
    for t in (tramos or []):
        if Path(t).exists() and (Path(t) / "veredictos.csv").exists():
            nombre = Path(t).name
            corridas[nombre] = _carga(Path(t))
            TITULOS[nombre] = f"corrida con tramo `{nombre}` (--desde/--hasta; ver línea Tramo)"
            CORTO[nombre] = nombre

    ahora = datetime.now(tz=ZoneInfo("America/New_York"))
    ver_m = corridas["micro"]["ver"]
    pasan = ver_m[ver_m.veredicto == "PASA"]
    tot_var = sum(d["resumen"]["total_variantes_backtest"] for d in corridas.values())
    tot_celdas = sum(d["resumen"]["celdas_seleccion"] for d in corridas.values())
    datos_m = {k: v for k, v in corridas["micro"]["resumen"].items() if k.startswith("datos_")}
    mejor = ver_m.sort_values("exp_R_base", ascending=False).iloc[0]
    git = corridas["micro"]["manifiesto"].get("git", {})

    L = [f"# REPORTE FASE 1 — Hermes v{__version__}", "",
         f"**Fecha:** {ahora:%Y-%m-%d %H:%M} ET ({ahora.astimezone(ZoneInfo('America/Bogota')):%H:%M} COL) · "
         f"**Motor:** v{MOTOR_VERSION} · **Commit:** `{(git.get('commit') or 'n/d')[:10]}`"
         f"{' (árbol sucio)' if git.get('sucio') else ''} · **Autonomía:** nivel 1 · **Hermes no ejecuta órdenes.**", "",
         f"Corrida micro: `{carpeta_micro}`" + (f" · historia larga: `{corridas['largo']['carpeta']}`" if "largo" in corridas else
                                                 " · historia larga ES/NQ: **no corrida** (ver limitaciones)")
         + "".join(f" · tramo: `{d['carpeta']}`" for k, d in corridas.items() if k not in ("micro", "largo")),
         "", "---", "", "## 1. Resumen ejecutivo", ""]
    if len(pasan):
        L.append(f"- **{len(pasan)} celda(s) pasan la puerta de Fase 1** (base y estrés): " +
                 "; ".join(f"{r.estrategia}/{r.contrato}/{r.clasif} (n={int(r.n_oos)}, exp {r.exp_R_base:+.3f}R, "
                           f"p_corr {r.p_corr_base:.4f})" for _, r in pasan.iterrows()) + ".")
    else:
        L.append("- **Ninguna celda pasa la puerta de Fase 1.** Ninguna combinación estrategia × contrato × "
                 "clasificador cumple n_oos ≥ 200, expectancy > 0 neta de costos y p corregido < 0.05 en base **y** estrés. "
                 "Es un resultado válido y final para estas hipótesis: no se \"pasa igual con la mejor\".")
    L += ["- Datos reales: " + "; ".join(f"{k[6:]} {v['dias']} días RTH ({v['desde']} → {v['hasta']}, "
                                          f"{v['dias_excluidos']} días excluidos)" for k, v in datos_m.items()) + ".",
          f"- Se evaluaron **{tot_celdas} celdas de selección** y **{tot_var} variantes** de backtest in-sample "
          "(grilla × pliegues, sumadas sobre todas las celdas; el estrés no cuenta como búsqueda). "
          "La corrección del motor (Šidák por celda) es la que manda; la columna p_global es la propuesta "
          "NO aplicada de `rules-changed.md`, mostrada solo como referencia.",
          f"- Mejor expectancy OOS base en micro: {mejor.estrategia}/{mejor.contrato}/{mejor.clasif} con "
          f"{_num(mejor.exp_R_base)}R (n={int(mejor.n_oos)}, p_corr {_num(mejor.p_corr_base, '{:.4f}')}, "
          f"veredicto {mejor.veredicto}).",
          "- Todas las señales de `hermes senal` para celdas que no pasaron salen **NO EJECUTABLES** (tamaño 0).", ""]

    for i, (nombre, d) in enumerate(corridas.items()):
        titulo = TITULOS[nombre]
        L += [f"## 2{_letra(i)}. Veredictos — {titulo}", "",
              f"Puerta: n_oos ≥ {min_n}, expectancy > 0 neta de costos, p corregido < {c.puerta['max_p']} en base "
              f"({c.costos['slippage_base']} tick/lado) **y** estrés ({c.costos['slippage_estres']} tick/lado). "
              "Comisión $1.24 RT/contrato, 4 contratos. Walk-forward IS 120 d / OOS 30 d rodante.", ""]
        if nombre not in ("micro", "largo"):
            tr = {k[6:]: v for k, v in d["resumen"].items() if k.startswith("tramo_")}
            L += ["Tramo: " + "; ".join(f"{k} {v.get('primera_sesion')} → {v.get('ultima_sesion')} ({v.get('sesiones')} sesiones, "
                                           f"primer OOS {v.get('oos_desde_efectivo')})" for k, v in tr.items())
                  + ". Estrategia pre-registrada en `state/edge-log.md` (piloto en exploración; la confirmación 2023→ "
                    "solo se corre si el piloto pasa su criterio). H1–H6 no se repiten.", ""]
        L += _tabla_veredictos(d["ver"], min_n)
        L += ["", f"Fuente: `{d['carpeta'] / 'veredictos.csv'}` · `matriz.csv` tiene la fila completa por escenario.", ""]

    L += ["## 3. Calibración del pipeline (Hermes probándose a sí mismo)", ""]
    L += _calibracion()
    L += ["", "Archivos: `output/calibracion/`. Detalle en `state/edge-log.md` (C1–C5).", ""]

    L += ["## 4. Análisis por régimen, hora y año (escenario base, OOS)", "",
          "Celdas: exp OOS en R (n). Clasificador por reglas; las estrategias sin régimen aparecen una sola vez. "
          "Hora en ET; la columna COL es la hora Colombia modal (ET−1 en verano de EE. UU., igual en invierno).", ""]
    for nombre, d in corridas.items():
        for contrato in d["ver"].contrato.unique():
            L += [f"### {contrato} — {CORTO[nombre]}", "", "**Por hora de entrada**", ""]
            L += _tabla_cruzada(d["carpeta"], d["ver"], "hora", "Hora ET", contrato, col_extra="hora_col_moda")
            L += ["", "**Por año**", ""]
            L += _tabla_cruzada(d["carpeta"], d["ver"], "anio", "Año", contrato)
            L += ["", "**Por régimen (etiqueta del clasificador al entrar)**", ""]
            L += _tabla_cruzada(d["carpeta"], d["ver"], "regimen", "Régimen", contrato, clasif_pref=("reglas", "gmm", "ninguno"))
            L.append("")

    expl = RAIZ / "output" / "exploracion"
    if (expl / "resumen.csv").exists():
        rx = pd.read_csv(expl / "resumen.csv")
        ix = json.loads((expl / "resumen.json").read_text(encoding="utf-8"))
        dias_x = "; ".join(f"{k} {v['dias']} días" for k, v in ix.get("datos", {}).items())
        costos_x = ", ".join(f"{k} {v:.1f}" for k, v in ix.get("costo_rt_ticks_1_contrato", {}).items())
        L += ["## 4b. Fase 1b — mapa de anomalías (exploración con holdout)", "",
              f"Tramo de exploración hasta {ix['tramo_exploracion_hasta']} ({dias_x}); "
              f"el tramo posterior queda intocable{' (holdout FORZADO en esta corrida)' if ix.get('holdout_forzado') else ''}. "
              f"**{ix['n_pruebas']} pruebas**, umbral pre-registrado |t| ≥ {ix['umbral_t']} "
              f"y ≥ {ix['umbral_ticks_neto']} tick neto: **{ix['candidatas']} candidatas**. Pre-registro y lectura en "
              "`state/edge-log.md`; gráficos en `output/graficos/`.", "",
              "| Ítem | Contrato | Prueba | n | Efecto | Unidad | t | Neto (ticks) |", "|---|---|---|---|---|---|---|---|"]
        for _, r in rx.head(10).iterrows():
            L.append(f"| {r['item']} | {r.contrato} | {r.prueba} | {int(r.n)} | {r.efecto:+.3f} | {r.unidad} | {r.t:+.1f} | "
                     f"{_num(r.efecto_neto_ticks, '{:+.2f}')} |")
        L += ["", f"Las 10 pruebas con mayor |t|. Costo de un round-turn de 1 contrato en ticks: {costos_x}. "
              "La columna *Neto* descuenta ese costo en las pruebas operables. La interpretación está en las notas "
              "del analista (§8). Fuente: `output/exploracion/resumen.csv`.", ""]

    L += ["## 5. Supervivencia prop", ""]
    for nombre, d in corridas.items():
        L += [f"**{CORTO[nombre].capitalize()}**", ""]
        L += _seccion_prop(d["prop"], d["ver"])
        L.append("")
    L += ["Las reglas en `config/propfirms.json` con confianza ≠ alta están marcadas **NO verificadas** "
          "(columna *Verificada*). Antes de cualquier decisión con dinero hay que confirmarlas en el help center "
          "oficial (`references/verificacion-reglas.md`).", ""]

    L += ["## 6. Limitaciones", "",
          "- Barras de 1 minuto: el orden stop/objetivo dentro de la barra es desconocido (se asume stop) y MAE/MFE "
          "es aproximación OHLC. Sesgo conservador (~−0.03R medido en C2).",
          "- Serie continua por volumen sin ajuste de roll; se excluye el primer día RTH de cada contrato "
          "(`datos/VALIDACION.md`).",
          "- Slippage fijo por tick; en apertura y noticias el real puede ser mayor que el escenario de estrés.",
          "- Comisión fija $1.24 RT/contrato; la de cada firma puede diferir.",
          "- La muestra micro empieza en mayo de 2019 (MES/MNQ). " +
          ("La historia larga ES/NQ desde 2010 se corrió como complemento." if "largo" in corridas else
           "ES/NQ desde 2010 NO se descargaron: el costo total (US$60.18) superaba el tope autorizado de US$25; "
           "se descargó solo MES+MNQ (US$19.12)."),
          "- El clasificador GMM se ajusta por pliegue (120 días): sus etiquetas no son comparables entre pliegues.",
          "- Multiplicidad: p_corr castiga grilla × pliegues; con 5–7 años son V≈200–500 por celda y exige t≈3.6–3.8. "
          "Un edge real pequeño (+0.1R) rara vez pasa esta puerta (C5). Es una decisión de diseño pendiente de Esteban, "
          "no se cambia después de ver resultados.", ""]

    L += ["## 7. Recomendación de siguiente paso", ""]
    if len(pasan):
        L += ["1. Para cada celda que pasó: Fase 2 (replay bar a bar, ≥100 operaciones) con los parámetros del último "
              "pliegue (`validaciones.json`), y verificación de reglas de la firma elegida contra el help center.",
              "2. No aumentar la grilla ni \"afinar\" la estrategia que pasó: cualquier cambio es una hipótesis nueva.", ""]
    else:
        L += ["1. **No comprar ninguna evaluación.** La puerta de capital (`references/risk-rules.md`) no se cumple.",
              "2. Decisión metodológica pendiente de Esteban (antes de nuevas corridas): mantener V = grilla × pliegues o "
              "pasar a V = celdas (propuesta en `state/rules-changed.md`). La columna p_global muestra qué habría cambiado; "
              "adoptarla ahora, después de ver resultados, está prohibido por diseño.",
              "3. Hipótesis nuevas solo con argumento de edge bruto ≥ 0.25R o costo relativo menor (barras de 5–15 min, "
              "menos trades, stops más amplios). Pre-registrar en `state/edge-log.md` antes de correr.",
              "4. Si se quiere más muestra: historia larga ES/NQ (US$41) requiere nueva autorización de gasto.", ""]

    notas = RAIZ / "references" / "reporte_notas.md"
    if notas.exists():
        L += ["## 8. Notas del analista", "", notas.read_text(encoding="utf-8").strip(), ""]

    L += ["---", "", "*Generado por `hermes reporte`. Cada número sale de un archivo en `output/`. "
          "Se habla en expectancy, distribuciones y probabilidad de supervivencia; no hay proyección de retornos.*", ""]
    out = Path(out) if out else RAIZ / "REPORTE_FASE1.md"
    out.write_text("\n".join(L), encoding="utf-8")
    return out
