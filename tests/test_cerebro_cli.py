"""Claude Code como único cerebro: comando, STDIN, entorno sin API key, --resume, herramientas/MCP/permisos, eventos,
errores, timeout y ruteo del Cerebro (v2.0: sin la API de Anthropic)."""
import io
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.ejecucion import cerebro_cli as C  # noqa: E402
from hermes.ejecucion.cerebro import Cerebro  # noqa: E402

EVENTOS_OK = [{"type": "system", "subtype": "init", "session_id": "s-1", "apiKeySource": "none", "model": "claude-opus-5-5"},
              {"type": "assistant", "message": {"content": [{"type": "text", "text": "42"}]}},
              {"type": "result", "subtype": "success", "is_error": False, "result": "42", "session_id": "s-1",
               "usage": {"input_tokens": 10, "output_tokens": 2}, "total_cost_usd": 0.01}]


class _PopenFalso:
    ultimo = None

    def __init__(self, cmd, eventos=EVENTOS_OK, colgar=False, **kw):
        _PopenFalso.ultimo = self
        self.cmd, self.kw, self.colgar = cmd, kw, colgar
        self.stdin = io.BytesIO()
        self.stdin.close = lambda: setattr(self, "entrada", self.stdin.getvalue())
        self.stdout = _Lento(eventos, colgar)
        self.stderr = io.BytesIO(b"")
        self.matado = False

    def kill(self):
        self.matado = True
        self.stdout.cortar = True

    def wait(self, timeout=None):
        return 0


class _Lento:
    def __init__(self, eventos, colgar):
        self.lineas = [(json.dumps(e) + "\n").encode() for e in eventos]
        self.colgar, self.cortar = colgar, False

    def readline(self):
        if self.colgar:
            while not self.cortar:
                time.sleep(0.01)
            return b""
        return self.lineas.pop(0) if self.lineas else b""


def _popen(**extra):
    return lambda cmd, **kw: _PopenFalso(cmd, **extra, **kw)


def test_comando_banderas_y_resume():
    cmd = C.comando("claude", "SIS", session_id="abc", modelo="claude-opus-5-5", effort="low")
    assert cmd[:6] == ["claude", "-p", "--output-format", "stream-json", "--verbose", "--append-system-prompt"]
    assert cmd[6] == "SIS" and cmd[cmd.index("--resume") + 1] == "abc" and cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    assert "--no-session-persistence" not in cmd                         # con --resume la sesión debe persistir
    assert "--no-session-persistence" in C.comando("claude", "SIS")
    assert cmd[cmd.index("--tools") + 1] == ""                         # sin herramientas por defecto (veto, lecturas)
    assert "--strict-mcp-config" in cmd and "--mcp-config" not in cmd and "--allowedTools" not in cmd
    assert "--permission-prompt-tool" not in cmd


def test_comando_con_herramientas_mcp_y_permisos():
    mcp = {"mcpServers": {"hermes": {"command": r"C:\py\python.exe", "args": ["-m", "x"], "env": {"A": "ñ"}}}}
    cmd = C.comando("claude", "SIS", herramientas=["WebSearch", "WebFetch"], mcp_config=mcp,
                    permitidas=["mcp__hermes__ver_estado", "WebSearch"], permiso_tool="mcp__hermes__permiso", persistir=True)
    assert cmd[cmd.index("--tools") + 1] == "WebSearch,WebFetch" and "--strict-mcp-config" in cmd
    crudo = cmd[cmd.index("--mcp-config") + 1]
    assert json.loads(crudo) == mcp and crudo.isascii() and " " not in crudo           # JSON compacto y ASCII
    i = cmd.index("--allowedTools")
    assert cmd[i + 1:i + 3] == ["mcp__hermes__ver_estado", "WebSearch"]
    assert cmd[cmd.index("--permission-prompt-tool") + 1] == "mcp__hermes__permiso"
    assert "--no-session-persistence" not in cmd                          # la conversación se reanuda con --resume
    vacio = C.comando("claude", "SIS", herramientas=[])
    assert vacio[vacio.index("--tools") + 1] == ""


def test_texto_por_stdin_y_sin_api_key(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-no-debe-pasar")
    monkeypatch.setattr(C, "CANDADO_ARCHIVO", tmp_path / ".candado")
    r = C.preguntar("¿7 × 6? ñ", "SIS", exe="claude", cwd=tmp_path, _popen=_popen())
    p = _PopenFalso.ultimo
    assert r.ok and r.texto == "42" and r.session_id == "s-1" and r.fuente_clave == "none"
    assert p.entrada == "¿7 × 6? ñ".encode()
    assert "¿7 × 6? ñ" not in " ".join(p.cmd)                            # nunca como argumento
    assert "ANTHROPIC_API_KEY" not in p.kw["env"]
    assert r.tokens_in == 10 and r.tokens_out == 2


def test_error_de_la_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CANDADO_ARCHIVO", tmp_path / ".candado")
    malos = EVENTOS_OK[:1] + [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "x"}]
    r = C.preguntar("hola", "SIS", exe="claude", cwd=tmp_path, _popen=_popen(eventos=malos))
    assert not r.ok and "error_during_execution" in r.error
    r2 = C.interpretar([json.dumps({"type": "result", "subtype": "success", "is_error": True, "result": "límite"})])
    assert not r2.ok


