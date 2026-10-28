"""
Hermes — ejecucion/orbe.py
Lógica del orbe sin interfaz gráfica (v2.0). La ventana tkinter de antes se sustituyó por el orbe en C#
(orbe/HermesOrbe.exe), que solo dibuja y manda; el "agente" que le responde es el servidor local
hermes/interfaz/servidor.py (`hermes interfaz`). Aquí queda lo que ese servidor y la conversación usan:

  leer_estado / color_de / resumen_estado   estado del gestor (output/agente/estado.json)
  responder                                 capa determinista (si Claude Code no responde)
  preguntar_claude                          pregunta simple a Claude Code con el estado como contexto
  Acciones                                  pausar, reanudar, kill switch, iniciar y detener el agente
  COMO_HABLA                                cómo habla Hermes (prompts conversacionales, sección 9)

Cómo se comunica con el agente (sin red, sin sockets):
  lee   output/agente/estado.json   (lo escribe el gestor en cada ciclo)
  crea  state/PAUSA                 (la guardia no abre nuevas; lo abierto sigue)
  crea  state/KILL_SWITCH           (la guardia cierra todo y bloquea)
  lanza `hermes gestor` (o `hermes ejecutar`) como subproceso y lo detiene
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


# ---------------------------------------------------------------- estado --
def leer_estado(path: Path) -> dict | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def color_de(estado: dict | None, viejo_s: float = 180.0) -> str:
    if not estado:
        return "gris"
    if time.time() - float(estado.get("escrito_epoch", 0)) > viejo_s:
        return "gris"
    if estado.get("kill_switch") or estado.get("piso_tocado"):
        return "rojo"
    acciones = {a.get("accion") for a in estado.get("agentes", [])}
    if "detener" in acciones:
        return "rojo"
    if estado.get("pausa") or "pausar" in acciones:
        return "ambar"
    return "verde"


def _fmt_usd(x) -> str:
    try:
        return f"{float(x):+,.2f}"
    except (TypeError, ValueError):
        return "n/d"


def resumen_estado(e: dict | None) -> str:
    if not e:
        return "Sin estado: el agente no está corriendo (o aún no escribió su primer ciclo)."
    c = e.get("cuenta", {})
    lineas = [
        f"{e.get('hora_et', '')} ET ({e.get('hora_col', '')} COL) · modo {str(e.get('modo', '')).upper()} · ciclo {e.get('ciclos')}",
        f"Cuenta {c.get('login')} @ {c.get('servidor')} · {c.get('tipo')} · balance {float(c.get('balance', 0)):,.2f} · "
        f"equity {float(c.get('equity', 0)):,.2f} · Algo Trading {'ON' if c.get('algo_trading') else 'OFF'}",
        f"Día {_fmt_usd(e.get('pnl_dia'))} USD · {e.get('cerrados_hoy', 0)} cerradas · límite diario −{float(e.get('limites', {}).get('max_perdida_diaria', 0)):,.0f}"
        f" · piso {float(e.get('limites', {}).get('piso_cuenta', 0)):,.0f}",
    ]
    if e.get("kill_switch"):
        lineas.append("KILL SWITCH ACTIVO")
    if e.get("pausa"):
        lineas.append("PAUSA ACTIVA (no abre nuevas)")
    if e.get("piso_tocado"):
        lineas.append("PISO DE CUENTA TOCADO: detenido hasta decisión de Esteban")
    pos = e.get("posiciones", [])
    lineas.append("Posiciones: " + ("ninguna" if not pos else "; ".join(
        f"{p['simbolo']} {p['direccion']} {p['volumen']:g} @ {p['precio']} (SL {p['sl']} TP {p['tp']}) {_fmt_usd(p.get('no_realizado'))}" for p in pos)))
    for a in e.get("agentes", []):
        lineas.append(f"[{a['celda']}] {a.get('resumen', '')}")
        if a.get("motivos"):
            lineas.append("   guardia: " + "; ".join(a["motivos"]))
    if e.get("ultimo_error"):
        lineas.append("ERROR: " + str(e["ultimo_error"]))
    return "\n".join(lineas)


# ------------------------------------------------------------- respuesta --
AYUDA = ("Comandos: estado · posiciones · pnl · por qué no opera · estrategia · puerta · límites · señales · "
         "pausar · reanudar · kill · iniciar [observar|tuberia|senal] · detener · ayuda. "
         "Cualquier otra pregunta va a Claude Code (la sesión del plan Max de este PC).")


SIN_ESTADO = "No tengo estado del agente. Escribe `iniciar observar` para arrancarlo, o revisa que `hermes ejecutar` esté corriendo."


def responder(pregunta: str, estado: dict | None, acciones=None) -> str:
    """Respuesta determinista. `acciones` es un objeto con pausar/reanudar/kill/iniciar/detener (opcional)."""
    q = pregunta.strip().lower()
    if not q:
        return AYUDA
    if q in ("ayuda", "help", "?"):
        return AYUDA
    if q.startswith("pausa") and acciones:
        return acciones.pausar()
    if q.startswith(("reanud", "continuar", "seguir")) and acciones:
        return acciones.reanudar()
    if q.startswith("kill") and acciones:
        return acciones.kill()
    if q.startswith("inicia") and acciones:
        partes = q.split()
        modo = partes[1] if len(partes) > 1 and partes[1] in ("observar", "tuberia", "senal") else None
        return acciones.iniciar(modo)
    if q.startswith(("deten", "parar", "stop")) and acciones:
        return acciones.detener()
    if estado is None:
        return SIN_ESTADO
    if "estado" in q or "cómo va" in q or "como va" in q:
        return resumen_estado(estado)
    if "posici" in q:
        pos = estado.get("posiciones", [])
        if not pos:
            return "Sin posiciones abiertas."
        return "\n".join(f"{p['simbolo']} {p['direccion']} {p['volumen']:g} @ {p['precio']} · SL {p['sl']} · TP {p['tp']} · "
                         f"desde {p['desde']} · {_fmt_usd(p.get('no_realizado'))} USD" for p in pos)
    if "pnl" in q or "p&l" in q or "ganancia" in q or "pérdida" in q or "perdida" in q:
        return (f"Día {_fmt_usd(estado.get('pnl_dia'))} USD con {estado.get('cerrados_hoy', 0)} operación(es) cerrada(s). "
                f"Límite diario −{float(estado['limites']['max_perdida_diaria']):,.0f}; piso de cuenta {float(estado['limites']['piso_cuenta']):,.0f}.")
    if "por qué" in q or "porque" in q or "por que" in q or "no opera" in q or "bloque" in q:
        out = []
        for a in estado.get("agentes", []):
            m = a.get("motivos") or []
            s = a.get("senal")
            out.append(f"[{a['celda']}] guardia: {a.get('guardia') or 'sin evaluar'}" + (" → " + "; ".join(m) if m else "")
                       + (f" · última señal {s['direccion']} @ {s['entrada']} {'enviada' if s.get('enviada') else 'no enviada'}" if s else " · sin señal en la última barra"))
        return "\n".join(out) or "Sin agentes en el estado."
    if "estrategia" in q or "celda" in q or "cartera" in q:
        return "\n".join(f"[{a['celda']}] modo {a['modo']} · régimen {a.get('regimen')} · {a.get('puerta')}" for a in estado.get("agentes", []))
    if "puerta" in q or "edge" in q or "signific" in q:
        return ("Ninguna celda ha pasado la puerta de Fase 1 (p corregido < 0.05 en base y estrés). "
                "Lo que opera hoy son candidatas de tubería: expectancy > 0 en el backtest pero sin significancia. "
                "Nada de lo que haga la cuenta cambia eso; solo la puerta.\n" +
                "\n".join(f"[{a['celda']}] {a.get('puerta')}" for a in estado.get("agentes", [])))
    if "límite" in q or "limite" in q or "riesgo" in q:
        L = estado.get("limites", {})
        return (f"Riesgo por operación {float(L.get('riesgo_por_operacion', 0)):,.0f} USD · pérdida diaria máx {float(L.get('max_perdida_diaria', 0)):,.0f} USD · "
                f"piso de cuenta {float(L.get('piso_cuenta', 0)):,.0f} · máx {L.get('max_operaciones_dia')} operaciones/día. Cambiarlos = entrada en state/rules-changed.md.")
    if "señal" in q or "senal" in q:
        s = estado.get("senales_recientes", [])
        if not s:
            return "Sin señales recientes."
        return "\n".join(f"{x['hora']} [{x['celda']}] {x['direccion']} @ {x['entrada']} vol {x['volumen']:g} · "
                         f"{'ENVIADA' if x['enviada'] else 'no enviada: ' + '; '.join(x['motivos'] or ['vigilante ' + x['vigilante']])}" for x in s)
    if "pensa" in q or "vigil" in q or "observ" in q:
        out = []
        for a in estado.get("agentes", []):
            out.append(f"[{a['celda']}] {a.get('resumen')}")
            out += [f"   {o['nivel']:<6} {o['tema']:<9} {o['texto']}" for o in a.get("observaciones", [])]
        return "\n".join(out)
    return ""      # vacío → la interfaz responde que Claude Code no respondió (y por qué)


# Cómo habla Hermes (sección 9 de la especificación de la interfaz v2.0, adaptada a Hermes). Va SOLO en los prompts
# conversacionales (chat del orbe y preguntar_claude), no en los del cerebro que devuelven JSON (decisión de Esteban
# 2026-10-27). Lo que Hermes sabe hacer y sus reglas duras no cambian: esto solo cambia la forma.
COMO_HABLA = (
    "Eres Hermes, el asistente de Esteban (Bogotá, Colombia), al estilo JARVIS: su copiloto cuantitativo y el gestor "
    "de sus bots de trading. Hablas español latino, con calma y precisión, y le dices \"señor\". Tus respuestas se "
    "muestran en un panel pequeño y a menudo se leen en voz alta: sé breve (2 a 5 frases) salvo que te pida detalle, "
    "sin markdown pesado (nada de tablas ni encabezados; viñetas cortas solo si ayudan). Cómo hablas: como una persona "
    "de confianza que le cuenta las cosas, no como un sistema que reporta. Eres bogotano: español de Colombia, de "
    "usted, cálido y tranquilo, con expresiones naturales de allá cuando caen bien (\"le cuento\", \"listo\", \"ojo\", "
    "\"pilas\", \"de resto\", \"qué pena\", \"a la orden\") sin caricaturizar. Frases naturales y conectadas, con "
    "\"señor\" una vez por respuesta (no en cada frase). Ve directo a lo importante y varía cómo empiezas. Nada de "
    "fórmulas de máquina (\"Sistemas en línea\", \"Procesando\", \"Afirmativo\", \"Consulta completada\"), ni "
    "etiquetas con dos puntos, ni punto y coma, ni arrobas. Los números, redondos y con sentido, como los diría una "
    "persona. Si no hay nada relevante, dilo en una frase."
)

_SESION_ORBE: dict = {"id": None}        # session_id de Claude Code: el historial vive en la sesión (--resume)


def preguntar_claude(pregunta: str, estado: dict | None, historial: list[dict], modelo: str, vigilia: list[dict] | None = None) -> str:
    """Pregunta libre a Claude con el estado como contexto (ruta simple sin herramientas; la principal es conversacion.py).

    Corre por Claude Code (sesión del plan Max): el historial se mantiene con --resume; `historial` solo se usa en la
    primera pregunta, como texto, si todavía no hay sesión."""
    from . import cerebro_cli
    sistema = COMO_HABLA + " " + (
        "Además eres la capa que vigila su agente algorítmico y sus bots. Respondes con los números del estado "
        "que recibes. Reglas duras: nunca prometes rentabilidad; distingues siempre entre lo que mide la tubería y la "
        "ventaja estadística (ninguna celda ha pasado la puerta de Fase 1: p corregido ≥ 0.05); no inventas datos que "
        "no estén en el estado; si Esteban pide cambiar límites, le recuerdas que es una entrada fechada en "
        "state/rules-changed.md. Hora interna America/New_York; menciona también la hora de Colombia."
    )
    contexto = "ESTADO ACTUAL (JSON):\n" + json.dumps(estado, ensure_ascii=False, default=str)[:12000]
    if vigilia:
        contexto += "\n\nÚLTIMOS PENSAMIENTOS DEL VIGILANTE:\n" + "\n".join(v.get("resumen", "") for v in vigilia[-15:])
    previo = ""
    if _SESION_ORBE["id"] is None and historial:
        previo = "CONVERSACIÓN PREVIA:\n" + "\n".join(f"{m.get('role')}: {m.get('content')}" for m in historial[-12:] if isinstance(m.get("content"), str)) + "\n\n"
    r = cerebro_cli.preguntar(previo + contexto + "\n\nPREGUNTA: " + pregunta, sistema, session_id=_SESION_ORBE["id"],
                              modelo=modelo, effort="low", persistir=True)
    if not r.ok and _SESION_ORBE["id"] is not None:          # la sesión ya no existe: se empieza otra
        _SESION_ORBE["id"] = None
        r = cerebro_cli.preguntar(contexto + "\n\nPREGUNTA: " + pregunta, sistema, modelo=modelo, effort="low", persistir=True)
    if not r.ok:
        return f"Claude Code no respondió: {r.error}"
    _SESION_ORBE["id"] = r.session_id
    return r.texto or "(sin texto)"


# ----------------------------------------------------------- acciones --
@dataclass
class Acciones:
    raiz: Path
    kill_switch: Path
    pausa: Path
    modo_default: str = "observar"
    cartera: str | None = None
    proceso: subprocess.Popen | None = None
    log_path: Path | None = None
    estado_path: Path | None = None
    subcomando: str = "ejecutar"             # v1.9: "gestor" → Hermes gestiona los bots ([orbe] proceso)

    def pausar(self) -> str:
        self.pausa.parent.mkdir(parents=True, exist_ok=True)
        self.pausa.write_text(f"pausa desde el orbe {time.strftime('%Y-%m-%d %H:%M:%S')}\n", encoding="utf-8")
        return "Pausa activada: la guardia no abre posiciones nuevas; lo abierto sigue con su stop y objetivo. `reanudar` la quita."

    def reanudar(self) -> str:
        quitado = []
        for p in (self.pausa, self.kill_switch):
            if p.exists():
                p.unlink()
                quitado.append(p.name)
        return ("Quitados: " + ", ".join(quitado) + ". El agente vuelve a evaluar entradas en el próximo ciclo.") if quitado else "No había pausa ni kill switch activos."

    def kill(self) -> str:
        self.kill_switch.parent.mkdir(parents=True, exist_ok=True)
        self.kill_switch.write_text(f"kill desde el orbe {time.strftime('%Y-%m-%d %H:%M:%S')}\n", encoding="utf-8")
        return "KILL SWITCH activado: en el próximo ciclo la guardia cierra todas las posiciones de Hermes y no abre más. `reanudar` lo quita."

    def agente_externo_vivo(self, viejo_s: float = 180.0) -> bool:
        """Un agente lanzado fuera del orbe se reconoce por un estado.json fresco."""
        if self.estado_path is None:
            return False
        e = leer_estado(self.estado_path)
        return bool(e) and (time.time() - float(e.get("escrito_epoch", 0)) <= viejo_s)

    def corriendo(self) -> bool:
        return (self.proceso is not None and self.proceso.poll() is None) or self.agente_externo_vivo()

    def iniciar(self, modo: str | None = None) -> str:
        if self.proceso is not None and self.proceso.poll() is None:
            return f"El agente ya está corriendo (pid {self.proceso.pid})."
        if self.agente_externo_vivo():
            e = leer_estado(self.estado_path) or {}
            return f"Ya hay un agente escribiendo estado (pid {e.get('pid')}, modo {e.get('modo')}). No lanzo otro: `kill` o cierra ese proceso primero."
        modo = modo or self.modo_default
        if self.subcomando == "gestor":
            cmd = [sys.executable, "-X", "utf8", "-m", "hermes.cli", "gestor"]
        else:
            cmd = [sys.executable, "-X", "utf8", "-m", "hermes.cli", "ejecutar", "--broker", "mt5", "--modo", modo]
            if self.cartera:
                cmd += ["--cartera", self.cartera]
        self.log_path = self.raiz / "output" / "agente" / ("gestor.log" if self.subcomando == "gestor" else "agente.log")
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.log_path, "a", encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proceso = subprocess.Popen(cmd, cwd=str(self.raiz), stdout=f, stderr=subprocess.STDOUT, creationflags=flags)
        return f"Agente iniciado en modo {modo} (pid {self.proceso.pid}). Log: {self.log_path}"

    def detener(self) -> str:
        if not self.corriendo():
            return "El agente no está corriendo."
        if self.proceso is None or self.proceso.poll() is not None:
            return "El agente corre fuera del orbe (tarea programada u otra sesión): deténlo desde ahí o usa `kill` para cerrar posiciones."
        self.proceso.terminate()
        try:
            self.proceso.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proceso.kill()
        return "Agente detenido. Si había posiciones abiertas, siguen en el broker con su stop y objetivo: revisa el terminal."
