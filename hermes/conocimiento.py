"""
Hermes — hermes/conocimiento.py
Lo que Hermes sabe del calendario macro, del estudio de eventos y de sus propios pronósticos (v2.1).

Fuentes (todas en el repo; ninguna función lanza: si falta un archivo, devuelve vacío):
  - datos/calendario/eventos_macro.csv          calendario histórico y futuro publicado (fuentes oficiales)
  - output/multiactivo/noticias/estudio_eventos.json   estudio de eventos DESCRIPTIVO (tramo de exploración)
  - references/conocimiento/digest.md           investigación con fuentes, resumida para el prompt del cerebro
  - output/gestor/estado.json["mercado"]        precios del broker que escribe el gestor (solo lectura del MT5)

Pronósticos que se califican solos (la automejora medible):
  pronosticar(ahora)  para cada evento ALTO que todavía no ocurrió en el día operativo × instrumento que mueve:
                      |movimiento| a 15 y 60 min (p50 y p80) con la distribución empírica = muestras de exploración
                      + observaciones forward ya calificadas (peso `peso_forward`, régimen reciente).
  registrar_pronosticos → state/pronosticos.jsonl (un id por evento × instrumento, sin duplicados).
  evaluar()           califica los vencidos con barras M15 del broker (solo lectura) → state/pronosticos_obs.jsonl
                      y output/conocimiento/calibracion.{json,md}: cobertura del p80 (debería rondar 80 %),
                      pérdida pinball y su evolución por mes. Solo datos de HOY EN ADELANTE: nunca el holdout.
  digest()            agrega "Medido por Hermes" (3 a 6 líneas) con números del estudio y de la calibración.

Nada de esto es evidencia de edge ni promete rentabilidad: describe cuánto se mueve el mercado alrededor de un
dato y mide si Hermes lo anticipa bien.
"""

from __future__ import annotations

import copy
import csv
import functools
import json
import math
import re
import time
from pathlib import Path

import pandas as pd

from .config import RAIZ
from .log import get

log = get("conocimiento")
ET = "America/New_York"
COL = "America/Bogota"
INSTRUMENTOS = ("NQ", "ES", "XAU", "EUR")
NOMBRES = {"NQ": "Nasdaq 100", "ES": "S&P 500", "XAU": "Oro", "EUR": "Euro-dólar"}
COLUMNAS = ("fecha", "hora_et", "evento", "pais", "impacto", "instrumentos", "nombre", "fuente", "verificacion", "nota")
CALENDARIO = "datos/calendario/eventos_macro.csv"
ESTUDIO = "output/multiactivo/noticias/estudio_eventos.json"
DIGEST = "references/conocimiento/digest.md"
ESTADO_GESTOR = "output/gestor/estado.json"
PRONOSTICOS = "state/pronosticos.jsonl"
OBSERVACIONES = "state/pronosticos_obs.jsonl"
SALIDA = "output/conocimiento"
MIN_MUESTRAS = 5                  # sin al menos 5 valores (exploración + forward) no se pronostica
ESPERA_CALIFICAR_MIN = 65         # la 4.ª barra M15 cierra a los 60 min; 5 de margen
DIAS_SIN_DATOS = 21               # sin la barra del evento después de esto → se marca "sin datos" y no se reintenta
N_BARRAS = 3000                   # ≈ un mes de M15
LATIDO_MAX_S = 180

_CACHE: dict[str, tuple] = {}


# ----------------------------------------------------------------- util --
def _seguro(defecto):
    """Ninguna función pública lanza: el gestor, la interfaz y el cerebro dependen de esto."""
    def deco(fn):
        @functools.wraps(fn)
        def envuelta(*a, **kw):
            try:
                return fn(*a, **kw)
            except Exception as e:  # noqa: BLE001
                log.warning(f"conocimiento.{fn.__name__} falló: {type(e).__name__}: {e}")
                return defecto()
        return envuelta
    return deco


def _raiz(raiz) -> Path:
    return Path(raiz) if raiz else RAIZ


def _raiz_escritura(raiz: Path) -> Path:
    """Dónde viven state/pronosticos*.jsonl y output/conocimiento/ para `raiz`. tests/conftest.py la redirige a una
    carpeta temporal cuando `raiz` es el repo real: ninguna prueba escribe en el state/ real."""
    return Path(raiz)


def configuracion() -> dict:
    """[conocimiento] de hermes.toml (vacío si no existe todavía): calendario, digest_max, peso_forward,
    revision_previa_min, pausa_max_h."""
    try:
        from .config import cfg
        return dict(cfg().raw.get("conocimiento", {}) or {})
    except Exception:  # noqa: BLE001
        return {}