def test_timeout_mata_el_proceso(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CANDADO_ARCHIVO", tmp_path / ".candado")
    t0 = time.monotonic()
    r = C.preguntar("hola", "SIS", exe="claude", cwd=tmp_path, timeout_s=0.3, _popen=_popen(colgar=True))
    assert not r.ok and "timeout" in r.error and _PopenFalso.ultimo.matado and time.monotonic() - t0 < 5


def test_on_evento_recibe_cada_evento_y_permisos_denegados(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CANDADO_ARCHIVO", tmp_path / ".candado")
    tool = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "mcp__hermes__kill_switch",
                                                          "input": {"confirmado": True}}]}}
    fin = {"type": "result", "subtype": "success", "is_error": False, "result": "No se autorizó, señor.", "session_id": "s-1",
           "permission_denials": [{"tool_name": "mcp__hermes__kill_switch", "tool_use_id": "t1"}]}
    vistos = []

    def roto(ev):
        vistos.append(ev["type"])
        raise RuntimeError("observador roto")          # nunca tumba la llamada

    r = C.preguntar("cierra todo", "SIS", exe="claude", cwd=tmp_path, on_evento=roto,
                    herramientas=["WebSearch"], permitidas=["WebSearch"], permiso_tool="mcp__hermes__permiso",
                    mcp_config={"mcpServers": {}}, _popen=_popen(eventos=[EVENTOS_OK[0], tool, fin]))
    assert vistos == ["system", "assistant", "result"]
    assert r.ok and r.permisos_denegados[0]["tool_name"] == "mcp__hermes__kill_switch"
    cmd = _PopenFalso.ultimo.cmd
    assert cmd[cmd.index("--permission-prompt-tool") + 1] == "mcp__hermes__permiso" and cmd[cmd.index("--tools") + 1] == "WebSearch"


def test_cerebro_usa_claude_code_sin_herramientas(monkeypatch):
    monkeypatch.setattr(C, "ejecutable", lambda configurado=None: "claude")
    llamadas = []

    def falso(texto, sistema, **kw):
        llamadas.append((texto, sistema, kw))
        return C.Respuesta(texto='{"accion": "pausar", "razon": "CPI"}', ok=True, usage={"input_tokens": 5, "output_tokens": 3})

    monkeypatch.setattr(C, "preguntar", falso)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cb = Cerebro({"activo": True, "modelo": "claude-opus-5-5", "effort": "low"})
    assert cb.disponible()                                                # sin API key
    op = cb.segunda_opinion("2026-10-28", {"id": "x"}, {}, [])
    assert op.accion == "pausar" and op.tokens_in == 5
    texto, sistema, kw = llamadas[0]
    assert "SEÑAL A PUNTO DE ENVIARSE" in texto and "segunda cabeza" in sistema
    assert kw["modelo"] == "claude-opus-5-5" and kw["effort"] == "low" and not kw.get("herramientas")


def test_briefing_va_por_claude_code_con_websearch(monkeypatch):
    monkeypatch.setattr(C, "ejecutable", lambda configurado=None: "claude")
    llamadas = []
    js = json.dumps({"eventos": [], "evitar": [{"desde": "08:20", "hasta": "08:40", "motivo": "CPI"}], "sesgo": "neutral",
                     "resumen": "CPI a las 08:30 ET (BLS)."})

    def falso(texto, sistema, **kw):
        llamadas.append(kw)
        return C.Respuesta(texto="Busqué y encontré esto:\n" + js, ok=True)

    monkeypatch.setattr(C, "preguntar", falso)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = Cerebro({"activo": True, "effort_briefing": "medium"}).briefing("2026-10-28", "ny", "09:30", {})
    assert r["evitar"] == [{"desde": "08:20", "hasta": "08:40", "motivo": "CPI"}] and "BLS" in r["resumen"]
    kw = llamadas[0]
    assert kw["herramientas"] == ["WebSearch", "WebFetch"] and kw["permitidas"] == ["WebSearch", "WebFetch"]
    assert kw["effort"] == "medium" and kw["timeout_s"] >= 300


def test_briefing_sin_cli_no_corre(monkeypatch):
    monkeypatch.setattr(C, "preguntar", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sin CLI no debe llamar")))
    assert Cerebro({"activo": True}).briefing("2026-10-28", "ny", "09:30", {}) is None      # conftest: sin CLI


def test_sin_api_de_anthropic():
    """v2.0: el único cerebro es Claude Code; no queda cliente de la API ni lectura de la clave."""
    import inspect

    from hermes.ejecucion import cerebro as CB
    from hermes.ejecucion import conversacion as CV
    for mod in (CB, CV, C):
        fuente = inspect.getsource(mod)
        assert "import anthropic" not in fuente and "anthropic.Anthropic" not in fuente
    assert not hasattr(CB, "cliente_anthropic") and not hasattr(CB, "refrescar_clave")
    assert not hasattr(Cerebro, "_preguntar_api") and not hasattr(Cerebro, "_api_disponible")
