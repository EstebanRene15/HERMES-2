"""
Hermes — hermes/manifiesto.py
Manifiesto de reproducibilidad: cada corrida escribe en su carpeta de salida
qué commit, qué datos (hash), qué parámetros, qué semillas y qué versión del
motor la produjeron. Sin manifiesto, un número en output/ no es evidencia.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import MOTOR_VERSION, __version__
from .config import RAIZ
from .log import ocultar_secretos


def sha256_archivo(path: Path | str, bloque: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(bloque), b""):
            h.update(chunk)
    return h.hexdigest()


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True, timeout=10)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def estado_git() -> dict[str, Any]:
    commit = _git("rev-parse", "HEAD")
    # "sucio" se refiere al CÓDIGO y la configuración: los resultados en output/ y
    # los datos en datos/ cambian con cada corrida y no cuentan.
    sucio = _git("status", "--porcelain", "--", ".", ":!output", ":!datos", ":!REPORTE_FASE1.md")
    return {"commit": commit, "sucio": bool(sucio) if sucio is not None else None,
            "rama": _git("rev-parse", "--abbrev-ref", "HEAD")}


def versiones_paquetes() -> dict[str, str]:
    import importlib.metadata as md
    out = {}
    for p in ("numpy", "pandas", "scipy", "scikit-learn", "pyarrow", "databento"):
        try:
            out[p] = md.version(p)
        except md.PackageNotFoundError:
            out[p] = "ausente"
    return out


def escribir(carpeta: Path | str, comando: str, parametros: dict[str, Any],
             datos: dict[str, Path | str] | None = None,
             semillas: dict[str, int] | None = None,
             extra: dict[str, Any] | None = None) -> Path:
    """Escribe `manifiesto.json` en `carpeta` y devuelve su ruta."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ahora = datetime.now(tz=ZoneInfo("America/New_York"))
    m: dict[str, Any] = {
        "hermes": __version__,
        "motor": MOTOR_VERSION,
        "comando": ocultar_secretos(comando),
        "fecha_et": ahora.isoformat(timespec="seconds"),
        "fecha_col": ahora.astimezone(ZoneInfo("America/Bogota")).isoformat(timespec="seconds"),
        "git": estado_git(),
        "python": sys.version.split()[0],
        "plataforma": platform.platform(),
        "paquetes": versiones_paquetes(),
        "parametros": parametros,
        "semillas": semillas or {},
        "datos": {},
    }
    for nombre, p in (datos or {}).items():
        p = Path(p)
        m["datos"][nombre] = {"ruta": str(p), "sha256": sha256_archivo(p) if p.exists() else None,
                              "bytes": p.stat().st_size if p.exists() else None}
    if extra:
        m["extra"] = extra
    out = carpeta / "manifiesto.json"
    out.write_text(json.dumps(m, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return out


def leer(carpeta: Path | str) -> dict[str, Any] | None:
    p = Path(carpeta) / "manifiesto.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
