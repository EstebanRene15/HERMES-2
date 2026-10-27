"""
Hermes — ejecucion/journal.py
Registro JSONL de la sesión del agente: señales, decisiones, órdenes, fills, cierres y
pensamientos del vigilante. Un archivo por día en output/agente/<fecha>/.

Los trades cerrados se escriben con los campos del esquema de references/journal-schema.md
más `modo` (observar/senal/tuberia): lo que se opere en `tuberia` no es evidencia de edge.
"""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from ..config import RAIZ
from ..log import COL, ET, ocultar_secretos


def _json(o):
    if is_dataclass(o):
        return asdict(o)
    if isinstance(o, (pd.Timestamp, datetime)):
        return o.isoformat()
    if isinstance(o, Path):
        return str(o)
    if hasattr(o, "item"):
        return o.item()
    return str(o)


class Journal:
    def __init__(self, raiz: Path | None = None, etiqueta: str = "agente"):
        self.raiz = Path(raiz) if raiz else RAIZ / "output" / "agente"
        self.etiqueta = etiqueta
        self._fecha: str | None = None
        self.carpeta: Path | None = None

    def _abrir(self, hora: pd.Timestamp) -> Path:
        fecha = fecha_operativa(hora)
        if fecha != self._fecha:
            self._fecha = fecha
            self.carpeta = self.raiz / fecha
            self.carpeta.mkdir(parents=True, exist_ok=True)
        return self.carpeta

    def escribir(self, archivo: str, hora: pd.Timestamp, **campos) -> dict:
        carpeta = self._abrir(hora)
        fila = {"hora_et": f"{hora:%Y-%m-%d %H:%M:%S}", "hora_col": f"{hora.tz_convert(COL):%H:%M}", **campos}
        linea = ocultar_secretos(json.dumps(fila, ensure_ascii=False, default=_json))
        with open(carpeta / archivo, "a", encoding="utf-8") as f:
            f.write(linea + "\n")
        return fila

    # atajos ----------------------------------------------------------------
    def evento(self, hora, tipo: str, **campos) -> dict:
        return self.escribir("eventos.jsonl", hora, tipo=tipo, **campos)

    def pensamiento(self, hora, veredicto, **campos) -> dict:
        return self.escribir("vigilia.jsonl", hora, accion=veredicto.accion, resumen=veredicto.resumen,
                             observaciones=[asdict(o) for o in veredicto.observaciones], **campos)

    def trade(self, hora, t, modo: str, setup: str, regimen: str, stop_inicial: float, objetivo: float,
              riesgo_usd: float) -> dict:
        r = (t.pnl / riesgo_usd) if riesgo_usd else None
        return self.escribir("trades.jsonl", hora,
                             trade_id=t.ticket, fecha=f"{t.hora_entrada:%Y-%m-%d}",
                             hora_entrada=f"{t.hora_entrada.tz_convert(COL):%H:%M}",
                             hora_salida=f"{t.hora_salida.tz_convert(COL):%H:%M}",
                             instrumento=t.simbolo, direccion="long" if t.direccion > 0 else "short",
                             contratos=t.volumen, precio_entrada=t.entrada, precio_salida=t.salida,
                             stop_inicial=stop_inicial, objetivo=objetivo, pnl_neto=t.pnl,
                             r_multiplo=r, setup=setup, regimen=regimen, en_plan=True,
                             tamano_autorizado=True,
                             salida_por_regla=t.motivo in ("stop", "objetivo", "tiempo", "cierre_forzado"),
                             motivo_salida=t.motivo, slippage_pts=t.slippage_pts, modo=modo,
                             evidencia_de_edge=(modo == "senal"))

    @staticmethod
    def leer(carpeta: Path, archivo: str) -> list[dict]:
        p = Path(carpeta) / archivo
        if not p.exists():
            return []
        return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def fecha_operativa(hora: pd.Timestamp) -> str:
    """Día de Globex: de 18:00 a 18:00 ET. La sesión de Asia de esta noche cuenta para mañana."""
    return f"{(pd.Timestamp(hora) + pd.Timedelta(hours=6)):%Y-%m-%d}"


def ahora_et() -> pd.Timestamp:
    return pd.Timestamp.now(tz=ET)
