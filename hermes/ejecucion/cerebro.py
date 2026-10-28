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

  lectura(contexto)         → v1.8: cada `lectura_cada_min` durante la sesión activa, Claude lee el
                               mercado como el humano que vigila el bot: sesgo, confianza, si deja
                               entrar señales nuevas hasta la próxima lectura y qué posiciones de
                               Hermes cerraría (solo reducir riesgo; nunca abre ni agranda).
  briefing(sesion)          → v1.8: al abrir cada sesión, calendario macro y noticias con búsqueda
                               web; ventanas a evitar (p. ej. ±10 min de un dato de alto impacto).

Sin credenciales o con `activo = false`, todo devuelve None y el agente sigue con la capa
determinista. Cada llamada gasta créditos de la API (no de la suscripción de Claude): el gasto en
USD se registra en output/agente/cerebro_gasto.json y se corta en `presupuesto_usd_dia` y
`presupuesto_usd_total` ([cerebro] en hermes.toml). Tope adicional: `max_llamadas_dia`.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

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


_ultima_revision_clave = 0.0


def refrescar_clave(cada_s: float = 60.0) -> bool:
    """
    Toma ANTHROPIC_API_KEY del entorno de usuario de Windows (HKCU\\Environment) si cambió desde que arrancó
    el proceso. Así Esteban configura la clave (scripts/configurar_clave_api.cmd) y el agente y el orbe la usan
    sin reiniciarse. La clave nunca se escribe en archivos ni en logs. Devuelve True si la clave cambió.
    """
    global _ultima_revision_clave
    ahora = time.monotonic()
    if ahora - _ultima_revision_clave < cada_s:
        return False
    _ultima_revision_clave = ahora
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            valor, _ = winreg.QueryValueEx(k, "ANTHROPIC_API_KEY")
    except OSError:
        return False
    valor = str(valor or "").strip()
    if valor and valor != os.environ.get("ANTHROPIC_API_KEY", ""):
        os.environ["ANTHROPIC_API_KEY"] = valor
        log.info("ANTHROPIC_API_KEY nueva tomada del entorno de usuario")
        return True
    return False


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


# ------------------------------------------------------------- gasto (USD) --
# Precios de la API por millón de tokens (entrada, salida, lectura de caché), octubre 2026.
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


