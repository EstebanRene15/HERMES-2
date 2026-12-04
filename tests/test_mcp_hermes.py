"""Servidor MCP `hermes` (stdio, JSON-RPC 2.0) que usa Claude Code en la conversación: initialize, server/discover,
tools/list, tools/call de lectura con raíz temporal, proceso real que no ensucia stdout, y la herramienta `permiso`
contra un broker HTTP falso que permite y otro que niega."""
import io
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.config import RAIZ  # noqa: E402
from hermes.ejecucion.conversacion import _herramientas  # noqa: E402
from hermes.interfaz import mcp_hermes as M  # noqa: E402


def _estado():
    return {"escrito_epoch": time.time(), "hora_et": "2026-10-27 13:00:00", "hora_col": "12:00", "modo": "tuberia", "ciclos": 60,
            "cuenta": {"login": 937447, "servidor": "BlackBull", "tipo": "DEMO", "balance": 10000, "equity": 10012.5, "algo_trading": True},
            "pnl_dia": 12.5, "cerrados_hoy": 1, "limites": {"riesgo_por_operacion": 25, "max_perdida_diaria": 100, "piso_cuenta": 9500, "max_operaciones_dia": 4},
            "kill_switch": False, "pausa": False, "piso_tocado": False, "posiciones": [], "agentes": [], "senales_recientes": [],
            "ultimo_error": None, "journal": None}


@pytest.fixture
def raiz(tmp_path):
    (tmp_path / "output" / "agente").mkdir(parents=True)
    (tmp_path / "output" / "agente" / "estado.json").write_text(json.dumps(_estado()), encoding="utf-8")
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "lessons.md").write_text("# lecciones\n1. el costo manda", encoding="utf-8")
    return tmp_path


@pytest.fixture
def servidor(raiz):
    return M.ServidorMCP(M.construir_conversacion(raiz))


def _rpc(id_, metodo, params=None):
    m = {"jsonrpc": "2.0", "method": metodo}
    if id_ is not None:
        m["id"] = id_
    if params is not None:
        m["params"] = params
    return m


def test_initialize_discover_ping_y_notificaciones(servidor):
    r = servidor.manejar(_rpc(1, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "claude-code"}}))
    assert r["id"] == 1 and r["result"]["protocolVersion"] == "2025-11-25"          # el que pida el cliente
    assert r["result"]["capabilities"] == {"tools": {}} and r["result"]["serverInfo"]["name"] == "hermes"
    assert servidor.manejar(_rpc(2, "initialize"))["result"]["protocolVersion"] == M.VERSION_PROTOCOLO
    assert servidor.manejar(_rpc(0, "server/discover")) == {"jsonrpc": "2.0", "id": 0, "result": {}}
    assert servidor.manejar(_rpc(3, "ping"))["result"] == {}
    assert servidor.manejar(_rpc(None, "notifications/initialized")) is None          # notificación: sin respuesta
    assert servidor.manejar({"jsonrpc": "2.0", "id": 9, "result": {}}) is None           # respuesta del cliente


def test_tools_list_formato_mcp(servidor):
    tools = servidor.manejar(_rpc(1, "tools/list"))["result"]["tools"]
    nombres = [t["name"] for t in tools]
    assert len(tools) == 20 and nombres[:19] == [h["name"] for h in _herramientas()] and nombres[-1] == "permiso"
    for t in tools:
        assert set(t) == {"name", "description", "inputSchema"} and t["inputSchema"]["type"] == "object"
        assert "strict" not in json.dumps(t)
    permiso = tools[-1]["inputSchema"]
    assert set(permiso["properties"]) == {"tool_name", "input", "tool_use_id"} and permiso["required"] == ["tool_name", "input"]


def test_tools_call_lectura_con_raiz_temporal(servidor, raiz):
    def llamar(nombre, args=None):
        r = servidor.manejar(_rpc(5, "tools/call", {"name": nombre, "arguments": args or {}}))["result"]
        return r["content"][0]["text"], r.get("isError")

    texto, err = llamar("ver_estado")
    assert "DEMO" in texto and "937447" in texto and not err
    assert "el costo manda" in llamar("leer_archivo", {"ruta": "state/lessons.md"})[0]
    assert "[d] state" in llamar("listar", {"ruta": ""})[0]
    assert "fuera del repo" in llamar("leer_archivo", {"ruta": "../x"})[0]
    texto, err = llamar("no_existe")
    assert err and "desconocida" in texto
    acc = servidor.conv.acciones                                            # las acciones viven en la raíz temporal
    assert raiz in acc.kill_switch.parents and raiz in acc.pausa.parents and acc.kill_switch.name == "KILL_SWITCH"


