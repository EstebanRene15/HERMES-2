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
  6. estado en output/bots/<id>/estado.json (latido que vigila Hermes).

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
from ..multiactivo.estrategias import HIPOTESIS, senales
from .bitacora import Bitacora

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

    # --------------------------------------------------------------- util --
    @staticmethod
    def _leer_json(p: Path, defecto):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return defecto

    def _escribir_json(self, p: Path, d) -> None:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        os.replace(tmp, p)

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
        motivo = meta.get("motivo_salida") or ("stop" if "sl" in s["comentario"].lower() else
                                               "objetivo" if "tp" in s["comentario"].lower() else s["comentario"] or "broker")
        self.bit.registrar(
            "trade_cerrado", self.cfg.id, ticket=ticket, simbolo=self.cfg.simbolo, instrumento=self.cfg.instrumento,
            hipotesis=self.cfg.hipotesis, params=self.cfg.params, modo=self.cfg.modo, direccion="largo" if d > 0 else "corto",
            volumen=e["volumen"], entrada_et=e["hora_et"], salida_et=s["hora_et"], dia_operativo=dia_operativo(pd.Timestamp(e["hora_et"])),
            precio_esperado=meta.get("precio_esperado"), precio_entrada=e["precio"], precio_salida=s["precio"],
            stop_inicial=meta.get("stop"), objetivo=meta.get("objetivo"), riesgo_pts=riesgo_pts, riesgo_usd=meta.get("riesgo_usd"),
            pnl_pts=round(pts, 6), pnl_usd=round(pnl, 2), comision=round(sum(x["comision"] + x["fee"] for x in deals), 2),
            swap=round(sum(x["swap"] for x in deals), 2), r=None if r is None else round(r, 4),
            slippage_pts=None if meta.get("precio_esperado") is None else round((e["precio"] - meta["precio_esperado"]) * d, 6),
            spread_entrada=meta.get("spread"), motivo_salida=motivo, senal_id=meta.get("senal_id"),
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
        ents = [e for e in senales(self.cfg.hipotesis, df, self.cfg.params) if e.i == len(df) - 1]
        if not ents:
            return
        e = ents[0]
        sid = f"{self.cfg.id}-{df.index[-1]:%Y%m%d%H%M}"
        cierre = float(df["close"].iloc[-1])
        base = {"senal_id": sid, "barra_et": clave, "direccion": "largo" if e.direccion > 0 else "corto", "cierre_senal": cierre,
                "stop": e.stop, "salida_et": str(e.salida), "rr": e.rr}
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
                           objetivo=tp, spread=round(tk.ask - tk.bid, 6), multiplicador=ctl["multiplicador"], **base)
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
        except Exception as e:  # noqa: BLE001 — un ciclo roto no tumba el bot; queda en estado y bitácora
            self.ultimo_error = f"{type(e).__name__}: {e}"
            log.exception(f"[{self.cfg.id}] error en el ciclo")
            self.bit.registrar("error", self.cfg.id, error=self.ultimo_error)
            df = pd.DataFrame()
        estado = {"id": self.cfg.id, "nombre": self.cfg.nombre, "pid": os.getpid(), "escrito_epoch": time.time(),
                  "hora_et": f"{ahora:%Y-%m-%d %H:%M:%S}", "hora_col": f"{ahora.tz_convert(COL):%H:%M}", "ciclos": self.ciclos,
                  "config": asdict(self.cfg), "control": ctl, "ultima_barra": self.ultima_barra, "ultima_senal": self.ultima_senal,
                  "abiertas": self.abiertas, "ultimo_precio": float(df["close"].iloc[-1]) if len(df) else None,
                  "ultimo_error": self.ultimo_error}
        self._escribir_json(self.dir_estado / "estado.json", estado)
        return estado

    def correr(self, intervalo_s: int = 20, max_ciclos: int | None = None) -> None:
        self.bit.registrar("arranque", self.cfg.id, config=asdict(self.cfg), pid=os.getpid())
        n = 0
        while max_ciclos is None or n < max_ciclos:
            self.ciclo()
            n += 1
            time.sleep(intervalo_s)
