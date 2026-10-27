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
from .journal import Journal, ahora_et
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

    @property
    def nombre(self) -> str:
        return f"{self.ca.estrategia}/{self.ca.contrato.symbol}→{self.ca.simbolo_broker}"

    # ---------------------------------------------------------- helpers --
    def _nuevo_dia(self, hora: pd.Timestamp, info: InfoCuenta) -> None:
        f = f"{hora:%Y-%m-%d}"
        if f != self._fecha:
            self._fecha = f
            self.n_bloqueadas = 0
            self.spec = self.broker.especificacion(self.ca.simbolo_broker)
            self.journal.evento(hora, "inicio_sesion", celda=self.nombre, modo=self.ca.modo, estrategia=self.ca.estrategia,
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
        bars = D.añadir_indicadores(D.filtrar_rth(raw, *self.ca.rth)) if len(raw) else raw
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

        vol = float(getattr(senal, "volumen", 0.0)) if senal else 0.0
        ctx = Contexto(hora=hora, modo=self.ca.modo, es_demo=info.es_demo, pnl_dia=q.pnl_dia, equity=info.equity,
                       operaciones_dia=len(q.cerrados) + len(q.posiciones), posiciones_simbolo=len(posiciones),
                       posiciones_cuenta=len(q.posiciones), spread_ticks=tick.spread / self.ca.contrato.tick_size,
                       volumen_pedido=vol, barras_sin_datos=atraso, puerta_aprobada=self.val.aprobada,
                       hay_senal=senal is not None, operable=(self.spec.operable if self.spec else True),
                       algo_trading=info.algo_trading, max_spread_ticks=self.ca.max_spread_ticks)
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

        ver = self.vigilante.observar(hora, raw, bars, regimen, tick, info, q.cerrados, posiciones, senal, decision)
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
            if decision.permitido and ver.accion == "continuar" and vol > 0 and self.cerebro is not None:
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
                                     "piso": self.guardia.lim.piso_cuenta}},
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
                       "spread_ticks": ctx.spread_ticks, "ultimo_precio": float(bars["close"].iloc[-1]) if len(bars) else None}
        return self.ultimo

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
        for ag in self.agentes:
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
        estado = self.escribir_estado(hora, info, q)
        # auditoría del día: tras el cierre forzado (una vez) o al cambiar la fecha
        f = f"{hora:%Y-%m-%d}"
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
                "celda": ag.nombre, "estrategia": ag.ca.estrategia, "contrato": ag.ca.contrato.symbol,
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
        n = 0
        while (pasos is None or n < pasos) and self.broker.avanzar():
            self.ciclo()
            n += 1
        return [ag.resumen() for ag in self.agentes]


# ----------------------------------------------------------- fábrica --
def construir(c: Config, broker: Broker, estrategia: str, contrato: str, modo: str, clasif: str = "reglas",
              firma: str = "apex_50k_intraday", corrida: Path | None = None, journal_raiz: Path | None = None,
              barras_historia: int | None = None, reloj=None, guardia: Guardia | None = None,
              journal: Journal | None = None, params: dict | None = None, cerebro=None) -> Agente:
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
                      rth=(c.hermes["rth_inicio"], c.hermes["rth_fin"]),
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
