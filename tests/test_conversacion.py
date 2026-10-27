"""Conversación en lenguaje natural con Claude como cerebro (bucle manual de herramientas, cliente falso)."""
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.ejecucion import orbe as O  # noqa: E402
from hermes.ejecucion.conversacion import Conversacion, _herramientas  # noqa: E402


class _Cliente:
    """Guion: lista de respuestas; cada una es ('tool', [(name, args)]) o ('text', str)."""

    def __init__(self, guion):
        self.guion, self.llamadas = list(guion), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.llamadas.append(kw)
        tipo, dato = self.guion.pop(0)
        if tipo == "tool":
            blocks = [SimpleNamespace(type="tool_use", id=f"tu{i}", name=n, input=a) for i, (n, a) in enumerate(dato)]
            return SimpleNamespace(stop_reason="tool_use", content=blocks)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=dato)])


def _estado():
    return {"escrito_epoch": time.time(), "hora_et": "2026-10-27 12:30:00", "hora_col": "11:30", "modo": "tuberia", "ciclos": 30,
            "cuenta": {"login": 937447, "servidor": "BlackBull", "tipo": "DEMO", "balance": 10000, "equity": 10000, "algo_trading": True},
            "pnl_dia": 0.0, "cerrados_hoy": 0, "limites": {"riesgo_por_operacion": 25, "max_perdida_diaria": 100, "piso_cuenta": 9500, "max_operaciones_dia": 4},
            "kill_switch": False, "pausa": False, "piso_tocado": False, "posiciones": [],
            "agentes": [{"celda": "vwap_pullback/MNQ→USTEC.f", "modo": "tuberia", "accion": "continuar", "resumen": "12:30 ET · rango → CONTINUAR",
                         "observaciones": [], "guardia": "bloquear", "motivos": ["fuera de la ventana"], "regimen": "rango", "puerta": "NO PASA", "senal": None}],
            "senales_recientes": [], "ultimo_error": None, "journal": None}


def test_herramientas_son_estrictas_y_cubren_acciones():
    hs = _herramientas()
    hs = [h for h in hs if "input_schema" in h]      # las de servidor (web) no llevan esquema local
    nombres = {h["name"] for h in hs}
    assert {"ver_estado", "pausar", "reanudar", "kill_switch", "iniciar_agente", "detener_agente", "ver_ranking"} <= nombres
    assert all(h["strict"] and h["input_schema"]["additionalProperties"] is False for h in hs)


def test_conversacion_lee_estado_y_responde(tmp_path):
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    cl = _Cliente([("tool", [("ver_estado", {})]), ("text", "Vas en cero hoy, sin posiciones; la guardia bloquea por ventana.")])
    cv = Conversacion(acc, _estado, {"modelo": "claude-opus-5-5"}, cliente=cl, journal_raiz=tmp_path)
    r = cv.responder("¿cómo vamos?")
    assert "cero" in r and cv.llamadas == 2
    primera = cl.llamadas[0]
    assert primera["model"] == "claude-opus-5-5" and primera["tools"] and primera["system"][0]["cache_control"]["type"] == "ephemeral"
    assert "[Esteban dice]" in primera["messages"][0]["content"]
    segunda = cl.llamadas[1]["messages"]
    assert segunda[-1]["role"] == "user" and segunda[-1]["content"][0]["type"] == "tool_result" and "DEMO" in segunda[-1]["content"][0]["content"]
    assert cv.historial and cv.historial[-1]["role"] == "assistant"


def test_conversacion_pausa_y_kill_requiere_confirmacion(tmp_path):
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    cl = _Cliente([("tool", [("pausar", {})]), ("text", "Listo, en pausa."),
                   ("tool", [("kill_switch", {"confirmado": False})]), ("text", "No lo activé: dímelo claro si quieres cerrar todo."),
                   ("tool", [("kill_switch", {"confirmado": True})]), ("text", "Cerrado todo.")])
    cv = Conversacion(acc, _estado, cliente=cl, journal_raiz=tmp_path)
    assert "pausa" in cv.responder("frena un momento, no abras nada más").lower() and (tmp_path / "P").exists()
    assert "claro" in cv.responder("mmm").lower() and not (tmp_path / "K").exists()
    assert "Cerrado" in cv.responder("cierra todo ya") and (tmp_path / "K").exists()


def test_conversacion_sin_creditos_devuelve_vacio_y_no_insiste(tmp_path, monkeypatch):
    import anthropic

    class _Falla:
        def __init__(self):
            self.messages = SimpleNamespace(create=self._create)

        def _create(self, **kw):
            resp = SimpleNamespace(status_code=400, headers={}, request=None)
            raise anthropic.BadRequestError("Your credit balance is too low to access the Anthropic API.", response=resp, body=None)

    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    cv = Conversacion(acc, _estado, cliente=_Falla(), journal_raiz=tmp_path)
    assert cv.responder("hola") == "" and cv.sin_credito and "créditos" in cv.ultimo_error
    assert not cv.disponible() and cv.responder("hola") == ""


def test_conversacion_ejecuta_herramientas_de_lectura(tmp_path):
    d = tmp_path / "2026-10-27"
    d.mkdir()
    (d / "vigilia.jsonl").write_text('{"resumen": "12:01 ET · rango → CONTINUAR"}\n{"resumen": "12:02 ET · rango → CONTINUAR"}\n', encoding="utf-8")
    (d / "trades.jsonl").write_text(json.dumps({"pnl_neto": -4.5, "r_multiplo": -1.0}) + "\n", encoding="utf-8")
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    cv = Conversacion(acc, _estado, cliente=_Cliente([]), journal_raiz=tmp_path)
    assert "12:02" in cv.ejecutar("ver_pensamientos", {"n": 1}) and "12:01" not in cv.ejecutar("ver_pensamientos", {"n": 1})
    assert "-4.5" in cv.ejecutar("ver_trades_hoy", {})
    assert "Ranking" in cv.ejecutar("ver_ranking", {}) and "25" in cv.ejecutar("ver_limites", {})
    assert "no está corriendo" in cv.ejecutar("detener_agente", {})
    assert cv.ejecutar("nada", {}).startswith("herramienta desconocida")
