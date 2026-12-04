"""Conversación en lenguaje natural con Claude Code como cerebro (v2.0): ejecutor falso que imita la CLI
(eventos tool_use, --allowedTools, --permission-prompt-tool, --resume) y ejecuta las herramientas como el servidor MCP."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.ejecucion import cerebro_cli as C  # noqa: E402
from hermes.ejecucion import orbe as O  # noqa: E402
from hermes.ejecucion.conversacion import (  # noqa: E402
    CON_PERMISO,
    HERRAMIENTA_PERMISO,
    SISTEMA,
    Conversacion,
    _herramientas,
    detalle_de,
)

WEB = ("WebSearch", "WebFetch")


class _ClaudeFalso:
    """Imita a Claude Code. Guion: un turno por llamada; cada turno es una lista de pasos ('tool', nombre, args) o
    ('text', respuesta). Lo que no está en --allowedTools pasa por `permiso` (como --permission-prompt-tool); las
    herramientas locales se ejecutan con Conversacion.ejecutar, como lo hace el servidor MCP."""

    def __init__(self, guion, permiso=lambda nombre, args: False, session="s-1", fallar_resume=False):
        self.guion, self.permiso, self.session, self.fallar_resume = list(guion), permiso, session, fallar_resume
        self.llamadas, self.resultados, self.permisos_pedidos = [], [], []
        self.conv = None

    def __call__(self, texto, sistema, **kw):
        self.llamadas.append({"texto": texto, "sistema": sistema, **kw})
        on = kw.get("on_evento") or (lambda ev: None)
        if self.fallar_resume and kw.get("session_id"):
            return C.Respuesta(error="error_during_execution: No conversation found with session ID", duracion_s=0.5)
        on({"type": "system", "subtype": "init", "session_id": self.session, "apiKeySource": "none"})
        final, denegados = "", []
        for paso in self.guion.pop(0):
            if paso[0] == "text":
                final = paso[1]
                continue
            _, nombre, args = paso
            completo = nombre if nombre in WEB else "mcp__hermes__" + nombre
            on({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "tu", "name": completo, "input": args}]}})
            if completo not in kw["permitidas"]:
                assert kw["permiso_tool"] == HERRAMIENTA_PERMISO
                self.permisos_pedidos.append(nombre)
                if not self.permiso(nombre, args):
                    denegados.append({"tool_name": completo, "tool_use_id": "tu"})
                    self.resultados.append("(denegado)")
                    continue
            self.resultados.append("resultado web" if nombre in WEB else self.conv.ejecutar(nombre, args))
        on({"type": "result", "subtype": "success", "result": final})
        return C.Respuesta(texto=final, session_id=self.session, ok=True, permisos_denegados=denegados)


def _estado():
    return {"escrito_epoch": time.time(), "hora_et": "2026-10-27 12:30:00", "hora_col": "11:30", "modo": "tuberia", "ciclos": 30,
            "cuenta": {"login": 937447, "servidor": "BlackBull", "tipo": "DEMO", "balance": 10000, "equity": 10000, "algo_trading": True},
            "pnl_dia": 0.0, "cerrados_hoy": 0, "limites": {"riesgo_por_operacion": 25, "max_perdida_diaria": 100, "piso_cuenta": 9500, "max_operaciones_dia": 4},
            "kill_switch": False, "pausa": False, "piso_tocado": False, "posiciones": [],
            "agentes": [{"celda": "vwap_pullback/MNQ→USTEC.f", "modo": "tuberia", "accion": "continuar", "resumen": "12:30 ET · rango → CONTINUAR",
                         "observaciones": [], "guardia": "bloquear", "motivos": ["fuera de la ventana"], "regimen": "rango", "puerta": "NO PASA", "senal": None}],
            "senales_recientes": [], "ultimo_error": None, "journal": None}


def _cv(tmp_path, cl, **kw):
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    cv = Conversacion(acc, _estado, kw.pop("cfg", {"modelo": "claude-opus-5-5"}), cliente=cl, journal_raiz=tmp_path, **kw)
    cl.conv = cv
    return cv


def test_herramientas_son_estrictas_y_cubren_acciones(tmp_path):
    hs = _herramientas()
    nombres = {h["name"] for h in hs}
    assert len(hs) == 19
    assert {"ver_estado", "pausar", "reanudar", "kill_switch", "iniciar_agente", "detener_agente", "ver_ranking",
            "ver_mercado", "ver_calendario", "ver_conocimiento"} <= nombres
    assert all(h["strict"] and h["input_schema"]["additionalProperties"] is False for h in hs)
    cv = _cv(tmp_path, _ClaudeFalso([]))
    permitidas = set(cv.permitidas())
    assert not any("mcp__hermes__" + n in permitidas for n in CON_PERMISO)          # piden autorización
    assert {"mcp__hermes__ver_estado", "mcp__hermes__pausar", "mcp__hermes__reanudar", "WebSearch", "WebFetch"} <= permitidas
    assert {"mcp__hermes__" + n for n in ("ver_mercado", "ver_calendario", "ver_conocimiento")} <= permitidas  # lectura
    assert set(cv.herramientas()) >= {"mcp__hermes__" + n for n in nombres} | {HERRAMIENTA_PERMISO, *WEB}


def test_conversacion_lee_estado_y_responde(tmp_path):
    cl = _ClaudeFalso([[("tool", "ver_estado", {}), ("text", "Le cuento, señor, vamos en cero hoy y sin posiciones.")],
                       [("text", "Sí, la guardia bloquea por ventana.")]])
    cv = _cv(tmp_path, cl, cfg={"modelo": "claude-opus-5-5", "effort": "low", "timeout_conversacion_s": 200})
    cv.entorno_mcp = {"HERMES_URL": "http://127.0.0.1:8791", "HERMES_TOKEN": "tok"}
    detalles = []
    r = cv.responder("¿cómo vamos?", on_detalle=detalles.append)
    assert "cero" in r and cv.llamadas == 1 and cv.session_id == "s-1"
    assert detalles == ["Consultando el estado…"] and cv.herramientas_usadas == ["mcp__hermes__ver_estado"]
    assert "DEMO" in cl.resultados[0]                                     # la herramienta leyó el estado real
    k = cl.llamadas[0]
    assert k["sistema"] == SISTEMA and "¿cómo vamos?" in k["texto"] and "Bogotá" in k["texto"]
    assert k["modelo"] == "claude-opus-5-5" and k["effort"] == "low" and k["timeout_s"] == 200 and k["persistir"] is True
    assert k["session_id"] is None and k["herramientas"] == ["WebSearch", "WebFetch"] and k["permiso_tool"] == HERRAMIENTA_PERMISO
    srv = k["mcp_config"]["mcpServers"]["hermes"]
    assert srv["command"] == sys.executable and srv["args"] == ["-X", "utf8", "-m", "hermes.interfaz.mcp_hermes"]
    assert srv["env"]["HERMES_TOKEN"] == "tok" and srv["env"]["HERMES_URL"].endswith(":8791") and srv["env"]["PYTHONPATH"]
    assert "guardia" in cv.responder("¿y por qué no opera?")
    assert cl.llamadas[1]["session_id"] == "s-1"                           # historial con --resume


def test_conversacion_pausa_y_kill_requiere_confirmacion_y_permiso(tmp_path):
    autoriza = {"si": False}
    cl = _ClaudeFalso([[("tool", "pausar", {}), ("text", "Listo, en pausa.")],
                       [("tool", "kill_switch", {"confirmado": True}), ("text", "Qué pena, señor, no se autorizó.")],
                       [("tool", "kill_switch", {"confirmado": False}), ("text", "No lo activé: dígamelo claro.")],
                       [("tool", "kill_switch", {"confirmado": True}), ("text", "Cerrado todo.")]],
                      permiso=lambda nombre, args: autoriza["si"])
    cv = _cv(tmp_path, cl)
    assert "pausa" in cv.responder("frena un momento, no abras nada más").lower() and (tmp_path / "P").exists()
    assert cl.permisos_pedidos == []                                       # pausar no pide permiso
    assert "autorizó" in cv.responder("cierra todo ya") and not (tmp_path / "K").exists()
    assert cl.permisos_pedidos == ["kill_switch"] and cv.permisos_denegados[0]["tool_name"] == "mcp__hermes__kill_switch"
    autoriza["si"] = True
    assert "claro" in cv.responder("mmm").lower() and not (tmp_path / "K").exists()     # sin confirmado no actúa
    assert "Cerrado" in cv.responder("cierra todo ya, de verdad") and (tmp_path / "K").exists()


def test_conversacion_sin_cli_o_con_error_devuelve_vacio(tmp_path):
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    sin_cli = Conversacion(acc, _estado, journal_raiz=tmp_path)            # conftest: no hay CLI
    assert not sin_cli.disponible() and sin_cli.responder("hola") == "" and "CLI" in sin_cli.ultimo_error

    def falla(texto, sistema, **kw):
        return C.Respuesta(error="timeout de 220 s: proceso terminado", duracion_s=220)

    cv = Conversacion(acc, _estado, cliente=falla, journal_raiz=tmp_path)
    assert cv.disponible() and cv.responder("hola") == "" and "timeout" in cv.ultimo_error and cv.session_id is None

    def explota(texto, sistema, **kw):
        raise RuntimeError("se cayó")

    cv2 = Conversacion(acc, _estado, cliente=explota, journal_raiz=tmp_path)
    assert cv2.responder("hola") == "" and "se cayó" in cv2.ultimo_error


def test_nueva_olvida_la_sesion_y_reintenta_si_la_sesion_ya_no_existe(tmp_path):
    cl = _ClaudeFalso([[("text", "Hola, señor.")], [("text", "Otra vez, señor.")], [("text", "Sesión nueva.")]])
    cv = _cv(tmp_path, cl)
    cv.responder("hola")
    assert cv.session_id == "s-1"
    cv.nueva()
    assert cv.session_id is None
    cv.responder("hola de nuevo")
    assert cl.llamadas[1]["session_id"] is None
    cl.fallar_resume, cl.session = True, "s-2"
    assert cv.responder("¿sigue ahí?") == "Sesión nueva." and cv.session_id == "s-2"
    assert [x["session_id"] for x in cl.llamadas[2:]] == ["s-1", None]   # falló el --resume → sesión nueva


def test_detalles_de_progreso_en_espanol():
    assert detalle_de("mcp__hermes__ver_estado") == "Consultando el estado…"
    assert detalle_de("WebSearch") == "Buscando en la web…" and detalle_de("WebFetch") == "Leyendo una página web…"
    assert detalle_de("mcp__hermes__leer_archivo") == "Leyendo un archivo…"
    assert "autorización" in detalle_de("mcp__hermes__kill_switch") and detalle_de("otra") == "Trabajando en eso…"


def test_sistema_habla_como_hermes_y_conserva_reglas():
    assert "señor" in SISTEMA and "2 a 5 frases" in SISTEMA and "dos o tres frases" not in SISTEMA
    for regla in ("nunca prometes rentabilidad", "puerta de Fase 1", "tubería", "No inventas datos", "rules-changed",
                  "kill switch solo con una petición clara", "WebSearch"):
        assert regla in SISTEMA


def test_conversacion_ejecuta_herramientas_de_lectura(tmp_path):
    d = tmp_path / "2026-10-27"
    d.mkdir()
    (d / "vigilia.jsonl").write_text('{"resumen": "12:01 ET · rango → CONTINUAR"}\n{"resumen": "12:02 ET · rango → CONTINUAR"}\n', encoding="utf-8")
    (d / "trades.jsonl").write_text(json.dumps({"pnl_neto": -4.5, "r_multiplo": -1.0}) + "\n", encoding="utf-8")
    cv = _cv(tmp_path, _ClaudeFalso([]))
    assert "12:02" in cv.ejecutar("ver_pensamientos", {"n": 1}) and "12:01" not in cv.ejecutar("ver_pensamientos", {"n": 1})
    assert "-4.5" in cv.ejecutar("ver_trades_hoy", {})
    assert "Ranking" in cv.ejecutar("ver_ranking", {}) and "25" in cv.ejecutar("ver_limites", {})
    assert "no está corriendo" in cv.ejecutar("detener_agente", {})
    assert cv.ejecutar("nada", {}).startswith("herramienta desconocida")
