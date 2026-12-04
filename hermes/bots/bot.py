"""
Hermes — bots/bot.py
Un bot = un proceso conectado al MT5 que ejecuta UNA estrategia sobre UN instrumento, con su propio número
mágico. Las señales salen de hermes/multiactivo/estrategias.py, el mismo código del backtest.

Ciclo (cada 20 s):
  1. lee el control: kill switch y pausa globales (state/KILL_SWITCH, state/PAUSA) y el suyo
     (state/bots/<id>/control.json, lo escribe Hermes como gestor): pausado, multiplicador de riesgo 0..1.
  2. barras M15 cerradas del broker (la barra en formación se descarta).
  3. salidas: por tiempo (cierre de la barra de salida de la estrategia) o por kill switch.
  4. trades cerrados (stop, objetivo, tiempo): los reconstruye de los deals del broker y los anota en la
     bitácora con R, slippage y spread.
  5. señal nueva en la última barra cerrada → tamaño por riesgo → orden a mercado con stop (y objetivo).
  6. estado en output/bots/<id>/estado.json (latido que vigila Hermes) y su gráfico del MT5 (graficos.py).

Cada barra nueva lee los indicadores de la Fase 4 (multiactivo/indicadores.py) y cada señal registra qué filtros
la habrían dejado: es seguimiento hacia adelante, no cambia la decisión (ningún filtro pasó la puerta).

El bot no decide si su estrategia es buena: eso lo decide Hermes (gestor.py) con evidencia.
"""

from __future__ import annotations

import json
import math
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

from ..config import RAIZ
from ..log import get
from ..multiactivo import datos as MD
from ..multiactivo import indicadores as IND
from ..multiactivo.estrategias import HIPOTESIS, dias_fomc, senales
from .bitacora import Bitacora
from .graficos import Exportador

log = get("bots")
ET = "America/New_York"
COL = "America/Bogota"
MODOS = ("observar", "tuberia", "senal")


@dataclass
class ConfigBot:
    id: str
    instrumento: str
    hipotesis: str
    params: dict
    magic: int
    riesgo_usd: float = 25.0
    modo: str = "tuberia"
    barras: int = 3000
    expectativa: dict = field(default_factory=dict)     # métricas de exploración (lo que el backtest esperaba)

    @property
    def simbolo(self) -> str:
        return MD.INSTRUMENTOS[self.instrumento].simbolo_mt5

    @property
    def nombre(self) -> str:
        return f"{self.id} · {HIPOTESIS[self.hipotesis]['nombre']} · {MD.INSTRUMENTOS[self.instrumento].nombre} ({self.simbolo})"


def dia_operativo(t: pd.Timestamp) -> str:
    return f"{pd.Timestamp(t) + pd.Timedelta(hours=6):%Y-%m-%d}"


# DEAL_REASON del MT5 en el deal de salida: quién cerró la posición
CERRADO_POR = {0: "manual_terminal", 1: "manual_movil", 2: "manual_web", 3: "programa", 4: "broker_sl", 5: "broker_tp",
               6: "broker_stop_out"}


def motivo_de_salida(deal_salida: dict, motivo_bot: str | None = None) -> tuple[str, str]:
    """(motivo, cerrado_por) del deal de salida. Manda la razón del broker, no el comentario: antes un cierre a mano
    desde el terminal (razón 0, comentario vacío) quedaba como "broker" (#230524735 y #231241798, 28 y 29-oct)."""
    razon = int(deal_salida.get("razon", -1))
    com = str(deal_salida.get("comentario", "") or "")
    por = CERRADO_POR.get(razon)
    if por is None:                               # sin razón legible: el comentario del broker, como antes
        c = com.lower()
        por = "broker_sl" if "sl" in c else "broker_tp" if "tp" in c else ("programa" if c.startswith("hermes:") else "desconocido")
    if por.startswith("manual"):
        return "manual", por
    if por == "broker_sl":
        return "stop", por
    if por == "broker_tp":
        return "objetivo", por
    if por == "broker_stop_out":
        return "stop_out", por
    if motivo_bot:
        return motivo_bot, "bot"
    if com.lower().startswith("hermes:"):          # lo cerró Hermes como gestor (límite diario, kill switch)
        return com.split(":", 1)[1] or "gestor", "gestor"
    return com or "desconocido", por


