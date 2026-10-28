"""Hermes como aplicación (acceso directo «Hermes»). Sin consola: la salida va a output/agente/app.log.

Si la interfaz (http://127.0.0.1:8791) no responde, la lanza en segundo plano; salvo --sin-orbe, abre el orbe
(orbe/HermesOrbe.exe, lo compila si falta). Termina enseguida. El orbe usa --sin-orbe para Despertar/Arrancar.
"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
os.chdir(RAIZ)
sys.path.insert(0, str(RAIZ))
log = RAIZ / "output" / "agente" / "app.log"
log.parent.mkdir(parents=True, exist_ok=True)
flujo = open(log, "a", encoding="utf-8", buffering=1)
if sys.stdout is None:
    sys.stdout = flujo
if sys.stderr is None:
    sys.stderr = flujo

from hermes.app import main  # noqa: E402

raise SystemExit(main(None, sin_orbe="--sin-orbe" in sys.argv[1:]))
