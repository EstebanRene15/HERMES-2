"""
Hermes — ejecucion/guardia.py
Límites duros del agente. La guardia no opina: aplica reglas que ninguna
señal, modo ni vigilante puede relajar. Orden de evaluación, de más grave a menos:

  1. kill switch (archivo)         → cerrar todo y bloquear
  2. pérdida total (piso de cuenta) → cerrar todo y bloquear hasta decisión de Esteban
  3. pérdida diaria alcanzada      → cerrar todo y bloquear el resto del día
  4. hora ≥ cierre forzado         → cerrar todo (nunca overnight)
  5. pausa (archivo)               → bloquear nuevas (lo abierto sigue con su stop/objetivo)
  6. broker no operable            → bloquear nuevas (símbolo deshabilitado, Algo Trading apagado)
  7. datos atrasados               → bloquear nuevas (no se opera a ciegas)
  8. fuera de la ventana           → bloquear nuevas
  9. tope de operaciones/día       → bloquear nuevas
 10. ya hay posición en el símbolo → bloquear nuevas (una a la vez por símbolo, como el motor)
 11. tope de posiciones en cuenta  → bloquear nuevas
 12. spread por encima del máximo  → bloquear nuevas
 13. volumen > máximo o = 0        → bloquear nuevas
 14. modo `senal` sin puerta superada → bloquear nuevas
 15. modo `observar`               → bloquear nuevas (nunca envía)

El tipo de cuenta (demo o real) no es un criterio: lo decide Esteban (rules-changed 2026-10-26).
Los números viven en [agente.limites] de hermes.toml; cambiarlos es cambio de reglas (regla 7).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ..config import RAIZ

MODOS = ("observar", "senal", "tuberia")


def _ruta(valor: str) -> Path:
    p = Path(valor)
    return p if p.is_absolute() else RAIZ / p


@dataclass(frozen=True)
class Limites:
    riesgo_por_operacion_usd: float = 250.0
    max_perdida_diaria_usd: float = 1000.0
    max_perdida_total_usd: float = 5000.0
    balance_referencia: float = 100_000.0
    max_volumen: float = 10.0
    max_operaciones_dia: int = 4
    max_posiciones_cuenta: int = 2
    max_spread_ticks: float = 4.0
    ventana: tuple[str, str] = ("09:30", "15:30")
    cierre_forzado: str = "15:55"
    kill_switch: Path = RAIZ / "state" / "KILL_SWITCH"
    pausa: Path = RAIZ / "state" / "PAUSA"
    max_barras_sin_datos: int = 2
    max_slippage_real_ticks: float = 1.0

    @property
    def piso_cuenta(self) -> float:
        return self.balance_referencia - self.max_perdida_total_usd

    @classmethod
    def desde_config(cls, agente_cfg) -> Limites:
        lim = agente_cfg["limites"]
        return cls(
            riesgo_por_operacion_usd=float(lim["riesgo_por_operacion_usd"]),
            max_perdida_diaria_usd=float(lim["max_perdida_diaria_usd"]),
            max_perdida_total_usd=float(lim["max_perdida_total_usd"]),
            balance_referencia=float(agente_cfg.get("balance_referencia", 100_000.0)),
            max_volumen=float(lim["max_volumen"]),
            max_operaciones_dia=int(lim["max_operaciones_dia"]),
            max_posiciones_cuenta=int(lim.get("max_posiciones_cuenta", 2)),
            max_spread_ticks=float(lim["max_spread_ticks"]),
            ventana=(str(lim["ventana"][0]), str(lim["ventana"][1])),
            cierre_forzado=str(lim["cierre_forzado"]),
            kill_switch=_ruta(lim["kill_switch"]),
            pausa=_ruta(lim.get("pausa", "state/PAUSA")),
            max_barras_sin_datos=int(lim["max_barras_sin_datos"]),
            max_slippage_real_ticks=float(lim.get("max_slippage_real_ticks", 1.0)),
        )


@dataclass
class Contexto:
    hora: pd.Timestamp                 # ET
    modo: str
    es_demo: bool = True               # informativo: no bloquea
    pnl_dia: float = 0.0               # de TODA la cuenta (todas las estrategias de Hermes)
    equity: float = 100_000.0
    operaciones_dia: int = 0
    posiciones_simbolo: int = 0
    posiciones_cuenta: int = 0
    spread_ticks: float = 0.0
    volumen_pedido: float = 0.0
    barras_sin_datos: int = 0
    puerta_aprobada: bool = False
    hay_senal: bool = False
    operable: bool = True
    algo_trading: bool = True
    max_spread_ticks: float | None = None   # tope por contrato ([agente.spread_max_ticks]); None → el general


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
        self.piso_tocado: bool = False                      # pérdida total: requiere decisión humana

    def kill_switch_activo(self) -> bool:
        return self.lim.kill_switch.exists()

    def pausa_activa(self) -> bool:
        return self.lim.pausa.exists()

    def evaluar(self, c: Contexto) -> Decision:
        L = self.lim
        if c.modo not in MODOS:
            return Decision("abortar", [f"modo desconocido: {c.modo}"])
        if self.kill_switch_activo():
            return Decision("cerrar_todo", [f"kill switch activo ({L.kill_switch.name}): cerrar todo y no abrir"])
        if c.equity <= L.piso_cuenta or self.piso_tocado:
            self.piso_tocado = True
            return Decision("cerrar_todo", [f"equity {c.equity:,.0f} ≤ piso de cuenta {L.piso_cuenta:,.0f} "
                                            f"(−{L.max_perdida_total_usd:,.0f} desde {L.balance_referencia:,.0f}): "
                                            "Hermes se detiene hasta decisión de Esteban"])
        if c.pnl_dia <= -L.max_perdida_diaria_usd:
            self.bloqueado_hasta = c.hora.normalize() + pd.Timedelta(days=1)
            return Decision("cerrar_todo", [f"pérdida diaria {c.pnl_dia:+.2f} USD alcanzó el límite (−{L.max_perdida_diaria_usd:,.0f}): día cerrado"])
        m = c.hora.hour * 60 + c.hora.minute
        if m >= _min(L.cierre_forzado):
            return Decision("cerrar_todo", [f"hora {c.hora:%H:%M} ET ≥ cierre forzado {L.cierre_forzado}: nunca overnight"])

        motivos = []
        if self.pausa_activa():
            motivos.append(f"pausa activa ({L.pausa.name}): no se abren posiciones")
        if self.bloqueado_hasta is not None and c.hora < self.bloqueado_hasta:
            motivos.append("día bloqueado por pérdida diaria")
        if not c.algo_trading:
            motivos.append("Algo Trading desactivado en el terminal MT5")
        if not c.operable:
            motivos.append("símbolo no operable en este broker")
        if c.barras_sin_datos > L.max_barras_sin_datos:
            motivos.append(f"datos atrasados {c.barras_sin_datos} barras (máx {L.max_barras_sin_datos}): no se opera a ciegas")
        if not (_min(L.ventana[0]) <= m <= _min(L.ventana[1])):
            motivos.append(f"fuera de la ventana {L.ventana[0]}–{L.ventana[1]} ET")
        if c.operaciones_dia >= L.max_operaciones_dia:
            motivos.append(f"tope de operaciones del día ({c.operaciones_dia}/{L.max_operaciones_dia})")
        if c.posiciones_simbolo >= 1:
            motivos.append("ya hay una posición en este símbolo (una a la vez)")
        if c.posiciones_cuenta >= L.max_posiciones_cuenta:
            motivos.append(f"tope de posiciones en la cuenta ({c.posiciones_cuenta}/{L.max_posiciones_cuenta})")
        tope_spread = L.max_spread_ticks if c.max_spread_ticks is None else c.max_spread_ticks
        if c.spread_ticks > tope_spread:
            motivos.append(f"spread {c.spread_ticks:.1f} ticks > máx {tope_spread:.1f}")
        if c.hay_senal and c.volumen_pedido <= 0:
            motivos.append("volumen 0: el riesgo por operación no alcanza para el volumen mínimo del símbolo")
        if c.volumen_pedido > L.max_volumen:
            motivos.append(f"volumen {c.volumen_pedido:g} > máx {L.max_volumen:g}")
        if c.modo == "observar":
            motivos.append("modo observar: nunca envía órdenes")
        if c.modo == "senal" and not c.puerta_aprobada:
            motivos.append("modo senal: la celda no tiene veredicto PASA archivado")
        return Decision("bloquear" if motivos else "operar", motivos)
