"""
Hermes — ejecucion/orbe.py
El orbe: una esfera flotante siempre visible en el escritorio (tkinter, sin dependencias).
Un clic la despliega en un panel con el estado del agente, sus pensamientos, las
posiciones, botones de control (iniciar/detener agente, pausa, kill switch) y un chat.

Cómo se comunica con el agente (sin red, sin sockets):
  lee   output/agente/estado.json   (lo escribe la cartera en cada ciclo)
  crea  state/PAUSA                 (la guardia no abre nuevas; lo abierto sigue)
  crea  state/KILL_SWITCH           (la guardia cierra todo y bloquea)
  lanza `hermes ejecutar --broker mt5 --modo <modo>` como subproceso y lo detiene

Chat: `responder()` contesta de forma determinista a partir del estado (estado, posiciones,
P&L, por qué no opera, estrategia, puerta, límites, comandos). Si en [orbe] está
`claude = true` y hay ANTHROPIC_API_KEY, las preguntas libres van a Claude con el estado
como contexto (gasta créditos: por eso viene apagado, regla 2).

Colores del orbe: gris (sin agente o estado viejo), verde (continuar), ámbar (pausar o
pausa activa), rojo (detener, kill switch o piso tocado). Late cuando hay posición abierta.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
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
    """Pregunta libre a Claude con el estado como contexto. Requiere ANTHROPIC_API_KEY y el extra [orbe]."""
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

    estado_path: Path | None = None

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
        cmd = [sys.executable, "-X", "utf8", "-m", "hermes.cli", "ejecutar", "--broker", "mt5", "--modo", modo]
        if self.cartera:
            cmd += ["--cartera", self.cartera]
        self.log_path = self.raiz / "output" / "agente" / "agente.log"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.log_path, "a", encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proceso = subprocess.Popen(cmd, cwd=str(self.raiz), stdout=f, stderr=subprocess.STDOUT, creationflags=flags)
        return f"Agente iniciado en modo {modo} (pid {self.proceso.pid}). Log: {self.log_path}"

    def detener(self) -> str:
        if not self.corriendo():
            return "El agente no está corriendo."
        self.proceso.terminate()
        try:
            self.proceso.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proceso.kill()
        return "Agente detenido. Si había posiciones abiertas, siguen en el broker con su stop y objetivo: revisa el terminal."


# ------------------------------------------------------------------ GUI --
def lanzar(c: Config | None = None, modo: str | None = None, cartera: str | None = None) -> int:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext

    c = c or cfg()
    ag_cfg = c.agente
    o_cfg = c.raw.get("orbe", {})
    estado_path = RAIZ / ag_cfg.get("estado", "output/agente/estado.json")
    lim = ag_cfg["limites"]
    ks, pa = Path(lim["kill_switch"]), Path(lim.get("pausa", "state/PAUSA"))
    acciones = Acciones(RAIZ, ks if ks.is_absolute() else RAIZ / ks, pa if pa.is_absolute() else RAIZ / pa,
                        modo or str(ag_cfg.get("modo_default", "observar")), cartera, estado_path=estado_path)
    usar_claude = bool(o_cfg.get("claude", False)) and bool(os.environ.get("ANTHROPIC_API_KEY"))
    modelo = str(o_cfg.get("modelo", "claude-opus-5-5"))
    # Conversación en lenguaje natural: Claude razona y actúa con herramientas; sin clave/créditos → determinista
    from .conversacion import Conversacion
    conversacion = Conversacion(acciones, lambda: leer_estado(estado_path), {"modelo": modelo, **dict(c.raw.get("cerebro", {}))}) if usar_claude else None
    refresco = int(float(o_cfg.get("refresco_s", 2)) * 1000)
    historial: list[dict] = []

    # voz: Hermes habla las respuestas y escucha el micrófono con palabra de activación
    v_cfg = dict(c.raw.get("voz", {}))
    voz_activa = bool(v_cfg.get("activa", False))
    hablar_eventos = bool(v_cfg.get("hablar_eventos", True))
    from .voz import Escucha, Voz, normalizar
    voz = Voz(v_cfg) if voz_activa else None
    pendientes_voz: queue.Queue = queue.Queue()
    escucha = Escucha(lambda cmd: pendientes_voz.put(cmd), v_cfg) if voz_activa else None
    anunciado = {"ordenes": None, "cerrados": None, "kill": None, "piso": None}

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
        cx = cy = D // 2
        cv.create_oval(cx - r - 8, cy - r - 8, cx + r + 8, cy + r + 8, fill="#111827", outline="")
        cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=col, outline="#e5e7eb", width=2)
        cv.create_oval(cx - r // 2, cy - r // 2 - 6, cx, cy - 4, fill="#ffffff", outline="", stipple="gray50")
        cv.create_text(cx, cy + 2, text="H", fill="#0b1020", font=("Segoe UI", 18, "bold"))
        if e and e.get("pnl_dia") is not None:
            cv.create_text(cx, cy + r + 2, text=_fmt_usd(e["pnl_dia"]), fill="#e5e7eb", font=("Segoe UI", 8))
        estado_act["fase"] = f + 1

    # arrastre
    drag = {"x": 0, "y": 0, "mov": False}

    def press(ev):
        drag.update(x=ev.x, y=ev.y, mov=False)

    def motion(ev):
        drag["mov"] = True
        raiz.geometry(f"+{raiz.winfo_x() + ev.x - drag['x']}+{raiz.winfo_y() + ev.y - drag['y']}")

    def release(ev):
        if not drag["mov"]:
            alternar_panel()

    cv.bind("<ButtonPress-1>", press)
    cv.bind("<B1-Motion>", motion)
    cv.bind("<ButtonRelease-1>", release)
    cv.bind("<Button-3>", lambda ev: salir())

    # panel
    panel = tk.Toplevel(raiz)
    panel.title("Hermes")
    panel.attributes("-topmost", True)
    panel.configure(bg="#0f172a")
    panel.geometry("520x640")
    panel.withdraw()
    panel.protocol("WM_DELETE_WINDOW", lambda: panel.withdraw())

    cab = tk.Label(panel, text="Hermes", fg="#e5e7eb", bg="#0f172a", font=("Segoe UI", 13, "bold"), anchor="w")
    cab.pack(fill="x", padx=12, pady=(10, 2))
    estado_lbl = tk.Label(panel, text="", fg="#cbd5e1", bg="#0f172a", font=("Consolas", 9), justify="left", anchor="w", wraplength=496)
    estado_lbl.pack(fill="x", padx=12)

    botones = tk.Frame(panel, bg="#0f172a")
    botones.pack(fill="x", padx=12, pady=6)
    chat = scrolledtext.ScrolledText(panel, height=16, bg="#111827", fg="#e5e7eb", font=("Consolas", 9), wrap="word", state="disabled")
    chat.pack(fill="both", expand=True, padx=12, pady=(0, 6))
    entrada = tk.Entry(panel, bg="#1f2937", fg="#e5e7eb", insertbackground="#e5e7eb", font=("Segoe UI", 10))
    entrada.pack(fill="x", padx=12, pady=(0, 10))

    def escribir(quien: str, texto: str):
        chat.configure(state="normal")
        chat.insert("end", f"{quien}: {texto}\n\n")
        chat.configure(state="disabled")
        chat.see("end")

    def enviar(ev=None):
        q = entrada.get().strip()
        if not q:
            return
        entrada.delete(0, "end")
        escribir("Esteban", q)
        e = estado_act["e"]
        r = ""
        if conversacion is not None and conversacion.disponible():
            # lenguaje natural: Claude entiende, razona y actúa con herramientas
            escribir("Hermes", "…")
            r = conversacion.responder(q)
            if not r and conversacion.ultimo_error:
                escribir("Hermes", f"(Claude no disponible: {conversacion.ultimo_error}; respondo con la capa determinista)")
        if not r:
            r = responder(q, e, acciones)
        if not r:
            if usar_claude:
                escribir("Hermes", "…")
                vig = []
                if e and e.get("journal"):
                    try:
                        from .journal import Journal
                        vig = Journal.leer(Path(e["journal"]), "vigilia.jsonl")
                    except Exception:  # noqa: BLE001
                        vig = []
                r = preguntar_claude(q, e, historial, modelo, vig)
                historial.append({"role": "user", "content": q})
                historial.append({"role": "assistant", "content": r})
            else:
                r = ("No entendí. " + AYUDA + " (Claude está apagado: [orbe].claude = false o sin ANTHROPIC_API_KEY.)")
        escribir("Hermes", r)
        if voz is not None:
            voz.hablar(r.split("\n")[0][:300] if len(r) > 300 else r)

    def enviar_texto(q: str):
        entrada.delete(0, "end")
        entrada.insert(0, q)
        enviar()

    entrada.bind("<Return>", enviar)

    def accion_btn(fn):
        def _():
            escribir("Hermes", fn())
        return _

    def confirmar_kill():
        if messagebox.askyesno("Hermes", "¿Activar el kill switch? Cierra todas las posiciones de Hermes y bloquea nuevas."):
            escribir("Hermes", acciones.kill())

    for txt, fn in (("Iniciar", lambda: acciones.iniciar(None)), ("Detener", acciones.detener),
                    ("Pausar", acciones.pausar), ("Reanudar", acciones.reanudar)):
        tk.Button(botones, text=txt, command=accion_btn(fn), bg="#1f2937", fg="#e5e7eb", relief="flat", padx=8).pack(side="left", padx=3)
    tk.Button(botones, text="KILL", command=confirmar_kill, bg="#7f1d1d", fg="#fee2e2", relief="flat", padx=8).pack(side="left", padx=3)

    def alternar_voz():
        if escucha is None:
            escribir("Hermes", "Voz apagada en la config ([voz] activa = false).")
            return
        if escucha.estado == "escuchando":
            escribir("Hermes", escucha.detener())
        else:
            msg = escucha.iniciar()
            escribir("Hermes", msg)
            if voz is not None and escucha.estado == "escuchando":
                voz.hablar("Te escucho. Di Hermes y luego el comando.")

    if voz_activa:
        tk.Button(botones, text="Voz", command=alternar_voz, bg="#1e3a8a", fg="#dbeafe", relief="flat", padx=8).pack(side="left", padx=3)
    tk.Button(botones, text="Ocultar", command=lambda: panel.withdraw(), bg="#1f2937", fg="#e5e7eb", relief="flat", padx=8).pack(side="right", padx=3)

    def alternar_panel():
        if panel.state() == "withdrawn":
            x = max(0, raiz.winfo_x() - 530)
            y = max(0, min(raiz.winfo_y() - 560, sh - 660))
            panel.geometry(f"520x640+{x}+{y}")
            panel.deiconify()
            entrada.focus_set()
        else:
            panel.withdraw()

    def anunciar(e: dict | None):
        """Avisos hablados cuando cambia algo que importa (órdenes, cierres, kill, piso)."""
        if voz is None or not hablar_eventos or not e:
            return
        n_ord = sum(int(a.get("ordenes") or 0) for a in e.get("agentes", []))
        n_cer = int(e.get("cerrados_hoy") or 0)
        if anunciado["ordenes"] is None:
            anunciado.update(ordenes=n_ord, cerrados=n_cer, kill=bool(e.get("kill_switch")), piso=bool(e.get("piso_tocado")))
            return
        if n_ord > anunciado["ordenes"]:
            s = (e.get("senales_recientes") or [{}])[0]
            voz.hablar(f"Orden enviada: {s.get('direccion', '')} en {s.get('celda', '').split('→')[-1]} a {s.get('entrada', '')}, volumen {s.get('volumen', '')}.")
        if n_cer > anunciado["cerrados"]:
            voz.hablar(f"Posición cerrada. Resultado del día {_fmt_usd(e.get('pnl_dia'))} dólares.")
        if bool(e.get("kill_switch")) and not anunciado["kill"]:
            voz.hablar("Kill switch activo. Cierro todo y no abro más.")
        if bool(e.get("piso_tocado")) and not anunciado["piso"]:
            voz.hablar("Piso de cuenta tocado. Me detengo hasta tu decisión.")
        anunciado.update(ordenes=n_ord, cerrados=n_cer, kill=bool(e.get("kill_switch")), piso=bool(e.get("piso_tocado")))

    def refrescar():
        e = leer_estado(estado_path)
        estado_act["e"] = e
        dibujar()
        anunciar(e)
        try:
            while True:
                cmd = pendientes_voz.get_nowait()
                escribir("Hermes", f"(oído: «{cmd}»)")
                enviar_texto(normalizar(cmd))
        except queue.Empty:
            pass
        estado_lbl.configure(text=resumen_estado(e)[:1800])
        claude_txt = "OFF" if conversacion is None else ("ON" if conversacion.disponible() else f"OFF ({conversacion.ultimo_error or 'sin créditos'})")
        cab.configure(text=f"Hermes · agente {'corriendo' if acciones.corriendo() else 'detenido'} · Claude {claude_txt}")
        raiz.after(refresco, refrescar)

    def salir():
        if acciones.corriendo() and not messagebox.askyesno("Hermes", "El agente sigue corriendo. ¿Cerrar el orbe de todas formas? (El agente sigue en segundo plano.)"):
            return
        raiz.destroy()

    escribir("Hermes", "Orbe listo. " + AYUDA)
    if escucha is not None:
        escribir("Hermes", escucha.iniciar())
    if voz is not None:
        voz.hablar("Hermes en línea. Di Hermes y luego el comando.")
    refrescar()
    raiz.mainloop()
    return 0
