"""
Hermes — ejecucion/cerebro_cli.py
Claude Code como cerebro: la CLI `claude` corre como subproceso con la sesión del plan Max ya iniciada en
este PC. No usa API key (se quita ANTHROPIC_API_KEY del entorno del subproceso para que la CLI no la tome).

  claude -p --output-format stream-json --verbose --append-system-prompt "<sistema>"
         [--resume <session_id>] [--model <modelo>] [--effort <nivel>]
         --tools "" --strict-mcp-config [--no-session-persistence]

  - El texto del usuario va por STDIN en UTF-8, nunca como argumento.
  - stdout se lee línea a línea como JSON: el evento "system" trae el session_id; la respuesta es el campo
    "result" del evento "result" (is_error o subtype distinto de "success" → error).
  - El historial se mantiene con --resume <session_id> en vez de reenviar mensajes.
  - Windows: sin ventana (CREATE_NO_WINDOW). Timeout configurable que mata el proceso. Un candado entre hilos
    y entre procesos (archivo) impide dos llamadas a la vez.
  - `--tools ""` y `--strict-mcp-config` dejan al cerebro sin herramientas ni conectores, igual que las llamadas
    de la API que reemplaza (ninguna usaba herramientas).

Ejecutable: `claude` en el PATH, %USERPROFILE%\\.local\\bin\\claude.exe, `[cerebro] claude_exe` en hermes.toml,
o el claude.exe más reciente de la extensión de VS Code (~/.vscode/extensions/anthropic.claude-code-*).
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config import RAIZ
from ..log import get

log = get("cerebro_cli")
_CANDADO = threading.Lock()
CANDADO_ARCHIVO = RAIZ / "output" / "cerebro_cli" / ".candado"
DIRECTORIO_TRABAJO = RAIZ / "output" / "cerebro_cli"     # neutro: la CLI no carga el CLAUDE.md del repo


@dataclass
class Respuesta:
    texto: str = ""
    session_id: str | None = None
    ok: bool = False
    error: str | None = None
    usage: dict = field(default_factory=dict)
    costo_referencia_usd: float | None = None     # lo que reporta la CLI; con el plan Max no se cobra por token
    fuente_clave: str | None = None               # apiKeySource del evento system: "none" = sesión de la suscripción
    modelo: str | None = None
    duracion_s: float = 0.0

    @property
    def tokens_in(self) -> int:
        u = self.usage or {}
        return int(u.get("input_tokens", 0) or 0) + int(u.get("cache_read_input_tokens", 0) or 0) + int(u.get("cache_creation_input_tokens", 0) or 0)

    @property
    def tokens_out(self) -> int:
        return int((self.usage or {}).get("output_tokens", 0) or 0)


def ejecutable(configurado: str | None = None) -> str | None:
    cands = [configurado, shutil.which("claude"), str(Path.home() / ".local" / "bin" / "claude.exe")]
    for c in cands:
        if c and Path(c).exists():
            return str(c)
    ext = sorted((Path.home() / ".vscode" / "extensions").glob("anthropic.claude-code-*/resources/native-binary/claude.exe"),
                 key=lambda p: p.stat().st_mtime, reverse=True)
    return str(ext[0]) if ext else None


@contextlib.contextmanager
def _candado(espera_s: float):
    """Una llamada a la vez: entre hilos (Lock) y entre procesos (agente, gestor y orbe), con archivo."""
    if not _CANDADO.acquire(timeout=espera_s):
        raise TimeoutError("cerebro_cli: otra llamada sigue en curso")
    try:
        from ..bots.bitacora import _bloqueo
        with _bloqueo(CANDADO_ARCHIVO, espera_s=espera_s):
            yield
    finally:
        _CANDADO.release()


def comando(exe: str, sistema: str, session_id: str | None = None, modelo: str | None = None, effort: str | None = None,
            persistir: bool = False) -> list[str]:
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--append-system-prompt", sistema]
    if session_id:
        cmd += ["--resume", session_id]
    if modelo:
        cmd += ["--model", modelo]
    if effort:
        cmd += ["--effort", effort]
    cmd += ["--tools", "", "--strict-mcp-config"]
    if not persistir and not session_id:
        cmd += ["--no-session-persistence"]
    return cmd


def interpretar(lineas) -> Respuesta:
    """Eventos stream-json → Respuesta. `lineas` es un iterable de str."""
    r = Respuesta()
    for ln in lineas:
        ln = ln.strip()
        if not ln:
            continue
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        tipo = ev.get("type")
        if tipo == "system" and ev.get("session_id"):
            r.session_id = ev["session_id"]
            r.fuente_clave = ev.get("apiKeySource", r.fuente_clave)
            r.modelo = ev.get("model", r.modelo)
        elif tipo == "result":
            r.session_id = ev.get("session_id") or r.session_id
            r.usage = ev.get("usage") or {}
            r.costo_referencia_usd = ev.get("total_cost_usd")
            if ev.get("is_error") or ev.get("subtype") != "success":
                r.ok = False
                r.error = f"{ev.get('subtype')}: {str(ev.get('result') or ev.get('errors') or '')[:300]}"
            else:
                r.ok = True
                r.texto = str(ev.get("result") or "").strip()
    if not r.ok and r.error is None:
        r.error = "la CLI terminó sin evento result"
    return r


def preguntar(texto: str, sistema: str, session_id: str | None = None, modelo: str | None = None, effort: str | None = None,
              timeout_s: float = 180.0, exe: str | None = None, persistir: bool = False, cwd: Path | None = None,
              _popen=subprocess.Popen) -> Respuesta:
    exe = exe or ejecutable()
    if not exe:
        return Respuesta(error="no encuentro la CLI de Claude Code (claude en el PATH, ~/.local/bin/claude.exe o la extensión de VS Code)")
    cmd = comando(exe, sistema, session_id, modelo, effort, persistir)
    env = os.environ.copy()
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        env.pop(k, None)                       # que la CLI use la sesión del plan Max, nunca la API key
    cwd = Path(cwd) if cwd else DIRECTORIO_TRABAJO
    cwd.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    try:
        with _candado(espera_s=timeout_s):
            p = _popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(cwd), env=env,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            matado = {"si": False}

            def matar():
                matado["si"] = True
                with contextlib.suppress(Exception):
                    p.kill()

            reloj = threading.Timer(timeout_s, matar)
            reloj.start()
            errores: list[bytes] = []
            lector = threading.Thread(target=lambda: errores.append(p.stderr.read() if p.stderr else b""), daemon=True)
            lector.start()
            try:
                with contextlib.suppress(BrokenPipeError, OSError):
                    p.stdin.write(texto.encode("utf-8"))
                    p.stdin.close()
                lineas = (b.decode("utf-8", errors="replace") for b in iter(p.stdout.readline, b""))
                r = interpretar(lineas)
                p.wait(timeout=10)
                lector.join(timeout=5)
                err = b"".join(errores).decode("utf-8", errors="replace").strip()
            finally:
                reloj.cancel()
    except TimeoutError as e:
        return Respuesta(error=str(e), duracion_s=time.monotonic() - t0)
    r.duracion_s = time.monotonic() - t0
    if matado["si"]:
        r.ok, r.texto, r.error = False, "", f"timeout de {timeout_s:.0f} s: proceso terminado"
    elif not r.ok and err:
        r.error = (r.error or "") + f" · stderr: {err[:300]}"
    if not r.ok:
        log.warning(f"cerebro_cli: {r.error}")
    return r
