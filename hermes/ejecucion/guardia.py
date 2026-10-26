"""
Hermes — ejecucion/guardia.py
Límites duros del agente demo. La guardia no opina: aplica reglas que ninguna
señal, modo ni vigilante puede relajar. Orden de evaluación, de más grave a menos:

  1. cuenta no demo            → abortar (desconectar, no operar)
  2. kill switch (archivo)     → cerrar todo y bloquear
  3. pérdida diaria alcanzada  → cerrar todo y bloquear el resto del día
  4. hora ≥ cierre forzado     → cerrar todo (nunca overnight)
  5. datos atrasados           → bloquear nuevas (no se opera a ciegas)
  6. fuera de la ventana       → bloquear nuevas
  7. tope de operaciones/día   → bloquear nuevas
  8. ya hay posición abierta   → bloquear nuevas (una a la vez, como el motor)
  9. spread por encima del máximo → bloquear nuevas
 10. contratos > máximo        → bloquear nuevas
 11. modo `senal` sin puerta superada → bloquear nuevas
 12. modo `observar`           → bloquear nuevas (nunca envía)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ..config import RAIZ

MODOS = ("observar", "senal", "tuberia")


@dataclass(frozen=True)
class Limites:
    max_contratos: int = 1
    max_operaciones_dia: int = 3
    max_perdida_diaria_usd: float = 150.0
    max_spread_ticks: float = 2.0
    ventana: tuple[str, str] = ("09:30", "15:30")
    cierre_forzado: str = "15:55"
    kill_switch: Path = RAIZ / "state" / "KILL_SWITCH"
    max_barras_sin_datos: int = 2
    max_slippage_real_ticks: float = 1.0
    solo_demo: bool = True

    @classmethod
    def desde_config(cls, demo_cfg) -> Limites:
        lim = demo_cfg["limites"]
        ks = Path(lim["kill_switch"])
        return cls(
            max_contratos=int(lim["max_contratos"]),
            max_operaciones_dia=int(lim["max_operaciones_dia"]),
            max_perdida_diaria_usd=float(lim["max_perdida_diaria_usd"]),
            max_spread_ticks=float(lim["max_spread_ticks"]),
            ventana=(str(lim["ventana"][0]), str(lim["ventana"][1])),
            cierre_forzado=str(lim["cierre_forzado"]),
            kill_switch=ks if ks.is_absolute() else RAIZ / ks,
            max_barras_sin_datos=int(lim["max_barras_sin_datos"]),
            max_slippage_real_ticks=float(lim.get("max_slippage_real_ticks", 1.0)),
            solo_demo=bool(demo_cfg["solo_demo"]),
        )


@dataclass
class Contexto:
    hora: pd.Timestamp                 # ET
    es_demo: bool
    modo: str
    pnl_dia: float = 0.0
    operaciones_dia: int = 0
    posiciones_abiertas: int = 0
    spread_ticks: float = 0.0
    contratos_pedidos: int = 0
    barras_sin_datos: int = 0
    puerta_aprobada: bool = False
    hay_senal: bool = False


@dataclass
class Decision:
    accion: str                        # operar | bloquear | cerrar_todo | abortar
    motivos: list[str] = field(default_factory=list)

    @property
    def permitido(self) -> bool:
        return self.accion == "operar"

    @property
    def cerrar(self) -> bool:
        return self.accion in ("cerrar_todo", "abortar")


def _min(h: str) -> int:
    hh, mm = h.split(":")
    return int(hh) * 60 + int(mm)


class Guardia:
    def __init__(self, limites: Limites):
        self.lim = limites
        self.bloqueado_hasta: pd.Timestamp | None = None    # bloqueo del resto del día

    def kill_switch_activo(self) -> bool:
        return self.lim.kill_switch.exists()

    def evaluar(self, c: Contexto) -> Decision:
        L = self.lim
        if c.modo not in MODOS:
            return Decision("abortar", [f"modo desconocido: {c.modo}"])
        if L.solo_demo and not c.es_demo:
            return Decision("abortar", ["la cuenta NO es demo: Hermes no opera (regla dura 1)"])
        if self.kill_switch_activo():
            return Decision("cerrar_todo", [f"kill switch activo ({L.kill_switch.name}): cerrar todo y no abrir"])
        if c.pnl_dia <= -L.max_perdida_diaria_usd:
            self.bloqueado_hasta = c.hora.normalize() + pd.Timedelta(days=1)
            return Decision("cerrar_todo", [f"pérdida diaria {c.pnl_dia:+.2f} USD alcanzó el límite (−{L.max_perdida_diaria_usd:.0f}): día cerrado"])
        m = c.hora.hour * 60 + c.hora.minute
        if m >= _min(L.cierre_forzado):
            return Decision("cerrar_todo", [f"hora {c.hora:%H:%M} ET ≥ cierre forzado {L.cierre_forzado}: nunca overnight"])

        motivos = []
        if self.bloqueado_hasta is not None and c.hora < self.bloqueado_hasta:
            motivos.append("día bloqueado por pérdida diaria")
        if c.barras_sin_datos > L.max_barras_sin_datos:
            motivos.append(f"datos atrasados {c.barras_sin_datos} barras (máx {L.max_barras_sin_datos}): no se opera a ciegas")
        if not (_min(L.ventana[0]) <= m <= _min(L.ventana[1])):
            motivos.append(f"fuera de la ventana {L.ventana[0]}–{L.ventana[1]} ET")
        if c.operaciones_dia >= L.max_operaciones_dia:
            motivos.append(f"tope de operaciones del día ({c.operaciones_dia}/{L.max_operaciones_dia})")
        if c.posiciones_abiertas >= 1:
            motivos.append("ya hay una posición abierta (una a la vez)")
        if c.spread_ticks > L.max_spread_ticks:
            motivos.append(f"spread {c.spread_ticks:.1f} ticks > máx {L.max_spread_ticks:.1f}")
        if c.contratos_pedidos > L.max_contratos:
            motivos.append(f"{c.contratos_pedidos} contratos > máx {L.max_contratos}")
        if c.modo == "observar":
            motivos.append("modo observar: nunca envía órdenes")
        if c.modo == "senal" and not c.puerta_aprobada:
            motivos.append("modo senal: la celda no tiene veredicto PASA archivado")
        if c.modo == "tuberia" and not c.es_demo:
            motivos.append("modo tuberia solo en demo")
        return Decision("bloquear" if motivos else "operar", motivos)