def test_servir_por_lineas_en_memoria(servidor):
    lineas = [_rpc(1, "initialize", {"protocolVersion": "2025-06-18"}), _rpc(None, "notifications/initialized"),
              _rpc(2, "tools/list"), _rpc(3, "tools/call", {"name": "ver_limites", "arguments": {}})]
    entrada = io.BytesIO(("\n".join(json.dumps(x) for x in lineas) + "\n\nesto no es json\n").encode("utf-8"))
    salida = io.BytesIO()
    servidor.servir(entrada, salida)
    resp = {r["id"]: r for r in (json.loads(x) for x in salida.getvalue().decode("utf-8").splitlines())}
    assert set(resp) == {1, 2, 3}
    assert '"max_perdida_diaria": 100' in resp[3]["result"]["content"][0]["text"]


def test_proceso_real_por_stdio_no_ensucia_stdout(raiz):
    """python -X utf8 -m hermes.interfaz.mcp_hermes: cada línea de stdout es JSON-RPC; los logs van al archivo."""
    env = {**os.environ, "PYTHONPATH": str(RAIZ), "HERMES_MCP_RAIZ": str(raiz), "HERMES_URL": "http://127.0.0.1:9", "HERMES_TOKEN": "x"}
    lineas = [_rpc(0, "server/discover"), _rpc(1, "initialize", {"protocolVersion": "2025-06-18"}),
              _rpc(None, "notifications/initialized"), _rpc(2, "tools/list"),
              _rpc(3, "tools/call", {"name": "ver_estado", "arguments": {}})]
    p = subprocess.run([sys.executable, "-X", "utf8", "-m", "hermes.interfaz.mcp_hermes"], cwd=str(RAIZ), env=env,
                       input=("\n".join(json.dumps(x) for x in lineas) + "\n").encode("utf-8"), capture_output=True, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    salida = [json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip()]
    assert p.returncode == 0 and all(m.get("jsonrpc") == "2.0" for m in salida)
    assert sorted(m["id"] for m in salida) == [0, 1, 2, 3]
    assert "DEMO" in next(m for m in salida if m["id"] == 3)["result"]["content"][0]["text"]
    assert (raiz / "output" / "agente" / "mcp_hermes.log").exists()
    assert not (raiz / "state" / "KILL_SWITCH").exists()


def test_responde_con_stdin_abierto_como_claude_code(raiz):
    """Regresión 2026-10-27: con stdin ABIERTO (Claude Code no lo cierra entre llamadas), el primer ver_estado carga
    numpy/pandas; si eso corre en un hilo mientras otro lee el stdin, en Windows se cuelga hasta la siguiente línea."""
    env = {**os.environ, "PYTHONPATH": str(RAIZ), "HERMES_MCP_RAIZ": str(raiz)}
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "hermes.interfaz.mcp_hermes"], cwd=str(RAIZ), env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    recibidas: list[dict] = []
    lector = threading.Thread(target=lambda: [recibidas.append(json.loads(x)) for x in iter(p.stdout.readline, b"") if x.strip()],
                              daemon=True)
    lector.start()
    try:
        for m in (_rpc(1, "initialize", {"protocolVersion": "2025-06-18"}), _rpc(2, "tools/call", {"name": "ver_estado", "arguments": {}})):
            p.stdin.write((json.dumps(m) + "\n").encode("utf-8"))
            p.stdin.flush()
        limite = time.monotonic() + 60
        while time.monotonic() < limite and not any(r.get("id") == 2 for r in recibidas):
            time.sleep(0.05)
        assert any(r.get("id") == 2 and "DEMO" in r["result"]["content"][0]["text"] for r in recibidas)
    finally:
        p.stdin.close()
        p.wait(timeout=30)


