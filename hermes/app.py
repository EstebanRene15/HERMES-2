"""
Hermes — app.py
Hermes como aplicación (acceso directo «Hermes», scripts/hermes_app.pyw, `hermes app` y `hermes orbe`):

  1. si la interfaz no responde en http://127.0.0.1:8791/ (GET con timeout de 1 s), la lanza en segundo plano
     (python.exe -X utf8 -m hermes.cli interfaz, sin ventana, salida a output/agente/interfaz.log). La interfaz
     es "el agente" del orbe: al arrancar lanza el gestor (y el gestor, los bots) si no está vivo.
  2. salvo --sin-orbe, abre orbe/HermesOrbe.exe --url http://127.0.0.1:8791 (si el .exe no existe, lo compila
     antes con orbe/compilar.ps1).
  3. termina enseguida. Cerrar el orbe no detiene nada; "Hibernar" (menú del orbe) detiene todo.

El orbe usa `--sin-orbe` para "Despertar"/"Arrancar" (ya está abierto: solo hace falta la interfaz).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from .config import RAIZ

PUERTO = 8791


def url_interfaz(puerto: int = PUERTO) -> str:
    return f"http://127.0.0.1:{int(puerto)}"


def _python_consola() -> Path:
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        py = py.with_name("python.exe")
    return py


def _flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def gestor_vivo(raiz: Path = RAIZ, viejo_s: float = 180.0) -> bool:
    try:
        e = json.loads((raiz / "output" / "gestor" / "estado.json").read_text(encoding="utf-8"))
        return time.time() - float(e.get("escrito_epoch", 0)) <= viejo_s
    except (OSError, ValueError):
        return False


def lanzar_gestor(raiz: Path = RAIZ) -> subprocess.Popen:
    log = raiz / "output" / "agente" / "gestor.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen([str(_python_consola()), "-X", "utf8", "-m", "hermes.cli", "gestor"], cwd=str(raiz),
                            stdout=open(log, "a", encoding="utf-8"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=_flags(), close_fds=True)


def interfaz_viva(url: str = url_interfaz(), timeout: float = 1.0) -> bool:
    """GET / sin proxy: True si la interfaz de Hermes responde con su página (la del token)."""
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with abridor.open(url.rstrip("/") + "/", timeout=timeout) as r:
            return r.status == 200 and b"const TOKEN" in r.read(4096)
    except (OSError, ValueError):
        return False


def lanzar_interfaz(raiz: Path = RAIZ) -> subprocess.Popen:
    log = raiz / "output" / "agente" / "interfaz.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", HERMES_INTERFAZ_LOG="stdout")   # el log ya va a interfaz.log
    return subprocess.Popen([str(_python_consola()), "-X", "utf8", "-m", "hermes.cli", "interfaz"], cwd=str(raiz),
                            stdout=open(log, "a", encoding="utf-8"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=_flags(), close_fds=True, env=env)


def exe_orbe(raiz: Path = RAIZ) -> Path:
    return raiz / "orbe" / "HermesOrbe.exe"


def compilar_orbe(raiz: Path = RAIZ, timeout_s: float = 180.0) -> bool:
    """orbe/compilar.ps1 (csc.exe de Windows, sin descargas). True si quedó el .exe."""
    script = raiz / "orbe" / "compilar.ps1"
    if not script.exists():
        print(f"falta {script}: no puedo compilar el orbe", file=sys.stderr)
        return False
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                           cwd=str(raiz), capture_output=True, text=True, timeout=timeout_s,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            print(f"compilar.ps1 terminó con {r.returncode}: {(r.stdout or '')[-800:]} {(r.stderr or '')[-800:]}", file=sys.stderr)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"no pude compilar el orbe: {e}", file=sys.stderr)
    return exe_orbe(raiz).exists()


def abrir_orbe(raiz: Path = RAIZ, url: str = url_interfaz()) -> subprocess.Popen | None:
    exe = exe_orbe(raiz)
    if not exe.exists() and not compilar_orbe(raiz):
        return None
    return subprocess.Popen([str(exe), "--url", url], cwd=str(raiz), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, close_fds=True)


def main(c=None, sin_orbe: bool = False, raiz: Path = RAIZ) -> int:
    puerto = PUERTO
    try:
        if c is None:
            from .config import cfg
            c = cfg()
        puerto = int(dict(c.raw.get("interfaz", {})).get("puerto", PUERTO))
    except Exception:  # noqa: BLE001 — sin config se usa el puerto de siempre
        pass
    url = url_interfaz(puerto)
    if not interfaz_viva(url):
        lanzar_interfaz(raiz)
    if not sin_orbe and abrir_orbe(raiz, url) is None:
        return 1
    return 0
