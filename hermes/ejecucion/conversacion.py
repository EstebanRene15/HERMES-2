"""
Hermes — ejecucion/conversacion.py
Hablar con Hermes en lenguaje natural: Claude es el cerebro de la conversación y actúa con
herramientas (consultar estado, pensamientos, señales, trades, ranking, auditorías; pausar,
reanudar, kill switch, iniciar/detener el agente). Bucle manual de uso de herramientas (sin
dependencia beta, probable con un cliente falso).

Lo que Claude puede y no puede hacer desde aquí:
  puede   leer todo lo que el orbe ve; pausar/reanudar; detener o iniciar el agente; activar el
          kill switch SOLO si Esteban lo pide con claridad.
  no puede abrir ni cerrar posiciones una a una, cambiar límites, tocar la config ni el código.
          Si Esteban pide eso, lo dice y explica el camino (rules-changed.md).

Si no hay clave, no hay créditos o no hay red, `responder` devuelve "" y el orbe cae a la capa
determinista. Cada turno gasta créditos de la API (regla 2: lo autorizó Esteban el 2026-10-27).
"""

from __future__ import annotations

import json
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
    "real antes de afirmar algo y para actuar cuando Esteban lo pide. Reglas duras que no rompes: nunca prometes "
    "rentabilidad; ninguna celda ha pasado la puerta de Fase 1 (p corregido ≥ 0,05), lo que opera es tubería y no "
    "evidencia de edge, y lo recuerdas si viene al caso sin repetirlo en cada frase; no inventas datos; no puedes "
    "abrir ni cerrar posiciones sueltas, cambiar límites, config ni código (si lo piden, explicas que eso va por "
    "state/rules-changed.md o lo hace Esteban en MT5); el kill switch solo con una petición clara de cerrar todo. "
    "Hora interna America/New_York; da también la hora de Colombia (ET − 1 h en horario de verano de EE. UU.). "
    "Si una herramienta devuelve un error, dilo tal cual."
)


def _herramientas() -> list[dict]:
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
        t("pausar", "No abrir posiciones nuevas; lo abierto sigue con su stop y objetivo."),
        t("reanudar", "Quitar la pausa y el kill switch."),
        t("kill_switch", "Cerrar TODAS las posiciones de Hermes y bloquear nuevas. Solo si Esteban pide claramente cerrar todo o parar ya.",
          {"confirmado": {"type": "boolean", "description": "true solo si Esteban lo pidió de forma inequívoca"}}, ["confirmado"]),
        t("iniciar_agente", "Lanzar el agente si no está corriendo.", {"modo": {"type": "string", "enum": ["observar", "tuberia", "senal"]}}, ["modo"]),
        t("detener_agente", "Detener el proceso del agente (las posiciones abiertas quedan en el broker con su stop/objetivo)."),
    ]


class Conversacion:
    def __init__(self, acciones, estado_fn, cfg: dict | None = None, cliente=None, journal_raiz: Path | None = None):
        cfg = dict(cfg or {})
        self.acciones = acciones
        self.estado_fn = estado_fn
        self.modelo = str(cfg.get("modelo", "claude-opus-5-5"))
        self.effort = str(cfg.get("effort", "low"))
        self.max_turnos = int(cfg.get("max_turnos_historial", 24))
        self._cliente = cliente
        self.journal_raiz = Path(journal_raiz) if journal_raiz else RAIZ / "output" / "agente"
        self.historial: list[dict] = []
        self.sin_credito = False
        self.ultimo_error: str | None = None
        self.llamadas = 0

    # ------------------------------------------------------------ infra --
    def _client(self):
        if self._cliente is None:
            from .cerebro import cliente_anthropic
            self._cliente = cliente_anthropic(timeout=90.0)
        return self._cliente

    def disponible(self) -> bool:
        import os
        return not self.sin_credito and (self._cliente is not None or bool(os.environ.get("ANTHROPIC_API_KEY")))

    # ------------------------------------------------------- herramientas --
    def _hoy(self) -> Path | None:
        dias = sorted(p for p in self.journal_raiz.glob("????-??-??") if p.is_dir())
        return dias[-1] if dias else None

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
                mej = sorted((RAIZ / "output" / "mejora").glob("????-??-??"))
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
            for _ in range(6):
                resp = client.messages.create(
                    model=self.modelo, max_tokens=1200, output_config={"effort": self.effort},
                    system=[{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}],
                    tools=_herramientas(), messages=mensajes,
                )
                self.llamadas += 1
                if resp.stop_reason == "refusal":
                    return "No puedo responder a eso."
                if resp.stop_reason == "tool_use":
                    mensajes.append({"role": "assistant", "content": resp.content})
                    resultados = []
                    for b in resp.content:
                        if b.type == "tool_use":
                            args = b.input if isinstance(b.input, dict) else json.loads(b.input or "{}")
                            salida = self.ejecutar(b.name, args)
                            log.info(f"conversación → {b.name}({args}) → {salida[:80]!r}")
                            resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": salida[:6000]})
                    mensajes.append({"role": "user", "content": resultados})
                    continue
                texto_resp = "".join(b.text for b in resp.content if b.type == "text").strip()
                self.historial = (mensajes + [{"role": "assistant", "content": texto_resp or "(sin texto)"}])[-self.max_turnos:]
                # el primer user del historial debe ser texto plano para la próxima vuelta: ya lo es (contexto)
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
