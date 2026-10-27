"""Conversación v1.7.3: herramientas de servidor (web), pause_turn, archivos del repo (solo lectura), notas, comandos permitidos."""
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.ejecucion import orbe as O  # noqa: E402
from hermes.ejecucion.conversacion import COMANDOS_PERMITIDOS, Conversacion  # noqa: E402


class _Cliente:
    def __init__(self, guion):
        self.guion, self.llamadas = list(guion), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.llamadas.append({k: (list(v) if k == "messages" else v) for k, v in kw.items()})
        tipo, dato = self.guion.pop(0)
        if tipo == "tool":
            return SimpleNamespace(stop_reason="tool_use", content=[SimpleNamespace(type="tool_use", id=f"tu{i}", name=n, input=a) for i, (n, a) in enumerate(dato)])
        if tipo == "pause":
            return SimpleNamespace(stop_reason="pause_turn", content=[SimpleNamespace(type="server_tool_use", id="s1", name="web_search", input={"query": dato})])
        if tipo == "server":   # tool_use con solo bloques de servidor ya resueltos
            return SimpleNamespace(stop_reason="tool_use", content=[SimpleNamespace(type="server_tool_use", id="s2", name="web_search", input={"query": dato}),
                                                                     SimpleNamespace(type="web_search_tool_result", tool_use_id="s2", content=[])])
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=dato)])


def _estado():
    return {"escrito_epoch": time.time(), "hora_et": "2026-10-27 13:00:00", "hora_col": "12:00", "modo": "tuberia", "ciclos": 60,
            "cuenta": {"login": 1, "servidor": "x", "tipo": "DEMO", "balance": 10000, "equity": 10000, "algo_trading": True},
            "pnl_dia": 0.0, "cerrados_hoy": 0, "limites": {"riesgo_por_operacion": 25, "max_perdida_diaria": 100, "piso_cuenta": 9500, "max_operaciones_dia": 4},
            "kill_switch": False, "pausa": False, "piso_tocado": False, "posiciones": [], "agentes": [], "senales_recientes": [], "ultimo_error": None, "journal": None}


def _cv(tmp_path, guion, **kw):
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    return Conversacion(acc, _estado, cliente=_Cliente(guion), journal_raiz=tmp_path / "agente", raiz=tmp_path, **kw)


def test_herramientas_incluyen_web_y_se_pueden_apagar(tmp_path):
    cv = _cv(tmp_path, [])
    tipos = {h.get("type") for h in cv.herramientas() if "type" in h}
    assert tipos == {"web_search_20260209", "web_fetch_20260209"}
    assert all("type" not in h for h in _cv(tmp_path, [], con_web=False).herramientas())


def test_pause_turn_y_bloques_de_servidor_se_reenvian(tmp_path):
    cv = _cv(tmp_path, [("pause", "noticias NASDAQ"), ("server", "noticias NASDAQ"), ("text", "El Nasdaq sube 0,4 % según Reuters.")])
    r = cv.responder("¿qué dicen las noticias del Nasdaq?")
    assert "Reuters" in r and cv.llamadas == 3
    msgs = cv._cliente.llamadas[2]["messages"]
    assert msgs[-1]["role"] == "assistant" and msgs[-2]["role"] == "assistant"      # turnos reenviados sin tool_result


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
