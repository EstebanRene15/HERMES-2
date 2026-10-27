"""
Hermes — ejecucion/vigilante.py
La "parte humana" del bot: cada barra lee el contexto y deja un pensamiento
escrito (output/demo/<fecha>/vigilia.jsonl). No manda órdenes: emite un veredicto
(continuar / pausar / detener) que el agente respeta antes de enviar nada.

Lo que mira, en este orden:
  datos      ¿la última barra cerrada es la que toca? (atraso, huecos, zona horaria mal puesta)
  mercado    régimen vigente, ATR relativo y su percentil, volumen relativo
  spread     en ticks, contra el máximo permitido
  eventos    ¿hoy hubo CPI/NFP 08:30? (references/eventos_cpi_nfp_2010_2026.json)
  costos     slippage real de los fills de hoy vs. el modelo (0.5 base / 1.0 estrés)
  cuenta     P&L del día contra el límite, racha de pérdidas
  posición   barras en posición vs. max_bars, excursión en R
  señal      qué dice la estrategia y qué dijo la guardia
  puerta     recordatorio de que la celda no pasó: lo de hoy no es evidencia de edge

Determinista y sin costo: no llama a ningún modelo externo. Una capa de
narrativa con Claude API es posible después, pero gasta créditos (regla 2).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import RAIZ
from ..core.prop_sim import Contract
from ..core.regime import features
from ..core.signal import SenalOperativa, Validacion
from .broker import InfoCuenta, Posicion, Tick, TradeCerrado
from .guardia import Decision, Limites

EVENTOS_PATH = RAIZ / "references" / "eventos_cpi_nfp_2010_2026.json"


@dataclass
class Observacion:
    nivel: str          # info | aviso | alerta
    tema: str
    texto: str


@dataclass
class Veredicto:
    accion: str         # continuar | pausar | detener
    observaciones: list[Observacion] = field(default_factory=list)
    resumen: str = ""

    def alertas(self) -> list[Observacion]:
        return [o for o in self.observaciones if o.nivel == "alerta"]


def cargar_eventos(path: Path = EVENTOS_PATH) -> dict[str, set[str]]:
    if not Path(path).exists():
        return {}
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return {k: set(v.get("fechas", [])) for k, v in d.get("eventos", {}).items()}


class Vigilante:
    def __init__(self, contrato: Contract, limites: Limites, validacion: Validacion, modo: str,
                 max_bars: int = 60, eventos: dict[str, set[str]] | None = None):
        self.contrato = contrato
        self.lim = limites
        self.val = validacion
        self.modo = modo
        self.max_bars = max_bars
        self.max_spread_ticks: float | None = None     # tope por contrato; None → el general de los límites
        self.eventos = cargar_eventos() if eventos is None else eventos

    # ------------------------------------------------------------ piezas --
    def _datos(self, hora: pd.Timestamp, raw: pd.DataFrame, obs: list) -> int:
        if raw is None or len(raw) == 0:
            obs.append(Observacion("alerta", "datos", "sin barras del broker"))
            return 10_000
        ultima = pd.Timestamp(raw.index[-1])
        delta = int((hora - (ultima + pd.Timedelta(minutes=1))).total_seconds() // 60)
        atraso = abs(delta)
        if delta < -self.lim.max_barras_sin_datos:
            obs.append(Observacion("alerta", "datos",
                                   f"última barra cerrada {ultima:%H:%M} ET está {-delta} min EN EL FUTURO: "
                                   f"zona horaria del broker mal configurada (tz_broker)"))
        elif atraso > self.lim.max_barras_sin_datos:
            obs.append(Observacion("alerta", "datos",
                                   f"última barra cerrada {ultima:%H:%M} ET, atraso {atraso} min: feed caído, mercado cerrado "
                                   f"o zona horaria del broker mal configurada (tz_broker)"))
        else:
            obs.append(Observacion("info", "datos", f"barra {ultima:%H:%M} al día"))
        cola = pd.DatetimeIndex(raw.index[-60:])
        if len(cola) > 2:
            d = pd.Series(cola).diff().dt.total_seconds().div(60).iloc[1:]
            mismo_dia = pd.Series(cola.date[1:] == cola.date[:-1], index=d.index)
            huecos = int(((d > 1) & mismo_dia).sum())      # el salto entre sesiones no es un hueco
            if huecos:
                obs.append(Observacion("aviso", "datos", f"{huecos} hueco(s) de minutos en las últimas 60 barras"))
        return atraso

    def _mercado(self, bars: pd.DataFrame, regimen: pd.Series, obs: list) -> str:
        if bars is None or len(bars) < 50:
            obs.append(Observacion("aviso", "mercado", "historia insuficiente para indicadores (< 50 barras RTH)"))
            return "indefinido"
        reg = str(regimen.iloc[-1]) if regimen is not None and len(regimen) else "indefinido"
        f = features(bars, 30)
        atr_rel = f["atr_rel"]
        pct = float(atr_rel.expanding(min_periods=200).rank(pct=True).iloc[-1]) if atr_rel.notna().sum() >= 200 else float("nan")
        vol_rel = float(bars["vol_rel"].iloc[-1]) if "vol_rel" in bars else float("nan")
        atr = float(bars["atr"].iloc[-1]) if "atr" in bars else float("nan")
        txt = f"régimen {reg} · ATR {atr:.2f} pts"
        if not np.isnan(pct):
            txt += f" (p{pct*100:.0f} de su historia)"
        if not np.isnan(vol_rel):
            txt += f" · volumen {vol_rel:.1f}× su media"
        obs.append(Observacion("info", "mercado", txt))
        if reg == "indefinido":
            obs.append(Observacion("aviso", "mercado", "régimen indefinido: el clasificador aún no tiene 200 barras"))
        return reg

    def _spread(self, tick: Tick | None, obs: list) -> float:
        if tick is None:
            return 0.0
        st = tick.spread / self.contrato.tick_size
        tope = self.lim.max_spread_ticks if self.max_spread_ticks is None else self.max_spread_ticks
        if st > tope:
            obs.append(Observacion("alerta", "spread", f"spread {st:.1f} ticks > máx {tope:.1f}: no se entra"))
        else:
            obs.append(Observacion("info", "spread", f"spread {st:.1f} ticks"))
        return st

    def _eventos(self, hora: pd.Timestamp, obs: list) -> None:
        hoy = f"{hora:%Y-%m-%d}"
        de = [k.upper() for k, fechas in self.eventos.items() if hoy in fechas]
        if de:
            obs.append(Observacion("aviso", "eventos",
                                   f"hoy publica {'/'.join(de)} 08:30 ET: la apertura puede no parecerse al promedio del backtest"))

    def _costos(self, cerrados: list[TradeCerrado], obs: list) -> float | None:
        sl = [t.slippage_pts / self.contrato.tick_size for t in cerrados if t.slippage_pts is not None]
        if not sl:
            return None
        media = float(np.mean(sl))
        if len(sl) >= 2 and media > self.lim.max_slippage_real_ticks:
            obs.append(Observacion("alerta", "costos",
                                   f"slippage real medio {media:+.2f} ticks en {len(sl)} fills supera el estrés "
                                   f"({self.lim.max_slippage_real_ticks:.1f}): la tubería no replica el modelo"))
        else:
            obs.append(Observacion("info", "costos", f"slippage real medio {media:+.2f} ticks ({len(sl)} fills); modelo 0.5 base / 1.0 estrés"))
        return media

    def _cuenta(self, info: InfoCuenta, cerrados: list[TradeCerrado], obs: list) -> float:
        pnl = float(sum(t.pnl for t in cerrados))
        lim = self.lim.max_perdida_diaria_usd
        usado = (-pnl / lim) if pnl < 0 and lim > 0 else 0.0
        txt = f"día {pnl:+.2f} USD de −{lim:.0f} permitidos · {len(cerrados)} cerrada(s) · balance {info.balance:,.0f}"
        if usado >= 0.8:
            obs.append(Observacion("alerta", "cuenta", txt + f" · {usado:.0%} del límite consumido"))
        elif usado >= 0.5:
            obs.append(Observacion("aviso", "cuenta", txt + f" · {usado:.0%} del límite consumido"))
        else:
            obs.append(Observacion("info", "cuenta", txt))
        racha = 0
        for t in reversed(cerrados):
            if t.pnl < 0:
                racha += 1
            else:
                break
        if racha >= 3:
            obs.append(Observacion("aviso", "cuenta", f"racha de {racha} pérdidas seguidas"))
        return pnl

    def _posicion(self, hora: pd.Timestamp, posiciones: list[Posicion], bars: pd.DataFrame, obs: list) -> None:
        if not posiciones:
            obs.append(Observacion("info", "posicion", "sin posición"))
            return
        p = posiciones[0]
        barras = int((hora - p.hora_apertura).total_seconds() // 60)
        c = float(bars["close"].iloc[-1]) if bars is not None and len(bars) else p.precio
        riesgo = abs(p.precio - p.sl) if p.sl else 0.0
        r = ((c - p.precio) * p.direccion / riesgo) if riesgo > 0 else float("nan")
        lado = "largo" if p.direccion > 0 else "corto"
        txt = f"{lado} {p.volumen:g} @ {p.precio:.2f} · {barras}/{self.max_bars} barras · {r:+.2f}R abierto"
        if barras >= self.max_bars:
            obs.append(Observacion("aviso", "posicion", txt + " · vence por tiempo: salir"))
        else:
            obs.append(Observacion("info", "posicion", txt))

    def _senal(self, senal: SenalOperativa | None, decision: Decision | None, obs: list) -> None:
        if senal is None:
            obs.append(Observacion("info", "senal", "sin señal en esta barra"))
            return
        txt = (f"{senal.setup} {senal.direccion} @ {senal.entrada:.2f} · stop {senal.ticks_riesgo:.0f} ticks · "
               f"RR 1:{senal.rr:.1f} · régimen {senal.regimen}")
        if decision is not None and not decision.permitido:
            obs.append(Observacion("aviso", "senal", txt + " · BLOQUEADA: " + "; ".join(decision.motivos)))
        else:
            obs.append(Observacion("info", "senal", txt + " · guardia: permitido"))

    def _puerta(self, obs: list) -> None:
        if self.val.aprobada:
            obs.append(Observacion("info", "puerta", f"celda con veredicto PASA ({self.val.corrida})"))
        elif self.modo == "tuberia":
            obs.append(Observacion("info", "puerta",
                                   f"celda NO pasó la puerta (exp OOS {self.val.expectancy_R:+.3f}R, n {self.val.n_oos}): "
                                   "modo tubería, lo de hoy mide fills y latencia, no edge"))
        else:
            obs.append(Observacion("info", "puerta", f"celda NO pasó la puerta (exp OOS {self.val.expectancy_R:+.3f}R): sin capital"))

    # ----------------------------------------------------------- público --
    def observar(self, hora: pd.Timestamp, raw: pd.DataFrame, bars: pd.DataFrame, regimen: pd.Series,
                 tick: Tick | None, info: InfoCuenta, cerrados: list[TradeCerrado], posiciones: list[Posicion],
                 senal: SenalOperativa | None, decision: Decision | None) -> Veredicto:
        obs: list[Observacion] = []
        atraso = self._datos(hora, raw, obs)
        reg = self._mercado(bars, regimen, obs)
        st = self._spread(tick, obs)
        self._eventos(hora, obs)
        self._costos(cerrados, obs)
        pnl = self._cuenta(info, cerrados, obs)
        self._posicion(hora, posiciones, bars, obs)
        self._senal(senal, decision, obs)
        self._puerta(obs)

        alertas = [o for o in obs if o.nivel == "alerta"]
        if atraso > 30 or st > 5 * (self.lim.max_spread_ticks if self.max_spread_ticks is None else self.max_spread_ticks):
            accion = "detener"
        elif alertas:
            accion = "pausar"
        else:
            accion = "continuar"

        piezas = [f"{hora:%H:%M} ET", reg, f"spread {st:.1f}t", f"día {pnl:+.0f}"]
        piezas.append("posición abierta" if posiciones else "sin posición")
        piezas.append("señal" if senal is not None else "sin señal")
        if alertas:
            piezas.append("ALERTA " + "; ".join(a.tema for a in alertas))
        avisos = [o for o in obs if o.nivel == "aviso"]
        if avisos:
            piezas.append("aviso " + "; ".join(a.tema for a in avisos))
        resumen = " · ".join(piezas) + f" → {accion.upper()}"
        return Veredicto(accion, obs, resumen)


def resumen_sesion(cerrados: list[TradeCerrado], contrato: Contract, validacion: Validacion, modo: str,
                   bloqueadas: int = 0) -> str:
    """Cierre del día: lo que pasó contra lo que el backtest habría esperado. Sin promesas."""
    n = len(cerrados)
    if n == 0:
        base = f"Sesión sin operaciones cerradas ({bloqueadas} señal(es) bloqueada(s)). Un día sin operar es un resultado válido."
    else:
        pnl = sum(t.pnl for t in cerrados)
        gan = sum(1 for t in cerrados if t.pnl > 0)
        sl = [t.slippage_pts / contrato.tick_size for t in cerrados if t.slippage_pts is not None]
        motivos = {}
        for t in cerrados:
            motivos[t.motivo] = motivos.get(t.motivo, 0) + 1
        base = (f"{n} operación(es) · P&L {pnl:+.2f} USD · {gan}/{n} ganadoras · salidas {motivos}"
                + (f" · slippage real medio {np.mean(sl):+.2f} ticks (modelo 0.5 / estrés 1.0)" if sl else "")
                + f" · {bloqueadas} señal(es) bloqueada(s)")
    if modo == "tuberia":
        base += (f" · MODO TUBERÍA: esta celda tiene exp OOS {validacion.expectancy_R:+.3f}R y veredicto "
                 f"{validacion.veredicto or 'sin corrida'}; nada de hoy es evidencia de edge.")
    return base
