"""
Hermes — ejecucion/seleccion.py
Qué celdas (estrategia × contrato × clasificador) opera el agente cuando la cartera
es "auto". Lee TODAS las validaciones archivadas en output/*/validaciones.json y, por
contrato, ordena por evidencia:

  1. veredicto PASA (base y estrés) → candidata de pleno derecho (modo `senal` la ejecuta)
  2. si ninguna pasa: candidata de tubería = expectancy > 0 en base Y estrés, n ≥ 200,
     ordenada por p corregido ascendente y expectancy descendente
  3. clasificador `gmm` se excluye en vivo: no hay ajuste por pliegue en tiempo real
  4. estrategias que el motor no define (ESTRATEGIAS) se excluyen

El ranking completo se imprime y va al journal: Esteban ve por qué se eligió cada una
y que ninguna tiene p < 0.05. Esto NO cambia la puerta de Fase 1: una candidata de
tubería opera en modo `tuberia` (tamaño por riesgo, etiquetada como no-edge).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..config import RAIZ
from ..core.strategies import ESTRATEGIAS


@dataclass
class Celda:
    contrato: str
    clasif: str
    estrategia: str
    n: int
    exp_base: float
    exp_estres: float
    p_base: float
    p_estres: float
    veredicto: str
    params: dict
    corrida: str
    sesion: str = "ny"         # Fase 1d: londres / asia corren con el reloj desplazado; en vivo solo ny
    motivo: str = ""           # por qué está o no está entre las candidatas

    @property
    def pasa(self) -> bool:
        return self.veredicto == "PASA"

    @property
    def candidata_tuberia(self) -> bool:
        return self.n >= 200 and self.exp_base > 0 and self.exp_estres > 0

    @property
    def clave(self) -> str:
        return f"{self.contrato}_{self.clasif}_{self.estrategia}"

    def fila(self) -> str:
        return (f"{self.estrategia:<18} {self.contrato:<4} {self.clasif:<8} n={self.n:<5} exp={self.exp_base:+.4f}R "
                f"estrés={self.exp_estres:+.4f}R p={self.p_base:.4f} {self.veredicto:<8} {self.motivo}")


def leer_celdas(raiz_output: Path | None = None) -> list[Celda]:
    raiz = Path(raiz_output) if raiz_output else RAIZ / "output"
    out: list[Celda] = []
    for f in sorted(raiz.glob("*/validaciones.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for ent in d.values():
            out.append(Celda(
                contrato=str(ent["contrato"]), clasif=str(ent["clasif"]), estrategia=str(ent["estrategia"]),
                n=int(ent.get("n") or 0), exp_base=float(ent.get("expectancy_R") or 0.0),
                exp_estres=float(ent.get("exp_R_estres") if ent.get("exp_R_estres") is not None else 0.0),
                p_base=float(ent.get("p_corregido") if ent.get("p_corregido") is not None else 1.0),
                p_estres=float(ent.get("p_corr_estres") if ent.get("p_corr_estres") is not None else 1.0),
                veredicto=str(ent.get("veredicto", "")), params=dict(ent.get("params") or {}),
                corrida=str(ent.get("corrida", f.parent.name)), sesion=str(ent.get("sesion", "ny")),
            ))
    return out


def seleccionar(celdas: list[Celda], contratos: tuple[str, ...] = ("MES", "MNQ"),
                sesion: str = "ny") -> tuple[dict[str, Celda], list[Celda]]:
    """Devuelve ({contrato: celda elegida}, ranking completo con motivo) para UNA sesión (v1.8: asia/londres/ny)."""
    elegidas: dict[str, Celda] = {}
    for c in celdas:
        if c.estrategia not in ESTRATEGIAS:
            c.motivo = "excluida: estrategia no definida en el motor"
        elif c.clasif == "gmm":
            c.motivo = "excluida: gmm no se opera en vivo"
        elif c.sesion != sesion:
            c.motivo = f"otra sesión ({c.sesion})"
        elif c.pasa:
            c.motivo = "PASA: candidata de pleno derecho"
        elif c.candidata_tuberia:
            c.motivo = "candidata de tubería (exp > 0 en base y estrés, n ≥ 200; p no significativo)"
        elif c.n < 200:
            c.motivo = "excluida: n < 200"
        else:
            c.motivo = "excluida: expectancy ≤ 0 en base o estrés"

    def orden(c: Celda):
        return (0 if c.pasa else 1, c.p_base, -c.exp_base)

    ranking = sorted(celdas, key=orden)
    for contrato in contratos:
        cands = [c for c in ranking if c.contrato == contrato and c.motivo.startswith(("PASA", "candidata"))]
        if cands:
            elegidas[contrato] = cands[0]
    return elegidas, ranking


def tabla(ranking: list[Celda], elegidas: dict[str, Celda], sesion: str | None = None) -> str:
    lineas = ["Ranking de celdas archivadas (output/*/validaciones.json)" + (f" · sesión {sesion}:" if sesion else ":")]
    for c in ranking:
        if sesion and c.sesion != sesion:
            continue
        marca = "→ " if any(e is c for e in elegidas.values()) else "  "
        lineas.append(marca + c.fila())
    if not any(c.motivo.startswith("PASA") for c in ranking):
        lineas.append("Ninguna celda operable pasa la puerta de Fase 1 (p corregido < 0.05): las elegidas son candidatas de tubería.")
    return "\n".join(lineas)
