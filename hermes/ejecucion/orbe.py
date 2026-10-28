"""
Hermes — ejecucion/orbe.py
El orbe: una esfera flotante siempre visible en el escritorio (tkinter, sin dependencias).
Interfaz mínima (pedido de Esteban 2026-10-27): sin ventanas ni pestañas. Un clic en el orbe
despliega una barra para escribir; cada respuesta aparece como una viñeta flotante junto al
orbe (con cola, como un comentario) que se desvanece sola. El clic derecho abre un menú corto
(pausar, reanudar, iniciar, detener, voz, kill, salir).

Cómo se comunica con el agente (sin red, sin sockets):
  lee   output/agente/estado.json   (lo escribe la cartera en cada ciclo)
  crea  state/PAUSA                 (la guardia no abre nuevas; lo abierto sigue)
  crea  state/KILL_SWITCH           (la guardia cierra todo y bloquea)
  lanza `hermes ejecutar --broker mt5 --modo <modo>` como subproceso y lo detiene

Conversación: lo escrito (o dicho) va a Claude con herramientas (conversacion.py). Sin clave,
créditos o red cae a `responder()`, determinista. La llamada a Claude corre en un hilo: la
interfaz nunca se congela.

Colores del orbe: gris (sin agente o estado viejo), verde (continuar), ámbar (pausar o pausa
activa), rojo (detener, kill switch o piso tocado). Late cuando hay posición abierta.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import RAIZ, Config, cfg
from ..log import get

log = get("orbe")

COLORES = {"gris": "#6b7280", "verde": "#22c55e", "ambar": "#f59e0b", "rojo": "#ef4444", "azul": "#3b82f6"}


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
         "Cualquier otra pregunta va a Claude si [orbe].claude = true y hay ANTHROPIC_API_KEY.")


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
        return "No tengo estado del agente. Escribe `iniciar observar` para arrancarlo, o revisa que `hermes ejecutar` esté corriendo."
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
    return ""      # vacío → el GUI intenta Claude si está habilitado; si no, muestra la ayuda


def preguntar_claude(pregunta: str, estado: dict | None, historial: list[dict], modelo: str, vigilia: list[dict] | None = None) -> str:
    """Pregunta libre a Claude con el estado como contexto (ruta simple sin herramientas; la principal es conversacion.py)."""
    try:
        import anthropic
    except ImportError:
        return "Falta el SDK: pip install -e '.[orbe]'"
    sistema = (
        "Eres Hermes, copiloto cuantitativo de Esteban Aldana (ingeniero financiero, Bogotá) y la capa que vigila "
        "su agente algorítmico sobre micro índices. Respondes en español, corto y concreto, con los números del estado "
        "que recibes. Reglas duras: nunca prometes rentabilidad; distingues siempre entre lo que mide la tubería y la "
        "ventaja estadística (ninguna celda ha pasado la puerta de Fase 1: p corregido ≥ 0.05); no inventas datos que "
        "no estén en el estado; si Esteban pide cambiar límites, le recuerdas que es una entrada fechada en "
        "state/rules-changed.md. Hora interna America/New_York; menciona también la hora de Colombia."
    )
    contexto = "ESTADO ACTUAL (JSON):\n" + json.dumps(estado, ensure_ascii=False, default=str)[:12000]
    if vigilia:
        contexto += "\n\nÚLTIMOS PENSAMIENTOS DEL VIGILANTE:\n" + "\n".join(v.get("resumen", "") for v in vigilia[-15:])
    mensajes = historial[-12:] + [{"role": "user", "content": contexto + "\n\nPREGUNTA: " + pregunta}]
    try:
        from .cerebro import cliente_anthropic
        client = cliente_anthropic()
        resp = client.beta.messages.create(
            model=modelo, max_tokens=1500,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low"},
            system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            messages=mensajes,
        )
        if resp.stop_reason == "refusal":
            return "Claude declinó responder esa pregunta."
        return "".join(b.text for b in resp.content if b.type == "text").strip() or "(sin texto)"
    except anthropic.AuthenticationError:
        return "ANTHROPIC_API_KEY inválida o ausente."
    except anthropic.RateLimitError:
        return "Límite de tasa de la API: intenta en un minuto."
    except anthropic.APIStatusError as e:
        return f"Error de la API ({e.status_code}): {e.message}"
    except anthropic.APIConnectionError:
        return "Sin conexión con la API."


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


# ------------------------------------------------------------------ GUI --
def lanzar(c: Config | None = None, modo: str | None = None, cartera: str | None = None) -> int:
    import tkinter as tk
    from tkinter import messagebox

    c = c or cfg()
    ag_cfg = c.agente
    o_cfg = c.raw.get("orbe", {})
    estado_path = RAIZ / ag_cfg.get("estado", "output/agente/estado.json")
    lim = ag_cfg["limites"]
    ks, pa = Path(lim["kill_switch"]), Path(lim.get("pausa", "state/PAUSA"))
    acciones = Acciones(RAIZ, ks if ks.is_absolute() else RAIZ / ks, pa if pa.is_absolute() else RAIZ / pa,
                        modo or str(ag_cfg.get("modo_default", "observar")), cartera, estado_path=estado_path,
                        subcomando=str(o_cfg.get("proceso", "ejecutar")))
    usar_claude = bool(o_cfg.get("claude", False)) and bool(os.environ.get("ANTHROPIC_API_KEY"))
    modelo = str(o_cfg.get("modelo", "claude-opus-5-5"))
    refresco = int(float(o_cfg.get("refresco_s", 2)) * 1000)
    from .conversacion import Conversacion
    conversacion = Conversacion(acciones, lambda: leer_estado(estado_path), {"modelo": modelo, **dict(c.raw.get("cerebro", {}))}) if usar_claude else None

    # voz
    v_cfg = dict(c.raw.get("voz", {}))
    voz_activa = bool(v_cfg.get("activa", False))
    hablar_eventos = bool(v_cfg.get("hablar_eventos", True))
    from .voz import Escucha, Voz, normalizar
    voz = Voz(v_cfg) if voz_activa else None
    pendientes_voz: queue.Queue = queue.Queue()
    escucha = Escucha(lambda cmd: pendientes_voz.put(cmd), v_cfg) if voz_activa else None
    respuestas: queue.Queue = queue.Queue()        # (texto, hablar) desde el hilo de Claude
    anunciado = {"ordenes": None, "cerrados": None, "kill": None, "piso": None}
    pensando = {"n": 0}

    # --------------------------------------------------------- orbe --
    raiz = tk.Tk()
    raiz.title("Hermes")
    raiz.overrideredirect(True)
    raiz.attributes("-topmost", True)
    fondo = "#010203"
    try:
        raiz.attributes("-transparentcolor", fondo)
    except tk.TclError:
        pass
    raiz.configure(bg=fondo)
    D = 84
    cv = tk.Canvas(raiz, width=D, height=D, bg=fondo, highlightthickness=0)
    cv.pack()
    sw, sh = raiz.winfo_screenwidth(), raiz.winfo_screenheight()
    raiz.geometry(f"{D}x{D}+{sw - D - 24}+{sh - D - 96}")
    estado_act: dict = {"e": None, "fase": 0}

    def dibujar():
        cv.delete("all")
        e = estado_act["e"]
        col = COLORES[color_de(e)]
        pos = bool(e and e.get("posiciones"))
        f = estado_act["fase"]
        r = 30 + (3 if pos and f % 2 else 0)
        if pensando["n"] > 0:
            r = 30 + (2 if f % 2 else 0)
        cx = cy = D // 2
        cv.create_oval(cx - r - 8, cy - r - 8, cx + r + 8, cy + r + 8, fill="#111827", outline="")
        cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=col, outline="#e5e7eb", width=2)
        cv.create_oval(cx - r // 2, cy - r // 2 - 6, cx, cy - 4, fill="#ffffff", outline="", stipple="gray50")
        cv.create_text(cx, cy + 2, text="H", fill="#0b1020", font=("Segoe UI", 18, "bold"))
        if e and e.get("pnl_dia") is not None:
            cv.create_text(cx, cy + r + 2, text=_fmt_usd(e["pnl_dia"]), fill="#e5e7eb", font=("Segoe UI", 8))
        estado_act["fase"] = f + 1

    # ------------------------------------------------------ viñeta --
    class Vineta:
        """Comentario flotante con cola, junto al orbe. Se desvanece solo."""

        def __init__(self):
            self.top: tk.Toplevel | None = None
            self.job = None

        def mostrar(self, texto: str, segundos: float | None = None):
            self.ocultar()
            texto = (texto or "").strip()
            if not texto:
                return
            W = 360
            t = tk.Toplevel(raiz)
            t.overrideredirect(True)
            t.attributes("-topmost", True)
            try:
                t.attributes("-transparentcolor", fondo)
            except tk.TclError:
                pass
            t.configure(bg=fondo)
            lbl = tk.Label(t, text=texto, fg="#e5e7eb", bg="#111827", font=("Segoe UI", 10), justify="left",
                           wraplength=W - 28, padx=12, pady=8)
            lbl.update_idletasks()
            h = lbl.winfo_reqheight() + 18
            cvv = tk.Canvas(t, width=W, height=h, bg=fondo, highlightthickness=0)
            cvv.pack()
            rr = 14
            x0, y0, x1, y1 = 0, 0, W - 1, h - 11
            # rectángulo redondeado + cola hacia el orbe (abajo a la derecha)
            cvv.create_polygon(
                x0 + rr, y0, x1 - rr, y0, x1, y0, x1, y0 + rr, x1, y1 - rr, x1, y1, x1 - rr, y1,
                x1 - 36, y1, x1 - 24, y1 + 10, x1 - 48, y1,
                x0 + rr, y1, x0, y1, x0, y1 - rr, x0, y0 + rr, x0, y0,
                fill="#111827", outline="#374151", smooth=False)
            cvv.create_window(W // 2, (h - 11) // 2, window=lbl, width=W - 8)
            x = max(8, raiz.winfo_x() - W + 40)
            y = max(8, raiz.winfo_y() - h - 6)
            t.geometry(f"{W}x{h}+{x}+{y}")
            t.bind("<Button-1>", lambda ev: self.ocultar())
            lbl.bind("<Button-1>", lambda ev: self.ocultar())
            self.top = t
            if segundos is None:
                segundos = min(45.0, 6.0 + len(texto) / 25.0)
            self.job = raiz.after(int(segundos * 1000), self.ocultar)

        def ocultar(self):
            if self.job is not None:
                try:
                    raiz.after_cancel(self.job)
                except tk.TclError:
                    pass
                self.job = None
            if self.top is not None:
                try:
                    self.top.destroy()
                except tk.TclError:
                    pass
                self.top = None

    vineta = Vineta()

    # -------------------------------------------------------- barra --
    class Barra:
        """Una sola línea para escribir, sin bordes. Enter envía, Esc cierra."""

        def __init__(self):
            self.top: tk.Toplevel | None = None
            self.entrada: tk.Entry | None = None

        def visible(self) -> bool:
            return self.top is not None

        def mostrar(self):
            if self.top is not None:
                self.entrada.focus_force()
                return
            W, H = 420, 38
            t = tk.Toplevel(raiz)
            t.overrideredirect(True)
            t.attributes("-topmost", True)
            t.configure(bg="#374151")
            marco = tk.Frame(t, bg="#1f2937", padx=1, pady=1)
            marco.pack(fill="both", expand=True, padx=1, pady=1)
            tk.Label(marco, text="›", fg="#9ca3af", bg="#1f2937", font=("Segoe UI", 13)).pack(side="left", padx=(10, 4))
            ent = tk.Entry(marco, bg="#1f2937", fg="#e5e7eb", insertbackground="#e5e7eb", relief="flat",
                           font=("Segoe UI", 11), highlightthickness=0)
            ent.pack(side="left", fill="both", expand=True, padx=(0, 10), pady=6)
            ent.bind("<Return>", lambda ev: self.enviar())
            ent.bind("<Escape>", lambda ev: self.ocultar())
            x = max(8, raiz.winfo_x() - W + 60)
            y = max(8, raiz.winfo_y() - H - 4)
            t.geometry(f"{W}x{H}+{x}+{y}")
            self.top, self.entrada = t, ent
            ent.focus_force()

        def ocultar(self):
            if self.top is not None:
                self.top.destroy()
                self.top, self.entrada = None, None

        def enviar(self):
            q = self.entrada.get().strip() if self.entrada else ""
            self.ocultar()
            if q:
                procesar(q)

    barra = Barra()

    # ---------------------------------------------------- respuestas --
    def decir(texto: str, hablar: bool = True):
        vineta.mostrar(texto)
        if voz is not None and hablar:
            voz.hablar(texto[:300] if len(texto) > 300 else texto)

    def procesar(q: str):
        """Texto o voz de Esteban → Claude (en hilo) o capa determinista."""
        e = estado_act["e"]
        if conversacion is not None and conversacion.disponible():
            pensando["n"] += 1
            vineta.mostrar("…", segundos=60)

            def _trabajo():
                try:
                    r = conversacion.responder(q)
                    if not r:
                        r = responder(q, e, acciones) or f"Claude no disponible ({conversacion.ultimo_error}). " + AYUDA
                except Exception as ex:  # noqa: BLE001
                    r = f"Error hablando con Claude: {type(ex).__name__}: {ex}"
                finally:
                    pensando["n"] -= 1
                respuestas.put(r)

            threading.Thread(target=_trabajo, daemon=True).start()
            return
        r = responder(q, e, acciones)
        if not r:
            r = ("No entendí. " + AYUDA if conversacion is None else
                 f"Claude no disponible ({conversacion.ultimo_error or 'sin créditos'}). " + AYUDA)
        decir(r)

    # ------------------------------------------------------- avisos --
    def anunciar(e: dict | None):
        if not e:
            return
        n_ord = sum(int(a.get("ordenes") or 0) for a in e.get("agentes", []))
        n_cer = int(e.get("cerrados_hoy") or 0)
        if anunciado["ordenes"] is None:
            anunciado.update(ordenes=n_ord, cerrados=n_cer, kill=bool(e.get("kill_switch")), piso=bool(e.get("piso_tocado")))
            return
        msg = None
        if n_ord > anunciado["ordenes"]:
            s = (e.get("senales_recientes") or [{}])[0]
            msg = f"Orden enviada: {s.get('direccion', '')} en {s.get('celda', '').split('→')[-1]} a {s.get('entrada', '')}, volumen {s.get('volumen', '')}."
        elif n_cer > anunciado["cerrados"]:
            msg = f"Posición cerrada. Resultado del día {_fmt_usd(e.get('pnl_dia'))} dólares."
        elif bool(e.get("kill_switch")) and not anunciado["kill"]:
            msg = "Kill switch activo. Cierro todo y no abro más."
        elif bool(e.get("piso_tocado")) and not anunciado["piso"]:
            msg = "Piso de cuenta tocado. Me detengo hasta tu decisión."
        anunciado.update(ordenes=n_ord, cerrados=n_cer, kill=bool(e.get("kill_switch")), piso=bool(e.get("piso_tocado")))
        if msg:
            decir(msg, hablar=hablar_eventos)

    # ------------------------------------------------------ eventos --
    drag = {"x": 0, "y": 0, "mov": False}

    def press(ev):
        drag.update(x=ev.x, y=ev.y, mov=False)

    def motion(ev):
        drag["mov"] = True
        raiz.geometry(f"+{raiz.winfo_x() + ev.x - drag['x']}+{raiz.winfo_y() + ev.y - drag['y']}")

    def release(ev):
        if not drag["mov"]:
            if barra.visible():
                barra.ocultar()
            else:
                vineta.ocultar()
                barra.mostrar()

    menu = tk.Menu(raiz, tearoff=0, bg="#111827", fg="#e5e7eb", activebackground="#1f2937", activeforeground="#ffffff", relief="flat")

    def item(txt, fn):
        menu.add_command(label=txt, command=lambda: decir(fn(), hablar=False))

    item("Estado", lambda: resumen_estado(estado_act["e"]))
    item("Pausar", acciones.pausar)
    item("Reanudar", acciones.reanudar)
    menu.add_separator()
    item("Iniciar agente", lambda: acciones.iniciar(None))
    item("Detener agente", acciones.detener)

    def alternar_voz():
        if escucha is None:
            return "Voz apagada en la config ([voz] activa = false)."
        return escucha.detener() if escucha.estado == "escuchando" else escucha.iniciar()

    if voz_activa:
        item("Voz: encender/apagar", alternar_voz)
    menu.add_separator()

    def confirmar_kill():
        if messagebox.askyesno("Hermes", "¿Activar el kill switch? Cierra todas las posiciones de Hermes y bloquea nuevas."):
            decir(acciones.kill())

    menu.add_command(label="KILL (cerrar todo)", command=confirmar_kill, foreground="#fca5a5")

    def salir():
        if acciones.proceso is not None and acciones.proceso.poll() is None and not messagebox.askyesno(
                "Hermes", "El agente que lanzó el orbe sigue corriendo. ¿Cerrar el orbe de todas formas? (El agente sigue en segundo plano.)"):
            return
        raiz.destroy()

    menu.add_command(label="Salir", command=salir)
    cv.bind("<ButtonPress-1>", press)
    cv.bind("<B1-Motion>", motion)
    cv.bind("<ButtonRelease-1>", release)
    cv.bind("<Button-3>", lambda ev: menu.tk_popup(ev.x_root, ev.y_root))

    def refrescar():
        e = leer_estado(estado_path)
        estado_act["e"] = e
        dibujar()
        anunciar(e)
        try:
            while True:
                r = respuestas.get_nowait()
                decir(r)
        except queue.Empty:
            pass
        try:
            while True:
                cmd = pendientes_voz.get_nowait()
                procesar(cmd if (conversacion is not None and conversacion.disponible()) else normalizar(cmd))
        except queue.Empty:
            pass
        raiz.after(refresco, refrescar)

    if escucha is not None:
        escucha.iniciar()
    saludo = "Hermes en línea." + (" Háblame o escríbeme con un clic." if conversacion is not None and conversacion.disponible()
                                   else " Claude sin créditos: respondo con comandos cortos; clic para escribir.")
    decir(saludo)
    refrescar()
    raiz.mainloop()
    return 0
