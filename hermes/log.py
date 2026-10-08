"""
Hermes — hermes/log.py
Logging estructurado: una línea por evento, con hora ET y Colombia.

Nunca se registran secretos. `ocultar_secretos` enmascara cualquier valor que
parezca una API key de Databento (prefijo `db-`) antes de escribirlo.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_PATRON_SECRETO = re.compile(r"db-[A-Za-z0-9]{8,}")
ET = ZoneInfo("America/New_York")
COL = ZoneInfo("America/Bogota")


def ocultar_secretos(texto: str) -> str:
    return _PATRON_SECRETO.sub("db-****", texto)


class _Formato(logging.Formatter):
    """`HH:MM ET (HH:MM COL) NIVEL modulo: mensaje`, con secretos enmascarados."""

    def format(self, record: logging.LogRecord) -> str:
        ahora = datetime.now(tz=ET)
        hora = f"{ahora:%H:%M:%S} ET ({ahora.astimezone(COL):%H:%M} COL)"
        msg = ocultar_secretos(record.getMessage())
        extra = getattr(record, "datos", None)
        if extra:
            msg += " " + ocultar_secretos(json.dumps(extra, ensure_ascii=False, default=str))
        return f"{hora} {record.levelname:<7} {record.name}: {msg}"


class _StdoutHandler(logging.StreamHandler):
    """Escribe siempre en el sys.stdout VIGENTE (pytest y redirecciones lo reemplazan)."""

    def __init__(self):
        super().__init__(sys.stdout)

    @property
    def stream(self):
        return sys.stdout

    @stream.setter
    def stream(self, valor):
        pass


def configurar(nivel: int = logging.INFO, archivo: Path | None = None) -> logging.Logger:
    """Configura el logger raíz 'hermes' (consola y, opcionalmente, archivo)."""
    log = logging.getLogger("hermes")
    log.setLevel(nivel)
    log.handlers.clear()
    h = _StdoutHandler()
    h.setFormatter(_Formato())
    log.addHandler(h)
    if archivo is not None:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(archivo, encoding="utf-8")
        fh.setFormatter(_Formato())
        log.addHandler(fh)
    log.propagate = False
    return log


def get(nombre: str) -> logging.Logger:
    log = logging.getLogger(f"hermes.{nombre}")
    if not logging.getLogger("hermes").handlers:
        configurar()
    return log
