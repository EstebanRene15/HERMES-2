"""
Hermes — ejecucion/broker.py
Adaptadores de broker. Interfaz mínima que necesita el agente:

  conectar() / desconectar()
  cuenta()               → InfoCuenta (login, servidor, es_demo, balance, equity, algo_trading)
  especificacion(simbolo) → Especificacion (valor del punto por lote, tick, volúmenes, operable)
  tick(simbolo)          → Tick (bid, ask)
  barras(simbolo, n)     → DataFrame OHLCV de 1 min, índice tz America/New_York, SOLO barras cerradas
  posiciones(simbolo)    → lista de Posicion (None → todas las de Hermes)
  enviar(Orden)          → Fill (a mercado, con SL y TP adjuntos)
  cerrar(Posicion)       → Fill
  cerrados_hoy(simbolo)  → trades cerrados en la sesión (None → todos; P&L del día y slippage real)

BrokerMT5 importa MetaTrader5 de forma perezosa (solo Windows, requiere el terminal
instalado). Registra en el log si la cuenta es DEMO o REAL y si el terminal tiene el
Algo Trading activado; en qué cuenta se opera lo decide Esteban. Credenciales SOLO en
HERMES_MT5_LOGIN/PASSWORD/SERVER.

BrokerSimulado reproduce barras históricas o sintéticas con fills conservadores
(apertura de la barra siguiente ± slippage; si una barra toca stop y objetivo, stop).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

import pandas as pd

from ..core.data import TZ
from ..log import get

log = get("broker")

ET = TZ


class BrokerError(RuntimeError):
    pass


# ---------------------------------------------------------------- tipos --
@dataclass(frozen=True)
class InfoCuenta:
    login: int
    servidor: str
    es_demo: bool
    balance: float
    equity: float
    moneda: str = "USD"
    algo_trading: bool = True        # MT5: botón "Algo Trading" del terminal

    @property
    def tipo(self) -> str:
        return "DEMO" if self.es_demo else "REAL"


@dataclass(frozen=True)
class Especificacion:
    """Lo que hace falta para dimensionar y mandar una orden en ESTE broker."""
    simbolo: str
    valor_punto_lote: float      # USD por punto de precio por 1.0 de volumen
    tick_size: float             # paso mínimo de precio del símbolo
    vol_min: float
    vol_max: float
    vol_step: float
    operable: bool = True
    descripcion: str = ""
    stops_level_pts: float = 0.0  # distancia mínima del SL/TP al precio, en puntos

    def redondear_volumen(self, v: float) -> float:
        if v <= 0:
            return 0.0
        pasos = int(v / self.vol_step + 1e-9)
        v = round(pasos * self.vol_step, 6)
        if v < self.vol_min:
            return 0.0
        return min(v, self.vol_max)

    def redondear_precio(self, p: float) -> float:
        return round(round(p / self.tick_size) * self.tick_size, 6)


@dataclass(frozen=True)
class Tick:
    bid: float
    ask: float
    hora: pd.Timestamp

    @property
    def spread(self) -> float:
        return self.ask - self.bid


@dataclass
class Posicion:
    ticket: int
    simbolo: str
    direccion: int            # +1 long, -1 short
    volumen: float
    precio: float
    sl: float
    tp: float
    hora_apertura: pd.Timestamp
    comentario: str = ""
    no_realizado: float = 0.0


@dataclass(frozen=True)
class Orden:
    simbolo: str
    direccion: int
    volumen: float
    sl: float
    tp: float
    comentario: str = ""
    precio_esperado: float | None = None   # cierre de la señal; sirve para medir slippage real


@dataclass(frozen=True)
class Fill:
    ok: bool
    ticket: int
    precio: float
    hora: pd.Timestamp | None
    mensaje: str = ""


@dataclass
class TradeCerrado:
    ticket: int
    simbolo: str
    direccion: int
    volumen: float
    entrada: float
    salida: float
    hora_entrada: pd.Timestamp
    hora_salida: pd.Timestamp
    pnl: float                 # neto de comisión según el broker
    motivo: str = ""
    comentario: str = ""
    precio_esperado: float | None = None

    @property
    def slippage_pts(self) -> float | None:
        """Entrada real vs. cierre de la señal, en puntos, adverso positivo."""
        if self.precio_esperado is None:
            return None
        return (self.entrada - self.precio_esperado) * self.direccion


class Broker(Protocol):
    def conectar(self) -> InfoCuenta: ...
    def desconectar(self) -> None: ...
    def cuenta(self) -> InfoCuenta: ...
    def especificacion(self, simbolo: str) -> Especificacion: ...
    def tick(self, simbolo: str) -> Tick: ...
    def barras(self, simbolo: str, n: int) -> pd.DataFrame: ...
    def posiciones(self, simbolo: str | None = None) -> list[Posicion]: ...
    def enviar(self, orden: Orden) -> Fill: ...
    def cerrar(self, pos: Posicion, motivo: str = "") -> Fill: ...
    def cerrados_hoy(self, simbolo: str | None = None) -> list[TradeCerrado]: ...


# ------------------------------------------------------------- simulado --
@dataclass
class BrokerSimulado:
    """
    Reproduce un DataFrame de barras de 1 min (índice ET) barra a barra.
    `cursor` es la última barra CERRADA visible. `avanzar()` cierra la siguiente
    barra, llena órdenes pendientes en su apertura y evalúa SL/TP.
    """
    bars: pd.DataFrame
    tick_size: float = 0.25
    point_value: float = 5.0
    slippage_ticks: float = 0.5
    comision_rt: float = 1.24
    balance_inicial: float = 50_000.0
    es_demo: bool = True
    cursor: int = 0
    simbolo: str = "MES"
    vol_min: float = 1.0
    vol_step: float = 1.0
    _pos: Posicion | None = None
    _pendiente: Orden | None = None
    _cerrados: list[TradeCerrado] = field(default_factory=list)
    _next_ticket: int = 1
    _pnl: float = 0.0
    _fills_entrada: dict[int, tuple[pd.Timestamp, float | None, str]] = field(default_factory=dict)

    def conectar(self) -> InfoCuenta:
        return self.cuenta()

    def desconectar(self) -> None:
        pass

    @property
    def ahora(self) -> pd.Timestamp:
        """Reloj simulado: un minuto después del cierre de la última barra visible."""
        return pd.Timestamp(self.bars.index[self.cursor]) + pd.Timedelta(minutes=1)

    def cuenta(self) -> InfoCuenta:
        bal = self.balance_inicial + self._pnl
        eq = bal + (self._no_realizado() if self._pos else 0.0)
        return InfoCuenta(login=0, servidor="simulado", es_demo=self.es_demo, balance=bal, equity=eq)

    def especificacion(self, simbolo: str) -> Especificacion:
        return Especificacion(simbolo, self.point_value, self.tick_size, self.vol_min, 100.0, self.vol_step, True, "simulado")

    def _no_realizado(self) -> float:
        c = float(self.bars["close"].iloc[self.cursor])
        return (c - self._pos.precio) * self._pos.direccion * self.point_value * self._pos.volumen

    def tick(self, simbolo: str) -> Tick:
        c = float(self.bars["close"].iloc[self.cursor])
        return Tick(bid=c - self.tick_size / 2, ask=c + self.tick_size / 2, hora=self.ahora)

    def barras(self, simbolo: str, n: int) -> pd.DataFrame:
        ini = max(0, self.cursor + 1 - n)
        return self.bars.iloc[ini:self.cursor + 1][["open", "high", "low", "close", "volume"]].copy()

    def posiciones(self, simbolo: str | None = None) -> list[Posicion]:
        if self._pos is None:
            return []
        self._pos.no_realizado = self._no_realizado()
        return [self._pos]

    def enviar(self, orden: Orden) -> Fill:
        if self._pos is not None:
            return Fill(False, 0, 0.0, None, "ya hay una posición abierta")
        if self._pendiente is not None:
            return Fill(False, 0, 0.0, None, "ya hay una orden pendiente")
        self._pendiente = orden
        return Fill(True, self._next_ticket, 0.0, None, "pendiente: se llena en la apertura de la próxima barra")

    def cerrar(self, pos: Posicion, motivo: str = "") -> Fill:
        if self._pos is None:
            return Fill(False, 0, 0.0, None, "sin posición")
        c = float(self.bars["close"].iloc[self.cursor])
        salida = c - pos.direccion * self.slippage_ticks * self.tick_size
        self._cerrar_en(salida, self.ahora, motivo or "manual")
        return Fill(True, pos.ticket, salida, self.ahora)

    def cerrados_hoy(self, simbolo: str | None = None) -> list[TradeCerrado]:
        hoy = (self.ahora + pd.Timedelta(hours=6)).date()           # día operativo 18:00→18:00 ET
        return [t for t in self._cerrados if (t.hora_salida + pd.Timedelta(hours=6)).date() == hoy]

    # ------------------------------------------------------------ motor --
    def _cerrar_en(self, salida: float, hora: pd.Timestamp, motivo: str) -> None:
        p = self._pos
        bruto = (salida - p.precio) * p.direccion * self.point_value * p.volumen
        pnl = bruto - self.comision_rt * p.volumen
        h_ent, esperado, com = self._fills_entrada.pop(p.ticket, (p.hora_apertura, None, p.comentario))
        self._cerrados.append(TradeCerrado(p.ticket, p.simbolo, p.direccion, p.volumen, p.precio, salida,
                                           h_ent, hora, pnl, motivo, com, esperado))
        self._pnl += pnl
        self._pos = None

    def avanzar(self) -> bool:
        """Cierra la siguiente barra. False si no hay más datos."""
        if self.cursor + 1 >= len(self.bars):
            return False
        self.cursor += 1
        b = self.bars.iloc[self.cursor]
        hora = pd.Timestamp(self.bars.index[self.cursor])
        if self._pendiente is not None:
            o, self._pendiente = self._pendiente, None
            precio = float(b["open"]) + o.direccion * self.slippage_ticks * self.tick_size
            self._pos = Posicion(self._next_ticket, o.simbolo, o.direccion, o.volumen, precio, o.sl, o.tp, hora, o.comentario)
            self._fills_entrada[self._next_ticket] = (hora, o.precio_esperado, o.comentario)
            self._next_ticket += 1
        if self._pos is not None:
            p = self._pos
            hi, lo = float(b["high"]), float(b["low"])
            toca_stop = lo <= p.sl if p.direccion > 0 else hi >= p.sl
            toca_tp = hi >= p.tp if p.direccion > 0 else lo <= p.tp
            if toca_stop:   # conservador: si toca ambos, stop
                salida = p.sl - p.direccion * self.slippage_ticks * self.tick_size
                self._cerrar_en(salida, hora + pd.Timedelta(minutes=1), "stop")
            elif toca_tp:
                self._cerrar_en(p.tp, hora + pd.Timedelta(minutes=1), "objetivo")
        return True


# ------------------------------------------------------------------ MT5 --
class BrokerMT5:
    """
    Adaptador MetaTrader 5. Requiere el terminal instalado y `pip install MetaTrader5`
    (extra `[mt5]`). Si HERMES_MT5_LOGIN/PASSWORD/SERVER están en el entorno se usan;
    si no, se toma la cuenta con la que el terminal ya está conectado.

    `cuenta()` informa `es_demo` (trade_mode == DEMO) y `algo_trading` (botón del
    terminal). No bloquea por tipo de cuenta: la decisión es de Esteban.
    """

    def __init__(self, tz_broker: str = "auto", magic: int = 20261026, desviacion_ticks: int = 20, mt5=None):
        self.tz_broker = tz_broker          # "auto": se mide contra el reloj del servidor al primer tick
        self.magic = magic
        self.desviacion_ticks = desviacion_ticks
        self._mt5 = mt5           # inyectable en pruebas
        self._conectado = False
        self._esperados: dict[int, float] = {}
        self._specs: dict[str, Especificacion] = {}

    TICK_FRESCO_S = 120.0       # residuo máximo tras redondear a la hora: más que eso es un tick viejo (mercado cerrado)
    RESPALDO_TZ = "NY+7"        # reloj de BlackBull: hora de NY + 7 h todo el año (multiactivo/datos.py)

    def _resolver_tz(self, simbolo: str) -> None:
        """tz_broker = "auto": desfase entre la hora del último tick (servidor) y UTC, redondeado a la hora.

        Solo se mide con un tick fresco. Con el mercado cerrado el último tick es del viernes y el "desfase" sale de
        −18 o −36 h: los bots relanzados el 2026-11-07/08 fijaron Etc/GMT+18 y Etc/GMT+36, y el lunes y el martes
        el ciclo cayó con ZoneInfoNotFoundError justo en la barra de la señal (señales perdidas). Sin medición
        fiable no se fija nada: `_a_et` usa el respaldo NY + 7 h y se vuelve a medir con el siguiente tick vivo."""
        if self.tz_broker != "auto":
            return
        t = self.mt5.symbol_info_tick(simbolo)
        if t is None or not t.time:
            raise BrokerError(f"no puedo medir la zona horaria del servidor: sin tick para {simbolo}")
        dif = int(t.time) - pd.Timestamp.now(tz="UTC").timestamp()
        horas = int(round(dif / 3600.0))
        if abs(dif - horas * 3600) > self.TICK_FRESCO_S or not -12 <= horas <= 14:
            if not getattr(self, "_aviso_tz", False):
                log.warning(f"zona horaria del servidor sin medir: el último tick de {simbolo} no es fresco (mercado cerrado); "
                            f"uso {self.RESPALDO_TZ} hasta el próximo tick vivo")
                self._aviso_tz = True
            return
        # Etc/GMT-3 significa UTC+3 (convención POSIX invertida)
        self.tz_broker = "Etc/UTC" if horas == 0 else f"Etc/GMT{-horas:+d}"
        log.info(f"zona horaria del servidor medida: UTC{horas:+d} → tz_broker {self.tz_broker}")

    @property
    def mt5(self):
        if self._mt5 is None:
            try:
                import MetaTrader5 as mt5  # type: ignore
            except ImportError as e:
                raise BrokerError("Falta el paquete MetaTrader5: pip install -e '.[mt5]' (solo Windows, con el terminal instalado)") from e
            self._mt5 = mt5
        return self._mt5

    # --------------------------------------------------------- conexión --
    def conectar(self) -> InfoCuenta:
        m = self.mt5
        login = os.environ.get("HERMES_MT5_LOGIN")
        pwd = os.environ.get("HERMES_MT5_PASSWORD")
        srv = os.environ.get("HERMES_MT5_SERVER")
        if login and pwd and srv:
            ok = m.initialize(login=int(login), password=pwd, server=srv)
        else:
            ok = m.initialize()
        if not ok:
            raise BrokerError(f"MT5 initialize falló: {m.last_error()}")
        self._conectado = True
        info = self.cuenta()
        (log.info if info.es_demo else log.warning)(
            f"MT5 conectado: login {info.login} · {info.servidor} · CUENTA {info.tipo} · balance {info.balance:,.2f} {info.moneda}")
        if not info.algo_trading:
            log.warning("Algo Trading DESACTIVADO en el terminal MT5: toda orden será rechazada hasta activar el botón")
        return info

    def desconectar(self) -> None:
        if self._conectado:
            self.mt5.shutdown()
            self._conectado = False

    def cuenta(self) -> InfoCuenta:
        m = self.mt5
        ai = m.account_info()
        if ai is None:
            raise BrokerError(f"account_info vacío: {m.last_error()}")
        es_demo = int(ai.trade_mode) == int(m.ACCOUNT_TRADE_MODE_DEMO)
        ti = m.terminal_info()
        algo = bool(ti.trade_allowed) if ti is not None else True
        return InfoCuenta(int(ai.login), str(ai.server), es_demo, float(ai.balance), float(ai.equity), str(ai.currency), algo)

    def especificacion(self, simbolo: str) -> Especificacion:
        m = self.mt5
        si = m.symbol_info(simbolo)
        if si is None:
            raise BrokerError(f"símbolo {simbolo} no existe en este broker: {m.last_error()}")
        if not si.visible:
            m.symbol_select(simbolo, True)
        self._resolver_tz(simbolo)
        tick = float(si.trade_tick_size) or float(si.point)
        valor_punto = (float(si.trade_tick_value) / tick) if tick else 0.0
        operable = int(si.trade_mode) == int(getattr(m, "SYMBOL_TRADE_MODE_FULL", 4))
        spec = Especificacion(simbolo, valor_punto, tick, float(si.volume_min), float(si.volume_max), float(si.volume_step),
                              operable, str(si.description), float(si.trade_stops_level) * float(si.point))
        self._specs[simbolo] = spec
        if not operable:
            log.warning(f"{simbolo} ('{si.description}') NO es operable en este broker (trade_mode={si.trade_mode})")
        return spec

    # ------------------------------------------------------------ datos --
    def _a_et(self, segundos) -> pd.DatetimeIndex:
        tz = self.RESPALDO_TZ if self.tz_broker == "auto" else self.tz_broker
        if tz.startswith("NY+"):         # reloj de pared de NY + h (BlackBull: + 7), exacto en ambos lados del cambio de hora
            pared = pd.to_datetime(segundos, unit="s") - pd.Timedelta(hours=float(tz[3:]))
            return pd.DatetimeIndex(pared).tz_localize(ET, ambiguous="NaT", nonexistent="shift_forward")
        return pd.to_datetime(segundos, unit="s").tz_localize(tz).tz_convert(ET)

    def tick(self, simbolo: str) -> Tick:
        self._resolver_tz(simbolo)
        t = self.mt5.symbol_info_tick(simbolo)
        if t is None:
            raise BrokerError(f"sin tick para {simbolo}: {self.mt5.last_error()}")
        return Tick(float(t.bid), float(t.ask), self._a_et([int(t.time)])[0])

    def barras(self, simbolo: str, n: int) -> pd.DataFrame:
        m = self.mt5
        if not m.symbol_select(simbolo, True):
            raise BrokerError(f"símbolo {simbolo} no disponible en Market Watch: {m.last_error()}")
        self._resolver_tz(simbolo)
        r = m.copy_rates_from_pos(simbolo, m.TIMEFRAME_M1, 0, n + 1)
        if r is None or len(r) == 0:
            raise BrokerError(f"sin barras para {simbolo}: {m.last_error()}")
        df = pd.DataFrame(r)
        df.index = self._a_et(df["time"].to_numpy())
        df.index.name = "dt"
        vol = df["real_volume"] if "real_volume" in df and df["real_volume"].sum() > 0 else df["tick_volume"]
        out = pd.DataFrame({"open": df["open"], "high": df["high"], "low": df["low"], "close": df["close"],
                            "volume": vol}, index=df.index).astype(float)
        return out.iloc[:-1]      # la última es la barra en formación: solo cerradas

    # -------------------------------------------------------- posiciones --
    def posiciones(self, simbolo: str | None = None) -> list[Posicion]:
        m = self.mt5
        ps = (m.positions_get(symbol=simbolo) if simbolo else m.positions_get()) or []
        out = []
        for p in ps:
            if int(p.magic) != self.magic:
                continue
            d = +1 if int(p.type) == int(m.POSITION_TYPE_BUY) else -1
            out.append(Posicion(int(p.ticket), str(p.symbol), d, float(p.volume), float(p.price_open),
                                float(p.sl), float(p.tp), self._a_et([int(p.time)])[0], str(p.comment),
                                float(getattr(p, "profit", 0.0))))
        return out

    def _filling(self, simbolo: str):
        m = self.mt5
        si = m.symbol_info(simbolo)
        modo = int(si.filling_mode) if si is not None else 0
        if modo & 2:
            return m.ORDER_FILLING_IOC
        if modo & 1:
            return m.ORDER_FILLING_FOK
        return getattr(m, "ORDER_FILLING_RETURN", m.ORDER_FILLING_IOC)

    def enviar(self, orden: Orden) -> Fill:
        m = self.mt5
        t = m.symbol_info_tick(orden.simbolo)
        if t is None:
            return Fill(False, 0, 0.0, None, f"sin tick: {m.last_error()}")
        compra = orden.direccion > 0
        req = {
            "action": m.TRADE_ACTION_DEAL, "symbol": orden.simbolo, "volume": float(orden.volumen),
            "type": m.ORDER_TYPE_BUY if compra else m.ORDER_TYPE_SELL,
            "price": float(t.ask if compra else t.bid), "sl": float(orden.sl), "tp": float(orden.tp),
            "deviation": int(self.desviacion_ticks), "magic": self.magic, "comment": orden.comentario[:31],
            "type_time": m.ORDER_TIME_GTC, "type_filling": self._filling(orden.simbolo),
        }
        res = m.order_send(req)
        if res is None:
            return Fill(False, 0, 0.0, None, f"order_send None: {m.last_error()}")
        ok = int(res.retcode) == int(m.TRADE_RETCODE_DONE)
        hora = pd.Timestamp.now(tz=ET)
        if ok and orden.precio_esperado is not None:
            self._esperados[int(res.order)] = orden.precio_esperado
        return Fill(ok, int(res.order), float(res.price), hora, f"retcode {res.retcode}: {res.comment}")

    def cerrar(self, pos: Posicion, motivo: str = "") -> Fill:
        m = self.mt5
        t = m.symbol_info_tick(pos.simbolo)
        if t is None:
            return Fill(False, pos.ticket, 0.0, None, f"sin tick: {m.last_error()}")
        compra = pos.direccion < 0      # cerrar un corto = comprar
        req = {
            "action": m.TRADE_ACTION_DEAL, "symbol": pos.simbolo, "volume": float(pos.volumen),
            "type": m.ORDER_TYPE_BUY if compra else m.ORDER_TYPE_SELL, "position": pos.ticket,
            "price": float(t.ask if compra else t.bid), "deviation": int(self.desviacion_ticks),
            "magic": self.magic, "comment": f"hermes:{motivo}"[:31],
            "type_time": m.ORDER_TIME_GTC, "type_filling": self._filling(pos.simbolo),
        }
        res = m.order_send(req)
        if res is None:
            return Fill(False, pos.ticket, 0.0, None, f"order_send None: {m.last_error()}")
        ok = int(res.retcode) == int(m.TRADE_RETCODE_DONE)
        return Fill(ok, pos.ticket, float(res.price), pd.Timestamp.now(tz=ET), f"retcode {res.retcode}: {res.comment}")

    def cerrados_hoy(self, simbolo: str | None = None) -> list[TradeCerrado]:
        """Reconstruye los trades del día a partir de los deals (entrada + salida por posición)."""
        m = self.mt5
        from ..core.data import inicio_dia_operativo
        hoy = inicio_dia_operativo(pd.Timestamp.now(tz=ET))          # día operativo: desde las 18:00 ET
        tz = self.RESPALDO_TZ if self.tz_broker == "auto" else self.tz_broker
        if tz.startswith("NY+"):
            desde = (hoy.tz_convert(ET).tz_localize(None) + pd.Timedelta(hours=float(tz[3:]))).to_pydatetime()
        else:
            desde = hoy.tz_convert(tz).tz_localize(None).to_pydatetime()
        deals = m.history_deals_get(desde, datetime.now()) or []
        por_pos: dict[int, list] = {}
        for d in deals:
            if int(d.magic) != self.magic or (simbolo and str(d.symbol) != simbolo):
                continue
            por_pos.setdefault(int(d.position_id), []).append(d)
        out = []
        for pid, ds in por_pos.items():
            ent = [d for d in ds if int(d.entry) == int(m.DEAL_ENTRY_IN)]
            sal = [d for d in ds if int(d.entry) in (int(m.DEAL_ENTRY_OUT), int(getattr(m, "DEAL_ENTRY_OUT_BY", -1)))]
            if not ent or not sal:
                continue
            e, s = ent[0], sal[-1]
            direccion = +1 if int(e.type) == int(m.DEAL_TYPE_BUY) else -1
            pnl = sum(float(d.profit) + float(d.commission) + float(d.swap) + float(getattr(d, "fee", 0.0)) for d in ds)
            out.append(TradeCerrado(pid, str(e.symbol), direccion, float(e.volume), float(e.price), float(s.price),
                                    self._a_et([int(e.time)])[0], self._a_et([int(s.time)])[0], pnl,
                                    str(s.comment), str(e.comment), self._esperados.get(int(e.order))))
        return sorted(out, key=lambda t: t.hora_salida)