# ----------------------------------------------------------------- permisos --
class _Broker(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length", 0))
        cuerpo = json.loads(self.rfile.read(n) or b"{}")
        if self.headers.get("X-Hermes-Token") != self.server.token:
            return self._json(403, {"error": "token inválido"})
        self.server.vistos.append((self.path, cuerpo, self.headers.get("Host")))
        if self.path == "/api/permiso/solicitar":
            return self._json(200, {"id": "p1"})
        if self.path == "/api/permiso/consultar":
            self.server.consultas += 1
            return self._json(200, {"estado": "pendiente" if self.server.consultas == 1 else self.server.decision})
        return self._json(404, {})

    def _json(self, codigo, d):
        datos = json.dumps(d).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def log_message(self, *a):
        pass


@pytest.fixture
def broker(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Broker)
    srv.token, srv.decision, srv.consultas, srv.vistos = "tok-123", "permitido", 0, []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("HERMES_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("HERMES_TOKEN", "tok-123")
    yield srv
    srv.shutdown()
    srv.server_close()


def _permiso(servidor, nombre="mcp__hermes__kill_switch", entrada=None):
    entrada = {"confirmado": True} if entrada is None else entrada
    r = servidor.manejar(_rpc(7, "tools/call", {"name": "permiso", "arguments": {"tool_name": nombre, "input": entrada, "tool_use_id": "tu1"}}))
    return json.loads(r["result"]["content"][0]["text"])


def test_permiso_permite(servidor, broker, raiz):
    d = _permiso(servidor)
    assert d == {"behavior": "allow", "updatedInput": {"confirmado": True}}
    ruta, cuerpo, host = broker.vistos[0]
    assert ruta == "/api/permiso/solicitar" and cuerpo["herramienta"] == "Cerrar todo (kill switch)"
    assert cuerpo["texto"] and cuerpo["entrada"] == {"confirmado": True} and host == f"127.0.0.1:{broker.server_port}"
    assert broker.consultas == 2                                          # esperó mientras estaba pendiente
    assert not (raiz / "state" / "KILL_SWITCH").exists()                  # permiso solo decide; no ejecuta nada
    assert _permiso(servidor, "mcp__hermes__iniciar_agente", {"modo": "tuberia"})["behavior"] == "allow"
    assert broker.vistos[-2][1]["herramienta"] == "Arrancar el gestor y los bots"


def test_permiso_niega(servidor, broker):
    broker.decision = "denegado"
    d = _permiso(servidor, "mcp__hermes__detener_agente", {})
    assert d["behavior"] == "deny" and d["message"]
    assert broker.vistos[0][1]["herramienta"] == "Detener el gestor y los bots"


def test_permiso_sin_servidor_o_con_token_malo_niega(servidor, broker, monkeypatch):
    monkeypatch.setenv("HERMES_TOKEN", "otro")
    assert _permiso(servidor)["behavior"] == "deny" and broker.vistos == []          # 403
    monkeypatch.setenv("HERMES_URL", "http://127.0.0.1:9")                             # nadie escucha
    assert _permiso(servidor)["behavior"] == "deny"


# ------------------------------------------------- iniciar/detener el gestor desde el MCP --
def _acciones_gestor(raiz, corre, lanzados, matados):
    from hermes.ejecucion.orbe import Acciones
    clase = M._acciones_gestor(Acciones)
    return clase(raiz, raiz / "state" / "KILL_SWITCH", raiz / "state" / "PAUSA", "observar", None,
                 estado_path=raiz / "output" / "agente" / "estado.json", subcomando="gestor",
                 lanzar_fn=lambda r: lanzados.append(r) or type("P", (), {"pid": 4242})(),
                 matar_fn=lambda pid: matados.append(pid) or True, corriendo_fn=lambda r: corre[0])


def _estados_gestor_y_bots(raiz):
    (raiz / "output" / "gestor").mkdir(parents=True, exist_ok=True)
    (raiz / "output" / "gestor" / "estado.json").write_text(json.dumps({"pid": 111, "escrito_epoch": time.time()}), encoding="utf-8")
    for nombre, pid in (("nq_orb", 222), ("xau_asia", 333)):
        (raiz / "output" / "bots" / nombre).mkdir(parents=True, exist_ok=True)
        (raiz / "output" / "bots" / nombre / "estado.json").write_text(json.dumps({"pid": pid}), encoding="utf-8")


def test_iniciar_agente_no_duplica_un_gestor_vivo(raiz):
    """El agente viejo (output/agente/estado.json) no cuenta: lo que manda es el gestor vivo."""
    _estados_gestor_y_bots(raiz)
    lanzados, matados, corre = [], [], [True]
    a = _acciones_gestor(raiz, corre, lanzados, matados)
    assert "ya está corriendo" in a.iniciar("observar") and lanzados == []
    corre[0] = False
    assert "Gestor iniciado (pid 4242)" in a.iniciar(None) and lanzados == [raiz]


def test_detener_agente_detiene_gestor_y_bots(raiz):
    _estados_gestor_y_bots(raiz)
    lanzados, matados, corre = [], [], [True]
    a = _acciones_gestor(raiz, corre, lanzados, matados)
    r = a.detener()
    assert matados == [111, 222, 333] and "el gestor y 2 bot(s)" in r and "broker" in r
    corre[0] = False
    matados.clear()
    assert a.detener() == "El gestor no está corriendo." and matados == []


def test_construir_conversacion_usa_acciones_del_gestor(raiz):
    from hermes.config import cfg
    conv = M.construir_conversacion(raiz, cfg())
    assert type(conv.acciones).__name__ == "AccionesGestor"
