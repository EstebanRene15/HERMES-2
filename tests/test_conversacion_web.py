"""Conversación v2.0: búsqueda web con las herramientas de Claude Code (WebSearch/WebFetch), archivos del repo (solo
lectura), notas y comandos permitidos. La prueba de pause_turn de la API (v1.7.3) se reemplazó por la de la búsqueda web
de Claude Code: la CLI resuelve sola las herramientas en un único turno y el progreso llega por los eventos tool_use."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.ejecucion import cerebro_cli as C  # noqa: E402
from hermes.ejecucion import orbe as O  # noqa: E402
from hermes.ejecucion.conversacion import COMANDOS_PERMITIDOS, Conversacion  # noqa: E402


class _ClaudeFalso:
    """Ejecutor con la firma de cerebro_cli.preguntar: emite tool_use por on_evento y devuelve el texto final."""

    def __init__(self, guion):
        self.guion, self.llamadas = list(guion), []

    def __call__(self, texto, sistema, **kw):
        self.llamadas.append({"texto": texto, **kw})
        final = ""
        for paso in self.guion.pop(0):
            if paso[0] == "tool":
                assert paso[1] in kw["permitidas"]                       # la web no pide permiso
                kw["on_evento"]({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": paso[1], "input": paso[2]}]}})
            else:
                final = paso[1]
        return C.Respuesta(texto=final, session_id="s-web", ok=True)


def _estado():
    return {"escrito_epoch": time.time(), "hora_et": "2026-10-27 13:00:00", "hora_col": "12:00", "modo": "tuberia", "ciclos": 60,
            "cuenta": {"login": 1, "servidor": "x", "tipo": "DEMO", "balance": 10000, "equity": 10000, "algo_trading": True},
            "pnl_dia": 0.0, "cerrados_hoy": 0, "limites": {"riesgo_por_operacion": 25, "max_perdida_diaria": 100, "piso_cuenta": 9500, "max_operaciones_dia": 4},
            "kill_switch": False, "pausa": False, "piso_tocado": False, "posiciones": [], "agentes": [], "senales_recientes": [], "ultimo_error": None, "journal": None}


def _cv(tmp_path, guion, **kw):
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    return Conversacion(acc, _estado, cliente=_ClaudeFalso(guion), journal_raiz=tmp_path / "agente", raiz=tmp_path, **kw)


def test_herramientas_incluyen_web_y_se_pueden_apagar(tmp_path):
    cv = _cv(tmp_path, [[("text", "ok")]])
    assert {"WebSearch", "WebFetch"} <= set(cv.herramientas()) and {"WebSearch", "WebFetch"} <= set(cv.permitidas())
    cv.responder("hola")
    assert cv._cliente.llamadas[0]["herramientas"] == ["WebSearch", "WebFetch"]
    sin = _cv(tmp_path, [[("text", "ok")]], con_web=False)
    assert not {"WebSearch", "WebFetch"} & (set(sin.herramientas()) | set(sin.permitidas()))
    sin.responder("hola")
    assert sin._cliente.llamadas[0]["herramientas"] is None                # → --tools ""


def test_busqueda_web_en_un_turno_con_progreso(tmp_path):
    cv = _cv(tmp_path, [[("tool", "WebSearch", {"query": "noticias NASDAQ"}), ("tool", "WebFetch", {"url": "https://www.reuters.com"}),
                         ("text", "Ojo, señor, el Nasdaq sube 0,4 % según Reuters.")]])
    detalles = []
    r = cv.responder("¿qué dicen las noticias del Nasdaq?", on_detalle=detalles.append)
    assert "Reuters" in r and cv.llamadas == 1 and len(cv._cliente.llamadas) == 1
    assert detalles == ["Buscando en la web…", "Leyendo una página web…"]
    assert cv.herramientas_usadas == ["WebSearch", "WebFetch"]


def test_mcp_apunta_a_la_raiz_de_datos_de_la_conversacion(tmp_path):
    cfg = _cv(tmp_path, []).mcp_config()["mcpServers"]["hermes"]
    assert cfg["env"]["HERMES_MCP_RAIZ"] == str(tmp_path)                 # pruebas: el servidor MCP no toca el repo real
    assert cfg["type"] == "stdio" and Path(cfg["env"]["PYTHONPATH"]).joinpath("hermes").is_dir()


def test_leer_y_listar_solo_dentro_del_repo(tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "lessons.md").write_text("# lecciones\n1. costo", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "x.txt").write_text("secreto", encoding="utf-8")
    cv = _cv(tmp_path, [])
    assert "costo" in cv.ejecutar("leer_archivo", {"ruta": "state/lessons.md"})
    assert "[d] state" in cv.ejecutar("listar", {"ruta": ""})
    assert "fuera del repo" in cv.ejecutar("leer_archivo", {"ruta": "../otro.txt"})
    assert "reservada" in cv.ejecutar("leer_archivo", {"ruta": ".venv/x.txt"})
    assert "no existe" in cv.ejecutar("leer_archivo", {"ruta": "nada.md"})


def test_escribir_nota_y_comandos_permitidos(tmp_path):
    cv = _cv(tmp_path, [])
    assert "nota guardada" in cv.ejecutar("escribir_nota", {"texto": "revisar spread de USTEC en apertura"})
    assert "revisar spread" in (tmp_path / "state" / "notas.md").read_text(encoding="utf-8")
    assert "no permitido" in cv.ejecutar("correr_hermes", {"comando": "rm -rf"})
    assert set(COMANDOS_PERMITIDOS) == {"ranking", "mejora", "reporte"}
