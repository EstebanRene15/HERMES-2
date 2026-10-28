"""
Hermes — app.py
`hermes app` (lo abre el acceso directo «Hermes» del escritorio y de la barra de tareas, con pythonw: sin consola):

  1. una sola instancia (mutex de Windows "Hermes.App"): si ya está abierta, no abre otra.
  2. si Hermes gestor no está escribiendo estado (> 3 min), lo lanza en segundo plano; el gestor lanza los bots.
     Cerrar el orbe NO detiene al gestor: los bots siguen bajo su vigilancia (se detiene desde el menú del orbe).
  3. abre el orbe (estado, chat, voz, control).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from .config import RAIZ


def _instancia_unica(nombre: str = "Hermes.App"):
    if sys.platform != "win32":
        return True
    import ctypes
    k32 = ctypes.windll.kernel32
    h = k32.CreateMutexW(None, False, nombre)
    if k32.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
        return None
    return h


def gestor_vivo(raiz: Path = RAIZ, viejo_s: float = 180.0) -> bool:
    try:
        e = json.loads((raiz / "output" / "gestor" / "estado.json").read_text(encoding="utf-8"))
        return time.time() - float(e.get("escrito_epoch", 0)) <= viejo_s
    except (OSError, ValueError):
        return False


def lanzar_gestor(raiz: Path = RAIZ) -> subprocess.Popen:
    log = raiz / "output" / "agente" / "gestor.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        py = py.with_name("python.exe")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen([str(py), "-X", "utf8", "-m", "hermes.cli", "gestor"], cwd=str(raiz),
                            stdout=open(log, "a", encoding="utf-8"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=flags, close_fds=True)


def main(c) -> int:
    mutex = _instancia_unica()
    if mutex is None:
        return 0
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Hermes.App")
    if not gestor_vivo():
        lanzar_gestor()
    from .ejecucion.orbe import lanzar
    return lanzar(c, None, None)
