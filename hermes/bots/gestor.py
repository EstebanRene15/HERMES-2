"""
Hermes — bots/gestor.py
Hermes como trader que gestiona bots. Los bots ejecutan; Hermes vigila, razona y corrige.

Cada ciclo (30 s):
  1. cuenta: pérdida del día operativo (realizada + flotante de los bots) y piso. Al tocar el límite diario
     escribe state/PAUSA (marcada como suya) y cierra lo de los bots; al tocar el piso, state/KILL_SWITCH.
     La pausa por límite diario se quita sola al empezar el siguiente día operativo (18:00 ET).
  2. latidos: un bot sin estado fresco (> 3 min) se relanza (máximo 3 veces por hora) y queda en la bitácora.
  3. trades nuevos: cada trade cerrado se compara con lo que el backtest esperaba y deja una lección
     (determinista y, si hay créditos, una reflexión de Claude).
  4. reglas de gestión (auto-mejora acotada, sin tocar código ni parámetros de estrategia):
       - racha de 5 pérdidas o −4 R en el día → pausa del bot hasta el siguiente día operativo
       - n ≥ 20 y R medio por debajo de lo esperado en estrés con 2 errores estándar → multiplicador 0,5
       - n ≥ 40 y sigue por debajo → pausa indefinida (requiere decisión de Esteban o nueva investigación)
       - slippage medio > 2 × spread medio → multiplicador 0,5 y alerta
  5. revisión de Claude cada `revision_cada_min` en sesión: por bot, continuar / reducir / pausar / pausar_hasta /
     reanudar. Hermes aplica dentro de los topes: multiplicador ≤ 1, nunca abre órdenes ni cambia estrategias.
     v2.1: el contexto trae los eventos macro de las próximas 24 h (calendario del repo) con lo medido en el estudio
     de eventos para el instrumento de cada bot, y el digest de conocimiento. Una revisión extra
     `revision_previa_min` antes de cada evento alto que toque a un bot activo (una vez por evento).
     "pausar_hasta" HH:MM ET (≤ `pausa_max_h`, mismo día operativo) usa la pausa temporal de siempre (por "hermes",
     con hasta, que el gestor levanta sola). Una pausa de Claude nunca acorta otra pausa vigente.
  6. informe diario del día operativo a las 17:05 ET (output/bitacora/<fecha>/informe.md).
     Bitácora de operaciones (bots/operaciones.py, output/bitacora/operaciones/): se pone al día cada vez que un bot
     cierra una operación y en el informe de las 17:05 (señales bloqueadas o perdidas del día incluidas).
  7. estado para el orbe (output/agente/estado.json, mismo formato que el agente anterior) y
     output/gestor/estado.json, con el bloque "mercado" (v2.1, cada ≥ 60 s, solo lectura del MT5): por instrumento
     precio, spread, cambio desde la apertura del día operativo (18:00 ET) y desde el cierre anterior (16:00 ET
     índices, 17:00 ET oro y EUR), máximo y mínimo del día.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .. import conocimiento as K
from ..config import RAIZ
from ..core import data as D
from ..ejecucion.cerebro import acotar_hasta
from ..log import get
from ..multiactivo import datos as MD
from .bitacora import Bitacora
from .bot import ConfigBot, dia_operativo

log = get("gestor")
ET = "America/New_York"
COL = "America/Bogota"
MARCA_PAUSA = "hermes-limite-diario"
CIERRE_REFERENCIA = {"NQ": "16:00", "ES": "16:00", "XAU": "17:00", "EUR": "17:00"}   # "cierre anterior" por instrumento
MERCADO_CADA_S = 60.0


@dataclass
class ReglasGestor:
    max_perdida_diaria_usd: float = 100.0
    piso_cuenta: float = 9500.0
    racha_pausa: int = 5
    r_dia_pausa: float = -4.0
    n_reducir: int = 20
    n_pausar: int = 40
    latido_max_s: float = 180.0
    revision_cada_min: int = 60
    max_relanzamientos_hora: int = 3


def bots_desde_config(c, expectativas: dict | None = None) -> list[ConfigBot]:
    b = c.raw.get("bots", {})
    out = []
    for bid in b.get("activos", []):
        x = b[bid]
        out.append(ConfigBot(id=bid, instrumento=str(x["instrumento"]), hipotesis=str(x["hipotesis"]), params=dict(x.get("params", {})),
                             magic=int(x["magic"]), riesgo_usd=float(x.get("riesgo_usd", 25.0)), modo=str(x.get("modo", b.get("modo", "tuberia"))),
                             expectativa=(expectativas or {}).get(bid, {})))
    return out


def expectativas_backtest(c, resultados: Path | None = None) -> dict:
    """Métricas de exploración de cada bot (output/multiactivo/fase2/resultados.json): lo que el backtest esperaba."""
    p = Path(resultados) if resultados else RAIZ / "output" / "multiactivo" / "fase2" / "resultados.json"
    try:
        filas = json.loads(p.read_text(encoding="utf-8"))["exploracion"]
    except (OSError, ValueError, KeyError):
        return {}
    out = {}
    for bid, x in c.raw.get("bots", {}).items():
        if not hasattr(x, "get") or "hipotesis" not in x:
            continue
        for f in filas:
            if f["hipotesis"] == x["hipotesis"] and f["instrumento"] == x["instrumento"] and f["params"] == dict(x.get("params", {})):
                out[bid] = {k: f.get(k) for k in ("n", "exp_base", "exp_estres", "p", "p_sidak", "acierto", "spread_medio_R", "desde", "hasta")}
    return out


class Gestor:
    def __init__(self, bots: list[ConfigBot], reglas: ReglasGestor, mt5=None, bitacora: Bitacora | None = None, cerebro=None,
                 reloj=None, raiz: Path | None = None, lanzar_bots: bool = True, limites_info: dict | None = None,
                 conocimiento: dict | None = None, bitacora_operaciones: bool = False):
        # [conocimiento] de hermes.toml (v2.1); sin la sección, los valores por defecto de la especificación
        kc = dict(conocimiento) if conocimiento is not None else K.configuracion()
        self.revision_previa_min = float(kc.get("revision_previa_min", 20))
        self.pausa_max_h = float(kc.get("pausa_max_h", 6))
        self.digest_max = int(kc.get("digest_max", 5000))
        self.mercado: dict = {}
        self._mercado_hora: pd.Timestamp | None = None
        self._previas: set[str] = set()          # eventos que ya tuvieron su revisión previa
        self.bots = bots
        self.reglas = reglas
        self._mt5 = mt5
        self.bit = bitacora or Bitacora()
        self.cerebro = cerebro
        self.reloj = reloj or (lambda: pd.Timestamp.now(tz=ET))
        self.raiz = Path(raiz) if raiz else RAIZ
        self.lanzar_bots = lanzar_bots
        self.limites_info = limites_info or {}
        self.procesos: dict[str, subprocess.Popen] = {}
        self.relanzados: dict[str, list[float]] = {}
        self.lanzado_en: dict[str, float] = {}             # epoch del último lanzamiento propio (gracia para el primer latido)
        self.estados_vistos: dict[str, dict] = {}          # último estado legible de cada bot
        self.ultimo_seq = max([e["seq"] for e in self.bit.leer()] or [0])
        self.ciclos = 0
        self.ultima_revision: pd.Timestamp | None = None
        self.informe_hecho: str | None = None
        self.ultimo_error: str | None = None
        self.revision: dict | None = None
        self.magics = {b.magic: b for b in bots}
        self.bitacora_operaciones = bitacora_operaciones      # `hermes gestor` la activa; las pruebas no tocan el MT5

    @property
    def mt5(self):
        if self._mt5 is None:
            import MetaTrader5 as mt5  # type: ignore
            if not mt5.initialize():
                raise RuntimeError(f"MT5 no inicializa: {mt5.last_error()}")
            self._mt5 = mt5
        return self._mt5

    # ------------------------------------------------------------- control --
    def _ctl_path(self, bid: str) -> Path:
        return self.raiz / "state" / "bots" / bid / "control.json"

    def control(self, bid: str) -> dict:
        try:
            return json.loads(self._ctl_path(bid).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"pausado": False, "multiplicador": 1.0}

    def fijar(self, bid: str, ahora: pd.Timestamp, accion: str, razon: str, por: str = "hermes", multiplicador: float | None = None,
              hasta: str | None = None) -> None:
        ctl = self.control(bid)
        antes = dict(ctl)
        if accion == "pausar":
            ctl.update(pausado=True, motivo=razon, por=por, hasta=hasta)
        elif accion == "reanudar":
            ctl.update(pausado=False, motivo=razon, por=por, hasta=None)
        if multiplicador is not None:
            m = float(min(1.0, max(0.0, multiplicador)))
            if accion == "reducir" and not ctl.get("pausado") and m != float(ctl.get("multiplicador", 1.0)):
                ctl.update(motivo=razon, por=por)              # el motivo vigente es el de este cambio, no el de una pausa vieja
            ctl["multiplicador"] = m
        ctl.setdefault("multiplicador", 1.0)
        if ctl == antes:
            return            # nada cambió (p. ej. Claude repite el multiplicador vigente): ni decisión, ni aviso, ni fecha nueva
        ctl["actualizado_et"] = str(ahora)
        p = self._ctl_path(bid)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")                            # atómico: el bot nunca lee un control a medio escribir
        tmp.write_text(json.dumps(ctl, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        self.bit.registrar("decision", "hermes", bot=bid, accion=accion, razon=razon, por=por, multiplicador=ctl["multiplicador"],
                           hasta=hasta, antes={k: antes.get(k) for k in ("pausado", "multiplicador")})
        log.info(f"Hermes → {bid}: {accion} ({razon}) mult {ctl['multiplicador']}")

    @staticmethod
    def _pausa_cubre(ctl: dict, hasta: pd.Timestamp) -> bool:
        """True si el bot ya está pausado al menos hasta `hasta` (o sin fecha de fin): una pausa nueva de Claude no
        acorta ni reemplaza otra vigente (solo puede reducir riesgo)."""
        if not ctl.get("pausado"):
            return False
        if not ctl.get("hasta"):
            return True
        try:
            return pd.Timestamp(ctl["hasta"]) >= hasta
        except (ValueError, TypeError):
            return True

    # -------------------------------------------------------------- cuenta --
    def _cuenta(self) -> dict:
        a = self.mt5.account_info()
        ti = self.mt5.terminal_info()
        tipo = "DEMO" if int(a.trade_mode) == int(getattr(self.mt5, "ACCOUNT_TRADE_MODE_DEMO", 0)) else "REAL"
        return {"login": int(a.login), "servidor": str(a.server), "tipo": tipo, "balance": float(a.balance), "equity": float(a.equity),
                "moneda": str(a.currency), "algo_trading": bool(getattr(ti, "trade_allowed", True))}

    def _posiciones(self) -> list[dict]:
        out = []
        for p in self.mt5.positions_get() or []:
            if int(p.magic) in self.magics:
                out.append({"ticket": int(p.ticket), "bot": self.magics[int(p.magic)].id, "simbolo": str(p.symbol),
                            "direccion": "long" if int(p.type) == int(self.mt5.POSITION_TYPE_BUY) else "short", "volumen": float(p.volume),
                            "precio": float(p.price_open), "sl": float(p.sl), "tp": float(p.tp),
                            "desde": f"{MD.servidor_a_et([int(p.time)])[0]:%H:%M}", "no_realizado": float(p.profit), "_p": p})
        return out

    @staticmethod
    def _srv(ts: pd.Timestamp) -> int:
        """Hora ET → segundos del reloj del servidor (NY + 7 h), como los guarda MT5."""
        return int((pd.Timestamp(ts).tz_convert(ET).tz_localize(None) + pd.Timedelta(hours=MD.DESFASE_SERVIDOR_H)).timestamp())

    def _pnl_dia(self, ahora: pd.Timestamp) -> tuple[float, int]:
        """PnL realizado del día operativo (18:00 ET) de las posiciones abiertas por los bots, con comisión y swap."""
        desde = self._srv(D.inicio_dia_operativo(ahora))
        deals = self.mt5.history_deals_get(desde - 3 * 86400, self._srv(ahora) + 3600) or []
        ent = int(self.mt5.DEAL_ENTRY_IN)
        mias = {int(d.position_id) for d in deals if int(d.magic) in self.magics and int(d.entry) == ent}
        pnl, cerrados = 0.0, 0
        for d in deals:
            if int(d.position_id) in mias and int(d.time) >= desde:
                pnl += float(d.profit) + float(d.commission) + float(d.swap) + float(getattr(d, "fee", 0.0))
                cerrados += int(int(d.entry) != ent)
        return pnl, cerrados

    def _cerrar(self, pos: dict, motivo: str) -> None:
        m = self.mt5
        p = pos["_p"]
        t = m.symbol_info_tick(p.symbol)
        compra = int(p.type) != int(m.POSITION_TYPE_BUY)
        si = m.symbol_info(p.symbol)
        fill = m.ORDER_FILLING_IOC if int(si.filling_mode) & 2 else m.ORDER_FILLING_FOK
        res = m.order_send({"action": m.TRADE_ACTION_DEAL, "symbol": p.symbol, "volume": float(p.volume), "position": int(p.ticket),
                            "type": m.ORDER_TYPE_BUY if compra else m.ORDER_TYPE_SELL, "price": float(t.ask if compra else t.bid),
                            "deviation": 50, "magic": int(p.magic), "comment": f"hermes:{motivo}"[:31],
                            "type_time": m.ORDER_TIME_GTC, "type_filling": fill})
        self.bit.registrar("cierre_pedido", "hermes", ticket=int(p.ticket), bot=pos["bot"], motivo=motivo,
                           retcode=None if res is None else int(res.retcode))

    def _limites_cuenta(self, ahora: pd.Timestamp, cuenta: dict, posiciones: list[dict], pnl_dia: float) -> list[str]:
        alertas = []
        pausa = self.raiz / "state" / "PAUSA"
        kill = self.raiz / "state" / "KILL_SWITCH"
        dia = dia_operativo(ahora)
        flotante = sum(p["no_realizado"] for p in posiciones)
        if cuenta["equity"] <= self.reglas.piso_cuenta and not kill.exists():
            kill.parent.mkdir(parents=True, exist_ok=True)
            kill.write_text(f"hermes: equity {cuenta['equity']:.2f} ≤ piso {self.reglas.piso_cuenta:.2f} {ahora}\n", encoding="utf-8")
            self.bit.registrar("decision", "hermes", accion="kill_switch", razon=f"equity {cuenta['equity']:.2f} tocó el piso "
                               f"{self.reglas.piso_cuenta:.2f}: se cierra todo hasta decisión de Esteban")
            alertas.append("piso de cuenta tocado: KILL SWITCH")
        if pnl_dia + flotante <= -self.reglas.max_perdida_diaria_usd:
            if not pausa.exists():
                pausa.parent.mkdir(parents=True, exist_ok=True)
                pausa.write_text(f"{MARCA_PAUSA} {dia}\n", encoding="utf-8")
                self.bit.registrar("decision", "hermes", accion="pausa_global",
                                   razon=f"pérdida del día {pnl_dia + flotante:+.2f} USD ≤ −{self.reglas.max_perdida_diaria_usd:.0f}: cierro lo de los bots y no se abre nada hasta las 18:00 ET")
            for p in posiciones:
                self._cerrar(p, "limite_diario")
            alertas.append("límite diario tocado")
        elif pausa.exists():
            txt = pausa.read_text(encoding="utf-8", errors="ignore")
            if txt.startswith(MARCA_PAUSA) and dia not in txt:
                pausa.unlink()
                self.bit.registrar("decision", "hermes", accion="fin_pausa_global", razon=f"nuevo día operativo {dia}: se levanta la pausa por límite diario")
        if kill.exists():
            for p in posiciones:
                self._cerrar(p, "kill_switch")
        return alertas

    # ------------------------------------------------------------- mercado --
    def _mercado(self, ahora: pd.Timestamp) -> dict:
        """Bloque "mercado" del estado, renovado cada ≥ 60 s. Solo lectura del MT5 (ticks y barras M15); un símbolo
        roto queda con "error" y nunca tumba el ciclo."""
        if self.mercado and self._mercado_hora is not None and abs((ahora - self._mercado_hora).total_seconds()) < MERCADO_CADA_S:
            return self.mercado
        out = {}
        for clave, ins in MD.INSTRUMENTOS.items():
            try:
                out[clave] = self._mercado_instrumento(ahora, clave, ins.simbolo_mt5)
            except Exception as e:  # noqa: BLE001
                out[clave] = {"simbolo": ins.simbolo_mt5, "error": f"{type(e).__name__}: {e}"[:200],
                              "actualizado": f"{ahora:%Y-%m-%d %H:%M:%S}"}
        self.mercado, self._mercado_hora = out, ahora
        return out

    @staticmethod
    def _cierre_anterior(ahora: pd.Timestamp, hhmm: str) -> pd.Timestamp:
        """La última vez, de lunes a viernes, que el reloj de Nueva York marcó `hhmm` antes de `ahora`."""
        d = ahora.tz_convert(ET).tz_localize(None).normalize()
        c = None
        for _ in range(8):
            c = pd.Timestamp(f"{d:%Y-%m-%d} {hhmm}").tz_localize(ET, ambiguous=False, nonexistent="shift_forward")
            if c <= ahora and c.weekday() < 5:
                return c
            d -= pd.Timedelta(days=1)
        return c

    def _mercado_instrumento(self, ahora: pd.Timestamp, clave: str, simbolo: str) -> dict:
        m = self.mt5
        t = m.symbol_info_tick(simbolo)
        if t is None:
            m.symbol_select(simbolo, True)
            t = m.symbol_info_tick(simbolo)
        if t is None:
            raise RuntimeError(f"sin tick de {simbolo}")
        bid, ask = float(t.bid), float(t.ask)
        ultimo = float(getattr(t, "last", 0.0) or 0.0) or bid          # los CFD no traen "last": las barras son de bid
        out = {"simbolo": simbolo, "bid": bid, "ask": ask, "spread": round(ask - bid, 6), "ultimo": ultimo,
               "cambio_pct_dia": None, "cambio_pct_cierre": None, "max_dia": None, "min_dia": None,
               "actualizado": f"{ahora:%Y-%m-%d %H:%M:%S}"}
        if getattr(t, "time", 0):
            out["tick_et"] = f"{MD.servidor_a_et([int(t.time)])[0]:%Y-%m-%d %H:%M:%S}"
        r = m.copy_rates_from_pos(simbolo, m.TIMEFRAME_M15, 0, 500)
        df = pd.DataFrame(r) if r is not None and len(r) else pd.DataFrame()
        if not len(df):
            return out
        df.index = MD.servidor_a_et(df["time"].to_numpy())
        df = df[df.index.notna()].sort_index()
        dia = df[df.index >= D.inicio_dia_operativo(ahora)]
        if len(dia):
            ap = float(dia["open"].iloc[0])
            out["apertura_dia"] = ap
            out["max_dia"] = max(float(dia["high"].max()), bid)
            out["min_dia"] = min(float(dia["low"].min()), bid)
            out["cambio_pct_dia"] = round((ultimo / ap - 1) * 100, 3) if ap > 0 else None
        c = self._cierre_anterior(ahora, CIERRE_REFERENCIA.get(clave, "17:00"))
        prev = df[df.index < c]
        if len(prev) and c - prev.index[-1] <= pd.Timedelta(days=4):
            cierre = float(prev["close"].iloc[-1])
            out["cierre_anterior"] = cierre
            out["cierre_ref_et"] = f"{c:%Y-%m-%d %H:%M}"
            out["cambio_pct_cierre"] = round((ultimo / cierre - 1) * 100, 3) if cierre > 0 else None
        return out

    # ------------------------------------------------------------- eventos --
    def _eventos_proximos(self, ahora: pd.Timestamp) -> list[dict] | None:
        """Eventos del calendario de las próximas 24 h que tocan el instrumento de algún bot, con lo medido en el
        estudio de eventos (compacto) por instrumento. None si no hay calendario (no es lo mismo que "ninguno")."""
        try:
            if not K.calendario_disponible(self.raiz):
                return None
            por_ins: dict[str, list[str]] = {}
            for b in self.bots:
                por_ins.setdefault(b.instrumento, []).append(b.id)
            out = []
            for e in K.proximos(ahora, 24, raiz=self.raiz):
                ins = [x for x in str(e.get("instrumentos", "")).split(";") if x in por_ins]
                if not ins:
                    continue
                out.append({k: e.get(k) for k in ("fecha", "hora_et", "evento", "nombre", "impacto", "en_min")}
                           | {"bots": [bid for x in ins for bid in por_ins[x]],
                              "stats": {x: K.compacto(K.stats_evento(e.get("evento", ""), x, raiz=self.raiz)) for x in ins}})
            return out[:25]
        except Exception as e:  # noqa: BLE001
            log.warning(f"eventos próximos: {type(e).__name__}: {e}")
            return None

    def _previas_pendientes(self, ahora: pd.Timestamp) -> list[dict]:
        """Eventos altos a ≤ `revision_previa_min` que tocan a un bot activo y aún no tuvieron su revisión previa."""
        activos: dict[str, list[str]] = {}
        for b in self.bots:
            if b.modo != "observar" and not self.control(b.id).get("pausado"):
                activos.setdefault(b.instrumento, []).append(b.id)
        if not activos:
            return []
        out = []
        for e in K.proximos(ahora, self.revision_previa_min / 60.0, impacto="alto", raiz=self.raiz):
            clave = f"{e.get('fecha')} {e.get('hora_et')} {e.get('evento')}"
            ins = [x for x in str(e.get("instrumentos", "")).split(";") if x in activos]
            if clave in self._previas or not ins:
                continue
            out.append({"clave": clave, "evento": e.get("evento"), "nombre": e.get("nombre"), "hora_et": e.get("hora_et"),
                        "en_min": e.get("en_min"), "instrumentos": ins, "bots": sorted({bid for x in ins for bid in activos[x]})})
        return out

    def _estudio_bots(self, eventos: list[dict]) -> dict:
        """Cómo le fue a cada bot en días de dato alto (estudio descriptivo de exploración), solo con los eventos próximos."""
        codigos = {e.get("evento") for e in eventos}
        out = {}
        for b in self.bots:
            x = K.estudio_bot(b.id, raiz=self.raiz)
            if not x:
                continue
            out[b.id] = {k: x.get(k) for k in ("estrategia", "instrumento", "dias_evento_alto", "dias_normales")} \
                | {"por_evento": {c: v for c, v in (x.get("por_evento") or {}).items() if c in codigos}}
        return out

    # ------------------------------------------------------------- latidos --
    def _estado_bot(self, bid: str, intentos: int = 3) -> dict:
        """estado.json del bot. En Windows la lectura puede fallar justo mientras el bot lo reemplaza (os.replace):
        se reintenta y, si sigue ilegible, se devuelve {} (quien llama decide con el último estado visto)."""
        p = self.raiz / "output" / "bots" / bid / "estado.json"
        for i in range(intentos):
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                if i + 1 < intentos:
                    time.sleep(0.2)
        return {}

    def lanzar(self, b: ConfigBot) -> None:
        logp = self.raiz / "output" / "bots" / b.id / "bot.log"
        logp.parent.mkdir(parents=True, exist_ok=True)
        f = open(logp, "a", encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.procesos[b.id] = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "hermes.cli", "bot", "--id", b.id],
                                               cwd=str(self.raiz), stdout=f, stderr=subprocess.STDOUT, creationflags=flags)
        self.lanzado_en[b.id] = time.time()
        self.bit.registrar("control", "hermes", bot=b.id, accion="lanzar_bot", pid=self.procesos[b.id].pid)

    def _latidos(self, ahora: pd.Timestamp) -> list[str]:
        alertas = []
        for b in self.bots:
            e = self._estado_bot(b.id)
            if e:
                self.estados_vistos[b.id] = e
            else:
                e = self.estados_vistos.get(b.id, {})          # ilegible un instante: no es lo mismo que sin latido
            viejo = time.time() - float(e.get("escrito_epoch", 0)) if e else 1e9
            pr = self.procesos.get(b.id)
            vivo = pr is not None and pr.poll() is None
            if viejo <= self.reglas.latido_max_s or (vivo and viejo < 3 * self.reglas.latido_max_s):
                continue
            if vivo and time.time() - self.lanzado_en.get(b.id, 0.0) < 3 * self.reglas.latido_max_s:
                continue                                       # recién lanzado: todavía no escribió su primer latido
            if not self.lanzar_bots:
                alertas.append(f"{b.id} sin latido hace {int(viejo)} s")
                continue
            hist = [t for t in self.relanzados.get(b.id, []) if time.time() - t < 3600]
            if len(hist) >= self.reglas.max_relanzamientos_hora:
                alertas.append(f"{b.id} caído y ya relanzado {len(hist)} veces en la última hora")
                continue
            if vivo:
                pr.terminate()
            self.lanzar(b)
            self.relanzados[b.id] = hist + [time.time()]
            texto = f"sin latido hace {int(viejo)} s: relanzado" if e else "sin estado legible: relanzado"
            self.bit.registrar("alerta", "hermes", bot=b.id, texto=texto)
        return alertas

    # ------------------------------------------------------- gestión por bot --
    def estadisticas(self, b: ConfigBot, ahora: pd.Timestamp) -> dict:
        tr = [e["datos"] for e in self.bit.leer(tipo="trade_cerrado", actor=b.id)]
        r = np.array([t["r"] for t in tr if t.get("r") is not None], dtype=float)
        hoy = dia_operativo(ahora)
        r_hoy = float(sum(t["r"] for t in tr if t.get("r") is not None and t.get("dia_operativo") == hoy))
        racha = 0
        for x in r[::-1]:
            if x < 0:
                racha += 1
            else:
                break
        slip = [t["slippage_pts"] for t in tr if t.get("slippage_pts") is not None]
        spr = [t["spread_entrada"] for t in tr if t.get("spread_entrada")]
        return {"n": int(len(r)), "r_medio": float(r.mean()) if len(r) else None, "r_total": float(r.sum()) if len(r) else 0.0,
                "sd": float(r.std(ddof=1)) if len(r) > 1 else None, "racha_perdidas": racha, "r_hoy": r_hoy,
                "pnl_usd": float(sum(t.get("pnl_usd") or 0 for t in tr)), "acierto": float((r > 0).mean()) if len(r) else None,
                "slippage_medio": float(np.mean(slip)) if slip else None, "spread_medio": float(np.mean(spr)) if spr else None}

    def _reglas_bot(self, b: ConfigBot, ahora: pd.Timestamp, st: dict) -> None:
        ctl = self.control(b.id)
        R = self.reglas
        manana = str(D.inicio_dia_operativo(ahora) + pd.Timedelta(days=1))
        # fin de pausas temporales
        if ctl.get("pausado") and ctl.get("hasta") and ahora >= pd.Timestamp(ctl["hasta"]) and ctl.get("por") == "hermes":
            self.fijar(b.id, ahora, "reanudar", f"terminó la pausa temporal ({ctl.get('motivo')})")
            ctl = self.control(b.id)
        if ctl.get("pausado"):
            return
        if st["racha_perdidas"] >= R.racha_pausa:
            self.fijar(b.id, ahora, "pausar", f"racha de {st['racha_perdidas']} pérdidas seguidas", hasta=manana)
            return
        if st["r_hoy"] <= R.r_dia_pausa:
            self.fijar(b.id, ahora, "pausar", f"{st['r_hoy']:+.1f} R en el día (tope {R.r_dia_pausa:+.0f} R)", hasta=manana)
            return
        esp = (b.expectativa or {}).get("exp_estres")
        if esp is not None and st["n"] >= R.n_reducir and st["sd"]:
            limite = esp - 2 * st["sd"] / np.sqrt(st["n"])
            if st["r_medio"] < limite:
                if st["n"] >= R.n_pausar:
                    self.fijar(b.id, ahora, "pausar", f"R medio en vivo {st['r_medio']:+.3f} con n={st['n']} sigue por debajo de lo "
                               f"esperado en estrés ({esp:+.3f}) menos 2 errores estándar: la estrategia no se comporta como en el backtest")
                elif float(ctl.get("multiplicador", 1.0)) > 0.5:
                    self.fijar(b.id, ahora, "reducir", f"R medio en vivo {st['r_medio']:+.3f} (n={st['n']}) bajo lo esperado en estrés "
                               f"{esp:+.3f} − 2 EE", multiplicador=0.5)
        if st["slippage_medio"] is not None and st["spread_medio"] and st["slippage_medio"] > 2 * st["spread_medio"] \
                and float(ctl.get("multiplicador", 1.0)) > 0.5:
            self.fijar(b.id, ahora, "reducir", f"slippage medio {st['slippage_medio']:.4g} > 2 × spread medio {st['spread_medio']:.4g}",
                       multiplicador=0.5)

    def _trades_nuevos(self, ahora: pd.Timestamp, contexto: dict) -> None:
        nuevos = [e for e in self.bit.leer(desde_seq=self.ultimo_seq) if e["tipo"] == "trade_cerrado"]
        todos = self.bit.leer(desde_seq=self.ultimo_seq)
        if todos:
            self.ultimo_seq = todos[-1]["seq"]
        for e in nuevos:
            t = e["datos"]
            b = next((x for x in self.bots if x.id == e["actor"]), None)
            esp = (b.expectativa if b else {}) or {}
            texto = (f"{t.get('direccion')} {t.get('simbolo')} {t.get('r', 0):+.2f} R ({t.get('pnl_usd', 0):+.2f} USD, salida {t.get('motivo_salida')}). "
                     f"El backtest esperaba {esp.get('exp_base', float('nan')):+.3f} R por operación en promedio; un trade solo no confirma ni refuta nada.")
            if t.get("slippage_pts") is not None and t.get("spread_entrada"):
                texto += f" Slippage {t['slippage_pts']:.4g} pts frente a spread {t['spread_entrada']:.4g}."
            refl = None
            if self.cerebro is not None and self.cerebro.disponible():
                try:
                    refl = self.cerebro.reflexion_trade(dia_operativo(ahora), t, esp, contexto)
                except Exception as ex:  # noqa: BLE001
                    log.warning(f"reflexión del trade falló: {ex}")
            self.bit.registrar("leccion", "hermes", bot=e["actor"], ticket=t.get("ticket"), texto=texto, reflexion_claude=refl)
            lec = self.raiz / "state" / "lecciones_bots.md"
            lec.parent.mkdir(parents=True, exist_ok=True)
            with open(lec, "a", encoding="utf-8", newline="\n") as f:
                f.write(f"- {ahora:%Y-%m-%d %H:%M} ET · {e['actor']} · {texto}" + (f" Claude: {refl}" if refl else "") + "\n")
        if nuevos:
            self._sincronizar_operaciones()

    def _sincronizar_operaciones(self) -> None:
        """Pone al día la bitácora de operaciones. Nunca rompe el ciclo: si falla, queda en el log y se reintenta en el
        siguiente cierre o en el informe de las 17:05."""
        if not self.bitacora_operaciones:
            return
        try:
            from .operaciones import FuenteMT5, sincronizar
            r = sincronizar(bit=self.bit, bots=self.bots, raiz=self.raiz, fuente=FuenteMT5(self.mt5), ahora=self.reloj())
            if r["nuevas"]:
                log.info(f"bitácora de operaciones al día: {r['total']} operaciones ({r['nuevas']} nuevas)")
        except Exception as ex:  # noqa: BLE001
            log.warning(f"bitácora de operaciones: {type(ex).__name__}: {ex}")

    def _revision_claude(self, ahora: pd.Timestamp, contexto: dict) -> None:
        if self.cerebro is None or not self.cerebro.disponible():
            return
        try:
            previa = self._previas_pendientes(ahora)
        except Exception as e:  # noqa: BLE001 — sin calendario legible sigue la revisión normal
            log.warning(f"revisión previa: {type(e).__name__}: {e}")
            previa = []
        if previa:
            self._previas.update(e["clave"] for e in previa)          # una vez por evento, aunque Claude no responda
        else:
            if self.ultima_revision is not None and ahora - self.ultima_revision < pd.Timedelta(minutes=self.reglas.revision_cada_min):
                return
            if D.sesion_de(ahora) is None:
                return
        self.ultima_revision = ahora
        ctx = dict(contexto)
        try:
            ctx["estudio_bots"] = self._estudio_bots(contexto.get("eventos_proximos") or [])
            ctx["digest"] = K.digest(self.raiz, max_chars=self.digest_max)
        except Exception as e:  # noqa: BLE001
            log.warning(f"conocimiento para la revisión: {type(e).__name__}: {e}")
        ctx["pausa_max_h"] = self.pausa_max_h
        if previa:
            ctx["revision_previa"] = [{k: v for k, v in e.items() if k != "clave"} for e in previa]
        rev = self.cerebro.revisar_bots(dia_operativo(ahora), ctx)
        if not rev:
            return
        ids = {b.id for b in self.bots}
        acciones, ignoradas = [], []
        for bid, d in (rev.get("bots") or {}).items():
            if bid not in ids or not isinstance(d, dict):
                continue
            acc = str(d.get("accion", "continuar"))
            razon = "Claude: " + str(d.get("razon", ""))[:240]
            if acc == "pausar_hasta":
                hasta = acotar_hasta(ahora, d.get("hasta"), self.pausa_max_h)
                if hasta is None:
                    ignoradas.append(f"{bid}: pausar_hasta sin hora válida ({d.get('hasta')!r})")
                    continue
                acciones.append((bid, "pausar", f"{razon} (hasta las {hasta:%H:%M} ET)", hasta, d))
            elif acc == "pausar":
                acciones.append((bid, "pausar", razon, D.inicio_dia_operativo(ahora) + pd.Timedelta(days=1), d))
            elif acc in ("reducir", "reanudar"):
                acciones.append((bid, acc, razon, None, d))
        extra = ({"previa": [e["clave"] for e in previa]} if previa else {}) | ({"ignoradas": ignoradas} if ignoradas else {})
        self.revision = rev | {"hora": str(ahora)} | extra
        self.bit.registrar("revision", "hermes", modelo=rev.get("modelo"), resumen=rev.get("resumen"), aprendizaje=rev.get("aprendizaje"),
                           **extra)
        for bid, acc, razon, hasta, d in acciones:
            ctl = self.control(bid)
            if acc == "pausar":
                if not self._pausa_cubre(ctl, hasta):
                    self.fijar(bid, ahora, "pausar", razon, hasta=str(hasta))
            elif acc == "reducir":
                self.fijar(bid, ahora, "reducir", razon,
                           multiplicador=min(float(ctl.get("multiplicador", 1.0)), float(d.get("multiplicador", 0.5))))
            elif acc == "reanudar" and ctl.get("pausado") and ctl.get("por") == "hermes" and "estrés" not in str(ctl.get("motivo", "")):
                self.fijar(bid, ahora, "reanudar", razon)

    # ------------------------------------------------------------- informe --
    def _informe(self, ahora: pd.Timestamp, cuenta: dict) -> None:
        dia = dia_operativo(ahora)
        m = ahora.hour * 60 + ahora.minute
        if not (17 * 60 + 5 <= m < 18 * 60) or self.informe_hecho == dia:
            return
        self.informe_hecho = dia
        esp = {b.id: b.expectativa for b in self.bots}
        p = self.bit.informe_diario(dia, esp, cuenta)
        self.bit.registrar("estado_cuenta", "hermes", dia_operativo=dia, tipo_cuenta=cuenta["tipo"],
                           **{k: cuenta[k] for k in ("balance", "equity", "moneda")})     # "tipo" choca con el tipo de la entrada
        if self.cerebro is not None and self.cerebro.disponible():
            try:
                txt = self.cerebro.auditoria_bots(dia, p.read_text(encoding="utf-8"))
                if txt:
                    with open(p, "a", encoding="utf-8") as f:
                        f.write("\n## Auditoría de Claude\n\n" + txt + "\n")
            except Exception as ex:  # noqa: BLE001
                log.warning(f"auditoría de Claude falló: {ex}")
        self.bit.registrar("informe", "hermes", dia_operativo=dia, ruta=str(p))
        self._sincronizar_operaciones()

    # --------------------------------------------------------------- ciclo --
    def ciclo(self) -> dict:
        ahora = pd.Timestamp(self.reloj())
        self.ciclos += 1
        alertas: list[str] = []
        try:
            cuenta = self._cuenta()
            posiciones = self._posiciones()
            pnl_dia, cerrados = self._pnl_dia(ahora)
            alertas += self._limites_cuenta(ahora, cuenta, posiciones, pnl_dia)
            alertas += self._latidos(ahora)
            stats = {b.id: self.estadisticas(b, ahora) for b in self.bots}
            self._mercado(ahora)
            contexto = self._contexto(ahora, cuenta, posiciones, pnl_dia, stats)
            self._trades_nuevos(ahora, contexto)
            for b in self.bots:
                self._reglas_bot(b, ahora, stats[b.id])
            self._revision_claude(ahora, contexto)
            self._informe(ahora, cuenta)
            self.ultimo_error = None
        except Exception as e:  # noqa: BLE001 — el gestor no se cae por un ciclo roto
            self.ultimo_error = f"{type(e).__name__}: {e}"
            log.exception("error en el ciclo del gestor")
            self.bit.registrar("error", "hermes", error=self.ultimo_error)
            return {}
        return self._escribir_estado(ahora, cuenta, posiciones, pnl_dia, cerrados, stats, alertas)

    def _contexto(self, ahora, cuenta, posiciones, pnl_dia, stats) -> dict:
        return {"hora_et": str(ahora), "sesion": D.sesion_de(ahora), "fase": D.etiqueta_fase(ahora), "cuenta": cuenta, "pnl_dia": pnl_dia,
                "limites": {"max_perdida_diaria": self.reglas.max_perdida_diaria_usd, "piso": self.reglas.piso_cuenta},
                "posiciones": [{k: v for k, v in p.items() if k != "_p"} for p in posiciones],
                "bots": {b.id: {"estrategia": b.nombre, "modo": b.modo, "riesgo_usd": b.riesgo_usd, "control": self.control(b.id),
                                "en_vivo": stats[b.id], "backtest": b.expectativa,
                                "ultima_senal": self._estado_bot(b.id).get("ultima_senal"),
                                "indicadores_fase4": self._estado_bot(b.id).get("indicadores")} for b in self.bots},
                "ultimas_decisiones": [e["datos"] for e in self.bit.leer(tipo="decision")[-8:]],
                "mercado": self.mercado, "eventos_proximos": self._eventos_proximos(ahora)}

    def _escribir_estado(self, ahora, cuenta, posiciones, pnl_dia, cerrados, stats, alertas) -> dict:
        agentes = []
        for b in self.bots:
            e = self._estado_bot(b.id)
            ctl = self.control(b.id)
            st = stats[b.id]
            viejo = time.time() - float(e.get("escrito_epoch", 0)) if e else None
            res = (f"{'PAUSADO' if ctl.get('pausado') else 'activo'} · mult {float(ctl.get('multiplicador', 1.0)):g} · "
                   f"{st['n']} trades · {st['r_total']:+.2f} R · {st['pnl_usd']:+.2f} USD"
                   + (f" · última señal {e['ultima_senal']['barra_et'][11:16]} {e['ultima_senal']['direccion']}" if e.get("ultima_senal") else "")
                   + ("" if viejo is not None and viejo < self.reglas.latido_max_s else " · SIN LATIDO"))
            agentes.append({"celda": b.nombre, "id": b.id, "modo": b.modo, "resumen": res,
                            "motivos": [ctl["motivo"]] if ctl.get("pausado") and ctl.get("motivo") else [],
                            "activa": not ctl.get("pausado"), "control": ctl, "en_vivo": st, "backtest": b.expectativa,
                            "latido_s": None if viejo is None else round(viejo), "ultimo_error": e.get("ultimo_error")})
        estado = {
            "hora_et": f"{ahora:%Y-%m-%d %H:%M:%S}", "hora_col": f"{ahora.tz_convert(COL):%H:%M}", "escrito_epoch": time.time(),
            "pid": os.getpid(), "ciclos": self.ciclos, "modo": "gestor de bots", "sesion": D.sesion_de(ahora), "fase": D.etiqueta_fase(ahora),
            "cuenta": cuenta, "pnl_dia": pnl_dia, "cerrados_hoy": cerrados,
            "limites": {"riesgo_por_operacion": max((b.riesgo_usd for b in self.bots), default=0.0),
                        "max_perdida_diaria": self.reglas.max_perdida_diaria_usd, "piso_cuenta": self.reglas.piso_cuenta,
                        "max_operaciones_dia": None},
            "kill_switch": (self.raiz / "state" / "KILL_SWITCH").exists(), "pausa": (self.raiz / "state" / "PAUSA").exists(),
            "piso_tocado": cuenta["equity"] <= self.reglas.piso_cuenta,
            "posiciones": [{k: v for k, v in p.items() if k != "_p"} for p in posiciones],
            "agentes": agentes, "senales_recientes": [], "alertas": alertas, "ultimo_error": self.ultimo_error,
            "journal": str(self.bit.raiz),
            "cerebro": None if self.cerebro is None else {"disponible": self.cerebro.disponible(), "modelo": self.cerebro.modelo,
                                                          "gasto": self.cerebro.gasto(), "revision": self.revision},
            "mercado": self.mercado,
        }
        for p in (self.raiz / "output" / "agente" / "estado.json", self.raiz / "output" / "gestor" / "estado.json"):
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(estado, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            os.replace(tmp, p)
        return estado

    def correr(self, intervalo_s: int = 30, max_ciclos: int | None = None) -> None:
        self.bit.registrar("arranque", "hermes", bots=[asdict(b) for b in self.bots], reglas=asdict(self.reglas), pid=os.getpid())
        if self.lanzar_bots:
            for b in self.bots:
                e = self._estado_bot(b.id)
                if not e or time.time() - float(e.get("escrito_epoch", 0)) > self.reglas.latido_max_s:
                    self.lanzar(b)
        n = 0
        try:
            while max_ciclos is None or n < max_ciclos:
                self.ciclo()
                n += 1
                time.sleep(intervalo_s)
        finally:
            for pr in self.procesos.values():
                if pr.poll() is None:
                    pr.terminate()