def _num(x) -> bool:
    try:
        return x is not None and not isinstance(x, bool) and math.isfinite(float(x))
    except (TypeError, ValueError):
        return False


def _ts_et(x=None) -> pd.Timestamp:
    t = pd.Timestamp.now(tz=ET) if x is None else pd.Timestamp(x)
    return t.tz_localize(ET) if t.tzinfo is None else t.tz_convert(ET)


def _fecha_txt(x) -> str | None:
    if x is None or x == "":
        return None
    if isinstance(x, str):
        return x.strip()[:10]
    t = pd.Timestamp(x)
    if t.tzinfo is not None:
        t = t.tz_convert(ET)
    return f"{t:%Y-%m-%d}"


def _inicio_dia_operativo(a: pd.Timestamp) -> pd.Timestamp:
    """18:00 ET más reciente (día de Globex)."""
    base = _localizar(f"{a:%Y-%m-%d} 18:00")
    return base if a >= base else _localizar(f"{a - pd.Timedelta(days=1):%Y-%m-%d} 18:00")


def _localizar(txt: str) -> pd.Timestamp:
    return pd.Timestamp(txt).tz_localize(ET, ambiguous=False, nonexistent="shift_forward")


def _leer_cacheado(p: Path, parser):
    """Lee y parsea un archivo una vez por versión (mtime y tamaño): el gestor consulta cada 30 s."""
    try:
        st = p.stat()
    except OSError:
        return None
    clave = (st.st_mtime_ns, st.st_size)
    c = _CACHE.get(str(p))
    if c is not None and c[0] == clave:
        return c[1]
    try:
        v = parser(p)
    except Exception as e:  # noqa: BLE001
        log.warning(f"no pude leer {p.name}: {type(e).__name__}: {e}")
        v = None
    _CACHE[str(p)] = (clave, v)
    return v


