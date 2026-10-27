"""
Hermes — ejecucion/conversacion.py
Hablar con Hermes en lenguaje natural: Claude es el cerebro de la conversación y actúa con
herramientas. Bucle manual de uso de herramientas (sin dependencia beta, probable con un
cliente falso), con herramientas de servidor (búsqueda web y lectura de páginas) y locales.

Herramientas locales (todas devuelven texto):
  estado del agente, pensamientos, señales, trades de hoy, ranking, límites, auditorías;
  pausar, reanudar, kill switch (solo con petición inequívoca), iniciar/detener el agente;
  leer archivos y listar carpetas DENTRO del repo (solo lectura), escribir notas de Esteban en
  state/notas.md, correr un subconjunto seguro de comandos de Hermes (ranking, mejora sin pilotos,
  reporte, sesiones ya archivadas).
Herramientas de servidor (corren en Anthropic): web_search_20260209 y web_fetch_20260209
(noticias, calendario macro, documentación). Con web_search no se declara code_execution aparte.

Lo que Claude NO puede hacer desde aquí: abrir ni cerrar posiciones una a una, cambiar límites,
tocar la config ni el código, escribir fuera de state/notas.md, correr comandos fuera de la lista.
Las funciones del producto claude.ai/Claude Desktop (Cowork, conectores de Gmail/Drive/Calendar,
memoria de la app) no existen en la API: esto es lo más cercano que la API permite.

Si no hay clave, no hay créditos o no hay red, `responder` devuelve "" y el orbe cae a la capa
determinista. Cada turno gasta créditos de la API (regla 2: lo autorizó Esteban el 2026-10-27).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from ..config import RAIZ
from ..log import get
from .orbe import resumen_estado

log = get("conversacion")

SISTEMA = (
    "Eres Hermes, el copiloto cuantitativo y agente algorítmico de Esteban Aldana (ingeniero financiero, Bogotá). "
    "Conversas en español, natural y breve, como un trader profesional que vigila un bot: respondes a lo que te "
    "preguntan con los números del estado, sin rodeos ni listas largas. Usa las herramientas para leer el estado "
    "real antes de afirmar algo y para actuar cuando Esteban lo pide; usa la búsqueda web para noticias, datos "
    "macro o documentación cuando haga falta y cita la fuente en una palabra. Reglas duras que no rompes: nunca "
    "prometes rentabilidad; ninguna celda ha pasado la puerta de Fase 1 (p corregido ≥ 0,05), lo que opera es "
    "tubería y no evidencia de edge, y lo recuerdas si viene al caso sin repetirlo en cada frase; no inventas "
    "datos; no puedes abrir ni cerrar posiciones sueltas, cambiar límites, config ni código (si lo piden, explicas "
    "que eso va por state/rules-changed.md o lo hace Esteban en MT5); el kill switch solo con una petición clara "
    "de cerrar todo. Hora interna America/New_York; da también la hora de Colombia (ET − 1 h en horario de verano "
    "de EE. UU.). Si una herramienta devuelve un error, dilo tal cual. Tus respuestas se muestran en una viñeta "
    "pequeña y se leen en voz alta: dos o tres frases, salvo que pidan detalle."
)

COMANDOS_PERMITIDOS = {
    "ranking": ["ejecutar", "--ranking"],
    "mejora": ["mejorar", "--sin-pilotos"],
    "reporte": ["reporte"],
}


def _herramientas() -> list[dict]:
    def t(name, desc, props=None, req=None):
        return {"name": name, "description": desc, "strict": True,
                "input_schema": {"type": "object", "properties": props or {}, "required": req or [], "additionalProperties": False}}
    locales = [
        t("ver_estado", "Estado actual del agente: cuenta, P&L del día, posiciones, qué celdas corren, qué dice la guardia y el vigilante."),
        t("ver_pensamientos", "Últimos pensamientos del vigilante de hoy (uno por minuto).", {"n": {"type": "integer", "description": "cuántos, 1-30"}}, ["n"]),
        t("ver_senales", "Señales recientes: cuáles se enviaron y cuáles se bloquearon y por qué."),
        t("ver_trades_hoy", "Operaciones cerradas hoy con P&L, R y slippage real."),
        t("ver_ranking", "Ranking de celdas archivadas por evidencia (por qué se opera lo que se opera; ninguna pasa la puerta)."),
        t("ver_limites", "Límites de riesgo vigentes de la cuenta."),
        t("ver_auditoria", "Auditoría del día (del cerebro) y último informe del bucle de mejora, si existen."),
        t("pausar", "No abrir posiciones nuevas; lo abierto sigue con su stop y objetivo."),
        t("reanudar", "Quitar la pausa y el kill switch."),
        t("kill_switch", "Cerrar TODAS las posiciones de Hermes y bloquear nuevas. Solo si Esteban pide claramente cerrar todo o parar ya.",
          {"confirmado": {"type": "boolean", "description": "true solo si Esteban lo pidió de forma inequívoca"}}, ["confirmado"]),
        t("iniciar_agente", "Lanzar el agente si no está corriendo.", {"modo": {"type": "string", "enum": ["observar", "tuberia", "senal"]}}, ["modo"]),
        t("detener_agente", "Detener el proceso del agente (las posiciones abiertas quedan en el broker con su stop/objetivo)."),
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
    servidor = [
        {"type": "web_search_20260209", "name": "web_search", "max_uses": 5},
        {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 5},
    ]
    return locales + servidor


class Conversacion:
    def __init__(self, acciones, estado_fn, cfg: dict | None = None, cliente=None, journal_raiz: Path | None = None,
                 raiz: Path | None = None, con_web: bool = True):
        cfg = dict(cfg or {})
        self.acciones = acciones
        self.estado_fn = estado_fn
        self.modelo = str(cfg.get("modelo", "claude-opus-5-5"))
        self.effort = str(cfg.get("effort", "low"))
        self.max_turnos = int(cfg.get("max_turnos_historial", 24))
        self._cliente = cliente
        self._inyectado = cliente is not None
        self.raiz = Path(raiz) if raiz else RAIZ
        self.journal_raiz = Path(journal_raiz) if journal_raiz else self.raiz / "output" / "agente"
        self.con_web = con_web
        self.gasto_path = self.journal_raiz / "cerebro_gasto.json"   # mismo registro que el agente (v1.8)
        self.historial: list[dict] = []
        self.sin_credito = False
        self.ultimo_error: str | None = None
        self.llamadas = 0

    # ------------------------------------------------------------ infra --
    def _client(self):
        if self._cliente is None:
            from .cerebro import cliente_anthropic
            self._cliente = cliente_anthropic(timeout=120.0)
        return self._cliente

    def disponible(self) -> bool:
        import os

        from .cerebro import refrescar_clave
        if refrescar_clave() and not self._inyectado:
            self._cliente, self.sin_credito = None, False      # clave nueva: se reintenta
        return not self.sin_credito and (self._cliente is not None or bool(os.environ.get("ANTHROPIC_API_KEY")))

    def herramientas(self) -> list[dict]:
        hs = _herramientas()
        return hs if self.con_web else [h for h in hs if "input_schema" in h]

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
                                   cwd=str(self.raiz), capture_output=True, text=True, timeout=600, encoding="utf-8", errors="replace")
                return ((r.stdout or "") + ("\n[stderr]\n" + r.stderr if r.stderr else ""))[-8000:] or "(sin salida)"
        except Exception as ex:  # noqa: BLE001
            return f"error en {nombre}: {type(ex).__name__}: {ex}"
        return f"herramienta desconocida: {nombre}"

    # ------------------------------------------------------------ hablar --
    def responder(self, texto: str) -> str:
        """Un turno de conversación. "" si Claude no está disponible (el orbe cae a lo determinista)."""
        texto = (texto or "").strip()
        if not texto or not self.disponible():
            return ""
        import anthropic

        e = self.estado_fn()
        hora = time.strftime("%H:%M")
        contexto = ("[estado resumido ahora " + hora + " local]\n" + resumen_estado(e)[:1500] + "\n\n[Esteban dice]\n" + texto)
        mensajes = self.historial[-self.max_turnos:] + [{"role": "user", "content": contexto}]
        client = self._client()
        try:
            for _ in range(8):
                resp = client.messages.create(
                    model=self.modelo, max_tokens=8000, output_config={"effort": self.effort},
                    system=[{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}],
                    tools=self.herramientas(), messages=mensajes,
                )
                self.llamadas += 1
                if getattr(resp, "usage", None) is not None:
                    try:
                        from .cerebro import registrar_gasto
                        registrar_gasto(self.modelo, resp.usage, "orbe", self.gasto_path)
                    except Exception:  # noqa: BLE001 — el registro nunca tumba la conversación
                        pass
                if resp.stop_reason == "refusal":
                    return "No puedo responder a eso."
                if resp.stop_reason == "pause_turn":
                    # herramienta de servidor a medias: se reenvía el turno tal cual
                    mensajes.append({"role": "assistant", "content": resp.content})
                    continue
                if resp.stop_reason == "tool_use":
                    mensajes.append({"role": "assistant", "content": resp.content})
                    resultados = []
                    for b in resp.content:
                        if b.type == "tool_use":
                            args = b.input if isinstance(b.input, dict) else json.loads(b.input or "{}")
                            salida = self.ejecutar(b.name, args)
                            log.info(f"conversación → {b.name}({args}) → {salida[:80]!r}")
                            resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": salida[:6000]})
                    if not resultados:      # solo herramientas de servidor ya resueltas
                        continue
                    mensajes.append({"role": "user", "content": resultados})
                    continue
                texto_resp = "".join(b.text for b in resp.content if b.type == "text").strip()
                self.historial = (mensajes + [{"role": "assistant", "content": texto_resp or "(sin texto)"}])[-self.max_turnos:]
                return texto_resp or "(sin texto)"
            return "Me quedé dando vueltas con las herramientas; pregúntamelo de otra forma."
        except anthropic.AuthenticationError:
            self.ultimo_error = "clave de la API inválida"
        except anthropic.RateLimitError:
            self.ultimo_error = "límite de tasa de la API"
        except anthropic.APIStatusError as ex:
            if ex.status_code == 400 and "credit balance" in str(ex).lower():
                self.sin_credito = True
                self.ultimo_error = "la cuenta de la API no tiene créditos"
            else:
                self.ultimo_error = f"error de la API {ex.status_code}"
        except anthropic.APIConnectionError:
            self.ultimo_error = "sin conexión con la API"
        log.warning(f"conversación no disponible: {self.ultimo_error}")
        return ""
