"""Claude Code como cerebro: comando, STDIN, entorno sin API key, --resume, errores, timeout y ruteo del Cerebro."""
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
    assert cmd[cmd.index("--tools") + 1] == ""                         # sin herramientas, como las llamadas que reemplaza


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
    assert kw["modelo"] == "claude-opus-5-5" and kw["effort"] == "low"


def test_briefing_con_herramientas_sigue_en_la_api_y_sin_clave_no_corre(monkeypatch):
    monkeypatch.setattr(C, "ejecutable", lambda configurado=None: "claude")
    monkeypatch.setattr(C, "preguntar", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debe ir por la CLI")))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert Cerebro({"activo": True}).briefing("2026-10-28", "ny", "09:30", {}) is None
