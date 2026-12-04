"""
Hermes — interfaz/mcp_hermes.py
Servidor MCP por stdio que Claude Code lanza en cada turno de la conversación (conversacion.py lo declara con
--mcp-config). JSON-RPC 2.0, un mensaje por línea, sin dependencias.

  initialize   → {protocolVersion: el que pida el cliente, capabilities: {tools: {}}, serverInfo}
  tools/list   → las 19 herramientas locales de la conversación (inputSchema) + `permiso`; desde v2.1 incluyen las de
                 lectura ver_mercado, ver_calendario {dias} y ver_conocimiento (sin permiso, van en --allowedTools)
  tools/call   → Conversacion.ejecutar(nombre, args) → texto;  `permiso` → broker del servidor HTTP
  otro método con id → {} (la CLI manda primero "server/discover");  notificaciones (sin id) → sin respuesta

`permiso` es la herramienta de --permission-prompt-tool: Claude Code la llama antes de kill_switch,
iniciar_agente o detener_agente con {tool_name, input, tool_use_id}. Pide la autorización al servidor HTTP de
la interfaz (POST /api/permiso/solicitar y /api/permiso/consultar, con HERMES_URL y HERMES_TOKEN del entorno)
y devuelve, como texto JSON, {"behavior": "allow", "updatedInput": <input>} o {"behavior": "deny", "message": ...}.
Si el servidor no responde, el token no sirve o nadie contesta a tiempo → deny.

stdout es el protocolo: NADA más se escribe ahí (los logs van a output/agente/mcp_hermes.log y cualquier print
suelto termina en stderr). Las Acciones se construyen desde la config igual que lo hacía el orbe: kill switch y
pausa de [agente.limites], subcomando de [orbe] proceso; el estado sale de [agente] estado
(output/agente/estado.json). HERMES_MCP_RAIZ (opcional, pruebas) cambia la raíz de datos.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..config import RAIZ

log = logging.getLogger("hermes.mcp_hermes")       # sin log.get(): ese configura un handler a stdout

VERSION_PROTOCOLO = "2025-06-18"
PREFIJO = "mcp__hermes__"
ESPERA_PERMISO_S = 130.0          # el broker deniega solo a los 120 s; esto es el respaldo por si no contesta
NOMBRES_LEGIBLES = {
    "kill_switch": "Cerrar todo (kill switch)",
    "iniciar_agente": "Arrancar el gestor y los bots",
    "detener_agente": "Detener el gestor y los bots",
}
TEXTOS_PERMISO = {
    "kill_switch": "Cierra todas las posiciones de los bots y bloquea nuevas.",
    "iniciar_agente": "Arranca el gestor, que lanza y vigila los bots.",
    "detener_agente": "Detiene el gestor y sus bots; lo abierto queda en el broker con su stop y su objetivo.",
}
PERMISO = {
    "name": "permiso",
    "description": ("Pide a Esteban, en el orbe, autorización para usar una herramienta sensible (kill_switch, "
                    "iniciar_agente, detener_agente). Claude Code la usa como permission prompt tool."),
    "inputSchema": {"type": "object",
                    "properties": {"tool_name": {"type": "string"}, "input": {"type": "object"},
                                   "tool_use_id": {"type": "string"}},
                    "required": ["tool_name", "input"]},
}


def herramientas_mcp() -> list[dict]:
    """Las herramientas locales de la conversación en formato MCP (inputSchema, sin "strict") + `permiso`."""
    from ..ejecucion.conversacion import _herramientas
    out = []
    for h in _herramientas():
        if "input_schema" not in h:          # las de servidor de la API (si quedara alguna) no van
            continue
        out.append({"name": h["name"], "description": h["description"], "inputSchema": json.loads(json.dumps(h["input_schema"]))})
    out.append(json.loads(json.dumps(PERMISO)))
    return out


# ---------------------------------------------------------------- permisos --
def _post(url: str, token: str, ruta: str, cuerpo: dict, timeout: float = 5.0) -> dict:
    datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + ruta, data=datos, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8", "X-Hermes-Token": token})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))       # local: nunca por proxy
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def _denegar(motivo: str) -> dict:
    return {"behavior": "deny", "message": motivo}


def texto_permiso(corto: str, entrada: dict) -> str:
    if corto in TEXTOS_PERMISO:
        return TEXTOS_PERMISO[corto]
    return f"Claude quiere usar {corto} con {json.dumps(entrada, ensure_ascii=False)[:200]}."


def pedir_permiso(tool_name: str, entrada: dict, url: str | None = None, token: str | None = None,
                  espera_s: float = ESPERA_PERMISO_S, cada_s: float = 0.5) -> dict:
    """Pide la autorización al broker del servidor HTTP (C.5) y espera la respuesta de Esteban."""
    url = url or os.environ.get("HERMES_URL") or "http://127.0.0.1:8791"
    token = token if token is not None else os.environ.get("HERMES_TOKEN", "")
    corto = tool_name[len(PREFIJO):] if tool_name.startswith(PREFIJO) else tool_name
    entrada = entrada if isinstance(entrada, dict) else {}
    cuerpo = {"herramienta": NOMBRES_LEGIBLES.get(corto, corto), "texto": texto_permiso(corto, entrada), "entrada": entrada}
    try:
        pid = _post(url, token, "/api/permiso/solicitar", cuerpo).get("id")
        if not pid:
            return _denegar("El servidor de Hermes no abrió la solicitud de autorización.")
        log.info(f"permiso pedido: {corto} (id {pid})")
        limite = time.monotonic() + espera_s
        while time.monotonic() < limite:
            estado = _post(url, token, "/api/permiso/consultar", {"id": pid}).get("estado")
            if estado == "permitido":
                log.info(f"permiso {pid} ({corto}): permitido")
                return {"behavior": "allow", "updatedInput": entrada}
            if estado == "denegado":
                log.info(f"permiso {pid} ({corto}): denegado")
                return _denegar("Esteban no lo autorizó.")
            time.sleep(cada_s)
        return _denegar("Esteban no respondió a tiempo.")
    except (urllib.error.URLError, OSError, ValueError) as e:      # HTTPError (403 por token) es URLError
        log.warning(f"permiso {corto}: el servidor de Hermes no respondió ({type(e).__name__}: {e})")
        return _denegar(f"No pude pedir la autorización al servidor de Hermes ({type(e).__name__}).")


# ---------------------------------------------------------------- servidor --
class ServidorMCP:
    def __init__(self, conversacion, permiso_fn=pedir_permiso, version: str = ""):
        self.conv = conversacion
        self.permiso_fn = permiso_fn
        self.herramientas = herramientas_mcp()
        self._nombres = {h["name"] for h in self.herramientas}
        self._lock = threading.Lock()
        if not version:
            try:
                from .. import __version__ as version
            except ImportError:
                version = "?"
        self.version = str(version)

    def manejar(self, msg) -> dict | None:
        """Un mensaje JSON-RPC → respuesta, o None (notificaciones y respuestas del cliente)."""
        if not isinstance(msg, dict) or "method" not in msg or msg.get("id") is None:
            return None
        id_, metodo, params = msg["id"], str(msg.get("method")), msg.get("params") or {}
        try:
            if metodo == "initialize":
                res = {"protocolVersion": params.get("protocolVersion") or VERSION_PROTOCOLO,
                       "capabilities": {"tools": {}},
                       "serverInfo": {"name": "hermes", "version": self.version}}
            elif metodo == "tools/list":
                res = {"tools": self.herramientas}
            elif metodo == "tools/call":
                res = self.llamar(str(params.get("name", "")), params.get("arguments") or {})
            else:
                res = {}
        except Exception as e:  # noqa: BLE001 — un error nunca tumba el servidor
            log.exception(f"error en {metodo}")
            return {"jsonrpc": "2.0", "id": id_, "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        return {"jsonrpc": "2.0", "id": id_, "result": res}

    def llamar(self, nombre: str, args) -> dict:
        args = args if isinstance(args, dict) else {}
        if nombre == "permiso":
            decision = self.permiso_fn(str(args.get("tool_name", "")), args.get("input") or {})
            return {"content": [{"type": "text", "text": json.dumps(decision, ensure_ascii=False)}]}
        if nombre not in self._nombres:
            return {"content": [{"type": "text", "text": f"herramienta desconocida: {nombre}"}], "isError": True}
        log.info(f"tools/call {nombre}({json.dumps(args, ensure_ascii=False)[:200]})")
        salida = str(self.conv.ejecutar(nombre, args))
        error = salida.startswith(("error en ", "herramienta desconocida"))
        return {"content": [{"type": "text", "text": salida[:12000]}], "isError": error}

    def _escribir(self, salida, resp: dict | None) -> None:
        if resp is None:
            return
        linea = (json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            salida.write(linea)
            salida.flush()

    def servir(self, entrada, salida) -> None:
        """Lee líneas (bytes) de `entrada` hasta EOF y contesta cada una EN ORDEN, en este mismo hilo.

        Nada de hilos a propósito (probado en Windows, 2026-10-27): mientras un hilo está bloqueado leyendo el stdin
        (pipe síncrono), otro hilo que carga una DLL (numpy/pandas al primer `ver_estado`) se cuelga hasta que llega
        la siguiente línea, y Claude Code espera esa respuesta para siempre. Con un solo hilo nunca hay lectura
        pendiente mientras corre una herramienta. Claude Code espera cada respuesta (también la de `permiso`), así
        que atender en serie no le quita nada."""
        for cruda in entrada:
            cruda = cruda.strip()
            if not cruda:
                continue
            try:
                msg = json.loads(cruda.decode("utf-8") if isinstance(cruda, bytes) else cruda)
            except ValueError:
                log.warning(f"línea no JSON: {cruda[:120]!r}")
                continue
            for m in (msg if isinstance(msg, list) else [msg]):
                self._escribir(salida, self.manejar(m))


# ------------------------------------------------------- gestor y bots (MCP) --
CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def lanzar_gestor_desacoplado(raiz: Path):
    """Lanza `hermes gestor` sin atarlo a este proceso, que Claude Code cierra al terminar el turno.

    Igual que hermes.app.lanzar_gestor (sin ventana, grupo propio, stdin cerrado) y, si Windows lo permite, fuera
    del job object de Claude Code. Si el job no deja salir, se lanza sin esa bandera."""
    import subprocess

    from ..app import _flags, _python_consola
    logf = raiz / "output" / "agente" / "gestor.log"
    logf.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(_python_consola()), "-X", "utf8", "-m", "hermes.cli", "gestor"]
    for extra in (CREATE_BREAKAWAY_FROM_JOB, 0):
        try:
            return subprocess.Popen(cmd, cwd=str(raiz), stdout=open(logf, "a", encoding="utf-8"), stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, creationflags=_flags() | extra, close_fds=True)
        except OSError:
            if not extra:
                raise
    raise OSError("no pude lanzar el gestor")


def _pids_gestor_y_bots(raiz: Path) -> list[tuple[str, int]]:
    from ..ejecucion.orbe import leer_estado
    out: list[tuple[str, int]] = []
    e = leer_estado(raiz / "output" / "gestor" / "estado.json") or {}
    try:
        if e.get("pid"):
            out.append(("gestor", int(e["pid"])))
    except (TypeError, ValueError):
        pass
    dir_bots = raiz / "output" / "bots"
    if dir_bots.exists():
        for d in sorted(dir_bots.iterdir()):
            eb = leer_estado(d / "estado.json") if d.is_dir() else None
            try:
                if eb and eb.get("pid"):
                    out.append((d.name, int(eb["pid"])))
            except (TypeError, ValueError):
                pass
    vistos, limpio = set(), []
    for nombre, pid in out:
        if pid > 0 and pid != os.getpid() and pid not in vistos:
            vistos.add(pid)
            limpio.append((nombre, pid))
    return limpio


def _acciones_gestor(base):
    """Acciones del orbe con iniciar/detener del GESTOR v1.9 (no del agente `ejecutar`).

    El servidor MCP vive un turno: Acciones.iniciar lo dejaría como padre del gestor y miraría
    output/agente/estado.json (el agente viejo), así que podría lanzar un segundo gestor con los bots duplicados;
    Acciones.detener solo para lo que lanzó esa misma instancia. Esto mira output/gestor/estado.json con el pid
    vivo (igual que la interfaz) y detiene el gestor y sus bots como la hibernación, sin tocar la interfaz."""
    from dataclasses import dataclass

    from .servidor import gestor_corriendo, matar_proceso

    @dataclass
    class AccionesGestor(base):
        lanzar_fn: object = None
        matar_fn: object = None
        corriendo_fn: object = None

        def _corre(self) -> bool:
            return bool((self.corriendo_fn or gestor_corriendo)(self.raiz))

        def corriendo(self) -> bool:
            return self._corre()

        def iniciar(self, modo: str | None = None) -> str:
            if self._corre():
                pid = dict(_pids_gestor_y_bots(self.raiz)).get("gestor")
                return f"El gestor ya está corriendo (pid {pid}). No lanzo otro."
            p = (self.lanzar_fn or lanzar_gestor_desacoplado)(self.raiz)
            return f"Gestor iniciado (pid {p.pid}); él lanza y vigila los bots. Log: output/agente/gestor.log"

        def detener(self) -> str:
            if not self._corre():
                return "El gestor no está corriendo."
            matar = self.matar_fn or matar_proceso
            detenidos = [n for n, pid in _pids_gestor_y_bots(self.raiz) if matar(pid)]
            if not detenidos:
                return "No pude detener el gestor (su pid ya no es un proceso de Python vivo)."
            n_bots = sum(1 for n in detenidos if n != "gestor")
            partes = (["el gestor"] if "gestor" in detenidos else []) + ([f"{n_bots} bot(s)"] if n_bots else [])
            return ("Detenidos " + " y ".join(partes) + ". Lo abierto queda en el broker con su stop y su objetivo; "
                    "la interfaz sigue viva.")

    return AccionesGestor


# ------------------------------------------------------------- construcción --
def construir_conversacion(raiz: Path | None = None, c=None):
    """Conversacion con Acciones desde la config, igual que lo hacía el orbe."""
    from ..config import cfg
    from ..ejecucion.conversacion import Conversacion
    from ..ejecucion.orbe import Acciones, leer_estado

    raiz = Path(raiz) if raiz else RAIZ
    c = c or cfg()
    ag = dict(c.agente)
    o_cfg = dict(c.raw.get("orbe", {}))
    lim = dict(ag.get("limites", {}))
    ks, pa = Path(lim.get("kill_switch", "state/KILL_SWITCH")), Path(lim.get("pausa", "state/PAUSA"))
    estado_path = raiz / str(ag.get("estado", "output/agente/estado.json"))
    subcomando = str(o_cfg.get("proceso", "ejecutar"))
    clase = _acciones_gestor(Acciones) if subcomando == "gestor" else Acciones
    acciones = clase(raiz, ks if ks.is_absolute() else raiz / ks, pa if pa.is_absolute() else raiz / pa,
                     str(ag.get("modo_default", "observar")), None, estado_path=estado_path, subcomando=subcomando)
    return Conversacion(acciones, lambda: leer_estado(estado_path), dict(c.raw.get("cerebro", {})),
                        journal_raiz=raiz / "output" / "agente", raiz=raiz)


def _configurar_log(archivo: Path) -> None:
    """Logger 'hermes' SOLO a archivo (stdout es el protocolo)."""
    from ..log import _Formato
    lg = logging.getLogger("hermes")
    lg.handlers.clear()
    lg.setLevel(logging.INFO)
    try:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(archivo, encoding="utf-8")
        fh.setFormatter(_Formato())
        lg.addHandler(fh)
    except OSError:
        lg.addHandler(logging.NullHandler())
    lg.propagate = False


def main() -> int:
    entrada = sys.stdin.buffer if sys.stdin is not None else open(os.devnull, "rb")
    salida = sys.stdout.buffer if sys.stdout is not None else open(os.devnull, "wb")
    sys.stdout = sys.stderr if sys.stderr is not None else open(os.devnull, "w", encoding="utf-8")   # prints sueltos ≠ protocolo
    raiz = Path(os.environ.get("HERMES_MCP_RAIZ") or RAIZ)
    _configurar_log(raiz / "output" / "agente" / "mcp_hermes.log")
    try:
        servidor = ServidorMCP(construir_conversacion(raiz))
        log.info(f"servidor MCP hermes listo (pid {os.getpid()}, raíz {raiz})")
        servidor.servir(entrada, salida)
    except Exception:  # noqa: BLE001
        log.exception("servidor MCP hermes terminó con error")
        return 1
    log.info("servidor MCP hermes: fin de la entrada, salgo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