def _leer_json(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _leer_jsonl(p: Path) -> list[dict]:
    out = []
    try:
        with open(p, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(d, dict):
                    out.append(d)
    except OSError:
        return []
    return out


def _escribir(p: Path, texto: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)
    tmp.replace(p)


def _anexar_jsonl(p: Path, filas: list[dict]) -> None:
    if not filas:
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        for d in filas:
            f.write(json.dumps(d, ensure_ascii=False, default=str) + "\n")


def _dec(x, d: int = 2) -> str:
    """Número con coma decimal (así lo lee Esteban)."""
    return f"{float(x):.{d}f}".replace(".", ",")


def _ins_de(fila: dict) -> list[str]:
    return [x for x in re.split(r"[;, ]+", str(fila.get("instrumentos") or "").upper()) if x in INSTRUMENTOS]


# ------------------------------------------------------------- calendario --
def _parsear_calendario(p: Path) -> list[dict]:
    filas = []
    with open(p, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            d = {k: str(r.get(k) or "").strip() for k in COLUMNAS}
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d["fecha"]):
                continue
            m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", d["hora_et"])
            d["hora_et"] = f"{int(m.group(1)):02d}:{m.group(2)}" if m else d["hora_et"]
            d["evento"] = d["evento"].upper()
            d["impacto"] = d["impacto"].lower()
            d["instrumentos"] = ";".join(_ins_de(d))
            ts = None
            if m:
                try:
                    ts = _localizar(f"{d['fecha']} {d['hora_et']}")
                except (ValueError, TypeError):
                    ts = None
            d["_ts"] = ts
            filas.append(d)
    filas.sort(key=lambda d: (d["fecha"], d["hora_et"], d["evento"]))
    return filas


def _calendario(raiz: Path) -> list[dict]:
    rel = str(configuracion().get("calendario") or CALENDARIO)
    return _leer_cacheado(raiz / rel, _parsear_calendario) or []


def _publica(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def _impactos(impacto) -> set[str] | None:
    if impacto is None:
        return None
    if isinstance(impacto, str):
        return {impacto.strip().lower()}
    return {str(x).strip().lower() for x in impacto}


@_seguro(bool)
def calendario_disponible(raiz: Path | None = None) -> bool:
    """True si el calendario existe y tiene filas legibles (para no decir "ningún evento" cuando falta el archivo)."""
    return bool(_calendario(_raiz(raiz)))


@_seguro(list)
def eventos(desde=None, hasta=None, impacto=None, raiz: Path | None = None) -> list[dict]:
    """Filas del calendario con fecha (ET) entre `desde` y `hasta` (incluidas), ordenadas por fecha y hora.
    `impacto`: None (todos), "alto", "medio" o una lista. Fecha y hora van como texto."""
    d, h, imp = _fecha_txt(desde), _fecha_txt(hasta), _impactos(impacto)
    return [_publica(f) for f in _calendario(_raiz(raiz))
            if (d is None or f["fecha"] >= d) and (h is None or f["fecha"] <= h) and (imp is None or f["impacto"] in imp)]


@_seguro(list)
def proximos(ahora=None, horas: float = 24, impacto=None, raiz: Path | None = None) -> list[dict]:
    """Eventos entre `ahora` y `ahora + horas`, con "en_min" (minutos hasta el evento, redondeados)."""
    a = _ts_et(ahora)
    fin = a + pd.Timedelta(hours=float(horas))
    d0, d1, imp = f"{a - pd.Timedelta(days=1):%Y-%m-%d}", f"{fin + pd.Timedelta(days=1):%Y-%m-%d}", _impactos(impacto)
    out = []
    for f in _calendario(_raiz(raiz)):
        ts = f.get("_ts")
        if ts is None or not (d0 <= f["fecha"] <= d1) or (imp is not None and f["impacto"] not in imp):
            continue
        if a <= ts <= fin:
            out.append(_publica(f) | {"en_min": int(round((ts - a).total_seconds() / 60))})
    out.sort(key=lambda e: (e["en_min"], e["evento"]))
    return out


# ----------------------------------------------------------------- estudio --
def _estudio(raiz: Path) -> dict:
    d = _leer_cacheado(raiz / ESTUDIO, lambda p: json.loads(p.read_text(encoding="utf-8")))
    return d if isinstance(d, dict) else {}


@_seguro(dict)
def estudio(raiz: Path | None = None) -> dict:
    """output/multiactivo/noticias/estudio_eventos.json completo (copia), o {}."""
    return copy.deepcopy(_estudio(_raiz(raiz)))


@_seguro(lambda: None)
def stats_evento(evento: str, instrumento: str, raiz: Path | None = None) -> dict | None:
    """El bloque del estudio para evento × instrumento, sin las muestras. None si no está."""
    b = ((_estudio(_raiz(raiz)).get("eventos") or {}).get(str(evento).upper()) or {}).get(str(instrumento).upper())
    if not isinstance(b, dict):
        return None
    return {k: copy.deepcopy(v) for k, v in b.items() if not str(k).startswith("muestras")}


@_seguro(lambda: None)
def estudio_bot(bot_id: str, raiz: Path | None = None) -> dict | None:
    """El bloque "bots"[bot_id] del estudio (backtest de exploración en días con y sin dato alto, descriptivo)."""
    b = (_estudio(_raiz(raiz)).get("bots") or {}).get(str(bot_id))
    return copy.deepcopy(b) if isinstance(b, dict) else None


def compacto(st: dict | None) -> dict | None:
    """Stats de un evento en pocas cifras (para prompts): n, p50/p80 a 15 y 60 min (%), ratios, persistencia, spread."""
    if not st:
        return None
    m = st.get("mov_abs_pct") or {}

    def r(x, d=3):
        return round(float(x), d) if _num(x) else None
    return {"n": st.get("n"), "p50_15m": r((m.get("15m") or {}).get("p50")), "p80_15m": r((m.get("15m") or {}).get("p80")),
            "p50_60m": r((m.get("60m") or {}).get("p50")), "p80_60m": r((m.get("60m") or {}).get("p80")),
            "ratio_15m": r(st.get("ratio_15m"), 2), "ratio_60m": r(st.get("ratio_60m"), 2),
            "persistencia": r(st.get("persistencia"), 2), "rango_dia_ratio": r(st.get("rango_dia_ratio"), 2),
            "spread_ratio": r(st.get("spread_ratio"), 2)}


# ------------------------------------------------------------------ digest --
def _calibracion_guardada(raiz: Path) -> dict:
    d = _leer_json(_raiz_escritura(raiz) / SALIDA / "calibracion.json")
    return d if isinstance(d, dict) else {}


@_seguro(list)
def medido(raiz: Path | None = None) -> list[str]:
    """"Medido por Hermes": hasta 6 líneas con números del estudio de eventos y de la calibración de pronósticos."""
    r = _raiz(raiz)
    est = _estudio(r)
    ev = est.get("eventos") or {}
    periodos = est.get("periodos") or {}
    L = []
    for ins in INSTRUMENTOS:
        mejor = None
        for cod, por_ins in ev.items():
            b = (por_ins or {}).get(ins) if isinstance(por_ins, dict) else None
            if not isinstance(b, dict) or not _num(b.get("ratio_15m")) or int(b.get("n") or 0) < 10:
                continue
            if mejor is None or float(b["ratio_15m"]) > float(mejor[1]["ratio_15m"]):
                mejor = (cod, b)
        if mejor is None:
            continue
        cod, b = mejor
        m = b.get("mov_abs_pct") or {}
        p15, p60 = (m.get("15m") or {}).get("p50"), (m.get("60m") or {}).get("p50")
        per = periodos.get(ins) or {}
        tramo = f", {str(per.get('desde', ''))[:4]} a {str(per.get('hasta', ''))[:4]}" if per.get("desde") else ""
        txt = f"{NOMBRES[ins]}: {cod} es el dato que más lo mueve, {_dec(b['ratio_15m'], 1)} veces una hora normal"
        if _num(p15):
            txt += f", mediana {_dec(p15)} % en 15 min"
        if _num(p60):
            txt += f" y {_dec(p60)} % en 60 min"
        L.append(txt + f" (n {int(b.get('n') or 0)}{tramo}).")
    bots = est.get("bots") or {}
    partes = []
    for bid, b in bots.items():
        a, n = (b or {}).get("dias_evento_alto") or {}, (b or {}).get("dias_normales") or {}
        if _num(a.get("exp_base")) and int(a.get("n") or 0) >= 5:
            t = f"{bid} {float(a['exp_base']):+.2f} R con n {int(a['n'])}".replace(".", ",")
            if _num(n.get("exp_base")):
                t += f" frente a {float(n['exp_base']):+.2f} R en días normales".replace(".", ",")
            if _num((b or {}).get("dif_alto_vs_normal_p")):
                p = float(b["dif_alto_vs_normal_p"])
                t += f" (p {p:.2f}{', no significativo' if p >= 0.05 else ''})".replace(".", ",")
            partes.append(t)
    if partes:
        L.append("Bots en días de dato alto (exploración, descriptivo, R por trade en base): " + "; ".join(partes) + ".")
    cal = (_calibracion_guardada(r).get("total") or {})
    n = int(cal.get("n") or 0)
    if n:
        t = f"Pronósticos propios calificados: {n}"
        if _num(cal.get("cobertura_p80_15")):
            t += f", el p80 cubrió {100 * float(cal['cobertura_p80_15']):.0f} % a 15 min"
        if _num(cal.get("cobertura_p80_60")):
            t += f" y {100 * float(cal['cobertura_p80_60']):.0f} % a 60 min"
        t += " (meta 80 %)" + (", muestra todavía chica." if n < 10 else ".")
        L.append(t)
    elif L:
        L.append("Pronósticos propios: todavía ninguno calificado; se califican solos con barras del broker.")
    return L[:6]


@_seguro(str)
def digest(raiz: Path | None = None, max_chars: int = 5000) -> str:
    """references/conocimiento/digest.md + "Medido por Hermes", en `max_chars` como máximo (lo medido no se recorta)."""
    r = _raiz(raiz)
    try:
        base = (r / DIGEST).read_text(encoding="utf-8").strip()
    except OSError:
        base = ""
    lineas = medido(r)
    med = ("Medido por Hermes:\n" + "\n".join(lineas)) if lineas else ""
    max_chars = int(max_chars)
    espacio = max_chars - (len(med) + 2 if med else 0)
    if len(base) > espacio:
        corte = base[:max(0, espacio - 1)]
        corte = corte[:corte.rfind("\n")] if "\n" in corte else corte
        base = (corte.rstrip() + "\n…") if corte else ""
    txt = "\n\n".join(x for x in (base, med) if x)
    return txt[:max_chars]


# ----------------------------------------------------------------- mercado --
@_seguro(dict)
def mercado(raiz: Path | None = None) -> dict:
    """Bloque "mercado" que escribe el gestor en output/gestor/estado.json, o {}."""
    d = _leer_json(_raiz(raiz) / ESTADO_GESTOR)
    m = d.get("mercado") if isinstance(d, dict) else None
    return m if isinstance(m, dict) else {}


def _bots(r: Path, est_g: dict) -> dict:
    agentes = {a.get("id"): a for a in (est_g.get("agentes") or []) if isinstance(a, dict) and a.get("id")}
    carpeta = r / "output" / "bots"
    ids = list(agentes) + sorted(p.parent.name for p in carpeta.glob("*/estado.json") if p.parent.name not in agentes)
    out = {}
    for bid in ids:
        ag = agentes.get(bid, {})
        eb = _leer_json(carpeta / bid / "estado.json") or {}
        ctl = ag.get("control") or eb.get("control") or {}
        viejo = time.time() - float(eb["escrito_epoch"]) if _num(eb.get("escrito_epoch")) else None
        out[bid] = {"estado": "pausado" if ctl.get("pausado") else "activo",
                    "instrumento": (eb.get("config") or {}).get("instrumento"),
                    "control": {k: ctl.get(k) for k in ("pausado", "multiplicador", "motivo", "por", "hasta") if k in ctl},
                    "ultima_senal": eb.get("ultima_senal"), "resumen": ag.get("resumen"),
                    "latido_s": None if viejo is None else int(viejo),
                    "sin_latido": viejo is None or viejo > LATIDO_MAX_S}
    return out


@_seguro(dict)
def contexto_protocolo(ahora=None, raiz: Path | None = None) -> dict:
    """Todo lo que el protocolo diario le pasa a Claude: hora, mercado, eventos del día operativo con lo medido por
    instrumento, próximos 48 h, bots, cuenta, digest y los pronósticos de hoy."""
    a, r = _ts_et(ahora), _raiz(raiz)
    est_g = _leer_json(r / ESTADO_GESTOR)
    est_g = est_g if isinstance(est_g, dict) else {}
    ini = _inicio_dia_operativo(a)
    fin = ini + pd.Timedelta(hours=24)
    hoy = []
    for f in _calendario(r):
        ts = f.get("_ts")
        if ts is None or not (ini <= ts < fin):
            continue
        st = {ins: s for ins in _ins_de(f) if (s := stats_evento(f["evento"], ins, r))}
        hoy.append(_publica(f) | {"en_min": int(round((ts - a).total_seconds() / 60)), "ya_paso": bool(ts < a), "stats": st})
    edad = time.time() - float(est_g["escrito_epoch"]) if _num(est_g.get("escrito_epoch")) else None
    cuenta = dict(est_g.get("cuenta") or {})
    if est_g:
        cuenta.update({k: est_g.get(k) for k in ("pnl_dia", "cerrados_hoy", "limites", "kill_switch", "pausa") if k in est_g})
    pron = [{k: p.get(k) for k in ("evento", "hora_et", "instrumento", "p50_15", "p80_15", "p50_60", "p80_60", "n_previo",
                                    "n_forward")} for p in pronosticar(a, r)]
    return {"hora_et": f"{a:%Y-%m-%d %H:%M}", "hora_col": f"{a.tz_convert(COL):%H:%M}", "dia_operativo": f"{fin:%Y-%m-%d}",
            "mercado": mercado(r), "eventos_hoy": hoy, "proximos_48h": proximos(a, 48, raiz=r), "bots": _bots(r, est_g),
            "cuenta": cuenta, "digest": digest(r, max_chars=int(configuracion().get("digest_max", 5000))),
            "pronosticos": pron,
            "estado_gestor": {"hora_et": est_g.get("hora_et"), "edad_s": None if edad is None else int(edad),
                              "fresco": edad is not None and edad <= LATIDO_MAX_S}}


# ------------------------------------------------------------- pronósticos --
def cuantil_ponderado(valores, pesos, q: float) -> float | None:
    """Cuantil de la distribución empírica ponderada (CDF invertida: el primer valor cuya masa acumulada llega a q)."""
    pares = sorted((float(v), float(w)) for v, w in zip(valores, pesos) if _num(v) and _num(w) and float(w) > 0)
    if not pares:
        return None
    total = sum(w for _, w in pares)
    acum = 0.0
    for v, w in pares:
        acum += w
        if acum >= q * total - 1e-12:
            return v
    return pares[-1][0]


def _id(fecha: str, hora: str, evento: str, ins: str) -> str:
    return f"{fecha} {hora} {evento} {ins}"


@_seguro(list)
def pronosticar(ahora=None, raiz: Path | None = None) -> list[dict]:
    """Pronóstico de |movimiento| (% del precio) a 15 y 60 min para cada evento alto que aún no ocurrió en el día
    operativo de `ahora` × instrumento que mueve. Exploración con peso 1 + forward calificado con `peso_forward`."""
    a, r = _ts_et(ahora), _raiz(raiz)
    fin = _inicio_dia_operativo(a) + pd.Timedelta(hours=24)
    ev = _estudio(r).get("eventos") or {}
    obs = [o for o in _leer_jsonl(_raiz_escritura(r) / OBSERVACIONES) if not o.get("sin_datos")]
    peso = float(configuracion().get("peso_forward", 2.0))
    out = []
    for f in _calendario(r):
        ts = f.get("_ts")
        if ts is None or f["impacto"] != "alto" or not (a < ts < fin):
            continue
        for ins in _ins_de(f):
            b = (ev.get(f["evento"]) or {}).get(ins) or {}
            fw = [o for o in obs if o.get("evento") == f["evento"] and o.get("instrumento") == ins]
            res = {}
            for h in ("15", "60"):
                m = [float(x) for x in (b.get(f"muestras_{h}m") or []) if _num(x)]
                fv = [float(o[f"mov_{h}"]) for o in fw if _num(o.get(f"mov_{h}"))]
                res[h] = (m, fv)
            m15, f15 = res["15"]
            if len(m15) + len(f15) < MIN_MUESTRAS:
                continue
            p = {"id": _id(f["fecha"], f["hora_et"], f["evento"], ins), "creado": a.isoformat(timespec="seconds"),
                 "evento": f["evento"], "fecha": f["fecha"], "hora_et": f["hora_et"], "instrumento": ins}
            for h, (m, fv) in res.items():
                ok = len(m) + len(fv) >= MIN_MUESTRAS
                for q in (50, 80):
                    v = cuantil_ponderado(m + fv, [1.0] * len(m) + [peso] * len(fv), q / 100) if ok else None
                    p[f"p{q}_{h}"] = None if v is None else round(v, 4)
            p.update(n_previo=len(m15), n_forward=len(f15), peso_forward=peso)
            out.append(p)
    return out


@_seguro(int)
def registrar_pronosticos(lista, raiz: Path | None = None) -> int:
    """Agrega a state/pronosticos.jsonl los pronósticos cuyo id no está. Devuelve cuántos agregó."""
    p = _raiz_escritura(_raiz(raiz)) / PRONOSTICOS
    vistos = {d.get("id") for d in _leer_jsonl(p)}
    nuevos = []
    for d in lista or []:
        if isinstance(d, dict) and d.get("id") and d["id"] not in vistos:
            vistos.add(d["id"])
            nuevos.append(d)
    _anexar_jsonl(p, nuevos)
    return len(nuevos)


def _barras_defecto(instrumento: str) -> pd.DataFrame:
    """Barras M15 del broker (solo lectura, MD.descargar_mt5). Las pruebas la reemplazan (conftest)."""
    from .multiactivo import datos as MD
    return MD.descargar_mt5(MD.INSTRUMENTOS[instrumento].simbolo_mt5, "M15", n=N_BARRAS)


def _ts_pronostico(p: dict) -> pd.Timestamp | None:
    try:
        return _localizar(f"{p['fecha']} {p['hora_et']}")
    except (KeyError, ValueError, TypeError):
        return None


def _observar(p: dict, df: pd.DataFrame | None, a: pd.Timestamp, fuente: str) -> dict | None:
    """Movimiento real del evento (M15: apertura de la barra del evento → cierre de la 1.ª y de la 4.ª barra).
    None = todavía no hay datos para calificarlo (se reintenta)."""
    ts = _ts_pronostico(p)
    base = {k: p.get(k) for k in ("id", "evento", "fecha", "hora_et", "instrumento", "p50_15", "p80_15", "p50_60", "p80_60",
                                   "n_previo", "n_forward")}
    base["calificado"] = a.isoformat(timespec="seconds")
    viejo = ts is None or a - ts > pd.Timedelta(days=DIAS_SIN_DATOS)
    if ts is None or df is None or not len(df):
        return base | {"sin_datos": True, "motivo": "sin barras"} if viejo else None
    t0 = ts.floor("15min")
    fin = t0 + pd.Timedelta(minutes=60)
    sub = df[(df.index >= t0) & (df.index < fin)]
    if not len(sub) or sub.index[0] != t0:
        if df.index[-1] >= fin or viejo:
            return base | {"sin_datos": True, "motivo": "no hay barra del broker a la hora del evento"}
        return None
    completo = sub.index[-1] == t0 + pd.Timedelta(minutes=45)
    if not completo and df.index[-1] < fin and not viejo:
        return None
    o0 = float(sub["open"].iloc[0])
    if not o0 > 0:
        return base | {"sin_datos": True, "motivo": "precio de apertura inválido"}
    m15 = abs(float(sub["close"].iloc[0]) - o0) / o0 * 100
    m60 = abs(float(sub["close"].iloc[-1]) - o0) / o0 * 100
    o = base | {"mov_15": round(m15, 4), "mov_60": round(m60, 4), "completo": bool(completo), "fuente": fuente}
    for h, y in (("15", m15), ("60", m60)):
        for q in (50, 80):
            v = p.get(f"p{q}_{h}")
            o[f"dentro_p{q}_{h}"] = bool(y <= float(v)) if _num(v) else None
    return o


def _pinball(q: float, y: float, f: float) -> float:
    return (y - f) * (q - (1.0 if y < f else 0.0))


def _bloque(obs: list[dict]) -> dict:
    out = {"n": len(obs)}
    for h in ("15", "60"):
        xs = [(float(o[f"mov_{h}"]), float(o[f"p50_{h}"]), float(o[f"p80_{h}"])) for o in obs
              if _num(o.get(f"mov_{h}")) and _num(o.get(f"p50_{h}")) and _num(o.get(f"p80_{h}"))]
        n = len(xs)
        out[f"n_{h}"] = n
        out[f"cobertura_p80_{h}"] = round(sum(y <= p80 for y, _, p80 in xs) / n, 4) if n else None
        out[f"cobertura_p50_{h}"] = round(sum(y <= p50 for y, p50, _ in xs) / n, 4) if n else None
        out[f"pinball_{h}"] = round(sum((_pinball(0.5, y, p50) + _pinball(0.8, y, p80)) / 2 for y, p50, p80 in xs) / n, 5) if n else None
    return out


def calibracion(obs: list[dict]) -> dict:
    """Cobertura del p50 y del p80 (meta 50 % y 80 %), pinball medio (q 0,5 y 0,8; menor es mejor), por mes e instrumento."""
    validas = [o for o in obs if not o.get("sin_datos") and _num(o.get("mov_15"))]
    meses = sorted({str(o.get("fecha", ""))[:7] for o in validas})
    cal = {"meta_p80": 0.8, "meta_p50": 0.5, "total": _bloque(validas),
           "por_mes": {m: _bloque([o for o in validas if str(o.get("fecha", ""))[:7] == m]) for m in meses},
           "por_instrumento": {i: _bloque([o for o in validas if o.get("instrumento") == i])
                               for i in INSTRUMENTOS if any(o.get("instrumento") == i for o in validas)},
           "sin_datos": sum(1 for o in obs if o.get("sin_datos"))}
    diag = []
    t = cal["total"]
    if t["n"] < 10:
        diag.append(f"Con {t['n']} pronósticos calificados todavía no se puede juzgar la calibración (hacen falta al menos 10).")
    else:
        for h in ("15", "60"):
            c, n = t.get(f"cobertura_p80_{h}"), t.get(f"n_{h}") or 0
            if c is None or not n:
                continue
            ee = math.sqrt(0.8 * 0.2 / n)
            if abs(c - 0.8) > 2 * ee:
                lado = "estrechos (el mercado se movió más de lo previsto)" if c < 0.8 else "anchos (se movió menos de lo previsto)"
                diag.append(f"A {h} min el p80 cubrió {100 * c:.0f} % con n {n}: se aleja del 80 %, los rangos están demasiado {lado}.")
            else:
                diag.append(f"A {h} min el p80 cubrió {100 * c:.0f} % con n {n}: dentro de lo esperable (80 % ± {200 * ee:.0f} puntos).")
    if len(meses) >= 2:
        a, b = cal["por_mes"][meses[-2]], cal["por_mes"][meses[-1]]
        if _num(a.get("pinball_15")) and _num(b.get("pinball_15")):
            mejor = "mejoró" if b["pinball_15"] < a["pinball_15"] else "empeoró" if b["pinball_15"] > a["pinball_15"] else "quedó igual"
            diag.append(f"Pérdida pinball a 15 min {mejor}: {a['pinball_15']:.4f} en {meses[-2]} → {b['pinball_15']:.4f} en {meses[-1]}.")
    cal["diagnostico"] = diag
    return cal


def _md_calibracion(cal: dict, generado: str) -> str:
    def pct(x):
        return "—" if x is None else f"{100 * x:.0f} %"
    t = cal["total"]
    L = [f"# Calibración de los pronósticos de Hermes — {generado}", "",
         "Pronósticos de |movimiento| a 15 y 60 min alrededor de los datos de alto impacto, calificados con barras M15 del "
         "broker de HOY EN ADELANTE (nunca el holdout). Si los rangos están bien calibrados, el p80 cubre cerca del 80 % de "
         "los casos y el p50 cerca del 50 %. La pinball mide el error de los cuantiles: menor es mejor.", "",
         f"- Calificados: {t['n']} · sin datos del broker: {cal['sin_datos']}",
         f"- Cobertura p80: {pct(t.get('cobertura_p80_15'))} a 15 min · {pct(t.get('cobertura_p80_60'))} a 60 min (meta 80 %)",
         f"- Cobertura p50: {pct(t.get('cobertura_p50_15'))} a 15 min · {pct(t.get('cobertura_p50_60'))} a 60 min (meta 50 %)",
         f"- Pinball: {t.get('pinball_15')} a 15 min · {t.get('pinball_60')} a 60 min", ""]
    L += [f"- {d}" for d in cal["diagnostico"]]
    if cal["por_mes"]:
        L += ["", "| mes | n | p80 15 min | p80 60 min | pinball 15 | pinball 60 |", "|---|---|---|---|---|---|"]
        for m, b in cal["por_mes"].items():
            L.append(f"| {m} | {b['n']} | {pct(b.get('cobertura_p80_15'))} | {pct(b.get('cobertura_p80_60'))} | "
                     f"{b.get('pinball_15')} | {b.get('pinball_60')} |")
    L += ["", "Esto mide si Hermes anticipa bien el TAMAÑO del movimiento; no es evidencia de edge ni dice la dirección."]
    return "\n".join(L) + "\n"


def evaluar(raiz: Path | None = None, barras_fn=None, ahora=None) -> dict:
    """Califica los pronósticos vencidos (≥ 65 min después del evento) con barras M15 del broker y reescribe
    output/conocimiento/calibracion.{json,md}. `barras_fn(instrumento) -> DataFrame` (índice ET, open/close) es
    inyectable; por defecto lee el MT5 en solo lectura. Nunca lanza."""
    try:
        return _evaluar(_raiz(raiz), barras_fn, ahora)
    except Exception as e:  # noqa: BLE001
        log.warning(f"conocimiento.evaluar falló: {type(e).__name__}: {e}")
        return {"error": f"{type(e).__name__}: {e}"[:300], "evaluados": 0}


def _evaluar(r: Path, barras_fn, ahora) -> dict:
    a = _ts_et(ahora)
    w = _raiz_escritura(r)
    pron = _leer_jsonl(w / PRONOSTICOS)
    obs = _leer_jsonl(w / OBSERVACIONES)
    hechos = {o.get("id") for o in obs}
    pend: dict[str, list[dict]] = {}
    for p in pron:
        ts = _ts_pronostico(p)
        if p.get("id") in hechos or ts is None or a < ts + pd.Timedelta(minutes=ESPERA_CALIFICAR_MIN):
            continue
        hechos.add(p.get("id"))
        pend.setdefault(str(p.get("instrumento")), []).append(p)
    fn = barras_fn or _barras_defecto
    nuevas, errores, esperando = [], [], 0
    for ins, lista in pend.items():
        try:
            df = fn(ins)
            df = df if isinstance(df, pd.DataFrame) else pd.DataFrame(df)
            if len(df):
                df = df.copy()
                df.index = pd.DatetimeIndex(df.index)
                df.index = df.index.tz_localize(ET) if df.index.tz is None else df.index.tz_convert(ET)
                df = df.sort_index()
        except Exception as e:  # noqa: BLE001 — sin broker se reintenta en el próximo ciclo
            errores.append(f"{ins}: {type(e).__name__}: {e}"[:200])
            esperando += len(lista)
            continue
        simbolo = ins
        try:
            from .multiactivo import datos as MD
            simbolo = MD.INSTRUMENTOS[ins].simbolo_mt5
        except (KeyError, ImportError):
            pass
        for p in lista:
            o = _observar(p, df, a, f"MT5 M15 {simbolo}")
            if o is None:
                esperando += 1
            else:
                nuevas.append(o)
    _anexar_jsonl(w / OBSERVACIONES, nuevas)
    cal = calibracion(obs + nuevas)
    gen = a.isoformat(timespec="seconds")
    cal["generado"] = gen
    salida = w / SALIDA
    _escribir(salida / "calibracion.json", json.dumps(cal, ensure_ascii=False, indent=1))
    _escribir(salida / "calibracion.md", _md_calibracion(cal, gen))
    return {"evaluados": sum(1 for o in nuevas if not o.get("sin_datos")),
            "sin_datos": sum(1 for o in nuevas if o.get("sin_datos")), "pendientes": esperando,
            "pronosticos": len(pron), "errores": errores, "calibracion": cal, "ruta": str(salida / "calibracion.md")}


@_seguro(lambda: None)
def actualizar_medido(raiz: Path | None = None) -> str | None:
    """Escribe output/conocimiento/digest_medido.md con las líneas "Medido por Hermes" vigentes (lo que el cerebro lee
    en cada prompt a través de digest()). Devuelve la ruta."""
    r = _raiz(raiz)
    lineas = medido(r)
    p = _raiz_escritura(r) / SALIDA / "digest_medido.md"
    _escribir(p, f"# Medido por Hermes — {_ts_et():%Y-%m-%d %H:%M} ET\n\n"
                 + "\n".join(lineas or ["Sin estudio de eventos ni pronósticos calificados todavía."]) + "\n")
    return str(p)
