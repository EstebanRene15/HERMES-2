"""
Hermes — ejecucion/cerebro.py
Claude como segunda cabeza del agente (opcional, [cerebro] en hermes.toml). Desde v2.0 (decisión de
Esteban 2026-10-27) el ÚNICO cerebro es Claude Code: la CLI `claude` con la sesión del plan Max
(cerebro_cli.py). No se usa la API de Anthropic ni ANTHROPIC_API_KEY. Usos, todos con veto pero sin mando:

  segunda_opinion(contexto)  → antes de enviar una orden: {accion: continuar|pausar, razon}.
                               "pausar" bloquea ESA entrada. Nunca puede forzar una orden,
                               relajar la guardia ni cambiar límites.
  auditoria_diaria(journal)  → al cierre: lee eventos/vigilia/trades del día y escribe un
                               informe (output/agente/<fecha>/auditoria.md) con lo que vio:
                               slippage real vs modelo, bloqueos de la guardia, fills vs señal,
                               y propuestas (texto) que van a state/propuestas/ para que Esteban
                               o `hermes mejorar` las conviertan en pre-registros. Nunca edita código.

  lectura(contexto)         → v1.8: cada `lectura_cada_min` durante la sesión activa, Claude lee el
                               mercado como el humano que vigila el bot: sesgo, confianza, si deja
                               entrar señales nuevas hasta la próxima lectura y qué posiciones de
                               Hermes cerraría (solo reducir riesgo; nunca abre ni agranda).
  briefing(sesion)          → v1.8: al abrir cada sesión, calendario macro y noticias con búsqueda
                               web; ventanas a evitar (p. ej. ±10 min de un dato de alto impacto).

  revisar_bots(contexto)    → gestor de bots: continuar / reducir / pausar / pausar_hasta ("HH:MM" ET, acotada a
                               `pausa_max_h` y al día operativo; solo reduce riesgo) / reanudar.

v2.1: lectura, briefing, revisar_bots y auditoria_bots reciben el CONOCIMIENTO (hermes/conocimiento.py: digest de la
investigación con fuentes + "Medido por Hermes") y los eventos del calendario del repo con lo medido en el estudio de
eventos. El veto no (rápido y sin contexto extra). Los prompts piden leerlo con prudencia estadística: es descriptivo
(tramo de exploración), un movimiento grande no dice la dirección y nada de eso es evidencia de edge.

Sin la CLI de Claude Code o con `activo = false`, todo devuelve None y el agente sigue con la capa
determinista. El briefing usa las herramientas integradas WebSearch y WebFetch de Claude Code; el resto
corre sin herramientas. Con el plan Max no se cobra por token: el registro de gasto en USD
(output/agente/cerebro_gasto.json, `presupuesto_usd_dia`, `presupuesto_usd_total`) se conserva como
historial de cuando había llamadas a la API y ya no suma. Tope que sí manda: `max_llamadas_dia`.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..config import RAIZ
from ..log import get

log = get("cerebro")
ET = "America/New_York"

SISTEMA = (
    "Eres Hermes, la segunda cabeza de un agente algorítmico y de los bots que operan CFD del broker (Nasdaq 100, "
    "S&P 500, oro y EUR/USD) para Esteban Aldana, ingeniero financiero en Bogotá. Hablas en español, corto y con números. "
    "Reglas duras que NO puedes romper: nunca prometes rentabilidad; ninguna celda ha pasado la puerta de Fase 1 "
    "(p corregido ≥ 0.05): lo que se opera es tubería, no edge; no puedes ordenar abrir una posición ni relajar "
    "límites, solo vetar (pausar) una entrada o dejarla pasar (continuar); no inventas datos que no estén en el "
    "contexto; si ves algo que debería cambiar reglas, lo dices como propuesta para state/rules-changed.md. "
    "Cuando el contexto trae eventos macro, el estudio de eventos o el CONOCIMIENTO, úsalos con prudencia "
    "estadística: son descriptivos (tramo de exploración), un movimiento grande no dice la dirección, mira el n antes "
    "de creer un número y cítalos con sus cifras. "
    "Hora interna America/New_York; menciona la hora de Colombia cuando des una hora."
)


LEYENDA_MEDIDO = ("En \"medido\"/\"stats\" por instrumento (estudio de eventos, tramo de exploración, descriptivo): n = eventos "
                  "medidos; p50_15m/p80_15m y p50_60m/p80_60m = |movimiento| en % del precio a 15 y 60 min (mediana y "
                  "percentil 80); ratio_15m/ratio_60m = cuántas veces el movimiento de una hora normal; persistencia = "
                  "probabilidad de que el movimiento de 15 a 60 min siga el signo de los primeros 15; spread_ratio = spread "
                  "del CFD en el evento frente a lo normal")


def acotar_hasta(ahora, hasta, max_h: float = 6.0) -> pd.Timestamp | None:
    """Fin de una pausa temporal pedida por Claude ("HH:MM", hora de Nueva York): la próxima vez que el reloj marque
    esa hora después de `ahora`, acotada a `max_h` horas y al día operativo en curso (termina a las 18:00 ET). Una hora
    ilegible o que ya pasó (su próxima ocurrencia queda a más de 12 h) → None: no se adivina. Solo sirve para pausar."""
    try:
        a = pd.Timestamp(ahora)
        a = a.tz_localize(ET) if a.tzinfo is None else a.tz_convert(ET)
        txt = str(hasta or "").strip()
        m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", txt) or re.search(r"[T ](\d{1,2}):(\d{2})", txt)
        if not m:
            return None
        h, mi = int(m.group(1)), int(m.group(2))
        if not (0 <= h <= 23 and 0 <= mi <= 59):
            return None
        dia = a.tz_localize(None).normalize()

        def en(d: pd.Timestamp, hh: int, mm: int) -> pd.Timestamp:
            return pd.Timestamp(f"{d:%Y-%m-%d} {hh:02d}:{mm:02d}").tz_localize(ET, ambiguous=False, nonexistent="shift_forward")
        c = en(dia, h, mi)
        if c <= a:
            c = en(dia + pd.Timedelta(days=1), h, mi)
        if c - a > pd.Timedelta(hours=12):
            return None
        fin_dia = en(dia, 18, 0)
        if fin_dia <= a:
            fin_dia = en(dia + pd.Timedelta(days=1), 18, 0)
        c = min(c, a + pd.Timedelta(hours=float(max_h)), fin_dia).floor("min")
        return c if c > a else None
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------- gasto (USD) --
# Historial: precios de la API por millón de tokens (entrada, salida, lectura de caché), octubre 2026,
# de cuando el cerebro corría en la API. Claude Code (plan Max) no cobra por token: nada nuevo suma acá.
# La escritura de caché cuesta 1,25 × la entrada. Búsqueda web: 10 USD por 1.000 búsquedas.
PRECIOS = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-fable-5-1": (10.00, 50.00, 0.25),
}
USD_BUSQUEDA_WEB = 0.01
GASTO_PATH = RAIZ / "output" / "agente" / "cerebro_gasto.json"
_lock_gasto = threading.Lock()


def _u(usage, campo: str) -> int:
    return int(getattr(usage, campo, 0) or 0) if usage is not None else 0


def costo_usd(modelo: str, usage) -> float:
    pin, pout, pcache = PRECIOS.get(modelo, PRECIOS["claude-opus-5-5"])
    stu = getattr(usage, "server_tool_use", None)
    busquedas = int(getattr(stu, "web_search_requests", 0) or 0) if stu is not None else 0
    return ((_u(usage, "input_tokens") * pin + _u(usage, "cache_creation_input_tokens") * pin * 1.25
             + _u(usage, "cache_read_input_tokens") * pcache + _u(usage, "output_tokens") * pout) / 1e6
            + busquedas * USD_BUSQUEDA_WEB)


def _fecha_operativa() -> str:
    return f"{pd.Timestamp.now(tz='America/New_York') + pd.Timedelta(hours=6):%Y-%m-%d}"


def leer_gasto(path: Path | None = None) -> dict:
    p = Path(path) if path else GASTO_PATH
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"total_usd": 0.0, "dias": {}, "por_origen": {}, "llamadas": 0}


def registrar_gasto(modelo: str, usage, origen: str, path: Path | None = None) -> float:
    """Suma el costo de una respuesta al registro compartido (agente y orbe). Devuelve el costo en USD."""
    usd = costo_usd(modelo, usage)
    p = Path(path) if path else GASTO_PATH
    with _lock_gasto:
        g = leer_gasto(p)
        f = _fecha_operativa()
        g["total_usd"] = round(float(g.get("total_usd", 0.0)) + usd, 6)
        g.setdefault("dias", {})[f] = round(float(g["dias"].get(f, 0.0)) + usd, 6)
        g.setdefault("por_origen", {})[origen] = round(float(g["por_origen"].get(origen, 0.0)) + usd, 6)
        g["llamadas"] = int(g.get("llamadas", 0)) + 1
        g["actualizado"] = time.strftime("%Y-%m-%d %H:%M:%S")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    return usd


def _json_de(texto: str, claves: tuple[str, ...] = ()) -> dict | None:
    """El objeto JSON de una respuesta con texto alrededor. Primero, del primer "{" al último "}"; si eso no parsea
    (p. ej. el briefing con búsqueda web trae llaves en el texto o una sección de fuentes), el objeto de nivel superior
    que más `claves` esperadas tenga (a igualdad, el último)."""
    try:
        ini, fin = texto.find("{"), texto.rfind("}")
        d = json.loads(texto[ini:fin + 1]) if ini >= 0 and fin > ini else None
        if isinstance(d, dict):
            return d
    except ValueError:
        pass
    dec, mejor, puntos, i = json.JSONDecoder(), None, -1, texto.find("{")
    while i >= 0:
        try:
            obj, fin = dec.raw_decode(texto, i)
        except ValueError:
            i = texto.find("{", i + 1)
            continue
        if isinstance(obj, dict):
            p = sum(1 for k in claves if k in obj)
            if p >= puntos:
                mejor, puntos = obj, p
        i = texto.find("{", fin)
    return mejor


@dataclass
class Opinion:
    accion: str          # continuar | pausar
    razon: str
    modelo: str
    tokens_in: int = 0
    tokens_out: int = 0


class Cerebro:
    """`cliente`: ejecutor inyectable con la firma de cerebro_cli.preguntar (pruebas). None → Claude Code real."""

    def __init__(self, cfg: dict | None = None, cliente=None):
        cfg = dict(cfg or {})
        self.activo = bool(cfg.get("activo", False))
        self.modelo = str(cfg.get("modelo", "claude-opus-5-5"))
        self.max_llamadas_dia = int(cfg.get("max_llamadas_dia", 60))
        self.effort = str(cfg.get("effort", "low"))
        self.presupuesto_dia = float(cfg.get("presupuesto_usd_dia", 3.0))
        self.presupuesto_total = float(cfg.get("presupuesto_usd_total", 100.0))
        self.lectura_cada_min = int(cfg.get("lectura_cada_min", 20))
        self.briefing_activo = bool(cfg.get("briefing", True))
        self.briefing_busquedas = int(cfg.get("briefing_busquedas", 3))
        self.effort_briefing = str(cfg.get("effort_briefing", "medium"))
        self.puede_bloquear = bool(cfg.get("puede_bloquear", True))
        self.puede_cerrar = bool(cfg.get("puede_cerrar", True))
        self.gasto_path = Path(cfg["gasto_path"]) if cfg.get("gasto_path") else GASTO_PATH
        self._aviso_presupuesto: str | None = None
        self._cliente = cliente                      # ejecutor con la firma de cerebro_cli.preguntar
        self.backend = "claude_code"                 # v2.0: único cerebro (sin API de Anthropic)
        self.claude_exe = str(cfg.get("claude_exe") or "") or None
        self.timeout_cli = float(cfg.get("timeout_s", 180))
        self.timeout_briefing = float(cfg.get("timeout_briefing_s", max(self.timeout_cli, 300.0)))
        self._aviso_sin_cli = False
        self._llamadas: dict[str, int] = {}
        # v2.1: conocimiento ([conocimiento] de hermes.toml, lo agrega cerebro_desde_config)
        self.digest_max = int(cfg.get("digest_max", 5000))
        self.pausa_max_h = float(cfg.get("pausa_max_h", 6))
        self.raiz_conocimiento = Path(cfg["raiz_conocimiento"]) if cfg.get("raiz_conocimiento") else None

    # ------------------------------------------------------- conocimiento --
    def _digest(self) -> str:
        try:
            from .. import conocimiento as K
            return K.digest(self.raiz_conocimiento, max_chars=self.digest_max)
        except Exception as e:  # noqa: BLE001 — sin conocimiento el cerebro sigue
            log.warning(f"cerebro: no pude leer el conocimiento: {type(e).__name__}: {e}")
            return ""

    def _conocimiento(self, horas: float | None = None, dia: str | None = None) -> str:
        """Bloque de texto para el prompt: eventos del calendario del repo (próximas `horas` o del día operativo `dia`)
        con lo medido para cada instrumento, y el digest. Vacío si no hay nada. Nunca lanza."""
        partes = []
        try:
            from .. import conocimiento as K
            if horas is not None:
                evs = K.proximos(pd.Timestamp.now(tz=ET), horas, raiz=self.raiz_conocimiento)
                titulo = f"EVENTOS DEL CALENDARIO DEL REPO (fuentes oficiales; próximas {horas:g} h, hora ET)"
            elif dia:
                evs = K.eventos(dia, dia, raiz=self.raiz_conocimiento)
                titulo = f"EVENTOS DEL CALENDARIO DEL REPO EL {dia} (hora ET)"
            else:
                evs, titulo = [], ""
            if evs:
                filas = []
                for e in evs[:20]:
                    ins = [x for x in str(e.get("instrumentos", "")).split(";") if x]
                    filas.append({k: e.get(k) for k in ("fecha", "hora_et", "evento", "nombre", "impacto", "en_min") if k in e}
                                 | {"medido": {x: K.compacto(K.stats_evento(e.get("evento", ""), x, raiz=self.raiz_conocimiento))
                                               for x in ins}})
                partes.append(titulo + ". " + LEYENDA_MEDIDO + ":\n" + json.dumps(filas, ensure_ascii=False, default=str)[:5000])
            elif titulo:
                partes.append(titulo + (": ninguno." if K.calendario_disponible(self.raiz_conocimiento) else ": no disponible (falta el archivo)."))
        except Exception as e:  # noqa: BLE001
            log.warning(f"cerebro: no pude leer el calendario: {type(e).__name__}: {e}")
        d = self._digest()
        if d:
            partes.append("CONOCIMIENTO (investigación con fuentes y lo medido por Hermes):\n" + d)
        return "\n\n".join(partes)

    # ------------------------------------------------------------ infra --
    def disponible(self) -> bool:
        """Solo depende de `activo` y de que exista la CLI de Claude Code (o de un ejecutor inyectado)."""
        if not self.activo:
            return False
        if self._cliente is not None:
            return True
        from .cerebro_cli import ejecutable
        if ejecutable(self.claude_exe) is None:
            if not self._aviso_sin_cli:
                log.warning("cerebro activo pero no encuentro la CLI de Claude Code: sigo con la capa determinista")
                self._aviso_sin_cli = True
            return False
        return True

    def _cupo(self, hoy: str) -> bool:
        n = self._llamadas.get(hoy, 0)
        if n >= self.max_llamadas_dia:
            log.warning(f"cerebro: tope diario de llamadas ({self.max_llamadas_dia}) alcanzado; sin segunda opinión")
            return False
        self._llamadas[hoy] = n + 1
        return True

    def gasto(self) -> dict:
        g = leer_gasto(self.gasto_path)
        dia = float(g.get("dias", {}).get(_fecha_operativa(), 0.0))
        return {"dia_usd": round(dia, 4), "total_usd": round(float(g.get("total_usd", 0.0)), 4),
                "presupuesto_dia": self.presupuesto_dia, "presupuesto_total": self.presupuesto_total,
                "llamadas": int(g.get("llamadas", 0))}

    def presupuesto_ok(self, tipo: str = "veto") -> bool:
        """Lecturas y briefings paran al 85 % del día; veto y auditoría siguen hasta el 100 %."""
        g = self.gasto()
        motivo = None
        if g["total_usd"] >= self.presupuesto_total:
            motivo = f"presupuesto total agotado ({g['total_usd']:.2f}/{self.presupuesto_total:.0f} USD)"
        elif g["dia_usd"] >= self.presupuesto_dia:
            motivo = f"presupuesto del día agotado ({g['dia_usd']:.2f}/{self.presupuesto_dia:.2f} USD)"
        elif tipo in ("lectura", "briefing") and g["dia_usd"] >= 0.85 * self.presupuesto_dia:
            motivo = f"85 % del presupuesto del día usado ({g['dia_usd']:.2f} USD): sin lecturas hasta mañana"
        if motivo and motivo != self._aviso_presupuesto:
            log.warning(f"cerebro: {motivo}")
            self._aviso_presupuesto = motivo
        return motivo is None

    def _preguntar(self, pregunta: str, contexto: str, max_tokens: int = 800, effort: str | None = None,
                   herramientas: list | None = None, origen: str = "veto", timeout_s: float | None = None) -> tuple[str, int, int]:
        """Una pregunta a Claude Code. `herramientas`: integradas de Claude Code (p. ej. WebSearch), permitidas sin
        preguntar. `max_tokens` se conserva por compatibilidad (la CLI no lo usa). Cualquier fallo → ("", 0, 0)."""
        from . import cerebro_cli
        ejecutor = self._cliente if self._cliente is not None else cerebro_cli.preguntar
        kw = {"modelo": self.modelo, "effort": effort or self.effort, "timeout_s": timeout_s or self.timeout_cli,
              "exe": cerebro_cli.ejecutable(self.claude_exe)}
        if herramientas:
            kw["herramientas"] = list(herramientas)
            kw["permitidas"] = list(herramientas)
        try:
            r = ejecutor(contexto + "\n\n" + pregunta, SISTEMA, **kw)
        except Exception as e:  # noqa: BLE001 — el cerebro nunca tumba al agente
            log.warning(f"cerebro ({origen}) por Claude Code falló: {type(e).__name__}: {e}")
            return "", 0, 0
        if not getattr(r, "ok", False):
            log.warning(f"cerebro ({origen}) por Claude Code falló: {getattr(r, 'error', None)}")
            return "", 0, 0
        log.info(f"cerebro ({origen}) por Claude Code · {getattr(r, 'duracion_s', 0.0):.1f} s · "
                 f"{r.tokens_in}+{r.tokens_out} tokens · sesión de la suscripción")
        return str(r.texto or ""), int(r.tokens_in), int(r.tokens_out)

    # ------------------------------------------------------ segunda opinión --
    def segunda_opinion(self, hoy: str, senal: dict, estado: dict, pensamientos: list[str]) -> Opinion | None:
        """Veto previo a la orden. Respuesta JSON estricta; cualquier fallo → None (no bloquea, no fuerza)."""
        if not self.disponible() or not self.presupuesto_ok("veto") or not self._cupo(hoy):
            return None
        contexto = ("SEÑAL A PUNTO DE ENVIARSE:\n" + json.dumps(senal, ensure_ascii=False, default=str) +
                    "\n\nESTADO DE LA CUENTA Y DEL AGENTE:\n" + json.dumps(estado, ensure_ascii=False, default=str)[:9000] +
                    "\n\nÚLTIMOS PENSAMIENTOS DEL VIGILANTE:\n" + "\n".join(pensamientos[-12:]))
        pregunta = ('Decide si esta entrada debe seguir ("continuar") o vetarse ("pausar") según riesgo, contexto de '
                    'mercado, costos y reglas. Responde SOLO con JSON: {"accion": "continuar"|"pausar", "razon": "<una frase>"}.')
        texto, ti, to = self._preguntar(pregunta, contexto, max_tokens=1500, origen="veto")
        if not texto:
            return None
        try:
            ini, fin = texto.find("{"), texto.rfind("}")
            d = json.loads(texto[ini:fin + 1])
            accion = "pausar" if str(d.get("accion", "")).lower().startswith("paus") else "continuar"
            return Opinion(accion, str(d.get("razon", ""))[:300], self.modelo, ti, to)
        except (ValueError, AttributeError):
            log.warning(f"cerebro: respuesta no parseable: {texto[:120]!r}")
            return None

    # ------------------------------------------------------- auditoría diaria --
    def auditoria_diaria(self, carpeta: Path, estado: dict | None = None) -> Path | None:
        """Informe del día a partir del journal. Devuelve la ruta del .md o None."""
        carpeta = Path(carpeta)
        hoy = carpeta.name
        if not self.disponible() or not self.presupuesto_ok("auditoria") or not self._cupo(hoy):
            return None
        from .journal import Journal
        ev = Journal.leer(carpeta, "eventos.jsonl")
        tr = Journal.leer(carpeta, "trades.jsonl")
        vig = Journal.leer(carpeta, "vigilia.jsonl")
        resumen_vig = [v.get("resumen", "") for v in vig][-60:]
        bloqueos = [e for e in ev if e.get("tipo") == "senal" and e.get("guardia") != "operar"]
        contexto = (f"DÍA {hoy}. TRADES ({len(tr)}):\n" + json.dumps(tr, ensure_ascii=False, default=str)[:6000] +
                    f"\n\nSEÑALES BLOQUEADAS ({len(bloqueos)}):\n" + json.dumps(bloqueos[:30], ensure_ascii=False, default=str)[:4000] +
                    "\n\nMUESTRA DE PENSAMIENTOS:\n" + "\n".join(resumen_vig) +
                    ("\n\nESTADO FINAL:\n" + json.dumps(estado, ensure_ascii=False, default=str)[:3000] if estado else ""))
        pregunta = ("Escribe la auditoría del día en Markdown, en español, máximo 350 palabras, con estas secciones: "
                    "## Qué pasó (números), ## Tubería (slippage real vs modelo 0,5/1,0 tick, latencia, bloqueos de la guardia y por qué), "
                    "## Riesgo (uso del límite diario, racha, tamaño), ## Propuestas (cada una como hipótesis falsable o cambio de regla "
                    "para state/rules-changed.md; nunca 'operar más'). Recuerda: nada de esto es evidencia de edge.")
        texto, ti, to = self._preguntar(pregunta, contexto, max_tokens=4000, effort=self.effort_briefing, origen="auditoria")
        if not texto:
            return None
        p = carpeta / "auditoria.md"
        p.write_text(f"# Auditoría {hoy} — Hermes (cerebro {self.modelo}, {ti}+{to} tokens)\n\n{texto}\n", encoding="utf-8")
        prop = RAIZ / "state" / "propuestas"
        prop.mkdir(parents=True, exist_ok=True)
        (prop / f"{hoy}.md").write_text(f"# Propuestas del cerebro {hoy}\n\nFuente: {p}\n\n{texto}\n", encoding="utf-8")
        log.info(f"auditoría del día escrita: {p}")
        return p


    # ------------------------------------------------------------ lectura --
    def lectura(self, hoy: str, contexto: dict) -> dict | None:
        """Lectura de mercado durante la sesión. Devuelve el JSON normalizado o None."""
        if not self.disponible() or not self.presupuesto_ok("lectura") or not self._cupo(hoy):
            return None
        txt = ("CONTEXTO EN VIVO (números del motor y del broker; no inventes otros):\n"
               + json.dumps(contexto, ensure_ascii=False, default=str)[:12000])
        extra = self._conocimiento(horas=3)
        if extra:
            txt += "\n\n" + extra
        pregunta = (
            "Eres la parte humana que vigila al bot. Lee el mercado y el estado del agente y decide para los próximos "
            f"{self.lectura_cada_min} minutos. Responde SOLO con JSON: "
            '{"sesgo": "alcista"|"bajista"|"neutral", "confianza": <0..1>, "permitir_entradas": true|false, '
            '"cerrar": [<tickets de posiciones de Hermes que cerrarías ya>], "razon": "<una frase con números>", '
            '"lectura": "<2-3 frases: qué ves, qué esperas, riesgos>", "vigilar": "<qué cambiaría tu lectura>"}. '
            "permitir_entradas=false solo con un motivo concreto (evento macro inminente, spread anómalo, datos rotos, "
            "mercado sin liquidez, pérdida del día cerca del límite). Cerrar solo para reducir riesgo con motivo concreto; "
            "nunca abres, agrandas ni mueves stops. Si hay un dato de alto impacto del calendario en la ventana, usa lo "
            "medido (cuánto se multiplica el movimiento y el spread) para decidir, sin inferir dirección; el sesgo sale "
            "del precio, no del calendario.")
        texto, ti, to = self._preguntar(pregunta, txt, max_tokens=2500, origen="lectura")
        d = _json_de(texto, ("sesgo", "permitir_entradas", "cerrar", "razon")) if texto else None
        if not d:
            if texto:
                log.warning(f"cerebro: lectura no parseable: {texto[:120]!r}")
            return None
        cerrar = [int(x) for x in (d.get("cerrar") or []) if str(x).lstrip("-").isdigit()]
        return {"sesgo": str(d.get("sesgo", "neutral"))[:20], "confianza": float(d.get("confianza") or 0.0),
                "permitir_entradas": bool(d.get("permitir_entradas", True)) or not self.puede_bloquear,
                "cerrar": cerrar if self.puede_cerrar else [], "razon": str(d.get("razon", ""))[:300],
                "lectura": str(d.get("lectura", ""))[:600], "vigilar": str(d.get("vigilar", ""))[:300],
                "modelo": self.modelo, "tokens": [ti, to]}

    # ----------------------------------------------------------- briefing --
    def briefing(self, hoy: str, sesion: str, hora_txt: str, contexto: dict) -> dict | None:
        """Apertura de sesión con búsqueda web (WebSearch/WebFetch de Claude Code): calendario, noticias y ventanas a evitar."""
        if not self.briefing_activo or not self.disponible() or not self.presupuesto_ok("briefing") or not self._cupo(hoy):
            return None
        herramientas = ["WebSearch", "WebFetch"]
        txt = (f"ABRE LA SESIÓN {sesion.upper()} · {hora_txt}.\nESTADO:\n"
               + json.dumps(contexto, ensure_ascii=False, default=str)[:6000])
        extra = self._conocimiento(horas=8)
        if extra:
            txt += "\n\n" + extra
        pregunta = (
            "Busca en la web el calendario económico de las próximas 8 horas y las noticias que muevan NAS100/SPX500 "
            f"(datos de EE. UU., Europa, China/Japón, bancos centrales, resultados grandes), con {self.briefing_busquedas} "
            "búsquedas como máximo. Contrasta lo que encuentres con el CALENDARIO DEL REPO (fuentes oficiales): si una hora "
            "no coincide, dilo en el resumen; usa lo medido para decir qué tan grande suele ser el movimiento, sin inferir "
            "dirección. Después responde con un "
            'JSON (puede ir después de tu texto): {"eventos": [{"hora_et": "HH:MM", "evento": "...", "impacto": '
            '"alto"|"medio"|"bajo"}], "evitar": [{"desde": "HH:MM", "hasta": "HH:MM", "motivo": "..."}], '
            '"sesgo": "alcista"|"bajista"|"neutral", "resumen": "<3-4 frases con lo importante y fuentes>"}. '
            "En `evitar` pon solo ventanas ET alrededor de datos de alto impacto (±10 min). Si no encuentras nada "
            "fiable, eventos vacío: no inventes horas. El JSON es obligatorio aunque no encuentres nada: válido (comillas "
            "dobles, sin comentarios), en un bloque ```json, y las fuentes van dentro de `resumen`.")
        texto, ti, to = self._preguntar(pregunta, txt, max_tokens=6000, effort=self.effort_briefing,
                                        herramientas=herramientas, origen="briefing", timeout_s=self.timeout_briefing)
        d = _json_de(texto, ("eventos", "evitar", "sesgo", "resumen")) if texto else None
        if not d:
            if texto:
                log.warning(f"cerebro: briefing sin JSON parseable: {texto[-300:]!r}")
            return None
        evitar = []
        for v in d.get("evitar") or []:
            try:
                desde, hasta = str(v["desde"])[:5], str(v["hasta"])[:5]
                int(desde[:2]), int(desde[3:5]), int(hasta[:2]), int(hasta[3:5])
                evitar.append({"desde": desde, "hasta": hasta, "motivo": str(v.get("motivo", ""))[:120]})
            except (KeyError, ValueError, TypeError):
                continue
        return {"sesion": sesion, "eventos": list(d.get("eventos") or [])[:20], "evitar": evitar,
                "sesgo": str(d.get("sesgo", "neutral"))[:20], "resumen": str(d.get("resumen", ""))[:1200],
                "texto": texto[:4000], "modelo": self.modelo, "tokens": [ti, to]}


    # ------------------------------------------------- gestor de bots (Fase 2) --
    def reflexion_trade(self, hoy: str, trade: dict, esperado: dict, contexto: dict) -> str | None:
        """Lección corta de un trade cerrado: qué salió como el backtest esperaba y qué no. Texto, nunca órdenes."""
        if not self.disponible() or not self.presupuesto_ok("lectura") or not self._cupo(hoy):
            return None
        txt = ("TRADE CERRADO:\n" + json.dumps(trade, ensure_ascii=False, default=str)
               + "\n\nLO QUE EL BACKTEST ESPERABA DE ESTE BOT (exploración):\n" + json.dumps(esperado, ensure_ascii=False, default=str)
               + "\n\nCONTEXTO DE LA CUENTA Y LOS BOTS:\n" + json.dumps(contexto, ensure_ascii=False, default=str)[:8000])
        pregunta = ("Escribe en 2 o 3 frases, en español y con números, la lección de este trade para el gestor: ejecución "
                    "(slippage frente al spread), si la salida fue la prevista por la estrategia, y si suma o no evidencia sobre el "
                    "bot (un trade solo casi nunca la suma). Sin promesas de rentabilidad.")
        texto, _, _ = self._preguntar(pregunta, txt, max_tokens=1500, origen="reflexion")
        return texto[:800] if texto else None

    def revisar_bots(self, hoy: str, contexto: dict) -> dict | None:
        """Revisión periódica de los bots. Devuelve {"bots": {id: {accion, multiplicador, razon[, hasta]}}, "resumen",
        "aprendizaje"}. El gestor puede pasar en `contexto`: "eventos_proximos", "estudio_bots", "digest", "pausa_max_h" y
        "revision_previa" (van en secciones propias del prompt); sin "digest", el cerebro lo lee de conocimiento."""
        if not self.disponible() or not self.presupuesto_ok("lectura") or not self._cupo(hoy):
            return None
        ctx = dict(contexto or {})
        digest = ctx.pop("digest", None)
        digest = self._digest() if digest is None else str(digest)
        eventos = ctx.pop("eventos_proximos", None)
        estudio_b = ctx.pop("estudio_bots", None)
        previa = ctx.pop("revision_previa", None)
        try:
            max_h = float(ctx.pop("pausa_max_h", self.pausa_max_h))
        except (TypeError, ValueError):
            max_h = self.pausa_max_h
        partes = ["ESTADO DE LA CUENTA Y DE LOS BOTS (números reales del broker y de la bitácora):\n"
                  + json.dumps(ctx, ensure_ascii=False, default=str)[:12000]]
        if eventos is not None:
            partes.append("EVENTOS PRÓXIMOS 24 H que tocan el instrumento de algún bot (calendario oficial del repo, hora ET, "
                          "en_min = minutos que faltan). " + LEYENDA_MEDIDO + ":\n"
                          + (json.dumps(eventos, ensure_ascii=False, default=str)[:6000] if eventos else "ninguno."))
        if estudio_b:
            partes.append("CÓMO LE FUE A CADA BOT EN DÍAS CON DATO ALTO FRENTE A DÍAS NORMALES (backtest de exploración, "
                          "descriptivo; exp en R por trade):\n" + json.dumps(estudio_b, ensure_ascii=False, default=str)[:3000])
        if previa:
            partes.append("REVISIÓN PREVIA A UN DATO DE ALTO IMPACTO (decide en concreto para los bots expuestos):\n"
                          + json.dumps(previa, ensure_ascii=False, default=str)[:1500])
        if digest:
            partes.append("CONOCIMIENTO (investigación con fuentes y lo medido por Hermes):\n" + digest)
        txt = "\n\n".join(partes)
        pregunta = (
            "Eres el trader que gestiona estos bots. Para cada bot decide: \"continuar\", \"reducir\" (multiplicador de riesgo "
            "entre 0,25 y 1), \"pausar\" (hasta el siguiente día operativo), \"pausar_hasta\" (con \"hasta\": \"HH:MM\" hora de "
            f"Nueva York, como máximo {max_h:g} h adelante y antes de las 18:00 ET, para no entrar alrededor de un dato) o "
            "\"reanudar\" (solo si lo pausó Hermes y el motivo ya no aplica). Compara el comportamiento en vivo con lo que el "
            "backtest esperaba, con prudencia estadística: con pocos trades, casi siempre continuar. Considera el mercado, la "
            "sesión y los EVENTOS PRÓXIMOS con lo medido: si un dato alto cae en la ventana en que un bot puede entrar o tiene "
            "posición, y lo medido dice que el movimiento o el spread se multiplican (ratio, spread_ratio) con un n que lo "
            "respalde, pausar_hasta poco después del dato es razonable; si el dato no toca la ventana del bot, continuar. El "
            "estudio de eventos es descriptivo: un movimiento grande no dice la dirección y nada de eso es evidencia de edge. "
            "Ningún bot pasó la puerta de Fase 1: todo es modo tubería. No puedes abrir órdenes, cambiar estrategias ni subir "
            "el riesgo por encima de 1. Responde SOLO con JSON: "
            '{"bots": {"<id>": {"accion": "...", "multiplicador": <0..1>, "hasta": "HH:MM (solo con pausar_hasta)", '
            '"razon": "<una frase con números>"}}, '
            '"resumen": "<2 frases sobre la cartera>", "aprendizaje": "<1 frase: qué aprendiste hoy que debería guiar la próxima '
            'investigación o regla (propuesta, no cambio)>"}')
        texto, ti, to = self._preguntar(pregunta, txt, max_tokens=4000, origen="revision_bots")
        d = _json_de(texto, ("bots", "resumen", "aprendizaje")) if texto else None
        if not d:
            return None
        ref = ctx.get("hora_et")
        bots = {}
        for bid, x in (d.get("bots") or {}).items():
            if not isinstance(x, dict):
                continue
            acc = str(x.get("accion", "continuar")).lower()
            acc = acc if acc in ("continuar", "reducir", "pausar", "pausar_hasta", "reanudar") else "continuar"
            try:
                mult = float(x.get("multiplicador", 1.0))
            except (TypeError, ValueError):
                mult = 1.0
            razon = str(x.get("razon", ""))[:300]
            hasta = None
            if acc == "pausar_hasta":
                if ref:
                    ts = acotar_hasta(ref, x.get("hasta"), max_h)
                    hasta = None if ts is None else f"{ts:%H:%M}"
                else:
                    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(x.get("hasta") or "").strip())
                    hasta = f"{int(m.group(1)):02d}:{m.group(2)}" if m and int(m.group(1)) < 24 and int(m.group(2)) < 60 else None
                if hasta is None:
                    acc, razon = "continuar", f"(pausar_hasta sin hora válida: {str(x.get('hasta'))[:20]!r}) {razon}"[:300]
            bots[str(bid)] = {"accion": acc, "multiplicador": min(1.0, max(0.25, mult)), "razon": razon}
            if hasta:
                bots[str(bid)]["hasta"] = hasta
        return {"bots": bots, "resumen": str(d.get("resumen", ""))[:600], "aprendizaje": str(d.get("aprendizaje", ""))[:400],
                "modelo": self.modelo, "tokens": [ti, to]}

    def auditoria_bots(self, hoy: str, informe_md: str) -> str | None:
        if not self.disponible() or not self.presupuesto_ok("auditoria") or not self._cupo(hoy):
            return None
        pregunta = ("Audita este informe diario de la bitácora como lo haría un jefe de riesgo: 4 a 6 viñetas en español con "
                    "números (ejecución, riesgo usado frente a límites, comportamiento de cada bot frente a su backtest, decisiones "
                    "de Hermes y si fueron correctas) y 1 o 2 propuestas como hipótesis falsables para pre-registrar. Si hubo "
                    "datos de alto impacto en el día, compara lo que hicieron los bots alrededor de ellos con lo medido en el "
                    "estudio de eventos y en el CONOCIMIENTO, con prudencia: un día no confirma ni refuta nada. Nada de esto "
                    "es evidencia de edge.")
        txt = "INFORME DEL DÍA:\n" + informe_md[:12000]
        extra = self._conocimiento(dia=hoy)
        if extra:
            txt += "\n\n" + extra
        texto, _, _ = self._preguntar(pregunta, txt, max_tokens=4000, effort=self.effort_briefing, origen="auditoria")
        return texto or None


def cerebro_desde_config(c) -> Cerebro:
    raw = dict(c.raw.get("cerebro", {})) if hasattr(c, "raw") else {}
    kc = c.raw.get("conocimiento", {}) if hasattr(c, "raw") else {}
    for k in ("digest_max", "pausa_max_h"):            # v2.1: [conocimiento] (por defecto 5000 y 6 h)
        if k in kc and k not in raw:
            raw[k] = kc[k]
    return Cerebro(raw)


def ahora_str() -> str:
    return time.strftime("%Y-%m-%d")
