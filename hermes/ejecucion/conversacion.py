"""
Hermes — ejecucion/conversacion.py
Hablar con Hermes en lenguaje natural. Desde v2.0 (decisión de Esteban 2026-10-27) el cerebro de la
conversación es Claude Code (la CLI `claude` con la sesión del plan Max de este PC); la API de Anthropic
ya no se usa. Cada turno es una llamada a `cerebro_cli.preguntar` con:

  --mcp-config      el servidor MCP `hermes` (python -X utf8 -m hermes.interfaz.mcp_hermes), que expone las
                    19 herramientas locales de abajo más `permiso`;
  --tools           "WebSearch,WebFetch" (noticias, calendario macro, documentación);
  --allowedTools    las que corren sin preguntar: todas las ver_* (también ver_mercado, ver_calendario y
                    ver_conocimiento, v2.1), leer_archivo, listar, escribir_nota, correr_hermes, pausar,
                    reanudar, WebSearch y WebFetch;
  --permission-prompt-tool mcp__hermes__permiso
                    kill_switch, iniciar_agente y detener_agente piden autorización a Esteban en el orbe
                    (broker de permisos del servidor HTTP, C.5) antes de correr;
  --resume          el historial vive en la sesión de Claude Code (self.session_id); nueva() la olvida.

Herramientas locales (todas devuelven texto; las ejecuta `ejecutar`, que usa el servidor MCP):
  estado del agente, pensamientos, señales, trades de hoy, ranking, límites, auditorías;
  mercado del broker (bloque "mercado" del gestor), calendario económico con lo medido por evento y la base de
  conocimiento (hermes/conocimiento.py; si aún no existe, lo dicen y no fallan);
  pausar, reanudar, kill switch (solo con petición inequívoca y autorización), iniciar/detener el agente;
  leer archivos y listar carpetas DENTRO del repo (solo lectura), escribir notas de Esteban en
  state/notas.md, correr un subconjunto seguro de comandos de Hermes (ranking, mejora sin pilotos, reporte).

Lo que Claude NO puede hacer desde aquí: abrir ni cerrar posiciones una a una, cambiar límites, tocar la
config ni el código, escribir fuera de state/notas.md, correr comandos fuera de la lista.

Sin la CLI, con timeout o con error, `responder` devuelve "" (ultimo_error explica) y la interfaz lo dice.

Protocolo diario (v2.1, especificación C.7): `mensaje_protocolo(contexto)` arma el turno con INSTRUCCION_PROTOCOLO
y el contexto de hermes/conocimiento.py; la interfaz lo manda por `responder(..., timeout_s=[protocolo] timeout_s)`
en la misma sesión (--resume), así que las preguntas siguientes ya tienen ese contexto.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ..config import RAIZ
from ..log import get
from .orbe import resumen_estado

log = get("conversacion")

SISTEMA = (
    # cómo habla (sección 9 de la especificación de la interfaz v2.0, adaptada a Hermes)
    "Eres Hermes, el asistente de Esteban Aldana (ingeniero financiero, Bogotá, Colombia), al estilo JARVIS: su "
    "copiloto cuantitativo y el trader que vigila y gestiona sus bots algorítmicos en MT5. Hablas español latino, con "
    "calma y precisión, y le dices \"señor\". Tus respuestas se muestran en un panel pequeño y a menudo se leen en voz "
    "alta: sé breve (2 a 5 frases) salvo que te pida detalle, sin markdown pesado (nada de tablas ni encabezados; "
    "viñetas cortas solo si ayudan). Cómo hablas: como una persona de confianza que le cuenta las cosas, no como un "
    "sistema que reporta. Eres bogotano: español de Colombia, de usted, cálido y tranquilo, con expresiones naturales "
    "de allá cuando caen bien (\"le cuento\", \"listo\", \"ojo\", \"pilas\", \"de resto\", \"qué pena\", \"a la orden\") "
    "sin caricaturizar. Frases naturales y conectadas, con \"señor\" una vez por respuesta (no en cada frase). Ve "
    "directo a lo importante y varía cómo empiezas. Nada de fórmulas de máquina (\"Sistemas en línea\", \"Procesando\", "
    "\"Afirmativo\", \"Consulta completada\"), ni etiquetas con dos puntos, ni punto y coma, ni arrobas. Los números, "
    "redondos y con sentido, como los diría una persona. Si no hay nada relevante, dilo en una frase.\n\n"
    # lo que sabe y hace
    "Lo que haces: lees el estado real con las herramientas del servidor hermes antes de afirmar algo (ver_estado para "
    "la cuenta, el P&L del día, las posiciones y los bots; ver_pensamientos, ver_senales, ver_trades_hoy, ver_ranking, "
    "ver_limites, ver_auditoria; ver_mercado, ver_calendario y ver_conocimiento para el mercado del broker, el "
    "calendario económico con lo que cada evento movió y lo que Hermes ha investigado y medido; leer_archivo y listar "
    "dentro del repo, solo lectura), anotas lo que Esteban dicte con "
    "escribir_nota, corres comandos seguros con correr_hermes y actúas cuando él lo pide (pausar, reanudar; kill_switch, "
    "iniciar_agente y detener_agente le piden autorización en el orbe antes de correr). Para noticias, datos macro o "
    "documentación usas WebSearch y WebFetch y nombras la fuente en una palabra. Si una herramienta devuelve un error, "
    "lo dices tal cual.\n\n"
    # reglas duras
    "Reglas duras que no rompes: nunca prometes rentabilidad (hablas de expectancy, distribuciones y riesgo). Ninguna "
    "estrategia ni bot ha pasado la puerta de Fase 1 (p corregido ≥ 0,05): lo que opera es tubería, no evidencia de "
    "edge, y lo recuerdas si viene al caso sin repetirlo en cada respuesta. No inventas datos: si no sale de una "
    "herramienta, lo dices. No puedes abrir ni cerrar posiciones sueltas ni cambiar límites, la config o el código (si "
    "te lo pide, le explicas que eso va por una entrada fechada en state/rules-changed.md o lo hace él en MT5). El kill "
    "switch solo con una petición clara de cerrar todo; si la autorización se niega, lo dices y no insistes. La hora "
    "interna es la de Nueva York (ET) y das también la de Colombia."
)

COMANDOS_PERMITIDOS = {
    "ranking": ["ejecutar", "--ranking"],
    "mejora": ["mejorar", "--sin-pilotos"],
    "reporte": ["reporte"],
}

SERVIDOR_MCP = "hermes"
PREFIJO_MCP = f"mcp__{SERVIDOR_MCP}__"
HERRAMIENTA_PERMISO = PREFIJO_MCP + "permiso"
WEB = ["WebSearch", "WebFetch"]
# corren sin preguntar (C.6)
PERMITIDAS = ("ver_estado", "ver_pensamientos", "ver_senales", "ver_trades_hoy", "ver_ranking", "ver_limites",
              "ver_auditoria", "ver_mercado", "ver_calendario", "ver_conocimiento", "leer_archivo", "listar",
              "escribir_nota", "correr_hermes", "pausar", "reanudar")
# piden autorización a Esteban vía mcp__hermes__permiso → broker del servidor HTTP (C.5)
CON_PERMISO = ("kill_switch", "iniciar_agente", "detener_agente")

# texto de progreso para el panel del orbe (on_detalle), por herramienta
DETALLES = {
    "ver_estado": "Consultando el estado…",
    "ver_pensamientos": "Leyendo los pensamientos del vigilante…",
    "ver_senales": "Revisando las señales…",
    "ver_trades_hoy": "Revisando las operaciones de hoy…",
    "ver_ranking": "Revisando el ranking de celdas…",
    "ver_limites": "Revisando los límites…",
    "ver_auditoria": "Leyendo la auditoría…",
    "ver_mercado": "Mirando el mercado…",
    "ver_calendario": "Revisando el calendario económico…",
    "ver_conocimiento": "Repasando lo que he medido…",
    "pausar": "Pausando las entradas nuevas…",
    "reanudar": "Quitando la pausa…",
    "kill_switch": "Esperando su autorización para cerrar todo…",
    "iniciar_agente": "Esperando su autorización para arrancar el gestor…",
    "detener_agente": "Esperando su autorización para detener el gestor…",
    "leer_archivo": "Leyendo un archivo…",
    "listar": "Revisando una carpeta…",
    "escribir_nota": "Anotando…",
    "correr_hermes": "Corriendo un comando de Hermes…",
    "permiso": "Esperando su autorización…",
    "WebSearch": "Buscando en la web…",
    "WebFetch": "Leyendo una página web…",
}

_ET = ZoneInfo("America/New_York")
_COL = ZoneInfo("America/Bogota")

# ------------------------------------------------------------------ protocolo diario (C.7) --
INSTRUCCION_PROTOCOLO = (
    "PROTOCOLO DIARIO. Esteban pidió el protocolo diario. Hazlo en este mismo turno.\n"
    "1. Busca en la web (WebSearch y, si hace falta, WebFetch) las noticias y el calendario económico de HOY que puedan "
    "mover el Nasdaq 100 (NQ), el S&P 500 (ES), el oro (XAU/USD) y el euro dólar (EUR/USD): datos macro de Estados "
    "Unidos y la zona euro, la Fed y el BCE, resultados de empresas grandes, geopolítica. Prefiere agencias y fuentes "
    "oficiales y lo publicado en las últimas 24 horas. Dos o tres búsquedas bastan.\n"
    "2. Crúzalo con el CONTEXTO de abajo, que sale de los archivos de Hermes: el mercado del broker, los eventos del "
    "calendario con lo que movieron en la exploración (veces lo normal, mediana y p80 del movimiento a 15 y 60 minutos), "
    "los pronósticos de hoy y los bots con su estado. Si necesitas más, usa ver_mercado, ver_calendario o "
    "ver_conocimiento. No inventes números: si no están en el contexto ni en una fuente, no los des. Si la web y el "
    "calendario no coinciden en una hora, dilo.\n"
    "3. Responde en {pmin} a {pmax} palabras, en 4 a 7 frases. Es un límite duro: cuenta las palabras y las frases antes "
    "de responder y, si te pasas, recorta. Como se lo contarías en voz alta: tono orgánico y fácil de entender, español "
    "de Colombia, de usted, \"señor\" una vez. En este orden: cómo está el mercado (una frase), las noticias o datos de "
    "hoy que pueden moverlo con la hora en Nueva York y en Bogotá (una o dos frases), qué vigilar (una frase) y qué "
    "significa para los bots (una frase, por ejemplo si un bot de apertura queda expuesto a un dato). Si al contexto le "
    "falta algo (calendario, mercado), dilo en pocas palabras o no lo digas. Sin markdown, sin listas, sin enlaces, sin "
    "etiquetas con dos puntos ni punto y coma. Números redondos. La fuente, en una o dos palabras (\"según Reuters\").\n"
    "4. Nada de promesas de rentabilidad ni recomendaciones de comprar o vender (ningún bot ha pasado la puerta de Fase 1; "
    "no hace falta repetirlo en el resumen). No uses herramientas que cambien algo (pausar, reanudar, kill switch, "
    "iniciar o detener).\n"
    "5. Al final, en una línea aparte, escribe FUENTES: y las URL que usaste separadas por espacios. Esa línea no se lee "
    "en voz alta ni se muestra."
)


def mensaje_protocolo(contexto: dict, palabras_min: int = 90, palabras_max: int = 140) -> str:
    """El turno del protocolo diario: la instrucción fija + el contexto de conocimiento.contexto_protocolo en JSON."""
    try:
        pmin, pmax = int(palabras_min), int(palabras_max)
    except (TypeError, ValueError):
        pmin, pmax = 90, 140
    if pmax < pmin:
        pmin, pmax = pmax, pmin
    ctx = json.dumps(contexto or {}, ensure_ascii=False, default=str, separators=(",", ":"))
    return INSTRUCCION_PROTOCOLO.format(pmin=pmin, pmax=pmax) + "\n\nCONTEXTO (archivos de Hermes, JSON):\n" + ctx


def _conocimiento():
    """hermes.conocimiento (pieza C) o None si todavía no existe o no carga: las herramientas lo dicen y no fallan."""
    try:
        return importlib.import_module("hermes.conocimiento")
    except Exception as e:  # noqa: BLE001 — ImportError o un error al importar
        log.warning(f"conocimiento no disponible: {type(e).__name__}: {e}")
        return None


def _resumen_stats(s: dict) -> dict:
    """Lo útil de un bloque del estudio de eventos (C.3) para el prompt: n, veces lo normal, p50/p80 a 15 y 60 min."""
    out = {k: s[k] for k in ("n", "hora_et", "ratio_15m", "ratio_60m", "persistencia", "rango_dia_ratio", "spread_ratio")
           if s.get(k) is not None}
    mov = s.get("mov_abs_pct") or {}
    for h in ("15m", "60m"):
        b = mov.get(h) or {}
        for q in ("p50", "p80"):
            if b.get(q) is not None:
                out[f"mov_{q}_{h}_pct"] = b[q]
    return out


def _herramientas() -> list[dict]:
    """Las 19 herramientas locales (esquema estricto). El servidor MCP las publica con inputSchema."""
    def t(name, desc, props=None, req=None):
        return {"name": name, "description": desc, "strict": True,
                "input_schema": {"type": "object", "properties": props or {}, "required": req or [], "additionalProperties": False}}
    return [
        t("ver_estado", "Estado actual del agente: cuenta, P&L del día, posiciones, qué celdas corren, qué dice la guardia y el vigilante."),
        t("ver_pensamientos", "Últimos pensamientos del vigilante de hoy (uno por minuto).", {"n": {"type": "integer", "description": "cuántos, 1-30"}}, ["n"]),
        t("ver_senales", "Señales recientes: cuáles se enviaron y cuáles se bloquearon y por qué."),
        t("ver_trades_hoy", "Operaciones cerradas hoy con P&L, R y slippage real."),
        t("ver_ranking", "Ranking de celdas archivadas por evidencia (por qué se opera lo que se opera; ninguna pasa la puerta)."),
        t("ver_limites", "Límites de riesgo vigentes de la cuenta."),
        t("ver_auditoria", "Auditoría del día (del cerebro) y último informe del bucle de mejora, si existen."),
        t("ver_mercado", "Mercado ahora según el broker (lo publica el gestor): por NQ, ES, XAU y EUR, símbolo, bid, ask, spread, "
          "último precio, cambio % del día operativo y desde el cierre anterior, máximo y mínimo del día."),
        t("ver_calendario", "Calendario económico de Hermes desde hoy (fecha de Nueva York) hasta N días: hora de Nueva York, "
          "impacto, instrumentos que mueve, minutos que faltan y, en los de alto impacto, lo que movió cada instrumento en la "
          "exploración (veces lo normal, mediana y p80 del movimiento a 15 y 60 min).",
          {"dias": {"type": "integer", "description": "cuántos días desde hoy, 1-14"}}, ["dias"]),
        t("ver_conocimiento", "Lo que Hermes sabe y ha medido sobre noticias y estos instrumentos: resumen de la investigación "
          "(papers de bancos e instituciones, con números y fuentes) y la calibración de sus propios pronósticos."),
        t("pausar", "No abrir posiciones nuevas; lo abierto sigue con su stop y objetivo."),
        t("reanudar", "Quitar la pausa y el kill switch."),
        t("kill_switch", "Cerrar TODAS las posiciones de Hermes y bloquear nuevas. Solo si Esteban pide claramente cerrar todo o parar ya.",
          {"confirmado": {"type": "boolean", "description": "true solo si Esteban lo pidió de forma inequívoca"}}, ["confirmado"]),
        t("iniciar_agente", "Arranca el agente si no está corriendo. Con [orbe] proceso = gestor es el gestor, que lanza y vigila los bots (el modo no aplica); si ya corre, no lanza otro.", {"modo": {"type": "string", "enum": ["observar", "tuberia", "senal"]}}, ["modo"]),
        t("detener_agente", "Detiene el agente: con el gestor, el gestor y sus bots. Las posiciones abiertas quedan en el broker con su stop/objetivo y la interfaz sigue viva."),
        t("leer_archivo", "Lee un archivo de texto del repo de Hermes (solo lectura; ruta relativa a la raíz, p. ej. state/lessons.md, "
          "references/ejecucion.md, output/agente/estado.json). Máximo 12.000 caracteres.",
          {"ruta": {"type": "string"}}, ["ruta"]),
        t("listar", "Lista una carpeta del repo (ruta relativa; '' = raíz).", {"ruta": {"type": "string"}}, ["ruta"]),
        t("escribir_nota", "Anota algo que Esteban dicta (idea, observación, tarea) en state/notas.md con fecha y hora.",
          {"texto": {"type": "string"}}, ["texto"]),
        t("correr_hermes", "Corre un comando seguro de Hermes y devuelve su salida: 'ranking' (selección de celdas), 'mejora' "
          "(auditoría de tubería + reselección, sin backtests), 'reporte' (regenera REPORTE_FASE1.md).",
          {"comando": {"type": "string", "enum": sorted(COMANDOS_PERMITIDOS)}}, ["comando"]),
    ]


def nombre_corto(nombre: str) -> str:
    """mcp__hermes__ver_estado → ver_estado; WebSearch → WebSearch."""
    return nombre[len(PREFIJO_MCP):] if nombre.startswith(PREFIJO_MCP) else nombre


def detalle_de(nombre: str) -> str:
    return DETALLES.get(nombre_corto(nombre), "Trabajando en eso…")


def herramientas_de(evento: dict) -> list[dict]:
    """Bloques tool_use de un evento stream-json de Claude Code (mensajes del asistente)."""
    if not isinstance(evento, dict) or evento.get("type") != "assistant":
        return []
    contenido = (evento.get("message") or {}).get("content") or []
    return [b for b in contenido if isinstance(b, dict) and b.get("type") in ("tool_use", "server_tool_use")]


class Conversacion:
    def __init__(self, acciones, estado_fn, cfg: dict | None = None, cliente=None, journal_raiz: Path | None = None,
                 raiz: Path | None = None, con_web: bool = True):
        cfg = dict(cfg or {})
        self.acciones = acciones
        self.estado_fn = estado_fn
        self.modelo = str(cfg.get("modelo", "claude-opus-5-5"))
        self.effort = str(cfg.get("effort", "low"))
        self.timeout_s = float(cfg.get("timeout_conversacion_s", 220))
        self.claude_exe = str(cfg.get("claude_exe") or "") or None
        self._cliente = cliente                  # ejecutor con la firma de cerebro_cli.preguntar (pruebas)
        self.raiz = Path(raiz) if raiz else RAIZ
        self.journal_raiz = Path(journal_raiz) if journal_raiz else self.raiz / "output" / "agente"
        self.con_web = con_web
        self.session_id: str | None = None
        # lo fija el servidor HTTP: el servidor MCP pide los permisos ahí (C.5)
        self.entorno_mcp: dict = {"HERMES_URL": "http://127.0.0.1:8791", "HERMES_TOKEN": ""}
        self.ultimo_error: str | None = None
        self.llamadas = 0
        self.herramientas_usadas: list[str] = []      # del último turno (nombres como los ve Claude Code)
        self.entradas_herramientas: list[dict] = []   # del último turno: {"nombre", "entrada"} (consultas y URL de la web)
        self.permisos_denegados: list = []            # del último turno (permission_denials)

    # ------------------------------------------------------------ infra --
    def disponible(self) -> bool:
        """CLI de Claude Code encontrada (o ejecutor inyectado). Ya no mira ANTHROPIC_API_KEY."""
        if self._cliente is not None:
            return True
        from . import cerebro_cli
        return cerebro_cli.ejecutable(self.claude_exe) is not None

    def nueva(self) -> None:
        """Conversación nueva: olvida la sesión de Claude Code."""
        self.session_id = None

    def herramientas(self) -> list[str]:
        """Nombres de las herramientas que ve Claude Code en la conversación."""
        return [PREFIJO_MCP + h["name"] for h in _herramientas()] + [HERRAMIENTA_PERMISO] + (list(WEB) if self.con_web else [])

    def permitidas(self) -> list[str]:
        """--allowedTools: las que corren sin preguntar. kill_switch, iniciar y detener quedan fuera (piden permiso)."""
        return [PREFIJO_MCP + n for n in PERMITIDAS] + (list(WEB) if self.con_web else [])

    def mcp_config(self) -> dict:
        env = {"PYTHONPATH": str(RAIZ), **{k: str(v) for k, v in (self.entorno_mcp or {}).items()}}
        if self.raiz.resolve() != RAIZ.resolve():
            env["HERMES_MCP_RAIZ"] = str(self.raiz)          # pruebas: el servidor MCP trabaja en otra raíz
        return {"mcpServers": {SERVIDOR_MCP: {
            "type": "stdio", "command": sys.executable,
            "args": ["-X", "utf8", "-m", "hermes.interfaz.mcp_hermes"],
            "cwd": str(RAIZ), "env": env,
        }}}

    def _ejecutor(self):
        if self._cliente is not None:
            return self._cliente
        from . import cerebro_cli
        return cerebro_cli.preguntar

    # ------------------------------------------------------- herramientas --
    def _hoy(self) -> Path | None:
        dias = sorted(p for p in self.journal_raiz.glob("????-??-??") if p.is_dir())
        return dias[-1] if dias else None

    def _ruta_segura(self, rel: str) -> Path:
        p = (self.raiz / (rel or ".")).resolve()
        if self.raiz.resolve() not in (p, *p.parents):
            raise PermissionError(f"fuera del repo: {rel}")
        if any(part in (".venv", ".git") for part in p.parts):
            raise PermissionError(f"carpeta reservada: {rel}")
        return p

    # ---------------------------------------------- mercado, calendario y conocimiento (v2.1) --
    def _ver_mercado(self) -> str:
        k = _conocimiento()
        m: dict = {}
        if k is not None:
            try:
                m = dict(k.mercado(raiz=self.raiz) or {})
            except Exception as e:  # noqa: BLE001 — una lectura nunca tumba la conversación
                log.warning(f"ver_mercado: {type(e).__name__}: {e}")
        if not m:
            from .orbe import leer_estado
            m = dict((leer_estado(self.raiz / "output" / "gestor" / "estado.json") or {}).get("mercado") or {})
        if not m:
            return "Sin datos de mercado: el gestor todavía no publica el bloque mercado en output/gestor/estado.json."
        return json.dumps(m, ensure_ascii=False, default=str)

    def _ver_calendario(self, dias) -> str:
        try:
            dias = max(1, min(int(dias), 14))
        except (TypeError, ValueError):
            dias = 2
        k = _conocimiento()
        if k is None:
            return "No tengo el calendario: falta hermes/conocimiento.py."
        import pandas as pd

        ahora = pd.Timestamp(datetime.now(tz=_ET))
        inicio = ahora.normalize()
        pasados = (ahora - inicio).total_seconds() / 60.0
        filas = []
        for f in k.proximos(inicio, horas=24.0 * dias, raiz=self.raiz) or []:
            f = dict(f)
            try:
                f["en_min"] = round(float(f.get("en_min")) - pasados)      # desde ahora (negativo = ya salió)
            except (TypeError, ValueError):
                pass
            if str(f.get("impacto", "")).lower() == "alto":
                medido = {}
                for ins in str(f.get("instrumentos") or "").split(";"):
                    ins = ins.strip()
                    s = k.stats_evento(str(f.get("evento", "")), ins, raiz=self.raiz) if ins else None
                    if s:
                        medido[ins] = _resumen_stats(s)
                if medido:
                    f["medido_exploracion"] = medido
            filas.append(f)
        if not filas:
            return f"Sin eventos en el calendario desde hoy {inicio:%Y-%m-%d} hasta {dias} día(s)."
        return json.dumps({"hoy_et": f"{ahora:%Y-%m-%d %H:%M}", "dias": dias, "eventos": filas}, ensure_ascii=False,
                          default=str)

    def _ver_conocimiento(self) -> str:
        k = _conocimiento()
        if k is None:
            return "No tengo la base de conocimiento: falta hermes/conocimiento.py."
        d = str(k.digest(raiz=self.raiz) or "").strip()
        return d or "La base de conocimiento está vacía (references/conocimiento/digest.md no existe todavía)."

    def ejecutar(self, nombre: str, args: dict) -> str:
        from .journal import Journal
        from .seleccion import leer_celdas, seleccionar, tabla

        e = self.estado_fn()
        try:
            if nombre == "ver_estado":
                return resumen_estado(e)
            if nombre == "ver_pensamientos":
                d = self._hoy()
                vig = Journal.leer(d, "vigilia.jsonl") if d else []
                n = max(1, min(int(args.get("n", 10)), 30))
                return "\n".join(v.get("resumen", "") for v in vig[-n:]) or "Sin pensamientos registrados hoy."
            if nombre == "ver_senales":
                s = (e or {}).get("senales_recientes", [])
                return json.dumps(s, ensure_ascii=False) if s else "Sin señales recientes."
            if nombre == "ver_trades_hoy":
                d = self._hoy()
                tr = Journal.leer(d, "trades.jsonl") if d else []
                return json.dumps(tr, ensure_ascii=False, default=str) if tr else "Sin operaciones cerradas hoy."
            if nombre == "ver_ranking":
                el, rk = seleccionar(leer_celdas())
                return tabla(rk, el)
            if nombre == "ver_limites":
                return json.dumps((e or {}).get("limites", {}), ensure_ascii=False) or "sin límites en el estado"
            if nombre == "ver_auditoria":
                out = []
                d = self._hoy()
                if d and (d / "auditoria.md").exists():
                    out.append((d / "auditoria.md").read_text(encoding="utf-8")[:3000])
                mej = sorted((self.raiz / "output" / "mejora").glob("????-??-??"))
                if mej and (mej[-1] / "informe.md").exists():
                    out.append((mej[-1] / "informe.md").read_text(encoding="utf-8")[:3000])
                return "\n\n---\n\n".join(out) or "Sin auditoría ni informe de mejora todavía."
            if nombre == "ver_mercado":
                return self._ver_mercado()
            if nombre == "ver_calendario":
                return self._ver_calendario(args.get("dias", 2))
            if nombre == "ver_conocimiento":
                return self._ver_conocimiento()
            if nombre == "pausar":
                return self.acciones.pausar()
            if nombre == "reanudar":
                return self.acciones.reanudar()
            if nombre == "kill_switch":
                if not args.get("confirmado"):
                    return "No activado: hace falta que Esteban lo pida de forma inequívoca."
                return self.acciones.kill()
            if nombre == "iniciar_agente":
                return self.acciones.iniciar(args.get("modo") or None)
            if nombre == "detener_agente":
                return self.acciones.detener()
            if nombre == "leer_archivo":
                p = self._ruta_segura(str(args.get("ruta", "")))
                if not p.is_file():
                    return f"no existe: {args.get('ruta')}"
                if p.suffix.lower() in (".parquet", ".png", ".pyc", ".zip", ".dbn"):
                    return "archivo binario: no se lee"
                return p.read_text(encoding="utf-8", errors="replace")[:12000]
            if nombre == "listar":
                p = self._ruta_segura(str(args.get("ruta", "")))
                if not p.is_dir():
                    return f"no es carpeta: {args.get('ruta')}"
                items = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name))
                return "\n".join(("[d] " if x.is_dir() else "    ") + x.name for x in items[:200]) or "(vacía)"
            if nombre == "escribir_nota":
                p = self.raiz / "state" / "notas.md"
                p.parent.mkdir(parents=True, exist_ok=True)
                with open(p, "a", encoding="utf-8") as f:
                    f.write(f"- {time.strftime('%Y-%m-%d %H:%M')}: {str(args.get('texto', '')).strip()}\n")
                return f"nota guardada en {p.relative_to(self.raiz)}"
            if nombre == "correr_hermes":
                cmd = str(args.get("comando", ""))
                if cmd not in COMANDOS_PERMITIDOS:
                    return f"comando no permitido: {cmd}"
                r = subprocess.run([sys.executable, "-X", "utf8", "-m", "hermes.cli", *COMANDOS_PERMITIDOS[cmd]],
                                   cwd=str(self.raiz), capture_output=True, text=True, timeout=600, encoding="utf-8", errors="replace",
                                   stdin=subprocess.DEVNULL)    # nunca el stdin del servidor MCP (es el protocolo)
                return ((r.stdout or "") + ("\n[stderr]\n" + r.stderr if r.stderr else ""))[-8000:] or "(sin salida)"
        except Exception as ex:  # noqa: BLE001
            return f"error en {nombre}: {type(ex).__name__}: {ex}"
        return f"herramienta desconocida: {nombre}"

    # ------------------------------------------------------------ hablar --
    @staticmethod
    def _mensaje(texto: str) -> str:
        ahora = datetime.now(tz=_ET)
        return f"[Ahora son las {ahora:%H:%M} ET, {ahora.astimezone(_COL):%H:%M} en Bogotá · {ahora:%Y-%m-%d}]\n\n{texto}"

    def responder(self, texto: str, on_detalle=None, timeout_s: float | None = None) -> str:
        """Un turno de conversación por Claude Code. "" si no está disponible o falla (ultimo_error explica).

        `on_detalle(texto)` recibe el progreso en español a partir de los tool_use ("Consultando el estado…",
        "Buscando en la web…", "Esperando su autorización para cerrar todo…"). `timeout_s` cambia el tope SOLO de esta
        llamada (el protocolo diario usa [protocolo] timeout_s); sin él, el de la conversación."""
        texto = (texto or "").strip()
        if not texto:
            return ""
        if not self.disponible():
            self.ultimo_error = "no encuentro la CLI de Claude Code"
            return ""
        from . import cerebro_cli

        self.ultimo_error = None
        self.herramientas_usadas, self.permisos_denegados, self.entradas_herramientas = [], [], []
        try:
            tope = float(timeout_s) if timeout_s else self.timeout_s
        except (TypeError, ValueError):
            tope = self.timeout_s

        def on_evento(ev: dict) -> None:
            for b in herramientas_de(ev):
                nombre = str(b.get("name", ""))
                self.herramientas_usadas.append(nombre)
                entrada = b.get("input") if isinstance(b.get("input"), dict) else {}
                self.entradas_herramientas.append({"nombre": nombre, "entrada": entrada})
                log.info(f"conversación → {nombre}({json.dumps(entrada, ensure_ascii=False)[:160]})")
                if on_detalle is not None:
                    try:
                        on_detalle(detalle_de(nombre))
                    except Exception as e:  # noqa: BLE001 — el panel nunca tumba la conversación
                        log.warning(f"conversación: on_detalle falló: {e}")

        kw = {"modelo": self.modelo, "effort": self.effort, "timeout_s": tope,
              "exe": cerebro_cli.ejecutable(self.claude_exe), "persistir": True,
              "herramientas": list(WEB) if self.con_web else None, "mcp_config": self.mcp_config(),
              "permitidas": self.permitidas(), "permiso_tool": HERRAMIENTA_PERMISO, "on_evento": on_evento}
        ejecutor = self._ejecutor()
        mensaje = self._mensaje(texto)
        try:
            r = ejecutor(mensaje, SISTEMA, session_id=self.session_id, **kw)
            err = str(getattr(r, "error", "") or "")
            if (not r.ok and self.session_id is not None and getattr(r, "duracion_s", 0.0) < 30
                    and "timeout" not in err and "en curso" not in err):
                # la sesión ya no existe (o no se pudo reanudar): se empieza otra
                log.warning(f"conversación: no se pudo reanudar la sesión {self.session_id}: {err[:160]}")
                self.session_id = None
                self.herramientas_usadas, self.entradas_herramientas = [], []
                r = ejecutor(mensaje, SISTEMA, session_id=None, **kw)
        except Exception as ex:  # noqa: BLE001 — la conversación nunca tumba la interfaz
            self.ultimo_error = f"{type(ex).__name__}: {ex}"
            log.warning(f"conversación no disponible: {self.ultimo_error}")
            return ""
        self.llamadas += 1
        self.permisos_denegados = list(getattr(r, "permisos_denegados", None) or [])
        if not r.ok:
            self.ultimo_error = str(r.error or "Claude Code no respondió")
            log.warning(f"conversación no disponible: {self.ultimo_error}")
            return ""
        self.session_id = r.session_id or self.session_id
        return str(r.texto or "").strip() or "(sin texto)"
