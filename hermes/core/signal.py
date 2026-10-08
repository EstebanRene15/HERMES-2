"""
Hermes — core/signal.py
Generación de señales operativas.

Una señal sin tamaño calculado no es una señal, es un dibujo. Este módulo toma
la salida de la capa de estrategias y la convierte en una orden ejecutable con:

  entrada, stop, objetivo, R:R
  tamaño en contratos, calculado contra el colchón REAL de la cuenta
  chequeos de reglas de la firma antes de emitir
  estado de validación del setup, visible en la tarjeta

El sizing es el corazón. Se calcula como el mínimo entre tres restricciones:
presupuesto de riesgo por operación, distancia al piso de la firma, y lo que
queda del límite diario. La más restrictiva manda. Un tamaño que ignora el
piso es el mecanismo por el que una operación normal mata una cuenta.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime

import pandas as pd

from .engine import Signal
from .prop_sim import CONTRACTS, Contract, PropRules


def _envolver(txt: str, ancho: int, sangria: int = 11) -> list[str]:
    """Envuelve texto largo respetando la sangría de la etiqueta."""
    if len(txt) <= ancho:
        return [txt]
    palabras, lineas, act = txt.split(), [], ""
    pad = " " * sangria
    for w in palabras:
        cand = (act + " " + w).strip() if act else w
        if len(cand) > (ancho if not lineas else ancho - sangria):
            lineas.append(act if not lineas else pad + act)
            act = w
        else:
            act = cand
    if act:
        lineas.append(act if not lineas else pad + act)
    return lineas


# ------------------------------------------------------------- validación --
@dataclass
class Validacion:
    """Estado de validación del setup. Viaja pegado a cada señal."""
    setup: str
    n_oos: int = 0
    expectancy_R: float = 0.0
    p_corregido: float = 1.0
    fecha: str = ""
    MIN_N: int = 200
    MAX_P: float = 0.05
    veredicto: str = ""        # "PASA" / "NO PASA" según fase1 (base Y estrés); "" = sin corrida
    corrida: str = ""          # carpeta de output de donde salió la validación

    @property
    def aprobada(self) -> bool:
        """
        Aprobada SOLO si hay una corrida archivada (`corrida`) cuyo veredicto es
        PASA (base y estrés) y los umbrales se cumplen. Sin corrida no hay
        aprobación, aunque los números sueltos pasen (auditoría de pruebas 2026-10-08).
        """
        umbrales = (self.n_oos >= self.MIN_N and self.expectancy_R > 0
                    and self.p_corregido < self.MAX_P)
        return bool(self.corrida) and self.veredicto == "PASA" and umbrales

    def linea(self) -> str:
        if self.aprobada:
            return (f"✓ PUERTA PASA  ·  n={self.n_oos}  exp={self.expectancy_R:+.3f}R  "
                    f"p={self.p_corregido:.4f}")
        faltas = []
        if not self.corrida:
            faltas.append("sin corrida vigente")
        if self.n_oos < self.MIN_N:
            faltas.append(f"n={self.n_oos} (mín {self.MIN_N})")
        if self.expectancy_R <= 0:
            faltas.append(f"exp={self.expectancy_R:+.3f}R")
        if self.p_corregido >= self.MAX_P:
            faltas.append(f"p={self.p_corregido:.4f} (máx {self.MAX_P})")
        if self.veredicto == "NO PASA" and not faltas:
            faltas.append("no pasa en estrés")
        return "✗ PUERTA NO PASA  ·  " + "  ·  ".join(faltas)

    @classmethod
    def desde_metricas(cls, setup: str, m: dict) -> Validacion:
        return cls(setup=setup, n_oos=int(m.get("n", 0)),
                   expectancy_R=float(m.get("expectancy_R", 0.0)),
                   p_corregido=float(m.get("p_corregido", 1.0)),
                   fecha=datetime.now().strftime("%Y-%m-%d"))


# ----------------------------------------------------------- estado cuenta --
@dataclass
class EstadoCuenta:
    reglas: PropRules
    balance: float
    piso: float | None = None          # None → se toma el piso inicial
    pnl_dia: float = 0.0
    operaciones_dia: int = 0
    max_operaciones_dia: int = 4

    def __post_init__(self):
        if self.piso is None:
            self.piso = self.reglas.floor_inicial()

    @property
    def colchon(self) -> float:
        """Dólares reales entre el balance y la liquidación."""
        return max(0.0, self.balance - self.piso)

    @property
    def diario_restante(self) -> float | None:
        if self.reglas.daily_loss_limit is None:
            return None
        return max(0.0, self.reglas.daily_loss_limit + min(0.0, self.pnl_dia))


@dataclass
class PresupuestoRiesgo:
    """Cuánto se puede arriesgar en UNA operación."""
    pct_colchon: float = 0.10       # máx 10% del colchón por trade
    max_usd: float = 150.0          # tope duro en dólares
    max_contratos: int = 10
    usar_pct_colchon_diario: float = 0.30   # máx 30% del colchón en el día


# ---------------------------------------------------------------- señal --
@dataclass
class SenalOperativa:
    id: str
    timestamp: str
    simbolo: str
    direccion: str
    setup: str
    regimen: str

    entrada: float
    stop: float
    objetivo: float
    tipo_orden: str

    pts_riesgo: float
    pts_objetivo: float
    ticks_riesgo: float
    ticks_objetivo: float
    rr: float

    contratos: int
    limitante: str
    riesgo_usd: float
    objetivo_usd: float
    pct_colchon: float

    balance: float
    piso: float
    colchon: float
    pnl_dia: float

    validacion: str
    aprobada: bool
    invalidacion: list[str] = field(default_factory=list)
    expira: str = ""
    avisos: list[str] = field(default_factory=list)
    ejecutable: bool = True
    motivo_bloqueo: str = ""

    # ------------------------------------------------------------ salida --
    def tarjeta(self, W: int = 64) -> str:
        """Tarjeta de señal alineada a ancho fijo."""
        def fila(txt: str = "") -> str:
            for chunk in _envolver(txt, W - 2):
                yield "║ " + chunk.ljust(W - 2) + "║"

        top, mid, sep = f"╔{'═'*W}╗", f"╠{'═'*W}╣", f"╟{'─'*W}╢"
        flecha = "▲ LARGO " if self.direccion == "long" else "▼ CORTO "

        L = [top]
        L += list(fila(f"HERMES · SEÑAL {self.id}".ljust(W - 20) + self.timestamp))
        L.append(mid)
        L += list(fila(f"{self.simbolo}  ·  {flecha} ·  {self.setup}  ·  {self.regimen}"))
        L.append(sep)
        L += list(fila(f"ENTRADA    {self.entrada:>10.2f}   {self.tipo_orden}"))
        L += list(fila(f"STOP       {self.stop:>10.2f}   {-self.pts_riesgo:+.2f} pts"
                       f"  ·  {self.ticks_riesgo:.0f} ticks"))
        L += list(fila(f"OBJETIVO   {self.objetivo:>10.2f}   {self.pts_objetivo:+.2f} pts"
                       f"  ·  {self.ticks_objetivo:.0f} ticks"))
        L += list(fila(f"R:R        1 : {self.rr:.2f}"))
        L.append(sep)

        if self.ejecutable:
            L += list(fila(f"TAMAÑO     {self.contratos} contrato(s)   ← {self.limitante}"))
            L += list(fila(f"RIESGO     ${self.riesgo_usd:,.2f}   "
                           f"({self.pct_colchon:.1%} del colchón)"))
            L += list(fila(f"GANANCIA   ${self.objetivo_usd:,.2f}"))
        else:
            L += list(fila(f"✗ NO EJECUTABLE — {self.motivo_bloqueo}"))

        L.append(sep)
        L += list(fila(f"CUENTA     ${self.balance:,.0f}  ·  piso ${self.piso:,.0f}"
                       f"  ·  colchón ${self.colchon:,.0f}"))
        L += list(fila(f"DÍA        P&L ${self.pnl_dia:+,.2f}"))
        L.append(sep)
        L += list(fila(f"VALIDACIÓN {self.validacion}"))

        if self.invalidacion:
            L.append(sep)
            for i, inv in enumerate(self.invalidacion):
                L += list(fila(("INVALIDA   " if i == 0 else "           ") + inv))
        if self.expira:
            L += list(fila(f"EXPIRA     {self.expira}"))
        if self.avisos:
            L.append(sep)
            for av in self.avisos:
                L += list(fila("⚠ " + av))
        L.append(f"╚{'═'*W}╝")
        return "\n".join(L)

    def json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    def fila_journal(self) -> dict:
        """Fila lista para el journal, con los campos del esquema."""
        return {
            "trade_id": self.id, "fecha": self.timestamp[:10],
            "hora_entrada": self.timestamp[11:], "instrumento": self.simbolo,
            "direccion": self.direccion, "contratos": self.contratos,
            "precio_entrada": self.entrada, "stop_inicial": self.stop,
            "objetivo": self.objetivo, "setup": self.setup,
            "regimen": self.regimen, "en_plan": True,
            "tamano_autorizado": self.ejecutable,
        }


# ------------------------------------------------------------- generación --
def _sizing(pts_riesgo: float, contrato: Contract, cuenta: EstadoCuenta,
            pres: PresupuestoRiesgo) -> tuple[int, str, float]:
    """Devuelve (contratos, restricción que mandó, riesgo en USD)."""
    riesgo_1 = pts_riesgo * contrato.point_value
    if riesgo_1 <= 0:
        return 0, "stop inválido", 0.0

    cands = {
        "presupuesto de riesgo": pres.max_usd,
        "% del colchón": cuenta.colchon * pres.pct_colchon,
    }
    if cuenta.diario_restante is not None:
        cands["límite diario restante"] = cuenta.diario_restante * 0.5

    limitante = min(cands, key=cands.get)
    presupuesto = cands[limitante]

    n = int(math.floor(presupuesto / riesgo_1))
    if n > pres.max_contratos:
        n, limitante = pres.max_contratos, "tope de contratos"
    return max(0, n), limitante, n * riesgo_1


def generar_senal(
    sig: Signal,
    bars: pd.DataFrame,
    cuenta: EstadoCuenta,
    validacion: Validacion,
    contrato: Contract = CONTRACTS["MES"],
    presupuesto: PresupuestoRiesgo = PresupuestoRiesgo(),
    max_barras: int = 30,
    fin_ventana: str = "12:00",
) -> SenalOperativa:
    """Convierte una Signal de estrategia en una señal operativa completa."""
    i = sig.idx
    ts = pd.Timestamp(bars.index[i])
    entrada = float(bars["close"].iloc[i])

    pts_r = abs(entrada - sig.stop)
    pts_o = abs(sig.target - entrada)
    rr = pts_o / pts_r if pts_r > 0 else 0.0

    n, limitante, riesgo_usd = _sizing(pts_r, contrato, cuenta, presupuesto)
    objetivo_usd = pts_o * contrato.point_value * n

    avisos, ejecutable, bloqueo = [], True, ""

    if not validacion.aprobada:
        # Sin puerta superada no hay capital: tamaño 0 y NO EJECUTABLE. La
        # tarjeta se emite igual, para registro y práctica.
        n, riesgo_usd, objetivo_usd = 0, 0.0, 0.0
        limitante = "puerta de Fase 1 no superada"
        ejecutable, bloqueo = False, "la estrategia NO pasó la puerta de Fase 1 (base y estrés)"
        avisos.append("Señal solo para registro y práctica. No autoriza capital.")
    if n == 0 and ejecutable:
        ejecutable, bloqueo = False, f"tamaño 0 — {limitante} insuficiente"
    if cuenta.operaciones_dia >= cuenta.max_operaciones_dia:
        ejecutable, bloqueo = False, (f"tope de operaciones del día alcanzado "
                                      f"({cuenta.operaciones_dia}/{cuenta.max_operaciones_dia})")
    if cuenta.diario_restante is not None and cuenta.diario_restante <= 0:
        ejecutable, bloqueo = False, "límite de pérdida diaria alcanzado — sesión cerrada"
    if riesgo_usd > cuenta.colchon * presupuesto.usar_pct_colchon_diario:
        avisos.append(f"El riesgo supera el {presupuesto.usar_pct_colchon_diario:.0%} "
                      f"del colchón. Considera media posición.")

    # Aviso específico del modo de trailing de la firma
    if cuenta.reglas.trail_mode == "intraday_peak":
        avisos.append("Trail intradía: la ganancia NO realizada sube el piso. "
                      "Devolver ganancia abierta consume colchón sin cerrar nada.")
    elif cuenta.reglas.trail_mode == "eod_realtime_breach":
        avisos.append("El piso se mueve al cierre pero el breach se evalúa en vivo "
                      "con no realizado incluido.")

    # Consistencia: ¿este objetivo desbalancea el día?
    if cuenta.reglas.consistency_pct is not None:
        tope_dia = cuenta.reglas.consistency_pct * (cuenta.reglas.profit_target or 0)
        if tope_dia and (cuenta.pnl_dia + objetivo_usd) > tope_dia:
            avisos.append(f"Cerrar en objetivo dejaría el día en "
                          f"${cuenta.pnl_dia + objetivo_usd:,.0f}, sobre el tope de "
                          f"consistencia (${tope_dia:,.0f}). Puede bloquear el paso.")

    j = min(i + max_barras, len(bars) - 1)
    exp_ts = pd.Timestamp(bars.index[j])
    lado = "bajo" if sig.direccion > 0 else "sobre"

    raw = f"{ts.isoformat()}{sig.setup}{entrada}{sig.direccion}"
    sid = hashlib.sha1(raw.encode()).hexdigest()[:6].upper()

    return SenalOperativa(
        id=sid, timestamp=ts.strftime("%Y-%m-%d %H:%M"),
        simbolo=contrato.symbol,
        direccion="long" if sig.direccion > 0 else "short",
        setup=sig.setup, regimen=sig.regimen or "n/d",
        entrada=round(entrada, 2), stop=round(sig.stop, 2),
        objetivo=round(sig.target, 2),
        tipo_orden="mercado, próxima apertura",
        pts_riesgo=round(pts_r, 2), pts_objetivo=round(pts_o, 2),
        ticks_riesgo=round(pts_r / contrato.tick_size),
        ticks_objetivo=round(pts_o / contrato.tick_size),
        rr=round(rr, 2),
        contratos=n, limitante=limitante,
        riesgo_usd=round(riesgo_usd, 2), objetivo_usd=round(objetivo_usd, 2),
        pct_colchon=(riesgo_usd / cuenta.colchon) if cuenta.colchon > 0 else 0.0,
        balance=cuenta.balance, piso=cuenta.piso, colchon=cuenta.colchon,
        pnl_dia=cuenta.pnl_dia,
        validacion=validacion.linea(), aprobada=validacion.aprobada,
        invalidacion=[f"cierre {lado} {sig.stop:.2f}",
                      f"salida de la ventana operativa ({fin_ventana})"],
        expira=exp_ts.strftime("%H:%M") + f" ({max_barras} barras)",
        avisos=avisos, ejecutable=ejecutable, motivo_bloqueo=bloqueo,
    )


def escanear(
    bars: pd.DataFrame,
    regimen: pd.Series,
    estrategia_fn,
    params: dict,
    cuenta: EstadoCuenta,
    validacion: Validacion,
    contrato: Contract = CONTRACTS["MES"],
    presupuesto: PresupuestoRiesgo = PresupuestoRiesgo(),
    ultimas_n: int = 1,
) -> list[SenalOperativa]:
    """
    Corre la estrategia sobre las barras y devuelve señales de las últimas N.
    Con ultimas_n=1 sirve para operación en vivo; con N grande, para revisar
    qué habría emitido Hermes en una sesión pasada.
    """
    sigs = estrategia_fn(bars, regimen, **params)
    corte = len(bars) - ultimas_n
    return [generar_senal(s, bars, cuenta, validacion, contrato, presupuesto)
            for s in sigs if s.idx >= corte]


def resumen_sesion(senales: list[SenalOperativa]) -> str:
    if not senales:
        return "Sin señales en la ventana. Un día sin operar es un resultado válido."
    ej = [s for s in senales if s.ejecutable]
    riesgo = sum(s.riesgo_usd for s in ej)
    return (f"{len(senales)} señal(es)  ·  {len(ej)} ejecutable(s)  ·  "
            f"riesgo total comprometido ${riesgo:,.2f}")
