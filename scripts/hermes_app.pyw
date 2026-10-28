"""Hermes como aplicación (lo abre el acceso directo «Hermes»). Sin consola: la salida va a output/agente/app.log."""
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

from hermes.cli import main  # noqa: E402

raise SystemExit(main(["app"]))