class Bot:
    def __init__(self, cfg: ConfigBot, broker, bitacora: Bitacora | None = None, reloj=None, barras_fn=None,
                 raiz: Path | None = None):
        self.cfg = cfg
        self.broker = broker                                   # BrokerMT5 con magic = cfg.magic (o un doble en pruebas)
        self.bit = bitacora or Bitacora()
        self.reloj = reloj or (lambda: pd.Timestamp.now(tz=ET))
        self.raiz = Path(raiz) if raiz else RAIZ
        self.barras_fn = barras_fn or (lambda: MD.descargar_mt5(cfg.simbolo, "M15", n=cfg.barras, mt5=self.broker.mt5))
        self.dir_estado = self.raiz / "output" / "bots" / cfg.id
        self.dir_control = self.raiz / "state" / "bots" / cfg.id
        self.abiertas_path = self.dir_control / "abiertas.json"
        self.abiertas: dict[str, dict] = self._leer_json(self.abiertas_path, {})
        self.ultima_barra: str | None = None
        self.ultima_senal: dict | None = None
        self.ultimo_error: str | None = None
        self.ciclos = 0
        self.spec = None
        self.indicadores: dict | None = None
        self.grafico = Exportador(getattr(broker, "mt5", None))

    # --------------------------------------------------------------- util --
    @staticmethod
    def _leer_json(p: Path, defecto):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return defecto

    def _escribir_json(self, p: Path, d, intentos: int = 5) -> None:
        """Escritura atómica. En Windows `os.replace` falla con PermissionError si otro proceso (el gestor, el orbe)
        tiene el destino abierto en ese instante: se reintenta. Antes tumbaba el bot entero (relanzamientos de
        madrugada del 2026-11-06 al 08)."""
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        for k in range(intentos):
            try:
                os.replace(tmp, p)
                return
            except PermissionError:
                if k == intentos - 1:
                    raise
                time.sleep(0.1 * (k + 1))

    def params(self) -> dict:
        """Parámetros de la estrategia. H18 recibe además los días de FOMC: esos días sale a las 13:45 ET
        (H23, rules-changed 2026-10-28)."""
        p = dict(self.cfg.params)
        if self.cfg.hipotesis == "H18":
            p["fomc"] = dias_fomc(self.raiz)
        return p

    def control(self) -> dict:
        c = self._leer_json(self.dir_control / "control.json", {})
        return {"pausado": bool(c.get("pausado", False)), "multiplicador": float(min(1.0, max(0.0, c.get("multiplicador", 1.0)))),
                "motivo": c.get("motivo", ""), "por": c.get("por", ""),
                "kill": (self.raiz / "state" / "KILL_SWITCH").exists(), "pausa_global": (self.raiz / "state" / "PAUSA").exists()}

    def _barras_cerradas(self, ahora: pd.Timestamp) -> pd.DataFrame:
        df = self.barras_fn()
        if len(df) and df.index[-1] + pd.Timedelta(minutes=15) > ahora:
            df = df.iloc[:-1]                                 # la barra en formación no cuenta
        return df

    # ------------------------------------------------------------ salidas --
    def _gestionar_abiertas(self, ahora: pd.Timestamp, ctl: dict) -> None:
        vivas = {str(p.ticket): p for p in self.broker.posiciones(self.cfg.simbolo)}
        for t, p in vivas.items():
            meta = self.abiertas.get(t)
            vence = pd.Timestamp(meta["salida_et"]) + pd.Timedelta(minutes=15) if meta else None
            motivo = "kill_switch" if ctl["kill"] else ("tiempo" if vence is not None and ahora >= vence else None)
            if motivo:
                f = self.broker.cerrar(p, motivo)
                self.bit.registrar("cierre_pedido", self.cfg.id, ticket=p.ticket, motivo=motivo, ok=f.ok, precio=f.precio, msg=f.mensaje)
                if f.ok and meta is not None:
                    meta["motivo_salida"] = motivo
        # posiciones que ya no están: trade cerrado
        for t in [t for t in list(self.abiertas) if t not in {str(p.ticket) for p in self.broker.posiciones(self.cfg.simbolo)}]:
            meta = self.abiertas.pop(t)
            self._registrar_cerrado(int(t), meta)
        self._escribir_json(self.abiertas_path, self.abiertas)

    def _registrar_cerrado(self, ticket: int, meta: dict) -> None:
        deals = self._deals(ticket)
        if not deals:
            self.bit.registrar("alerta", self.cfg.id, texto=f"posición {ticket} desapareció sin deals legibles", meta=meta)
            return
        ent = [d for d in deals if d["entrada"]]
        sal = [d for d in deals if not d["entrada"]]
        if not ent or not sal:
            return
        e, s = ent[0], sal[-1]
        pnl = sum(d["profit"] + d["comision"] + d["swap"] + d["fee"] for d in deals)
        riesgo_pts = float(meta.get("riesgo_pts") or 0.0)
        d = int(meta["direccion"])
        pts = (s["precio"] - e["precio"]) * d
        r = pnl / float(meta["riesgo_usd"]) if meta.get("riesgo_usd") else (pts / riesgo_pts if riesgo_pts else None)
        motivo, cerrado_por = motivo_de_salida(s, meta.get("motivo_salida"))
        if cerrado_por.startswith("manual"):
            self.bit.registrar("alerta", self.cfg.id, ticket=ticket, texto=f"posición {ticket} cerrada a mano ({cerrado_por}): "
                               "el resultado no sale de la regla del bot")
        self.bit.registrar(
            "trade_cerrado", self.cfg.id, ticket=ticket, simbolo=self.cfg.simbolo, instrumento=self.cfg.instrumento,
            hipotesis=self.cfg.hipotesis, params=self.cfg.params, modo=self.cfg.modo, direccion="largo" if d > 0 else "corto",
            volumen=e["volumen"], entrada_et=e["hora_et"], salida_et=s["hora_et"], dia_operativo=dia_operativo(pd.Timestamp(e["hora_et"])),
            precio_esperado=meta.get("precio_esperado"), precio_entrada=e["precio"], precio_salida=s["precio"],
            stop_inicial=meta.get("stop"), objetivo=meta.get("objetivo"), riesgo_pts=riesgo_pts, riesgo_usd=meta.get("riesgo_usd"),
            pnl_pts=round(pts, 6), pnl_usd=round(pnl, 2), comision=round(sum(x["comision"] + x["fee"] for x in deals), 2),
            swap=round(sum(x["swap"] for x in deals), 2), r=None if r is None else round(r, 4),
            slippage_pts=None if meta.get("precio_esperado") is None else round((e["precio"] - meta["precio_esperado"]) * d, 6),
            spread_entrada=meta.get("spread"), motivo_salida=motivo, cerrado_por=cerrado_por,
            salida_por_regla=not cerrado_por.startswith("manual"), senal_id=meta.get("senal_id"),
            evidencia_de_edge=self.cfg.modo == "senal")
        log.info(f"[{self.cfg.id}] trade cerrado #{ticket}: {pnl:+.2f} USD ({motivo})")

    def _deals(self, ticket: int) -> list[dict]:
        m = self.broker.mt5
        ds = m.history_deals_get(position=ticket) or []
        out = []
        for x in ds:                                   # todos los deals de la posición (el cierre por SL/TP también cuenta)
            out.append({"entrada": int(x.entry) == int(m.DEAL_ENTRY_IN), "precio": float(x.price), "volumen": float(x.volume),
                        "profit": float(x.profit), "comision": float(x.commission), "swap": float(x.swap),
                        "fee": float(getattr(x, "fee", 0.0)), "comentario": str(x.comment),
                        "razon": int(getattr(x, "reason", -1)), "magic": int(getattr(x, "magic", 0)),
                        "hora_et": str(MD.servidor_a_et([int(x.time)])[0])})
        return out

    def _spread_normal(self, ahora: pd.Timestamp) -> float | None:
        if not hasattr(self, "_tabla_spread"):
            try:
                self._tabla_spread = MD.tabla_spread(self.cfg.instrumento)
            except Exception:  # noqa: BLE001 — sin tabla no hay chequeo de spread anómalo
                self._tabla_spread = None
        t = self._tabla_spread
        return None if t is None else float(t.get(ahora.hour, float("nan")))

    # ------------------------------------------------------------ entradas --
    def _volumen(self, riesgo_pts: float, mult: float) -> tuple[float, float]:
        sp = self.spec
        if sp is None or riesgo_pts <= 0 or sp.valor_punto_lote <= 0:
            return 0.0, 0.0
        bruto = self.cfg.riesgo_usd * mult / (riesgo_pts * sp.valor_punto_lote)
        vol = math.floor(bruto / sp.vol_step + 1e-9) * sp.vol_step
        vol = round(min(vol, sp.vol_max), 2)
        if vol < sp.vol_min:
            return 0.0, 0.0
        return vol, round(vol * riesgo_pts * sp.valor_punto_lote, 2)

    def _entrar(self, ahora: pd.Timestamp, df: pd.DataFrame, ctl: dict) -> None:
        if not len(df):
            return
        clave = str(df.index[-1])
        if clave == self.ultima_barra:
            return
        self.ultima_barra = clave
        try:
            self.indicadores = IND.estado_vivo(df, self.cfg.hipotesis)
        except Exception as ex:  # noqa: BLE001 — sin lectura de indicadores el bot opera igual
            self.indicadores = None
            log.warning(f"[{self.cfg.id}] indicadores: {type(ex).__name__}: {ex}")
        ents = [e for e in senales(self.cfg.hipotesis, df, self.params()) if e.i == len(df) - 1]
        if not ents:
            return
        e = ents[0]
        sid = f"{self.cfg.id}-{df.index[-1]:%Y%m%d%H%M}"
        cierre = float(df["close"].iloc[-1])
        base = {"senal_id": sid, "barra_et": clave, "direccion": "largo" if e.direccion > 0 else "corto", "cierre_senal": cierre,
                "stop": e.stop, "salida_et": str(e.salida), "rr": e.rr,
                "filtros_fase4": (self.indicadores or {}).get("largo" if e.direccion > 0 else "corto")}
        self.ultima_senal = base | {"hora_et": str(ahora)}
        motivo = None
        if ctl["kill"]:
            motivo = "kill switch activo"
        elif ctl["pausa_global"]:
            motivo = "pausa global (state/PAUSA)"
        elif ctl["pausado"]:
            motivo = f"bot pausado por {ctl['por'] or 'Hermes'}: {ctl['motivo']}"
        elif self.cfg.modo == "observar":
            motivo = "modo observar"
        elif self.broker.posiciones(self.cfg.simbolo):
            motivo = "ya hay una posición de este bot"
        elif ahora >= pd.Timestamp(e.salida):
            motivo = "la ventana de la señal ya venció"
        elif any(x["datos"].get("senal_id") == sid for x in self.bit.leer(tipo="orden", actor=self.cfg.id)):
            # un relanzamiento vuelve a ver la última barra cerrada: si su orden ya salió (y quizá ya cerró), no se repite
            motivo = "esta señal ya se operó (bot relanzado)"
        if motivo:
            self.bit.registrar("senal_bloqueada", self.cfg.id, motivo=motivo, **base)
            return
        tk = self.broker.tick(self.cfg.simbolo)
        precio = tk.ask if e.direccion > 0 else tk.bid
        normal = self._spread_normal(ahora)
        if normal and (tk.ask - tk.bid) > 3 * normal:
            self.bit.registrar("senal_bloqueada", self.cfg.id, motivo=f"spread anómalo {tk.ask - tk.bid:.5g} > 3 × {normal:.5g} (mediana de esta hora)", **base)
            return
        riesgo_pts = (precio - e.stop) * e.direccion
        if not riesgo_pts > 0:
            self.bit.registrar("senal_bloqueada", self.cfg.id, motivo="el precio ya cruzó el stop", precio=precio, **base)
            return
        vol, riesgo_usd = self._volumen(riesgo_pts, ctl["multiplicador"])
        if vol <= 0:
            self.bit.registrar("senal_bloqueada", self.cfg.id, motivo="volumen bajo el mínimo del broker con este riesgo",
                               riesgo_pts=riesgo_pts, multiplicador=ctl["multiplicador"], **base)
            return
        objetivo = precio + e.direccion * e.rr * riesgo_pts if e.rr else 0.0
        stop = self.spec.redondear_precio(e.stop)
        tp = self.spec.redondear_precio(objetivo) if objetivo else 0.0
        from ..ejecucion.broker import Orden
        orden = Orden(self.cfg.simbolo, e.direccion, vol, stop, tp, f"b:{self.cfg.id}:{df.index[-1]:%d%H%M}", precio_esperado=cierre)
        self.bit.registrar("senal", self.cfg.id, precio=precio, volumen=vol, riesgo_pts=round(riesgo_pts, 6), riesgo_usd=riesgo_usd,
                           objetivo=tp, spread=round(tk.ask - tk.bid, 6), multiplicador=ctl["multiplicador"],
                           decision_et=f"{pd.Timestamp.now(tz=ET):%Y-%m-%d %H:%M:%S.%f}"[:-3], tick_et=str(getattr(tk, "hora", "")), **base)
        f = self.broker.enviar(orden)
        if not f.ok:
            self.bit.registrar("orden_rechazada", self.cfg.id, senal_id=sid, msg=f.mensaje)
            log.error(f"[{self.cfg.id}] orden rechazada: {f.mensaje}")
            return
        # el ticket de la posición en MT5 = ticket de la orden de apertura en cuentas de cobertura
        pos = [p for p in self.broker.posiciones(self.cfg.simbolo)]
        ticket = str(pos[-1].ticket) if pos else str(f.ticket)
        self.abiertas[ticket] = {"senal_id": sid, "direccion": e.direccion, "precio_esperado": cierre, "stop": stop, "objetivo": tp or None,
                                 "riesgo_pts": riesgo_pts, "riesgo_usd": riesgo_usd, "salida_et": str(e.salida),
                                 "spread": round(tk.ask - tk.bid, 6), "abierta_et": str(ahora)}
        self._escribir_json(self.abiertas_path, self.abiertas)
        self.bit.registrar("orden", self.cfg.id, senal_id=sid, ticket=int(ticket), precio=f.precio, volumen=vol, stop=stop, objetivo=tp,
                           slippage_pts=round((f.precio - cierre) * e.direccion, 6), msg=f.mensaje)
        log.info(f"[{self.cfg.id}] orden {base['direccion']} {vol} @ {f.precio} · stop {stop} · objetivo {tp or '—'}")

    # ------------------------------------------------------------- ciclo --
    def ciclo(self) -> dict:
        ahora = pd.Timestamp(self.reloj())
        self.ciclos += 1
        if self.spec is None:
            self.spec = self.broker.especificacion(self.cfg.simbolo)
        ctl = self.control()
        try:
            self._gestionar_abiertas(ahora, ctl)
            df = self._barras_cerradas(ahora)
            self._entrar(ahora, df, ctl)
            self.ultimo_error = None
            if len(df):
                self.grafico.exportar(self.cfg, df, self.params(), self.indicadores, ctl, self.abiertas, ahora)
        except Exception as e:  # noqa: BLE001 — un ciclo roto no tumba el bot; queda en estado y bitácora
            self.ultimo_error = f"{type(e).__name__}: {e}"
            log.exception(f"[{self.cfg.id}] error en el ciclo")
            self.bit.registrar("error", self.cfg.id, error=self.ultimo_error)
            df = pd.DataFrame()
        estado = {"id": self.cfg.id, "nombre": self.cfg.nombre, "pid": os.getpid(), "escrito_epoch": time.time(),
                  "hora_et": f"{ahora:%Y-%m-%d %H:%M:%S}", "hora_col": f"{ahora.tz_convert(COL):%H:%M}", "ciclos": self.ciclos,
                  "config": asdict(self.cfg), "control": ctl, "ultima_barra": self.ultima_barra, "ultima_senal": self.ultima_senal,
                  "abiertas": self.abiertas, "ultimo_precio": float(df["close"].iloc[-1]) if len(df) else None,
                  "indicadores": self.indicadores, "ultimo_error": self.ultimo_error}
        try:
            self._escribir_json(self.dir_estado / "estado.json", estado)
        except OSError as e:          # el latido de este ciclo se pierde; el bot sigue (el siguiente lo escribe)
            log.warning(f"[{self.cfg.id}] no pude escribir el estado: {e}")
        return estado

    MARGEN_CIERRE_S = 2.0          # se despierta 2 s después del cierre de cada barra M15 (holgura de reloj PC/servidor)

    @classmethod
    def espera(cls, intervalo_s: float, ahora_epoch: float | None = None) -> float:
        """Segundos hasta el próximo ciclo: el intervalo normal o, si llega antes, el cierre de la próxima barra M15 más
        el margen. El backtest entra a la apertura de la barra siguiente; con el ciclo fijo de 20 s las órdenes salían
        5–16 s después del cierre y la deriva costó ~+0,05 R por operación en contra (6 de 7; bitácora de operaciones,
        rules-changed 2026-11-13)."""
        ahora = time.time() if ahora_epoch is None else ahora_epoch
        cierre = (math.floor(ahora / 900.0) + 1) * 900.0 + cls.MARGEN_CIERRE_S
        if ahora < math.floor(ahora / 900.0) * 900.0 + cls.MARGEN_CIERRE_S:         # aún dentro del margen de la barra recién cerrada
            cierre = math.floor(ahora / 900.0) * 900.0 + cls.MARGEN_CIERRE_S
        return max(0.2, min(float(intervalo_s), cierre - ahora))

    def correr(self, intervalo_s: int = 20, max_ciclos: int | None = None) -> None:
        self.bit.registrar("arranque", self.cfg.id, config=asdict(self.cfg), pid=os.getpid())
        n = 0
        while max_ciclos is None or n < max_ciclos:
            self.ciclo()
            n += 1
            time.sleep(self.espera(intervalo_s))
