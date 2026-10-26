"""
Hermes — ejecucion/agente.py
El ciclo del agente, una vez por barra de 1 minuto:

  1. cuenta       → balance y tipo de cuenta (demo/real, informativo) del broker
  2. barras       → últimas N barras cerradas, RTH, indicadores, régimen
  3. cerrados     → trades cerrados hoy (P&L del día, slippage real) al journal
  4. posición     → salida por tiempo (max_bars) si corresponde
  5. señal        → la estrategia sobre la última barra cerrada → SenalOperativa
  6. guardia      → límites duros (kill switch, pérdida diaria, ventana, spread...)
  7. vigilante    → lectura del contexto y veredicto (continuar / pausar / detener)
  8. orden        → solo si hay señal, la guardia permite y el vigilante dice continuar
  9. journal      → todo queda escrito en output/agente/<fecha>/

Modos: observar (nunca envía), senal (solo celdas con veredicto PASA archivado),
tuberia (tamaño fijo, 1 contrato, para medir fills y latencia; NO es evidencia de edge).

Misma lógica que el motor: la señal se decide con el cierre de la barra i y la orden
va a mercado, es decir, se llena en la barra i+1. Una posición a la vez. Nunca overnight.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ..config import Config
from ..core import data as D
from ..core.prop_sim import Contract, PropRules
from ..core.regime import regimen_reglas
from ..core.signal import EstadoCuenta, PresupuestoRiesgo, SenalOperativa, Validacion, generar_senal
from ..core.strategies import ESTRATEGIAS
from ..log import ET, get
from .broker import Broker, Orden, TradeCerrado
from .guardia import Contexto, Guardia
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
    riesgo_max_usd: float = 150.0


@dataclass
class MetaOrden:
    senal: SenalOperativa
    riesgo_usd: float


class Agente:
    def __init__(self, broker: Broker, c: Config, ca: ConfigAgente, guardia: Guardia, vigilante: Vigilante,
                 journal: Journal, validacion: Validacion, reloj=None):
        self.broker = broker
        self.c = c
        self.ca = ca
        self.guardia = guardia
        self.vigilante = vigilante
        self.journal = journal
        self.val = validacion
        self.reloj = reloj or ahora_et
        self.reglas = PropRules.from_config(ca.firma)
        self._meta: dict[str, MetaOrden] = {}          # comentario → señal que originó la orden
        self._vistos: set[int] = set()                  # tickets de trades cerrados ya escritos
        self._fecha: str | None = None
        self.n_bloqueadas = 0
        self.n_ordenes = 0
        self.n_ciclos = 0
        self._ultimo_veredicto = None

    # ---------------------------------------------------------- helpers --
    def _nuevo_dia(self, hora: pd.Timestamp) -> None:
        f = f"{hora:%Y-%m-%d}"
        if f != self._fecha:
            self._fecha = f
            self.n_bloqueadas = 0
            info = self.broker.cuenta()
            self.journal.evento(hora, "inicio_sesion", modo=self.ca.modo, estrategia=self.ca.estrategia,
                                contrato=self.ca.contrato.symbol, simbolo_broker=self.ca.simbolo_broker,
                                params=self.ca.params, puerta=self.val.linea(),
                                cuenta={"login": info.login, "servidor": info.servidor,
                                        "tipo": "DEMO" if info.es_demo else "REAL", "balance": info.balance})

    def _registrar_cerrados(self, hora: pd.Timestamp, cerrados: list[TradeCerrado]) -> None:
        for t in cerrados:
            if t.ticket in self._vistos:
                continue
            self._vistos.add(t.ticket)
            m = self._meta.get(t.comentario)
            if m is not None:
                s = m.senal
                self.journal.trade(hora, t, self.ca.modo, s.setup, s.regimen, s.stop, s.objetivo, m.riesgo_usd)
            else:
                self.journal.trade(hora, t, self.ca.modo, self.ca.estrategia, "n/d", 0.0, 0.0, 0.0)
            log.info(f"trade cerrado #{t.ticket}: {t.motivo} · {t.pnl:+.2f} USD · slippage {t.slippage_pts}")

    def _senal_de_la_barra(self, bars: pd.DataFrame, regimen: pd.Series, info, cerrados) -> SenalOperativa | None:
        fn = ESTRATEGIAS[self.ca.estrategia]
        sigs = fn(bars, regimen, **self.ca.params)
        ult = [s for s in sigs if s.idx == len(bars) - 1]
        if not ult:
            return None
        piso = info.balance - (self.reglas.max_loss_limit if self.reglas.max_loss_limit else 0.0)
        cuenta = EstadoCuenta(reglas=self.reglas, balance=info.balance, piso=piso,
                              pnl_dia=float(sum(t.pnl for t in cerrados)), operaciones_dia=len(cerrados),
                              max_operaciones_dia=self.guardia.lim.max_operaciones_dia)
        pres = PresupuestoRiesgo(max_usd=self.ca.riesgo_max_usd, max_contratos=self.guardia.lim.max_contratos)
        s = generar_senal(ult[0], bars, cuenta, self.val, self.ca.contrato, pres, max_barras=self.ca.max_bars)
        if self.ca.modo == "tuberia":
            # Tubería: tamaño fijo (1 contrato por config) aunque la puerta no haya pasado. La guardia
            # y el vigilante siguen mandando. Se etiqueta para que nunca se confunda con edge.
            n = self.guardia.lim.max_contratos
            s.contratos = n
            s.riesgo_usd = round(s.pts_riesgo * self.ca.contrato.point_value * n, 2)
            s.objetivo_usd = round(s.pts_objetivo * self.ca.contrato.point_value * n, 2)
            s.limitante = "modo tubería (tamaño fijo, no autoriza capital real)"
            s.avisos.append("MODO TUBERÍA: mide fills y latencia. No es evidencia de edge.")
        return s

    # ------------------------------------------------------------ ciclo --
    def ciclo(self) -> dict:
        hora = self.reloj()
        self.n_ciclos += 1
        self._nuevo_dia(hora)
        info = self.broker.cuenta()
        sim = self.ca.simbolo_broker

        raw = self.broker.barras(sim, self.ca.barras_historia)
        bars = D.añadir_indicadores(D.filtrar_rth(raw, *self.ca.rth)) if len(raw) else raw
        regimen = regimen_reglas(bars) if len(bars) >= 50 else pd.Series(dtype=object)
        tick = self.broker.tick(sim)
        cerrados = self.broker.cerrados_hoy(sim)
        self._registrar_cerrados(hora, cerrados)
        posiciones = self.broker.posiciones(sim)
        pnl_dia = float(sum(t.pnl for t in cerrados))

        # salida por tiempo (misma regla que el motor: max_bars)
        for p in posiciones:
            if (hora - p.hora_apertura) >= pd.Timedelta(minutes=self.ca.max_bars):
                f = self.broker.cerrar(p, "tiempo")
                self.journal.evento(hora, "cierre", ticket=p.ticket, motivo="tiempo", ok=f.ok, precio=f.precio, msg=f.mensaje)
                log.info(f"cierre por tiempo #{p.ticket}: {f.mensaje}")
        posiciones = self.broker.posiciones(sim)

        atraso = 0
        if len(raw):
            atraso = int(max(0.0, (hora - (pd.Timestamp(raw.index[-1]) + pd.Timedelta(minutes=1))).total_seconds() // 60))

        senal = None
        if len(bars) >= 50 and len(regimen):
            senal = self._senal_de_la_barra(bars, regimen, info, cerrados)

        ctx = Contexto(hora=hora, es_demo=info.es_demo, modo=self.ca.modo, pnl_dia=pnl_dia,
                       operaciones_dia=len(cerrados) + len(posiciones), posiciones_abiertas=len(posiciones),
                       spread_ticks=tick.spread / self.ca.contrato.tick_size,
                       contratos_pedidos=senal.contratos if senal else 0, barras_sin_datos=atraso,
                       puerta_aprobada=self.val.aprobada, hay_senal=senal is not None)
        decision = self.guardia.evaluar(ctx)

        if decision.cerrar and posiciones:
            for p in posiciones:
                motivo = "cierre_forzado" if "cierre forzado" in " ".join(decision.motivos) else "guardia"
                f = self.broker.cerrar(p, motivo)
                self.journal.evento(hora, "cierre", ticket=p.ticket, motivo=motivo, ok=f.ok, precio=f.precio,
                                    msg=f.mensaje, razon=decision.motivos)
                log.warning(f"guardia cierra #{p.ticket}: {decision.motivos}")
            posiciones = self.broker.posiciones(sim)
        if decision.accion == "abortar":
            self.journal.evento(hora, "abortar", motivos=decision.motivos)
            raise RuntimeError("; ".join(decision.motivos))

        ver = self.vigilante.observar(hora, raw, bars, regimen, tick, info, cerrados, posiciones, senal, decision)
        self._ultimo_veredicto = ver
        self.journal.pensamiento(hora, ver)
        log.info(ver.resumen)

        enviada = False
        if senal is not None:
            self.journal.evento(hora, "senal", id=senal.id, direccion=senal.direccion, entrada=senal.entrada,
                                stop=senal.stop, objetivo=senal.objetivo, contratos=senal.contratos,
                                rr=senal.rr, regimen=senal.regimen, aprobada=senal.aprobada,
                                guardia=decision.accion, vigilante=ver.accion, motivos=decision.motivos)
            if decision.permitido and ver.accion == "continuar" and senal.contratos > 0:
                com = f"h:{senal.id}:{self.ca.modo[:3]}"
                orden = Orden(sim, +1 if senal.direccion == "long" else -1, float(senal.contratos), senal.stop,
                              senal.objetivo, com, precio_esperado=senal.entrada)
                fill = self.broker.enviar(orden)
                self.n_ordenes += int(fill.ok)
                enviada = fill.ok
                if fill.ok:
                    self._meta[com] = MetaOrden(senal, senal.riesgo_usd)
                self.journal.evento(hora, "orden", id=senal.id, ok=fill.ok, ticket=fill.ticket, precio=fill.precio,
                                    msg=fill.mensaje, orden=orden)
                (log.info if fill.ok else log.error)(f"orden {senal.id} {senal.direccion} {senal.contratos}x @ mercado · {fill.mensaje}")
            else:
                self.n_bloqueadas += 1
                log.info(f"señal {senal.id} {senal.direccion} NO enviada · guardia {decision.accion} · vigilante {ver.accion}")

        return {"hora": hora, "senal": senal, "decision": decision, "veredicto": ver, "enviada": enviada,
                "posiciones": len(posiciones), "pnl_dia": pnl_dia, "cerrados": len(cerrados)}

    # ------------------------------------------------------------ bucles --
    def replay(self, pasos: int | None = None) -> dict:
        """Con BrokerSimulado: avanza barra a barra y corre un ciclo por barra."""
        n = 0
        while (pasos is None or n < pasos) and self.broker.avanzar():
            self.ciclo()
            n += 1
        return self.resumen()

    def correr(self, intervalo_s: int = 60, max_ciclos: int | None = None) -> dict:
        """En vivo: un ciclo por minuto, alineado al cierre de barra (segundo 2 de cada minuto)."""
        n = 0
        try:
            while max_ciclos is None or n < max_ciclos:
                self.ciclo()
                n += 1
                if max_ciclos is not None and n >= max_ciclos:
                    break
                ahora = pd.Timestamp.now(tz=ET)
                espera = intervalo_s - (ahora.second + ahora.microsecond / 1e6) + 2
                time.sleep(max(1.0, espera))
        except KeyboardInterrupt:
            log.warning("interrupción manual: cerrando posiciones de Hermes")
            for p in self.broker.posiciones(self.ca.simbolo_broker):
                self.broker.cerrar(p, "interrupcion")
        return self.resumen()

    def resumen(self) -> dict:
        hora = self.reloj()
        cerrados = self.broker.cerrados_hoy(self.ca.simbolo_broker)
        self._registrar_cerrados(hora, cerrados)
        texto = resumen_sesion(cerrados, self.ca.contrato, self.val, self.ca.modo, self.n_bloqueadas)
        self.journal.evento(hora, "resumen_sesion", texto=texto, ciclos=self.n_ciclos, ordenes=self.n_ordenes)
        log.info(texto)
        return {"texto": texto, "ciclos": self.n_ciclos, "ordenes": self.n_ordenes, "bloqueadas": self.n_bloqueadas,
                "cerrados": cerrados, "carpeta": self.journal.carpeta}


# ----------------------------------------------------------- fábrica --
def construir(c: Config, broker: Broker, estrategia: str, contrato: str, modo: str, clasif: str = "reglas",
              firma: str = "apex_50k_intraday", corrida: Path | None = None, journal_raiz: Path | None = None,
              barras_historia: int | None = None, reloj=None) -> Agente:
    """Arma agente + guardia + vigilante + journal desde la config y la corrida vigente."""
    from ..core.prop_sim import contratos_desde_config
    from ..core.strategies import SIN_REGIMEN
    from ..senal import cargar_validacion
    from .guardia import Limites

    specs = contratos_desde_config(c.contratos)
    if contrato not in specs:
        raise SystemExit(f"Contrato desconocido: {contrato}. Opciones: {list(specs)}")
    if estrategia not in ESTRATEGIAS:
        raise SystemExit(f"Estrategia desconocida: {estrategia}. Opciones: {list(ESTRATEGIAS)}")
    clasif = "ninguno" if estrategia in SIN_REGIMEN else clasif
    val, ent = cargar_validacion(contrato, clasif, estrategia, corrida)
    params = ent.get("params") or {k: v[0] for k, v in c.grilla(estrategia).items()}
    params = {k: v for k, v in params.items() if k != "dummy"}
    ag_cfg = c.agente
    lim = Limites.desde_config(ag_cfg)
    max_bars = int(c.estrategias[estrategia].get("max_bars", c.walkforward["max_bars"]))
    ca = ConfigAgente(estrategia=estrategia, contrato=specs[contrato],
                      simbolo_broker=str(ag_cfg["simbolos"].get(contrato, contrato)), modo=modo, clasif=clasif,
                      params=params, firma=firma,
                      barras_historia=int(barras_historia or ag_cfg["barras_historia"]), max_bars=max_bars,
                      rth=(c.hermes["rth_inicio"], c.hermes["rth_fin"]))
    vig = Vigilante(specs[contrato], lim, val, modo, max_bars=max_bars)
    return Agente(broker, c, ca, Guardia(lim), vig, Journal(journal_raiz), val, reloj=reloj)
