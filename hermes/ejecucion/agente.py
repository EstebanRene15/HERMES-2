"""
Hermes — ejecucion/agente.py
El ciclo del agente, una vez por barra de 1 minuto y por celda (estrategia × contrato):

  1. cuadro        → la cartera trae cuenta, posiciones y trades del día de TODA la cuenta
  2. barras        → últimas N barras cerradas del símbolo, RTH, indicadores, régimen
  3. cerrados      → trades cerrados del símbolo al journal (P&L, slippage real)
  4. posición      → salida por tiempo (max_bars) si corresponde
  5. señal         → la estrategia sobre la última barra cerrada → tarjeta + volumen por riesgo
  6. guardia       → límites duros de la cuenta (kill switch, piso, pérdida diaria, pausa, ventana...)
  7. vigilante     → lectura del contexto y veredicto (continuar / pausar / detener)
  8. orden         → solo si hay señal, la guardia permite y el vigilante dice continuar
  9. journal       → todo queda escrito en output/agente/<fecha>/; estado.json para el orbe

Volumen = riesgo_por_operacion / (puntos de stop × valor del punto por lote del broker),
redondeado al paso del símbolo y acotado por max_volumen. Es el sizing de un trader que
arriesga una fracción fija de la cuenta por operación.

Modos: observar (nunca envía), senal (solo celdas con veredicto PASA archivado),
tuberia (sizing por riesgo sobre una celda que NO pasó la puerta: mide fills y latencia,
NO es evidencia de edge).

Misma lógica que el motor: la señal se decide con el cierre de la barra i y la orden
va a mercado, es decir, se llena en la barra i+1. Una posición por símbolo. Nunca overnight.
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

from ..config import RAIZ, Config
from ..core import data as D
from ..core.prop_sim import Contract, PropRules
from ..core.regime import regimen_reglas
from ..core.signal import EstadoCuenta, PresupuestoRiesgo, SenalOperativa, Validacion, generar_senal
from ..core.strategies import ESTRATEGIAS
from ..log import COL, ET, get
from .broker import Broker, Especificacion, InfoCuenta, Orden, Posicion, TradeCerrado
from .guardia import Contexto, Guardia, Limites
from .journal import Journal, ahora_et, fecha_operativa
from .vigilante import Vigilante, resumen_sesion

log = get("agente")


@dataclass
class ConfigAgente:
    estrategia: str
    contrato: Contract
    simbolo_broker: str
    modo: str = "observar"
    clasif: str = "reglas"
    params: dict = field(default_factory=dict)
    firma: str = "apex_50k_intraday"
    barras_historia: int = 12000
    max_bars: int = 60
    rth: tuple[str, str] = ("09:30", "15:59")
    max_spread_ticks: float | None = None     # tope de spread para este contrato ([agente.spread_max_ticks])
    sesion: str = "ny"                         # v1.8: asia / londres / ny (reloj desplazado como en Fase 1d)


@dataclass
class MetaOrden:
    senal: SenalOperativa
    riesgo_usd: float


@dataclass
class Cuadro:
    """Foto de la cuenta al inicio del ciclo, común a todas las celdas."""
    info: InfoCuenta
    posiciones: list[Posicion]
    cerrados: list[TradeCerrado]

    @property
    def pnl_dia(self) -> float:
        return float(sum(t.pnl for t in self.cerrados))


class Agente:
    def __init__(self, broker: Broker, c: Config, ca: ConfigAgente, guardia: Guardia, vigilante: Vigilante,
                 journal: Journal, validacion: Validacion, reloj=None, cerebro=None):
        self.broker = broker
        self.c = c
        self.ca = ca
        self.guardia = guardia
        self.vigilante = vigilante
        self.journal = journal
        self.val = validacion
        self.reloj = reloj or ahora_et
        self.cerebro = cerebro                          # Claude como segunda cabeza (veto); None → solo determinista
        self.pensamientos: deque[str] = deque(maxlen=30)
        self.reglas = PropRules.from_config(ca.firma)
        self.spec: Especificacion | None = None
        self._meta: dict[str, MetaOrden] = {}          # comentario → señal que originó la orden
        self._vistos: set[int] = set()                  # tickets de trades cerrados ya escritos
        self._fecha: str | None = None
        self.n_bloqueadas = 0
        self.n_ordenes = 0
        self.n_ciclos = 0
        self.ultimo: dict = {}
        self.lectura: dict | None = None               # última lectura del cerebro (la pone la Cartera)

    @property
    def nombre(self) -> str:
        base = f"{self.ca.estrategia}/{self.ca.contrato.symbol}→{self.ca.simbolo_broker}"
        return base if self.ca.sesion == "ny" else f"{base} [{self.ca.sesion}]"

    @property
    def por_sesion(self) -> bool:
        return bool(self.guardia.lim.sesiones) and self.ca.sesion in self.guardia.lim.sesiones

    # ---------------------------------------------------------- helpers --
    def _nuevo_dia(self, hora: pd.Timestamp, info: InfoCuenta) -> None:
        f = (f"{self.ca.sesion}:{D.inicio_sesion(hora, self.ca.sesion):%Y-%m-%d %H:%M}" if self.por_sesion
             else f"{hora:%Y-%m-%d}")
        if f != self._fecha:
            self._fecha = f
            self.n_bloqueadas = 0
            self.spec = self.broker.especificacion(self.ca.simbolo_broker)
            self.journal.evento(hora, "inicio_sesion", celda=self.nombre, sesion=self.ca.sesion, modo=self.ca.modo, estrategia=self.ca.estrategia,
                                contrato=self.ca.contrato.symbol, simbolo_broker=self.ca.simbolo_broker,
                                params=self.ca.params, puerta=self.val.linea(), especificacion=asdict(self.spec),
                                cuenta={"login": info.login, "servidor": info.servidor, "tipo": info.tipo,
                                        "balance": info.balance, "algo_trading": info.algo_trading})

    def _registrar_cerrados(self, hora: pd.Timestamp, cerrados: list[TradeCerrado]) -> None:
        for t in cerrados:
            if t.ticket in self._vistos or t.simbolo != self.ca.simbolo_broker:
                continue
            m = self._meta.get(t.comentario)
            self._vistos.add(t.ticket)
            if m is not None:
                s = m.senal
                self.journal.trade(hora, t, self.ca.modo, s.setup, s.regimen, s.stop, s.objetivo, m.riesgo_usd)
            else:
                self.journal.trade(hora, t, self.ca.modo, self.ca.estrategia, "n/d", 0.0, 0.0, 0.0)
            log.info(f"[{self.nombre}] trade cerrado #{t.ticket}: {t.motivo} · {t.pnl:+.2f} USD · slippage {t.slippage_pts}")

    def _volumen(self, pts_riesgo: float) -> tuple[float, float]:
        """(volumen, riesgo_usd) por riesgo fijo contra la especificación del broker."""
        if self.spec is None or pts_riesgo <= 0 or self.spec.valor_punto_lote <= 0:
            return 0.0, 0.0
        bruto = self.guardia.lim.riesgo_por_operacion_usd / (pts_riesgo * self.spec.valor_punto_lote)
        vol = self.spec.redondear_volumen(min(bruto, self.guardia.lim.max_volumen))
        return vol, round(vol * pts_riesgo * self.spec.valor_punto_lote, 2)

    def _senal_de_la_barra(self, bars: pd.DataFrame, regimen: pd.Series, q: Cuadro) -> SenalOperativa | None:
        fn = ESTRATEGIAS[self.ca.estrategia]
        sigs = fn(bars, regimen, **self.ca.params)
        ult = [s for s in sigs if s.idx == len(bars) - 1]
        if not ult:
            return None
        info = q.info
        piso = info.balance - (self.reglas.max_loss_limit if self.reglas.max_loss_limit else 0.0)
        cuenta = EstadoCuenta(reglas=self.reglas, balance=info.balance, piso=piso, pnl_dia=q.pnl_dia,
                              operaciones_dia=len(q.cerrados), max_operaciones_dia=self.guardia.lim.max_operaciones_dia)
        pres = PresupuestoRiesgo(max_usd=self.guardia.lim.riesgo_por_operacion_usd, max_contratos=int(self.guardia.lim.max_volumen))
        s = generar_senal(ult[0], bars, cuenta, self.val, self.ca.contrato, pres, max_barras=self.ca.max_bars)
        vol, riesgo = self._volumen(s.pts_riesgo)
        s.volumen = vol                                    # atributo extra: volumen en unidades del broker
        if self.ca.modo in ("tuberia", "senal"):
            s.contratos = int(round(vol))
            s.riesgo_usd = riesgo
            s.objetivo_usd = round(vol * s.pts_objetivo * (self.spec.valor_punto_lote if self.spec else 0.0), 2)
            s.limitante = f"riesgo fijo {self.guardia.lim.riesgo_por_operacion_usd:.0f} USD / ({s.pts_riesgo:.2f} pts × {self.spec.valor_punto_lote:g} USD/pt/lote)"
        if self.ca.modo == "tuberia":
            s.avisos.append("MODO TUBERÍA: la celda no pasó la puerta. Mide fills y latencia; no es evidencia de edge.")
        if self.spec is not None:
            s.stop = self.spec.redondear_precio(s.stop)
            s.objetivo = self.spec.redondear_precio(s.objetivo)
        return s

    # ------------------------------------------------------------ ciclo --
    def ciclo(self, q: Cuadro | None = None) -> dict:
        hora = self.reloj()
        self.n_ciclos += 1
        if q is None:
            info = self.broker.cuenta()
            q = Cuadro(info, self.broker.posiciones(None), self.broker.cerrados_hoy(None))
        info = q.info
        self._nuevo_dia(hora, info)
        sim = self.ca.simbolo_broker

        raw = self.broker.barras(sim, self.ca.barras_historia)
        # v1.8: fuera de NY el reloj se desplaza para que la sesión empiece a las 09:30, igual que en el
        # backtest de Fase 1d (VWAP, rango de apertura y percentiles se anclan a la sesión correcta).
        desf = D.desfase_sesion(self.ca.sesion) if self.ca.sesion in D.SESIONES else 0
        if not len(raw):
            bars = raw
        elif desf:
            bars = D.añadir_indicadores(D.filtrar_rth(raw.set_axis(raw.index + pd.Timedelta(minutes=desf)),
                                                      *D.ventana_equivalente(self.ca.sesion)))
        else:
            bars = D.añadir_indicadores(D.filtrar_rth(raw, *self.ca.rth))
        bars_v = bars.set_axis(bars.index - pd.Timedelta(minutes=desf)) if (desf and len(bars)) else bars
        regimen = regimen_reglas(bars) if len(bars) >= 50 else pd.Series(dtype=object)
        tick = self.broker.tick(sim)
        self._registrar_cerrados(hora, q.cerrados)
        posiciones = [p for p in q.posiciones if p.simbolo == sim]

        # salida por tiempo (misma regla que el motor: max_bars)
        for p in posiciones:
            if (hora - p.hora_apertura) >= pd.Timedelta(minutes=self.ca.max_bars):
                f = self.broker.cerrar(p, "tiempo")
                self.journal.evento(hora, "cierre", celda=self.nombre, ticket=p.ticket, motivo="tiempo", ok=f.ok, precio=f.precio, msg=f.mensaje)
                log.info(f"[{self.nombre}] cierre por tiempo #{p.ticket}: {f.mensaje}")
        posiciones = [p for p in self.broker.posiciones(sim)]

        atraso = 0
        if len(raw):
            atraso = int(abs((hora - (pd.Timestamp(raw.index[-1]) + pd.Timedelta(minutes=1))).total_seconds()) // 60)

        senal = None
        if len(bars) >= 50 and len(regimen):
            senal = self._senal_de_la_barra(bars, regimen, q)
            if senal is not None and desf:
                senal.timestamp = f"{pd.Timestamp(senal.timestamp) - pd.Timedelta(minutes=desf):%Y-%m-%d %H:%M}"
                senal.avisos.append(f"sesión {self.ca.sesion}: evidencia de Fase 1d ({self.val.linea()})")
        if self.por_sesion:
            ini_ses = D.inicio_sesion(hora, self.ca.sesion)
            ops_sesion = sum(1 for t in q.cerrados if t.hora_entrada >= ini_ses) + len(q.posiciones)
        else:
            ops_sesion = 0

        vol = float(getattr(senal, "volumen", 0.0)) if senal else 0.0
        ctx = Contexto(hora=hora, modo=self.ca.modo, es_demo=info.es_demo, pnl_dia=q.pnl_dia, equity=info.equity,
                       operaciones_dia=len(q.cerrados) + len(q.posiciones), posiciones_simbolo=len(posiciones),
                       posiciones_cuenta=len(q.posiciones), spread_ticks=tick.spread / self.ca.contrato.tick_size,
                       volumen_pedido=vol, barras_sin_datos=atraso, puerta_aprobada=self.val.aprobada,
                       hay_senal=senal is not None, operable=(self.spec.operable if self.spec else True),
                       algo_trading=info.algo_trading, max_spread_ticks=self.ca.max_spread_ticks,
                       sesion=self.ca.sesion if self.por_sesion else None, operaciones_sesion=ops_sesion)
        decision = self.guardia.evaluar(ctx)

        if decision.cerrar and posiciones:
            for p in posiciones:
                motivo = "cierre_forzado" if "cierre forzado" in " ".join(decision.motivos) else "guardia"
                f = self.broker.cerrar(p, motivo)
                self.journal.evento(hora, "cierre", celda=self.nombre, ticket=p.ticket, motivo=motivo, ok=f.ok, precio=f.precio,
                                    msg=f.mensaje, razon=decision.motivos)
                log.warning(f"[{self.nombre}] guardia cierra #{p.ticket}: {decision.motivos}")
            posiciones = self.broker.posiciones(sim)
        if decision.accion == "abortar":
            self.journal.evento(hora, "abortar", celda=self.nombre, motivos=decision.motivos)
            raise RuntimeError("; ".join(decision.motivos))

        ver = self.vigilante.observar(hora, raw, bars_v, regimen, tick, info, q.cerrados, posiciones, senal, decision)
        self.journal.pensamiento(hora, ver, celda=self.nombre)
        self.pensamientos.append(ver.resumen)
        log.info(f"[{self.nombre}] {ver.resumen}")

        enviada = False
        if senal is not None:
            self.journal.evento(hora, "senal", celda=self.nombre, id=senal.id, direccion=senal.direccion, entrada=senal.entrada,
                                stop=senal.stop, objetivo=senal.objetivo, volumen=vol, riesgo_usd=senal.riesgo_usd,
                                rr=senal.rr, regimen=senal.regimen, aprobada=senal.aprobada,
                                guardia=decision.accion, vigilante=ver.accion, motivos=decision.motivos)
            veto = None
            lec = self.lectura or {}
            if (decision.permitido and ver.accion == "continuar" and vol > 0 and lec.get("permitir_entradas") is False
                    and lec.get("vigente_hasta") and hora <= pd.Timestamp(lec["vigente_hasta"])):
                # la última lectura del cerebro suspendió entradas nuevas: cuenta como veto
                from .cerebro import Opinion
                veto = Opinion("pausar", "lectura del cerebro: " + str(lec.get("razon", ""))[:200], str(lec.get("modelo", "")))
                self.journal.evento(hora, "cerebro", celda=self.nombre, id=senal.id, accion="pausar", razon=veto.razon,
                                    modelo=veto.modelo, origen="lectura")
            elif decision.permitido and ver.accion == "continuar" and vol > 0 and self.cerebro is not None:
                # Claude como segunda cabeza: puede vetar (pausar) esta entrada; nunca forzarla
                try:
                    veto = self.cerebro.segunda_opinion(
                        f"{hora:%Y-%m-%d}",
                        {"celda": self.nombre, "id": senal.id, "direccion": senal.direccion, "entrada": senal.entrada,
                         "stop": senal.stop, "objetivo": senal.objetivo, "volumen": vol, "riesgo_usd": senal.riesgo_usd,
                         "rr": senal.rr, "regimen": senal.regimen, "puerta": self.val.linea(), "modo": self.ca.modo},
                        {"cuenta": asdict(info), "pnl_dia": q.pnl_dia, "posiciones": len(q.posiciones),
                         "cerrados_hoy": len(q.cerrados), "spread_ticks": ctx.spread_ticks, "atraso": atraso,
                         "limites": {"riesgo": self.guardia.lim.riesgo_por_operacion_usd,
                                     "max_perdida_diaria": self.guardia.lim.max_perdida_diaria_usd,
                                     "piso": self.guardia.lim.piso_cuenta},
                         "sesion": self.ca.sesion, "fase": D.etiqueta_fase(hora), "lectura_cerebro": self.lectura},
                        list(self.pensamientos))
                except Exception as e:  # noqa: BLE001 — el cerebro nunca tumba el ciclo
                    log.warning(f"[{self.nombre}] cerebro falló: {type(e).__name__}: {e}")
                    veto = None
                if veto is not None:
                    self.journal.evento(hora, "cerebro", celda=self.nombre, id=senal.id, accion=veto.accion, razon=veto.razon,
                                        modelo=veto.modelo, tokens=[veto.tokens_in, veto.tokens_out])
                    log.info(f"[{self.nombre}] cerebro ({veto.modelo}): {veto.accion.upper()} · {veto.razon}")
            if decision.permitido and ver.accion == "continuar" and vol > 0 and (veto is None or veto.accion == "continuar"):
                com = f"h:{senal.id}:{self.ca.modo[:3]}"
                orden = Orden(sim, +1 if senal.direccion == "long" else -1, vol, senal.stop, senal.objetivo, com,
                              precio_esperado=senal.entrada)
                fill = self.broker.enviar(orden)
                self.n_ordenes += int(fill.ok)
                enviada = fill.ok
                if fill.ok:
                    self._meta[com] = MetaOrden(senal, senal.riesgo_usd)
                self.journal.evento(hora, "orden", celda=self.nombre, id=senal.id, ok=fill.ok, ticket=fill.ticket, precio=fill.precio,
                                    msg=fill.mensaje, orden=orden)
                (log.info if fill.ok else log.error)(f"[{self.nombre}] orden {senal.id} {senal.direccion} {vol:g} @ mercado · {fill.mensaje}")
            else:
                self.n_bloqueadas += 1
                log.info(f"[{self.nombre}] señal {senal.id} {senal.direccion} NO enviada · guardia {decision.accion} · vigilante {ver.accion}")

        self.ultimo = {"hora": hora, "senal": senal, "decision": decision, "veredicto": ver, "enviada": enviada,
                       "posiciones": len(posiciones), "pnl_dia": q.pnl_dia, "cerrados": len(q.cerrados),
                       "regimen": str(regimen.iloc[-1]) if len(regimen) else "n/d", "atraso": atraso,
                       "spread_ticks": ctx.spread_ticks, "ultimo_precio": float(bars["close"].iloc[-1]) if len(bars) else None,
                       "contexto": self._contexto_mercado(bars_v, regimen)}
        return self.ultimo

    def _contexto_mercado(self, bars: pd.DataFrame, regimen: pd.Series) -> dict:
        """Resumen numérico compacto de la sesión para el cerebro (no calcula nada que el motor no tenga)."""
        if bars is None or not len(bars):
            return {}
        ult = bars.iloc[-1]
        ini = D.inicio_sesion(pd.Timestamp(bars.index[-1]), self.ca.sesion) if self.ca.sesion in D.SESIONES else None
        hoy = bars[bars.index >= ini] if ini is not None else bars[bars.index.date == bars.index[-1].date()]
        out = {"precio": round(float(ult["close"]), 2), "barras_sesion": int(len(hoy)),
               "regimen": str(regimen.iloc[-1]) if len(regimen) else "n/d"}
        for col in ("vwap", "vwap_sd", "atr", "atr_5m"):
            if col in bars.columns and pd.notna(ult[col]):
                out[col] = round(float(ult[col]), 2)
        if len(hoy):
            out.update({"apertura_sesion": round(float(hoy["open"].iloc[0]), 2), "max_sesion": round(float(hoy["high"].max()), 2),
                        "min_sesion": round(float(hoy["low"].min()), 2),
                        "ret_15m_pts": round(float(hoy["close"].iloc[-1] - hoy["close"].iloc[max(0, len(hoy) - 16)]), 2),
                        "ret_60m_pts": round(float(hoy["close"].iloc[-1] - hoy["close"].iloc[max(0, len(hoy) - 61)]), 2)})
        return out

    # ------------------------------------------------------------ bucles --
    def replay(self, pasos: int | None = None) -> dict:
        """Con BrokerSimulado: avanza barra a barra y corre un ciclo por barra."""
        n = 0
        while (pasos is None or n < pasos) and self.broker.avanzar():
            self.ciclo()
            n += 1
        return self.resumen()

    def resumen(self) -> dict:
        hora = self.reloj()
        cerrados = [t for t in self.broker.cerrados_hoy(None) if t.simbolo == self.ca.simbolo_broker]
        self._registrar_cerrados(hora, cerrados)
        texto = resumen_sesion(cerrados, self.ca.contrato, self.val, self.ca.modo, self.n_bloqueadas)
        self.journal.evento(hora, "resumen_sesion", celda=self.nombre, texto=texto, ciclos=self.n_ciclos, ordenes=self.n_ordenes)
        log.info(f"[{self.nombre}] {texto}")
        return {"texto": texto, "ciclos": self.n_ciclos, "ordenes": self.n_ordenes, "bloqueadas": self.n_bloqueadas,
                "cerrados": cerrados, "carpeta": self.journal.carpeta}


# ----------------------------------------------------------- cartera --
class Cartera:
    """Varias celdas sobre una misma cuenta: guardia compartida, estado.json para el orbe."""

    def __init__(self, broker: Broker, agentes: list[Agente], guardia: Guardia, journal: Journal,
                 estado_path: Path | None = None, modo: str = "observar", reloj=None):
        self.broker = broker
        self.agentes = agentes
        self.guardia = guardia
        self.journal = journal
        self.estado_path = Path(estado_path) if estado_path else RAIZ / "output" / "agente" / "estado.json"
        self.modo = modo
        self.reloj = reloj or ahora_et
        self.ciclos = 0
        self.iniciado = self.reloj()
        self.senales = deque(maxlen=12)
        self.ultimo_error: str | None = None
        self.cerebro = next((ag.cerebro for ag in agentes if ag.cerebro is not None), None)
        self._fecha_auditada: str | None = None
        self._fecha_ciclo: str | None = None
        # v1.8: sesiones y cerebro en vivo
        self.sesion: str | None = None
        self.lectura: dict | None = None
        self.briefing: dict | None = None
        self.sincrono = False                         # replay/pruebas: el cerebro corre en el mismo hilo
        self._hilo: threading.Thread | None = None
        self._resultados: queue.Queue = queue.Queue()
        self._ultima_lectura: pd.Timestamp | None = None
        self._briefing_de: str | None = None          # sesión+fecha del último briefing pedido

    # ------------------------------------------------------- sesiones (v1.8) --
    def _sesion_actual(self, hora: pd.Timestamp) -> str | None:
        ses = self.guardia.lim.sesiones
        return D.sesion_de(hora, list(ses)) if ses else None

    def _activos(self, ses: str | None) -> list[Agente]:
        if not self.guardia.lim.sesiones:
            return list(self.agentes)                    # ventana única (compatibilidad)
        return [ag for ag in self.agentes if ag.ca.sesion == ses]

    def _cerrar_todas(self, hora: pd.Timestamp, motivo: str, q: Cuadro) -> None:
        for p in q.posiciones:
            f = self.broker.cerrar(p, motivo)
            self.journal.evento(hora, "cierre", celda="cartera", ticket=p.ticket, motivo=motivo, ok=f.ok, precio=f.precio,
                                msg=f.mensaje)
            log.warning(f"cartera cierra #{p.ticket}: {motivo} · {f.mensaje}")

    # ----------------------------------------------------- cerebro en vivo --
    def _lanzar(self, tipo: str, fn, *args) -> None:
        def trabajo():
            try:
                self._resultados.put((tipo, fn(*args)))
            except Exception as e:  # noqa: BLE001 — el cerebro nunca tumba la cartera
                log.warning(f"cerebro ({tipo}) falló: {type(e).__name__}: {e}")
                self._resultados.put((tipo, None))
        if self.sincrono:
            trabajo()
            return
        if self._hilo is not None and self._hilo.is_alive():
            return
        self._hilo = threading.Thread(target=trabajo, name=f"cerebro-{tipo}", daemon=True)
        self._hilo.start()

    def _contexto_cerebro(self, hora: pd.Timestamp, ses: str | None, q: Cuadro) -> dict:
        activos = self._activos(ses)
        return {
            "hora_et": f"{hora:%Y-%m-%d %H:%M}", "hora_col": f"{hora.tz_convert(COL):%H:%M}",
            "sesion": ses, "fase": D.etiqueta_fase(hora),
            "cuenta": {"tipo": q.info.tipo, "balance": q.info.balance, "equity": q.info.equity,
                       "algo_trading": q.info.algo_trading},
            "pnl_dia": q.pnl_dia, "cerrados_dia": len(q.cerrados),
            "limites": {"riesgo": self.guardia.lim.riesgo_por_operacion_usd, "max_perdida_diaria": self.guardia.lim.max_perdida_diaria_usd,
                        "piso": self.guardia.lim.piso_cuenta},
            "posiciones": [{"ticket": p.ticket, "simbolo": p.simbolo, "direccion": "long" if p.direccion > 0 else "short",
                            "volumen": p.volumen, "precio": p.precio, "sl": p.sl, "tp": p.tp,
                            "desde": f"{p.hora_apertura:%H:%M}", "no_realizado": p.no_realizado} for p in q.posiciones],
            "celdas": [{"celda": ag.nombre, "puerta": ag.val.linea(), "modo": ag.ca.modo,
                        "mercado": (ag.ultimo or {}).get("contexto"), "spread_ticks": (ag.ultimo or {}).get("spread_ticks"),
                        "guardia": getattr((ag.ultimo or {}).get("decision"), "accion", None),
                        "pensamientos": list(ag.pensamientos)[-8:]} for ag in activos],
            "senales_recientes": list(self.senales)[:5],
            "briefing": None if not self.briefing else {k: self.briefing.get(k) for k in ("sesion", "eventos", "evitar", "sesgo", "resumen")},
            "lectura_anterior": None if not self.lectura else {k: self.lectura.get(k) for k in ("hora", "sesgo", "razon", "lectura")},
        }

    def _consumir_cerebro(self, hora: pd.Timestamp, q: Cuadro) -> None:
        while True:
            try:
                tipo, res = self._resultados.get_nowait()
            except queue.Empty:
                return
            if not res:
                continue
            if tipo == "briefing":
                self.briefing = res | {"hora": f"{hora:%Y-%m-%d %H:%M}"}
                self.journal.evento(hora, "briefing", celda="cerebro", **{k: res.get(k) for k in ("sesion", "eventos", "evitar", "sesgo", "resumen", "modelo", "tokens")})
                carpeta = self.journal.carpeta
                if carpeta is not None:
                    (carpeta / f"briefing_{res.get('sesion')}.md").write_text(
                        f"# Briefing {res.get('sesion')} · {hora:%Y-%m-%d %H:%M} ET ({res.get('modelo')})\n\n{res.get('texto', '')}\n",
                        encoding="utf-8")
                log.info(f"cerebro · briefing {res.get('sesion')}: {res.get('resumen', '')[:200]}")
            elif tipo == "lectura":
                vig = hora + pd.Timedelta(minutes=(self.cerebro.lectura_cada_min if self.cerebro else 20) + 2)
                self.lectura = res | {"hora": f"{hora:%Y-%m-%d %H:%M}", "vigente_hasta": vig.isoformat()}
                self.journal.evento(hora, "lectura", celda="cerebro", **{k: res.get(k) for k in ("sesgo", "confianza", "permitir_entradas", "cerrar", "razon", "lectura", "vigilar", "modelo", "tokens")})
                for ag in self.agentes:
                    ag.pensamientos.append(f"{hora:%H:%M} cerebro: {res.get('sesgo')} · {res.get('razon')}")
                log.info(f"cerebro · lectura: {res.get('sesgo')} ({res.get('confianza')}) · entradas "
                         f"{'sí' if res.get('permitir_entradas') else 'NO'} · {res.get('razon')}")
                tickets = set(res.get("cerrar") or [])
                for p in q.posiciones:
                    if p.ticket in tickets:
                        f = self.broker.cerrar(p, "cerebro")
                        self.journal.evento(hora, "cierre", celda="cerebro", ticket=p.ticket, motivo="cerebro", ok=f.ok,
                                            precio=f.precio, msg=f.mensaje, razon=res.get("razon"))
                        log.warning(f"cerebro cierra #{p.ticket}: {res.get('razon')} · {f.mensaje}")

    def _lectura_efectiva(self, hora: pd.Timestamp) -> dict | None:
        """Lectura vigente para los agentes; una ventana `evitar` del briefing bloquea entradas aunque la lectura no."""
        if self.briefing:
            m = hora.hour * 60 + hora.minute
            for v in self.briefing.get("evitar") or []:
                a, b = D._minutos(v["desde"]), D._minutos(v["hasta"])
                if (a <= m <= b) if a <= b else (m >= a or m <= b):
                    hasta = hora.normalize() + pd.Timedelta(minutes=b)
                    return {"permitir_entradas": False, "razon": f"briefing: evitar {v['desde']}–{v['hasta']} ET ({v.get('motivo', '')})",
                            "vigente_hasta": (hasta if hasta >= hora else hasta + pd.Timedelta(days=1)).isoformat(),
                            "modelo": self.briefing.get("modelo", "")}
        return self.lectura

    def _pedir_cerebro(self, hora: pd.Timestamp, ses: str | None, q: Cuadro) -> None:
        cb = self.cerebro
        if cb is None or ses is None or not cb.disponible():
            return
        hoy = fecha_operativa(hora)
        clave = f"{hoy}:{ses}"
        if cb.briefing_activo and self._briefing_de != clave:
            self._briefing_de = clave
            self._lanzar("briefing", cb.briefing, hoy, ses, f"{hora:%H:%M} ET ({hora.tz_convert(COL):%H:%M} Bogotá)",
                         self._contexto_cerebro(hora, ses, q))
            return
        if self._ultima_lectura is None or hora - self._ultima_lectura >= pd.Timedelta(minutes=cb.lectura_cada_min):
            self._ultima_lectura = hora
            self._lanzar("lectura", cb.lectura, hoy, self._contexto_cerebro(hora, ses, q))

    def auditar(self, carpeta: Path | None, estado: dict | None = None) -> Path | None:
        """Auditoría del día con el cerebro (si está activo). Una vez por fecha."""
        if self.cerebro is None or carpeta is None:
            return None
        fecha = Path(carpeta).name
        if fecha == self._fecha_auditada:
            return None
        self._fecha_auditada = fecha
        try:
            return self.cerebro.auditoria_diaria(Path(carpeta), estado)
        except Exception as e:  # noqa: BLE001
            log.warning(f"auditoría diaria falló: {type(e).__name__}: {e}")
            return None

    def ciclo(self) -> list[dict]:
        hora = self.reloj()
        try:
            info = self.broker.cuenta()
            q = Cuadro(info, self.broker.posiciones(None), self.broker.cerrados_hoy(None))
        except Exception as e:  # noqa: BLE001 — sin cuenta no hay ciclo; se reintenta (y reconecta) en el siguiente
            self.ultimo_error = f"cuenta: {type(e).__name__}: {e}"
            log.exception("no se pudo leer la cuenta del broker; reintento en el próximo ciclo")
            self.journal.evento(hora, "error", celda="cartera", error=self.ultimo_error)
            self.ciclos += 1
            try:
                self.broker.desconectar()
                self.broker.conectar()
            except Exception as e2:  # noqa: BLE001
                log.warning(f"reconexión fallida: {type(e2).__name__}: {e2}")
            return []
        salidas = []
        ses = self._sesion_actual(hora)
        if ses != self.sesion:
            self.journal.evento(hora, "cambio_sesion", celda="cartera", de=self.sesion, a=ses, fase=D.etiqueta_fase(hora))
            log.info(f"sesión: {self.sesion} → {ses} ({D.etiqueta_fase(hora)})")
            self.sesion = ses
            self.lectura = None
            self._ultima_lectura = None
        self._consumir_cerebro(hora, q)
        activos = self._activos(ses)
        if self.guardia.lim.sesiones and q.posiciones and (not activos or self.guardia.kill_switch_activo()):
            # entre sesiones (o kill switch sin agente de la sesión) no queda nada abierto
            self._cerrar_todas(hora, "kill_switch" if self.guardia.kill_switch_activo() else "fuera_de_sesion", q)
        lec = self._lectura_efectiva(hora)
        for ag in activos:
            ag.lectura = lec
            try:
                r = ag.ciclo(q)
                salidas.append(r)
                if r.get("senal") is not None:
                    s = r["senal"]
                    self.senales.appendleft({"hora": f"{hora:%H:%M}", "celda": ag.nombre, "direccion": s.direccion,
                                             "entrada": s.entrada, "volumen": getattr(s, "volumen", 0.0),
                                             "enviada": r["enviada"], "guardia": r["decision"].accion,
                                             "vigilante": r["veredicto"].accion, "motivos": r["decision"].motivos})
                self.ultimo_error = None
            except Exception as e:  # noqa: BLE001 — una celda rota no tumba la cartera; queda en estado.json
                self.ultimo_error = f"{ag.nombre}: {type(e).__name__}: {e}"
                log.exception(f"[{ag.nombre}] error en el ciclo")
                self.journal.evento(hora, "error", celda=ag.nombre, error=self.ultimo_error)
        self.ciclos += 1
        try:
            self._pedir_cerebro(hora, ses, q)
        except Exception as e:  # noqa: BLE001
            log.warning(f"cerebro: no se pudo pedir lectura/briefing: {type(e).__name__}: {e}")
        if self.sincrono:
            self._consumir_cerebro(hora, q)
        estado = self.escribir_estado(hora, info, q)
        # auditoría del día operativo: tras el cierre de NY (una vez) o al cambiar el día operativo
        f = fecha_operativa(hora)
        m = hora.hour * 60 + hora.minute
        if self._fecha_ciclo and f != self._fecha_ciclo:
            self.auditar(self.journal.raiz / self._fecha_ciclo, estado)
        elif m >= 16 * 60 and self.journal.carpeta is not None:
            self.auditar(self.journal.carpeta, estado)
        self._fecha_ciclo = f
        return salidas

    def escribir_estado(self, hora: pd.Timestamp, info: InfoCuenta, q: Cuadro) -> dict:
        agentes = []
        for ag in self.agentes:
            u = ag.ultimo or {}
            ver = u.get("veredicto")
            dec = u.get("decision")
            s = u.get("senal")
            agentes.append({
                "celda": ag.nombre, "sesion": ag.ca.sesion, "activa": ag in self._activos(self.sesion),
                "estrategia": ag.ca.estrategia, "contrato": ag.ca.contrato.symbol,
                "simbolo": ag.ca.simbolo_broker, "modo": ag.ca.modo, "puerta": ag.val.linea(),
                "accion": ver.accion if ver else "sin ciclo", "resumen": ver.resumen if ver else "",
                "observaciones": [asdict(o) for o in ver.observaciones] if ver else [],
                "guardia": dec.accion if dec else "", "motivos": dec.motivos if dec else [],
                "regimen": u.get("regimen"), "ultimo_precio": u.get("ultimo_precio"), "atraso": u.get("atraso"),
                "spread_ticks": u.get("spread_ticks"),
                "senal": None if s is None else {"id": s.id, "direccion": s.direccion, "entrada": s.entrada, "stop": s.stop,
                                                 "objetivo": s.objetivo, "volumen": getattr(s, "volumen", 0.0),
                                                 "riesgo_usd": s.riesgo_usd, "rr": s.rr, "enviada": u.get("enviada")},
                "operable": ag.spec.operable if ag.spec else None, "ordenes": ag.n_ordenes, "bloqueadas": ag.n_bloqueadas,
            })
        estado = {
            "hora_et": f"{hora:%Y-%m-%d %H:%M:%S}", "hora_col": f"{hora.tz_convert(COL):%H:%M}", "escrito_epoch": time.time(),
            "pid": os.getpid(), "ciclos": self.ciclos, "iniciado": f"{self.iniciado:%Y-%m-%d %H:%M}", "modo": self.modo,
            "cuenta": {"login": info.login, "servidor": info.servidor, "tipo": info.tipo, "balance": info.balance,
                       "equity": info.equity, "moneda": info.moneda, "algo_trading": info.algo_trading},
            "pnl_dia": q.pnl_dia, "cerrados_hoy": len(q.cerrados),
            "limites": {"riesgo_por_operacion": self.guardia.lim.riesgo_por_operacion_usd,
                        "max_perdida_diaria": self.guardia.lim.max_perdida_diaria_usd,
                        "piso_cuenta": self.guardia.lim.piso_cuenta, "max_operaciones_dia": self.guardia.lim.max_operaciones_dia},
            "kill_switch": self.guardia.kill_switch_activo(), "pausa": self.guardia.pausa_activa(),
            "piso_tocado": self.guardia.piso_tocado,
            "posiciones": [{"ticket": p.ticket, "simbolo": p.simbolo, "direccion": "long" if p.direccion > 0 else "short",
                            "volumen": p.volumen, "precio": p.precio, "sl": p.sl, "tp": p.tp,
                            "desde": f"{p.hora_apertura:%H:%M}", "no_realizado": p.no_realizado} for p in q.posiciones],
            "sesion": self.sesion, "fase": D.etiqueta_fase(hora),
            "cerebro": None if self.cerebro is None else {
                "disponible": self.cerebro.disponible(), "modelo": self.cerebro.modelo, "gasto": self.cerebro.gasto(),
                "lectura": self.lectura, "briefing": None if not self.briefing else
                {k: self.briefing.get(k) for k in ("sesion", "hora", "eventos", "evitar", "sesgo", "resumen")}},
            "agentes": agentes, "senales_recientes": list(self.senales), "ultimo_error": self.ultimo_error,
            "journal": str(self.journal.carpeta) if self.journal.carpeta else None,
        }
        self.estado_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.estado_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(estado, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        os.replace(tmp, self.estado_path)
        return estado

    def correr(self, intervalo_s: int = 60, max_ciclos: int | None = None) -> list[dict]:
        """En vivo: un ciclo por minuto, alineado al cierre de barra (segundo 2 de cada minuto)."""
        n = 0
        try:
            while max_ciclos is None or n < max_ciclos:
                try:
                    self.ciclo()
                except KeyboardInterrupt:
                    raise
                except Exception as e:  # noqa: BLE001 — el bucle en vivo no se cae por un ciclo roto
                    self.ultimo_error = f"ciclo: {type(e).__name__}: {e}"
                    log.exception("error no previsto en el ciclo; sigo en el próximo")
                n += 1
                if max_ciclos is not None and n >= max_ciclos:
                    break
                ahora = pd.Timestamp.now(tz=ET)
                espera = intervalo_s - (ahora.second + ahora.microsecond / 1e6) + 2
                time.sleep(max(1.0, espera))
        except KeyboardInterrupt:
            log.warning("interrupción manual: cerrando posiciones de Hermes")
            for p in self.broker.posiciones(None):
                self.broker.cerrar(p, "interrupcion")
        return [ag.resumen() for ag in self.agentes]

    def replay(self, pasos: int | None = None) -> list[dict]:
        self.sincrono = True
        n = 0
        while (pasos is None or n < pasos) and self.broker.avanzar():
            self.ciclo()
            n += 1
        return [ag.resumen() for ag in self.agentes]


# ----------------------------------------------------------- fábrica --
def construir(c: Config, broker: Broker, estrategia: str, contrato: str, modo: str, clasif: str = "reglas",
              firma: str = "apex_50k_intraday", corrida: Path | None = None, journal_raiz: Path | None = None,
              barras_historia: int | None = None, reloj=None, guardia: Guardia | None = None,
              journal: Journal | None = None, params: dict | None = None, cerebro=None, sesion: str = "ny") -> Agente:
    """Arma agente + guardia + vigilante + journal desde la config y la corrida vigente."""
    from ..core.prop_sim import contratos_desde_config
    from ..core.strategies import SIN_REGIMEN
    from ..senal import cargar_validacion

    specs = contratos_desde_config(c.contratos)
    if contrato not in specs:
        raise SystemExit(f"Contrato desconocido: {contrato}. Opciones: {list(specs)}")
    if estrategia not in ESTRATEGIAS:
        raise SystemExit(f"Estrategia desconocida: {estrategia}. Opciones: {list(ESTRATEGIAS)}")
    clasif = "ninguno" if estrategia in SIN_REGIMEN else clasif
    val, ent = cargar_validacion(contrato, clasif, estrategia, corrida)
    if params is None:
        params = ent.get("params") or {k: v[0] for k, v in c.grilla(estrategia).items()}
    params = {k: v for k, v in params.items() if k != "dummy"}
    ag_cfg = c.agente
    lim = Limites.desde_config(ag_cfg)
    max_bars = int(c.estrategias[estrategia].get("max_bars", c.walkforward["max_bars"]))
    ca = ConfigAgente(estrategia=estrategia, contrato=specs[contrato],
                      simbolo_broker=str(ag_cfg["simbolos"].get(contrato, contrato)), modo=modo, clasif=clasif,
                      params=params, firma=firma,
                      barras_historia=int(barras_historia or ag_cfg["barras_historia"]), max_bars=max_bars,
                      rth=(c.hermes["rth_inicio"], c.hermes["rth_fin"]), sesion=sesion,
                      max_spread_ticks=(float(ag_cfg["spread_max_ticks"][contrato])
                                        if contrato in ag_cfg.get("spread_max_ticks", {}) else None))
    vig = Vigilante(specs[contrato], lim, val, modo, max_bars=max_bars)
    vig.max_spread_ticks = ca.max_spread_ticks
    if cerebro is None:
        from .cerebro import cerebro_desde_config
        cerebro = cerebro_desde_config(c)
        if not cerebro.activo:
            cerebro = None
    return Agente(broker, c, ca, guardia or Guardia(lim), vig, journal or Journal(journal_raiz), val, reloj=reloj,
                  cerebro=cerebro)