def _json_de(texto: str) -> dict | None:
    try:
        ini, fin = texto.find("{"), texto.rfind("}")
        return json.loads(texto[ini:fin + 1]) if ini >= 0 and fin > ini else None
    except ValueError:
        return None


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
        self.presupuesto_dia = float(cfg.get("presupuesto_usd_dia", 3.0))
        self.presupuesto_total = float(cfg.get("presupuesto_usd_total", 100.0))
        self.lectura_cada_min = int(cfg.get("lectura_cada_min", 20))
        self.briefing_activo = bool(cfg.get("briefing", True))
        self.briefing_busquedas = int(cfg.get("briefing_busquedas", 3))
        self.effort_briefing = str(cfg.get("effort_briefing", "medium"))
        self.puede_bloquear = bool(cfg.get("puede_bloquear", True))
        self.puede_cerrar = bool(cfg.get("puede_cerrar", True))
        self.gasto_path = Path(cfg["gasto_path"]) if cfg.get("gasto_path") else GASTO_PATH
        self._clave_invalida = False
        self._aviso_presupuesto: str | None = None
        self._cliente_inyectado = cliente is not None
        self._cliente = cliente
        # 2026-10-28: el cerebro razona con Claude Code (sesión del plan Max, sin API key). Solo las llamadas con
        # herramientas de la API (briefing con búsqueda web) y un cliente inyectado (pruebas) usan la API.
        self.backend = "api" if cliente is not None else str(cfg.get("backend", "claude_code"))
        self.claude_exe = str(cfg.get("claude_exe") or "") or None
        self.timeout_cli = float(cfg.get("timeout_s", 180))
        self._aviso_sin_cli = False
        self._llamadas: dict[str, int] = {}
        self._aviso_sin_credenciales = False
        self._sin_credito = False

    # ------------------------------------------------------------ infra --
    def disponible(self) -> bool:
        if self.backend != "claude_code":
            return self._api_disponible()
        if not self.activo:
            return False
        from .cerebro_cli import ejecutable
        if ejecutable(self.claude_exe) is None:
            if not self._aviso_sin_cli:
                log.warning("cerebro activo pero no encuentro la CLI de Claude Code: sigo con la capa determinista")
                self._aviso_sin_cli = True
            return False
        return True

    def _api_disponible(self) -> bool:
        """Solo para las llamadas que siguen en la API (con herramientas de servidor)."""
        if self.activo and refrescar_clave() and not self._cliente_inyectado:
            # clave nueva: se reintenta todo (créditos cargados, clave rotada)
            self._cliente, self._clave_invalida, self._sin_credito = None, False, False
        if not self.activo or self._sin_credito or self._clave_invalida:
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
                   herramientas: list | None = None, origen: str = "veto") -> tuple[str, int, int]:
        if herramientas or self.backend != "claude_code":
            return self._preguntar_api(pregunta, contexto, max_tokens, effort, herramientas, origen)
        from . import cerebro_cli
        r = cerebro_cli.preguntar(contexto + "\n\n" + pregunta, SISTEMA, modelo=self.modelo, effort=effort or self.effort,
                                  timeout_s=self.timeout_cli, exe=cerebro_cli.ejecutable(self.claude_exe))
        if not r.ok:
            log.warning(f"cerebro ({origen}) por Claude Code falló: {r.error}")
            return "", 0, 0
        log.info(f"cerebro ({origen}) por Claude Code · {r.duracion_s:.1f} s · {r.tokens_in}+{r.tokens_out} tokens · sesión de la suscripción")
        return r.texto, r.tokens_in, r.tokens_out

    def _preguntar_api(self, pregunta: str, contexto: str, max_tokens: int = 800, effort: str | None = None,
                       herramientas: list | None = None, origen: str = "veto") -> tuple[str, int, int]:
        import anthropic
        client = self._client()
        mensajes = [{"role": "user", "content": contexto + "\n\n" + pregunta}]
        ti = to = 0
        try:
            for _ in range(4):                 # pause_turn de las herramientas de servidor (búsqueda web)
                kw = {"tools": herramientas} if herramientas else {}
                resp = client.beta.messages.create(
                    model=self.modelo, max_tokens=max_tokens,
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                    output_config={"effort": effort or self.effort},
                    system=[{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}],
                    messages=mensajes, **kw,
                )
                try:
                    registrar_gasto(self.modelo, resp.usage, origen, self.gasto_path)
                except Exception as e:  # noqa: BLE001 — el registro nunca tumba la llamada
                    log.warning(f"cerebro: no se pudo registrar el gasto: {e}")
                ti += _u(resp.usage, "input_tokens")
                to += _u(resp.usage, "output_tokens")
                if resp.stop_reason != "pause_turn":
                    break
                mensajes = mensajes + [{"role": "assistant", "content": resp.content}]
        except anthropic.AuthenticationError:
            self._clave_invalida = True
            log.error("cerebro: ANTHROPIC_API_KEY inválida o revocada (console.anthropic.com → API Keys); "
                      "sigo con la capa determinista")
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
        texto = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        return texto, ti, to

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
        pregunta = (
            "Eres la parte humana que vigila al bot. Lee el mercado y el estado del agente y decide para los próximos "
            f"{self.lectura_cada_min} minutos. Responde SOLO con JSON: "
            '{"sesgo": "alcista"|"bajista"|"neutral", "confianza": <0..1>, "permitir_entradas": true|false, '
            '"cerrar": [<tickets de posiciones de Hermes que cerrarías ya>], "razon": "<una frase con números>", '
            '"lectura": "<2-3 frases: qué ves, qué esperas, riesgos>", "vigilar": "<qué cambiaría tu lectura>"}. '
            "permitir_entradas=false solo con un motivo concreto (evento macro inminente, spread anómalo, datos rotos, "
            "mercado sin liquidez, pérdida del día cerca del límite). Cerrar solo para reducir riesgo con motivo concreto; "
            "nunca abres, agrandas ni mueves stops.")
        texto, ti, to = self._preguntar(pregunta, txt, max_tokens=2500, origen="lectura")
        d = _json_de(texto) if texto else None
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
        """Apertura de sesión con búsqueda web: calendario, noticias y ventanas a evitar."""
        # usa la herramienta de búsqueda web de la API: sigue en la API (pendiente de decisión de Esteban)
        if not self.briefing_activo or not self._api_disponible() or not self.presupuesto_ok("briefing") or not self._cupo(hoy):
            return None
        herramientas = [{"type": "web_search_20260209", "name": "web_search", "max_uses": self.briefing_busquedas}]
        txt = (f"ABRE LA SESIÓN {sesion.upper()} · {hora_txt}.\nESTADO:\n"
               + json.dumps(contexto, ensure_ascii=False, default=str)[:6000])
        pregunta = (
            "Busca en la web el calendario económico de las próximas 8 horas y las noticias que muevan NAS100/SPX500 "
            "(datos de EE. UU., Europa, China/Japón, bancos centrales, resultados grandes). Después responde con un "
            'JSON (puede ir después de tu texto): {"eventos": [{"hora_et": "HH:MM", "evento": "...", "impacto": '
            '"alto"|"medio"|"bajo"}], "evitar": [{"desde": "HH:MM", "hasta": "HH:MM", "motivo": "..."}], '
            '"sesgo": "alcista"|"bajista"|"neutral", "resumen": "<3-4 frases con lo importante y fuentes>"}. '
            "En `evitar` pon solo ventanas ET alrededor de datos de alto impacto (±10 min). Si no encuentras nada "
            "fiable, eventos vacío: no inventes horas.")
        texto, ti, to = self._preguntar(pregunta, txt, max_tokens=6000, effort=self.effort_briefing,
                                        herramientas=herramientas, origen="briefing")
        d = _json_de(texto) if texto else None
        if not d:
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
        """Revisión periódica de los bots. Devuelve {"bots": {id: {accion, multiplicador, razon}}, "resumen", "aprendizaje"}."""
        if not self.disponible() or not self.presupuesto_ok("lectura") or not self._cupo(hoy):
            return None
        txt = "ESTADO DE LA CUENTA Y DE LOS BOTS (números reales del broker y de la bitácora):\n" + json.dumps(contexto, ensure_ascii=False, default=str)[:14000]
        pregunta = (
            "Eres el trader que gestiona estos bots. Para cada bot decide: \"continuar\", \"reducir\" (multiplicador de riesgo "
            "entre 0,25 y 1), \"pausar\" (hasta el siguiente día operativo) o \"reanudar\" (solo si lo pausó Hermes y el motivo ya no "
            "aplica). Compara el comportamiento en vivo con lo que el backtest esperaba, con prudencia estadística: con pocos trades, "
            "casi siempre continuar. Considera el contexto de mercado y la sesión. Ningún bot pasó la puerta de Fase 1: todo es "
            "modo tubería. No puedes abrir órdenes, cambiar estrategias ni subir el riesgo por encima de 1. Responde SOLO con JSON: "
            '{"bots": {"<id>": {"accion": "...", "multiplicador": <0..1>, "razon": "<una frase con números>"}}, '
            '"resumen": "<2 frases sobre la cartera>", "aprendizaje": "<1 frase: qué aprendiste hoy que debería guiar la próxima '
            'investigación o regla (propuesta, no cambio)>"}')
        texto, ti, to = self._preguntar(pregunta, txt, max_tokens=4000, origen="revision_bots")
        d = _json_de(texto) if texto else None
        if not d:
            return None
        bots = {}
        for bid, x in (d.get("bots") or {}).items():
            acc = str(x.get("accion", "continuar")).lower()
            acc = acc if acc in ("continuar", "reducir", "pausar", "reanudar") else "continuar"
            try:
                mult = float(x.get("multiplicador", 1.0))
            except (TypeError, ValueError):
                mult = 1.0
            bots[str(bid)] = {"accion": acc, "multiplicador": min(1.0, max(0.25, mult)), "razon": str(x.get("razon", ""))[:300]}
        return {"bots": bots, "resumen": str(d.get("resumen", ""))[:600], "aprendizaje": str(d.get("aprendizaje", ""))[:400],
                "modelo": self.modelo, "tokens": [ti, to]}

    def auditoria_bots(self, hoy: str, informe_md: str) -> str | None:
        if not self.disponible() or not self.presupuesto_ok("auditoria") or not self._cupo(hoy):
            return None
        pregunta = ("Audita este informe diario de la bitácora como lo haría un jefe de riesgo: 4 a 6 viñetas en español con "
                    "números (ejecución, riesgo usado frente a límites, comportamiento de cada bot frente a su backtest, decisiones "
                    "de Hermes y si fueron correctas) y 1 o 2 propuestas como hipótesis falsables para pre-registrar. Nada de esto "
                    "es evidencia de edge.")
        texto, _, _ = self._preguntar(pregunta, "INFORME DEL DÍA:\n" + informe_md[:12000], max_tokens=4000,
                                      effort=self.effort_briefing, origen="auditoria")
        return texto or None


def cerebro_desde_config(c) -> Cerebro:
    raw = c.raw.get("cerebro", {}) if hasattr(c, "raw") else {}
    return Cerebro(dict(raw))


def ahora_str() -> str:
    return time.strftime("%Y-%m-%d")
