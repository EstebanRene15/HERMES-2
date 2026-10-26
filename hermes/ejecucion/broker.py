"""
Hermes — ejecucion/broker.py
Adaptadores de broker. Interfaz mínima que necesita el agente:

  conectar() / desconectar()
  cuenta()            → InfoCuenta (login, servidor, es_demo, balance, equity)
  tick(simbolo)       → Tick (bid, ask)
  barras(simbolo, n)  → DataFrame OHLCV de 1 min, índice tz America/New_York, SOLO barras cerradas
  posiciones(simbolo) → lista de Posicion
  enviar(Orden)       → Fill (a mercado, con SL y TP adjuntos)
  cerrar(Posicion)    → Fill
  cerrados_hoy(simbolo) → trades cerrados en la sesión (para P&L del día y slippage real)

BrokerMT5 importa MetaTrader5 de forma perezosa (solo Windows, requiere el terminal
instalado). Se niega a operar si la cuenta no es demo (CuentaNoDemo): es la regla
dura 1 hecha código. Credenciales SOLO en HERMES_MT5_LOGIN/PASSWORD/SERVER.

BrokerSimulado reproduce barras históricas o sintéticas con fills conservadores
(apertura de la barra siguiente ± slippage; si una barra toca stop y objetivo, stop).
Sirve para pruebas y para ensayar el agente sin terminal.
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


class CuentaNoDemo(RuntimeError):
    """La cuenta conectada no es demo. Hermes no opera (regla dura 1)."""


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
    def tick(self, simbolo: str) -> Tick: ...
    def barras(self, simbolo: str, n: int) -> pd.DataFrame: ...
    def posiciones(self, simbolo: str) -> list[Posicion]: ...
    def enviar(self, orden: Orden) -> Fill: ...
    def cerrar(self, pos: Posicion, motivo: str = "") -> Fill: ...
    def cerrados_hoy(self, simbolo: str) -> list[TradeCerrado]: ...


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

    def _no_realizado(self) -> float:
        c = float(self.bars["close"].iloc[self.cursor])
        return (c - self._pos.precio) * self._pos.direccion * self.point_value * self._pos.volumen

    def tick(self, simbolo: str) -> Tick:
        c = float(self.bars["close"].iloc[self.cursor])
        return Tick(bid=c - self.tick_size / 2, ask=c + self.tick_size / 2, hora=self.ahora)

    def barras(self, simbolo: str, n: int) -> pd.DataFrame:
        ini = max(0, self.cursor + 1 - n)
        return self.bars.iloc[ini:self.cursor + 1][["open", "high", "low", "close", "volume"]].copy()

    def posiciones(self, simbolo: str) -> list[Posicion]:
        return [self._pos] if self._pos is not None else []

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

    def cerrados_hoy(self, simbolo: str) -> list[TradeCerrado]:
        hoy = self.ahora.date()
        return [t for t in self._cerrados if t.hora_salida.date() == hoy]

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

    En `conectar()` y en cada `cuenta()` se verifica `trade_mode == DEMO`. Si no lo
    es, se desconecta y lanza CuentaNoDemo. No hay flag para saltarse esto.
    """

    def __init__(self, tz_broker: str = "Etc/UTC", magic: int = 20261026, desviacion_ticks: int = 2,
                 tick_size: float = 0.25, solo_demo: bool = True, mt5=None):
        self.tz_broker = tz_broker
        self.magic = magic
        self.desviacion_ticks = desviacion_ticks
        self.tick_size = tick_size
        self.solo_demo = solo_demo
        self._mt5 = mt5           # inyectable en pruebas
        self._conectado = False
        self._esperados: dict[int, float] = {}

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
        log.info(f"MT5 conectado: login {info.login} · {info.servidor} · {'DEMO' if info.es_demo else 'NO DEMO'} · balance {info.balance:,.2f}")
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
        if self.solo_demo and not es_demo:
            self.desconectar()
            raise CuentaNoDemo(f"La cuenta {ai.login} @ {ai.server} NO es demo (trade_mode={ai.trade_mode}). Hermes no opera.")
        return InfoCuenta(int(ai.login), str(ai.server), es_demo, float(ai.balance), float(ai.equity), str(ai.currency))

    # ------------------------------------------------------------ datos --
    def _a_et(self, segundos) -> pd.DatetimeIndex:
        return pd.to_datetime(segundos, unit="s").tz_localize(self.tz_broker).tz_convert(ET)

    def tick(self, simbolo: str) -> Tick:
        t = self.mt5.symbol_info_tick(simbolo)
        if t is None:
            raise BrokerError(f"sin tick para {simbolo}: {self.mt5.last_error()}")
        return Tick(float(t.bid), float(t.ask), self._a_et([int(t.time)])[0])

    def barras(self, simbolo: str, n: int) -> pd.DataFrame:
        m = self.mt5
        if not m.symbol_select(simbolo, True):
            raise BrokerError(f"símbolo {simbolo} no disponible en Market Watch: {m.last_error()}")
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
    def posiciones(self, simbolo: str) -> list[Posicion]:
        m = self.mt5
        ps = m.positions_get(symbol=simbolo) or []
        out = []
        for p in ps:
            if int(p.magic) != self.magic:
                continue
            d = +1 if int(p.type) == int(m.POSITION_TYPE_BUY) else -1
            out.append(Posicion(int(p.ticket), simbolo, d, float(p.volume), float(p.price_open),
                                float(p.sl), float(p.tp), self._a_et([int(p.time)])[0], str(p.comment)))
        return out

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
            "type_time": m.ORDER_TIME_GTC, "type_filling": m.ORDER_FILLING_IOC,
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
            "type_time": m.ORDER_TIME_GTC, "type_filling": m.ORDER_FILLING_IOC,
        }
        res = m.order_send(req)
        if res is None:
            return Fill(False, pos.ticket, 0.0, None, f"order_send None: {m.last_error()}")
        ok = int(res.retcode) == int(m.TRADE_RETCODE_DONE)
        return Fill(ok, pos.ticket, float(res.price), pd.Timestamp.now(tz=ET), f"retcode {res.retcode}: {res.comment}")

    def cerrados_hoy(self, simbolo: str) -> list[TradeCerrado]:
        """Reconstruye los trades del día a partir de los deals (entrada + salida por posición)."""
        m = self.mt5
        hoy = pd.Timestamp.now(tz=ET).normalize()
        desde = hoy.tz_convert(self.tz_broker).tz_localize(None).to_pydatetime()
        deals = m.history_deals_get(desde, datetime.now()) or []
        por_pos: dict[int, list] = {}
        for d in deals:
            if int(d.magic) != self.magic or str(d.symbol) != simbolo:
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
            out.append(TradeCerrado(pid, simbolo, direccion, float(e.volume), float(e.price), float(s.price),
                                    self._a_et([int(e.time)])[0], self._a_et([int(s.time)])[0], pnl,
                                    str(s.comment), str(e.comment), self._esperados.get(int(e.order))))
        return sorted(out, key=lambda t: t.hora_salida)
