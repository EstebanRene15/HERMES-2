"""
Hermes — hermes/autoinvestigacion.py
`hermes mejorar`: el bucle de auto-mejora del agente, DENTRO del método del repo.

Qué hace cada ciclo (y qué no):
  1. Auditoría de tubería (determinista): lee output/agente/<fecha>/ (trades, eventos, vigilia) y
     mide slippage real vs. modelo, bloqueos de la guardia y por qué, alertas del vigilante, fills
     por señal, P&L. Escribe output/mejora/<fecha>/auditoria_tuberia.md.
  2. Reselección: vuelve a rankear todas las celdas archivadas (seleccion.py) y compara con la
     cartera que está operando; si cambia, lo dice (la cartera "auto" lo aplica al reiniciar).
  3. Generación de hipótesis (autogenerativa, acotada): mutaciones paramétricas de las familias
     existentes (puntos de grilla vecinos aún no probados). Cada lote se PRE-REGISTRA en
     state/edge-log.md con su multiplicidad ANTES de correr, se corre como piloto sobre el tramo de
     exploración (≤ 2022-12-30) y solo pasa a candidata si cumple el criterio de piloto. Nunca toca
     2023 →, nunca cambia límites, nunca escribe código: genera y prueba hipótesis, no programas.
  4. Recoge las propuestas del cerebro (state/propuestas/*.md) y las lista para Esteban.
  5. v2.1 — pronósticos que se califican solos (hermes/conocimiento.py): califica con barras M15 del broker (solo
     lectura, datos de hoy en adelante) los pronósticos de |movimiento| alrededor de los datos de alto impacto,
     reescribe output/conocimiento/calibracion.{json,md} (cobertura del p80 frente al 80 %, pinball, evolución por
     mes) y el "Medido por Hermes" que el cerebro lee en el digest (output/conocimiento/digest_medido.md).
     Es la medida de si Hermes es cada vez más preciso; no elige hipótesis ni toca el holdout.
  6. Informe output/mejora/<fecha>/informe.md y una línea en state/mejoras.md.

`--bucle` repite el ciclo cada día a la hora indicada (ET). El tope de variantes por ciclo acota la
búsqueda múltiple: la puerta sigue mandando y "que nada pase" sigue siendo un resultado válido.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .config import RAIZ, Config, cfg
from .ejecucion.journal import Journal
from .ejecucion.seleccion import leer_celdas, seleccionar, tabla
from .exploracion import HASTA_EXPLORACION
from .log import ET, get

log = get("mejorar")

# Vecinos que el generador puede proponer por parámetro (paso aditivo); solo si no están ya en la grilla.
PASOS = {"atr_stop": 0.5, "rr": 0.5, "banda_sd": 0.5, "buffer_atr": 0.05, "umbral_atr": 0.25, "stop_atr": 0.25,
         "min_rango_atr5": 0.25, "buffer_atr5": 0.05, "min_riesgo_atr5": 0.25}
MINIMOS = {"atr_stop": 0.5, "rr": 1.0, "banda_sd": 1.0, "buffer_atr": 0.0, "umbral_atr": 0.25, "stop_atr": 0.25,
           "min_rango_atr5": 0.25, "buffer_atr5": 0.0, "min_riesgo_atr5": 0.25}


# ------------------------------------------------------------ 1. tubería --
def auditoria_tuberia(raiz_agente: Path) -> dict:
    dias = sorted(p for p in Path(raiz_agente).glob("????-??-??") if p.is_dir())
    trades, bloqueos, alertas, ordenes, senales = [], {}, {}, 0, 0
    for d in dias:
        for t in Journal.leer(d, "trades.jsonl"):
            t["dia"] = d.name
            trades.append(t)
        for e in Journal.leer(d, "eventos.jsonl"):
            if e.get("tipo") == "senal":
                senales += 1
                if e.get("guardia") != "operar":
                    for m in e.get("motivos") or ["(vigilante)"]:
                        k = m.split("(")[0].split(":")[0].strip()[:60]
                        bloqueos[k] = bloqueos.get(k, 0) + 1
            elif e.get("tipo") == "orden" and e.get("ok"):
                ordenes += 1
        for v in Journal.leer(d, "vigilia.jsonl"):
            for o in v.get("observaciones", []):
                if o.get("nivel") == "alerta":
                    alertas[o.get("tema", "?")] = alertas.get(o.get("tema", "?"), 0) + 1
    sl = [t["slippage_pts"] for t in trades if t.get("slippage_pts") is not None]
    pnl = [t.get("pnl_neto", 0.0) for t in trades]
    r = [t["r_multiplo"] for t in trades if t.get("r_multiplo") is not None]
    out = {
        "dias": [d.name for d in dias], "n_trades": len(trades), "senales": senales, "ordenes_ok": ordenes,
        "pnl_total": float(sum(pnl)), "ganadoras": int(sum(1 for x in pnl if x > 0)),
        "r_medio": float(np.mean(r)) if r else None, "slippage_pts_medio": float(np.mean(sl)) if sl else None,
        "slippage_pts_p90": float(np.percentile(sl, 90)) if sl else None,
        "bloqueos": dict(sorted(bloqueos.items(), key=lambda kv: -kv[1])), "alertas": alertas,
        "motivos_salida": pd.Series([t.get("motivo_salida") for t in trades]).value_counts().to_dict() if trades else {},
        "modos": pd.Series([t.get("modo") for t in trades]).value_counts().to_dict() if trades else {},
    }
    return out


def _md_tuberia(a: dict, contrato_tick: float = 0.25) -> str:
    L = [f"# Auditoría de tubería — {len(a['dias'])} sesión(es)", ""]
    L.append(f"- Trades: **{a['n_trades']}** · señales {a['senales']} · órdenes aceptadas {a['ordenes_ok']} · P&L {a['pnl_total']:+.2f} USD · "
             f"ganadoras {a['ganadoras']}/{a['n_trades']} · R medio {a['r_medio'] if a['r_medio'] is None else round(a['r_medio'], 3)}")
    if a["slippage_pts_medio"] is not None:
        L.append(f"- Slippage real medio **{a['slippage_pts_medio']:+.3f} pts** ({a['slippage_pts_medio']/contrato_tick:+.1f} ticks de MES/MNQ) · "
                 f"p90 {a['slippage_pts_p90']:+.3f} pts · modelo del motor 0,5 tick base / 1,0 estrés")
    else:
        L.append("- Slippage real: sin fills todavía")
    L.append("- Salidas: " + (", ".join(f"{k} {v}" for k, v in a["motivos_salida"].items()) or "ninguna"))
    L.append("- Bloqueos de la guardia (señal no enviada): " + (", ".join(f"{k} ×{v}" for k, v in a["bloqueos"].items()) or "ninguno"))
    L.append("- Alertas del vigilante: " + (", ".join(f"{k} ×{v}" for k, v in a["alertas"].items()) or "ninguna"))
    L.append("")
    L.append("Lectura: nada de esto es evidencia de edge (regla 9). Lo que sí dice: si el slippage real supera el modelo, "
             "la Fase 1 subestimó el costo para este broker; si los bloqueos dominan, la tubería no está operando y hay que "
             "resolver la causa (Algo Trading, spread, símbolo) antes de leer resultados.")
    return "\n".join(L)


# -------------------------------------------------------- 3. generador --
def generar_mutaciones(c: Config, max_variantes: int, ya_probadas: set[tuple[str, str]]) -> list[dict]:
    """Propone extensiones de grilla vecinas, aún no probadas, para las familias con parámetros."""
    props = []
    for est in c.nombres_estrategias():
        if c.estrategias[est].get("requiere_tramo"):
            continue        # rondas 3-4: hipótesis con parámetros fijos pre-registrados, no se "afinan"
        g = c.grilla(est)
        base = sum(1 for _ in _producto(g))
        for k, vals in g.items():
            if k not in PASOS or k == "dummy":
                continue
            for v in (min(vals) - PASOS[k], max(vals) + PASOS[k]):
                v = round(v, 3)
                if v < MINIMOS[k] or (est, f"{k}={v}") in ya_probadas:
                    continue
                nueva = {kk: list(vv) for kk, vv in g.items()}
                nueva[k] = [v]           # solo el punto nuevo: lo demás ya está medido
                n_var = sum(1 for _ in _producto(nueva))
                props.append({"estrategia": est, "parametro": k, "valor": v, "grilla": nueva, "variantes": n_var,
                              "grilla_base": base})
    props.sort(key=lambda p: (p["estrategia"], p["parametro"], p["valor"]))
    out, total = [], 0
    for p in props:
        if total + p["variantes"] > max_variantes:
            break
        out.append(p)
        total += p["variantes"]
    return out


def _producto(g: dict):
    import itertools
    keys = list(g)
    for combo in itertools.product(*[g[k] for k in keys]):
        yield dict(zip(keys, combo))


def leer_probadas(edge_log: Path) -> set[tuple[str, str]]:
    """Mutaciones ya pre-registradas por ciclos anteriores (líneas 'mutación: estrategia param=valor')."""
    out = set()
    if not edge_log.exists():
        return out
    for ln in edge_log.read_text(encoding="utf-8").splitlines():
        if ln.strip().startswith("- mutación:"):
            try:
                _, resto = ln.split("mutación:", 1)
                est, par = resto.strip().split(" ", 1)
                out.add((est, par.strip()))
            except ValueError:
                continue
    return out


def preregistrar(edge_log: Path, fecha: str, props: list[dict], hasta: str) -> None:
    if not props:
        return
    n = sum(p["variantes"] for p in props)
    L = [f"\n## {fecha} — PRE-REGISTRO automático (hermes mejorar): mutaciones de grilla, lote de {len(props)} ({n} variantes)",
         "", f"Generadas por `hermes/autoinvestigacion.py` ANTES de correr. Piloto sobre el tramo de exploración (≤ {hasta}),",
         "walk-forward IS 120 / OOS 30, costos del motor, clasificador por reglas. Criterio de rechazo: NO PASA si expectancy",
         "OOS ≤ 0 en base o estrés, o n_oos < 200, o p corregido ≥ 0,05 (la puerta). Una mutación que pase el piloto se",
         "pre-registra para confirmación 2023 →; nada se aplica en vivo sin pasar la puerta y sin entrada de reglas.", ""]
    for p in props:
        L.append(f"- mutación: {p['estrategia']} {p['parametro']}={p['valor']} (grilla base {p['grilla_base']} combos; esta: {p['variantes']})")
    with open(edge_log, "a", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def correr_piloto(c: Config, props: list[dict], archivos: dict, out: Path, hasta: str) -> pd.DataFrame | None:
    if not props:
        return None
    from .fase1 import correr as fase1
    raw = c.como_dict()
    for p in props:
        raw["estrategias"][p["estrategia"]]["grilla"] = {k: list(v) for k, v in p["grilla"].items()}
    cc = C.Config(raw=C._congelar(raw), origen=c.origen)
    ests = sorted({p["estrategia"] for p in props})
    ver = fase1(archivos, out, cc, rapido=True, estrategias=ests, vigente=False, hasta=hasta,
                comando=f"hermes mejorar (piloto automático: {', '.join(ests)})")
    return ver


# ------------------------------------------------------- 5. conocimiento --
def conocimiento(raiz: Path, barras_fn=None, ahora=None) -> dict:
    """Califica los pronósticos vencidos y actualiza el digest medido. Nunca lanza (el ciclo sigue sin broker)."""
    try:
        from . import conocimiento as K
        ev = K.evaluar(raiz=raiz, barras_fn=barras_fn, ahora=ahora)
        cal = ev.get("calibracion") or {}
        return {"evaluados": ev.get("evaluados", 0), "sin_datos": ev.get("sin_datos", 0), "pendientes": ev.get("pendientes", 0),
                "pronosticos": ev.get("pronosticos", 0), "errores": ev.get("errores") or ([ev["error"]] if ev.get("error") else []),
                "total": cal.get("total") or {}, "diagnostico": cal.get("diagnostico") or [], "calibracion": ev.get("ruta"),
                "medido": K.medido(raiz), "digest_medido": K.actualizar_medido(raiz)}
    except Exception as e:  # noqa: BLE001
        log.warning(f"conocimiento en el ciclo de mejora falló: {type(e).__name__}: {e}")
        return {"errores": [f"{type(e).__name__}: {e}"[:300]]}


def _md_conocimiento(k: dict) -> list[str]:
    t = k.get("total") or {}

    def pct(x):
        return "—" if x is None else f"{100 * float(x):.0f} %"
    L = [f"- Pronósticos registrados {k.get('pronosticos', 0)} · calificados en este ciclo {k.get('evaluados', 0)} · "
         f"sin datos del broker {k.get('sin_datos', 0)} · pendientes {k.get('pendientes', 0)}",
         f"- Total calificados {t.get('n', 0)} · cobertura del p80 {pct(t.get('cobertura_p80_15'))} a 15 min y "
         f"{pct(t.get('cobertura_p80_60'))} a 60 min (meta 80 %) · pinball {t.get('pinball_15')} / {t.get('pinball_60')}"]
    L += [f"- {d}" for d in k.get("diagnostico") or []]
    L += [f"- Error: {e}" for e in k.get("errores") or []]
    if k.get("calibracion"):
        L.append(f"- Calibración: {k['calibracion']}")
    if k.get("digest_medido"):
        L.append(f"- Digest medido (lo que el cerebro lee): {k['digest_medido']}")
    L += [f"  - {x}" for x in k.get("medido") or []]
    L.append("- Esto mide el tamaño del movimiento que Hermes anticipa alrededor de los datos, con datos de hoy en "
             "adelante; no es evidencia de edge ni elige hipótesis.")
    return L


# ---------------------------------------------------------------- ciclo --
def ciclo(c: Config | None = None, archivos: dict | None = None, hasta: str = HASTA_EXPLORACION,
          max_variantes: int = 24, correr_pilotos: bool = True, raiz_out: Path | None = None) -> dict:
    c = c or cfg()
    fecha = datetime.now(tz=ET).strftime("%Y-%m-%d")
    raiz_out = Path(raiz_out) if raiz_out else RAIZ / "output" / "mejora"
    out = raiz_out / fecha
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    informe = {"fecha": fecha}

    # 1. tubería
    a = auditoria_tuberia(RAIZ / "output" / "agente")
    (out / "auditoria_tuberia.md").write_text(_md_tuberia(a), encoding="utf-8")
    (out / "auditoria_tuberia.json").write_text(json.dumps(a, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    informe["tuberia"] = a

    # 2. reselección
    elegidas, ranking = seleccionar(leer_celdas())
    informe["seleccion"] = {k: v.clave for k, v in elegidas.items()}
    estado_p = RAIZ / "output" / "agente" / "estado.json"
    vivas = []
    if estado_p.exists():
        try:
            e = json.loads(estado_p.read_text(encoding="utf-8"))
            vivas = [f"{ag['contrato']}_{ag['estrategia']}" for ag in e.get("agentes", [])]
        except (OSError, json.JSONDecodeError):
            pass
    informe["cartera_viva"] = vivas
    cambio = sorted(f"{v.contrato}_{v.estrategia}" for v in elegidas.values()) != sorted(vivas)
    informe["cartera_cambia"] = bool(vivas) and cambio

    # 3. generación + piloto
    archivos = archivos or {"MES": RAIZ / "datos" / "mes_1m.parquet", "MNQ": RAIZ / "datos" / "mnq_1m.parquet"}
    edge = RAIZ / "state" / "edge-log.md"
    props = generar_mutaciones(c, max_variantes, leer_probadas(edge))
    informe["mutaciones"] = [{k: v for k, v in p.items() if k != "grilla"} for p in props]
    ver = None
    if props and correr_pilotos and all(Path(p).exists() for p in archivos.values()):
        preregistrar(edge, fecha, props, hasta)
        ver = correr_piloto(c, props, archivos, out / "piloto", hasta)
        pasan = ver[ver.veredicto == "PASA"] if ver is not None else pd.DataFrame()
        informe["piloto"] = {"celdas": int(len(ver)) if ver is not None else 0, "pasan": int(len(pasan)),
                             "mejor": None if ver is None or ver.empty else ver.sort_values("exp_R_base", ascending=False).iloc[0][
                                 ["estrategia", "contrato", "n_oos", "exp_R_base", "exp_R_estres", "p_corr_base", "veredicto"]].to_dict()}
        with open(edge, "a", encoding="utf-8") as f:
            f.write(f"\n### Resultado del lote automático {fecha} (`{out / 'piloto'}`): {informe['piloto']['pasan']} de "
                    f"{informe['piloto']['celdas']} celdas PASAN; mejor: {informe['piloto']['mejor']}\n")
    elif props:
        informe["piloto"] = {"nota": "no corrido (sin datos o --sin-pilotos)"}

    # 4. propuestas del cerebro
    prop_dir = RAIZ / "state" / "propuestas"
    informe["propuestas_cerebro"] = sorted(p.name for p in prop_dir.glob("*.md")) if prop_dir.exists() else []

    # 5. pronósticos calificados y digest medido (conocimiento)
    informe["conocimiento"] = conocimiento(RAIZ)

    # 6. informe
    L = [f"# Informe de mejora — {fecha}", "", "## 1. Tubería", _md_tuberia(a).split("\n", 2)[2], "",
         "## 2. Selección de cartera", tabla(ranking, elegidas),
         f"\nCartera viva: {vivas or 'ninguna (agente apagado)'} · {'CAMBIA al reiniciar' if informe['cartera_cambia'] else 'sin cambio'}", "",
         "## 3. Hipótesis generadas (mutaciones de grilla, pre-registradas antes de correr)"]
    L += [f"- {p['estrategia']} {p['parametro']}={p['valor']} ({p['variantes']} variantes)" for p in props] or ["- ninguna nueva (vecindario agotado)"]
    if "piloto" in informe:
        L.append(f"\nPiloto: {informe['piloto']}")
    L += ["", "## 4. Propuestas del cerebro (texto, para Esteban)"] + [f"- state/propuestas/{n}" for n in informe["propuestas_cerebro"]] or ["- ninguna"]
    L += ["", "## 5. Pronósticos propios y conocimiento (¿Hermes es más preciso?)"] + _md_conocimiento(informe["conocimiento"])
    L += ["", f"Duración {time.time()-t0:.0f} s. Nada de lo anterior cambia límites ni código: la puerta de Fase 1 sigue mandando."]
    (out / "informe.md").write_text("\n".join(L), encoding="utf-8")
    (out / "informe.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    with open(RAIZ / "state" / "mejoras.md", "a", encoding="utf-8") as f:
        f.write(f"- {fecha}: trades {a['n_trades']} · slippage {a['slippage_pts_medio']} · mutaciones {len(props)} · "
                f"pasan {informe.get('piloto', {}).get('pasan', 'n/a')} · cartera {'cambia' if informe['cartera_cambia'] else 'igual'} · {out}\n")
    log.info(f"informe de mejora: {out / 'informe.md'}")
    return informe


def bucle(hora: str = "17:30", **kw) -> None:
    """Corre un ciclo ahora y luego cada día a la hora indicada (ET)."""
    ciclo(**kw)
    hh, mm = (int(x) for x in hora.split(":"))
    while True:
        ahora = pd.Timestamp.now(tz=ET)
        prox = ahora.normalize() + pd.Timedelta(hours=hh, minutes=mm)
        if prox <= ahora:
            prox += pd.Timedelta(days=1)
        espera = (prox - ahora).total_seconds()
        log.info(f"próximo ciclo de mejora: {prox:%Y-%m-%d %H:%M} ET ({espera/3600:.1f} h)")
        time.sleep(max(60.0, espera))
        try:
            ciclo(**kw)
        except Exception as e:  # noqa: BLE001
            log.exception(f"ciclo de mejora falló: {type(e).__name__}: {e}")
