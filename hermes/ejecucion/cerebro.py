"""
Hermes — ejecucion/cerebro.py
Claude como segunda cabeza del agente (opcional, [cerebro] en hermes.toml, requiere
ANTHROPIC_API_KEY). Dos usos, los dos con veto pero sin mando:

  segunda_opinion(contexto)  → antes de enviar una orden: {accion: continuar|pausar, razon}.
                               "pausar" bloquea ESA entrada. Nunca puede forzar una orden,
                               relajar la guardia ni cambiar límites.
  auditoria_diaria(journal)  → al cierre: lee eventos/vigilia/trades del día y escribe un
                               informe (output/agente/<fecha>/auditoria.md) con lo que vio:
                               slippage real vs modelo, bloqueos de la guardia, fills vs señal,
                               y propuestas (texto) que van a state/propuestas/ para que Esteban
                               o `hermes mejorar` las conviertan en pre-registros. Nunca edita código.

Sin credenciales o con `activo = false`, todo devuelve None y el agente sigue con la capa
determinista. Cada llamada gasta créditos: tope diario `max_llamadas_dia`.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import RAIZ
from ..log import get

log = get("cerebro")

SISTEMA = (
    "Eres Hermes, la segunda cabeza de un agente algorítmico que opera micro índices (CFD sobre futuros "
    "SPX500/NAS100) para Esteban Aldana, ingeniero financiero en Bogotá. Hablas en español, corto y con números. "
    "Reglas duras que NO puedes romper: nunca prometes rentabilidad; ninguna celda ha pasado la puerta de Fase 1 "
    "(p corregido ≥ 0.05): lo que se opera es tubería, no edge; no puedes ordenar abrir una posición ni relajar "
    "límites, solo vetar (pausar) una entrada o dejarla pasar (continuar); no inventas datos que no estén en el "
    "contexto; si ves algo que debería cambiar reglas, lo dices como propuesta para state/rules-changed.md. "
    "Hora interna America/New_York; menciona la hora de Colombia cuando des una hora."
)


def cliente_anthropic(timeout: float = 60.0):
    """
    Cliente de la API con el contexto SSL de certifi. En esta máquina el `truststore` de Windows que
    usa el SDK por defecto entra en recursión infinita (RecursionError en ssl.verify_mode, 2026-10-27);
    con certifi la conexión funciona.
    """
    import ssl

    import anthropic
    import certifi

    ctx = ssl.create_default_context(cafile=certifi.where())
    return anthropic.Anthropic(timeout=timeout, http_client=anthropic.DefaultHttpxClient(verify=ctx))


@dataclass
class Opinion:
    accion: str          # continuar | pausar
    razon: str
    modelo: str
    tokens_in: int = 0
    tokens_out: int = 0


class Cerebro:
    def __init__(self, cfg: dict | None = None, cliente=None):
        cfg = dict(cfg or {})
        self.activo = bool(cfg.get("activo", False))
        self.modelo = str(cfg.get("modelo", "claude-opus-5-5"))
        self.max_llamadas_dia = int(cfg.get("max_llamadas_dia", 60))
        self.effort = str(cfg.get("effort", "low"))
        self._cliente = cliente
        self._llamadas: dict[str, int] = {}
        self._aviso_sin_credenciales = False
        self._sin_credito = False

    # ------------------------------------------------------------ infra --
    def disponible(self) -> bool:
        if not self.activo or self._sin_credito:
            return False
        if self._cliente is not None:
            return True
        if not os.environ.get("ANTHROPIC_API_KEY"):
            if not self._aviso_sin_credenciales:
                log.warning("cerebro activo pero sin ANTHROPIC_API_KEY: sigo con la capa determinista")
                self._aviso_sin_credenciales = True
            return False
        return True

    def _client(self):
        if self._cliente is None:
            self._cliente = cliente_anthropic()
        return self._cliente

    def _cupo(self, hoy: str) -> bool:
        n = self._llamadas.get(hoy, 0)
        if n >= self.max_llamadas_dia:
            log.warning(f"cerebro: tope diario de llamadas ({self.max_llamadas_dia}) alcanzado; sin segunda opinión")
            return False
        self._llamadas[hoy] = n + 1
        return True

    def _preguntar(self, pregunta: str, contexto: str, max_tokens: int = 800) -> tuple[str, int, int]:
        import anthropic
        client = self._client()
        try:
            resp = client.beta.messages.create(
                model=self.modelo, max_tokens=max_tokens,
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                output_config={"effort": self.effort},
                system=[{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": contexto + "\n\n" + pregunta}],
            )
        except anthropic.AuthenticationError:
            log.error("cerebro: ANTHROPIC_API_KEY inválida")
            return "", 0, 0
        except anthropic.RateLimitError:
            log.warning("cerebro: rate limit; sin opinión esta vez")
            return "", 0, 0
        except anthropic.APIStatusError as e:
            if e.status_code == 400 and "credit balance" in str(e).lower():
                self._sin_credito = True
                log.error("cerebro: la cuenta de la API no tiene créditos (console.anthropic.com → Plans & Billing); "
                          "sigo con la capa determinista hasta que haya saldo")
                return "", 0, 0
            log.error(f"cerebro: error de API {e.status_code}: {e.message}")
            return "", 0, 0
        except anthropic.APIConnectionError:
            log.warning("cerebro: sin conexión con la API")
            return "", 0, 0
        if resp.stop_reason == "refusal":
            return "", 0, 0
        texto = "".join(b.text for b in resp.content if b.type == "text").strip()
        u = resp.usage
        return texto, int(getattr(u, "input_tokens", 0) or 0), int(getattr(u, "output_tokens", 0) or 0)

    # ------------------------------------------------------ segunda opinión --
    def segunda_opinion(self, hoy: str, senal: dict, estado: dict, pensamientos: list[str]) -> Opinion | None:
        """Veto previo a la orden. Respuesta JSON estricta; cualquier fallo → None (no bloquea, no fuerza)."""
        if not self.disponible() or not self._cupo(hoy):
            return None
        contexto = ("SEÑAL A PUNTO DE ENVIARSE:\n" + json.dumps(senal, ensure_ascii=False, default=str) +
                    "\n\nESTADO DE LA CUENTA Y DEL AGENTE:\n" + json.dumps(estado, ensure_ascii=False, default=str)[:9000] +
                    "\n\nÚLTIMOS PENSAMIENTOS DEL VIGILANTE:\n" + "\n".join(pensamientos[-12:]))
        pregunta = ('Decide si esta entrada debe seguir ("continuar") o vetarse ("pausar") según riesgo, contexto de '
                    'mercado, costos y reglas. Responde SOLO con JSON: {"accion": "continuar"|"pausar", "razon": "<una frase>"}.')
        texto, ti, to = self._preguntar(pregunta, contexto, max_tokens=300)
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
        if not self.disponible() or not self._cupo(hoy):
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
        texto, ti, to = self._preguntar(pregunta, contexto, max_tokens=1200)
        if not texto:
            return None
        p = carpeta / "auditoria.md"
        p.write_text(f"# Auditoría {hoy} — Hermes (cerebro {self.modelo}, {ti}+{to} tokens)\n\n{texto}\n", encoding="utf-8")
        prop = RAIZ / "state" / "propuestas"
        prop.mkdir(parents=True, exist_ok=True)
        (prop / f"{hoy}.md").write_text(f"# Propuestas del cerebro {hoy}\n\nFuente: {p}\n\n{texto}\n", encoding="utf-8")
        log.info(f"auditoría del día escrita: {p}")
        return p


def cerebro_desde_config(c) -> Cerebro:
    raw = c.raw.get("cerebro", {}) if hasattr(c, "raw") else {}
    return Cerebro(dict(raw))


def ahora_str() -> str:
    return time.strftime("%Y-%m-%d")
