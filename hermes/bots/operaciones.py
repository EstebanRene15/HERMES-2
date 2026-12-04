"""
Hermes — bots/operaciones.py
Bitácora de operaciones: el registro para estudiar cada operación de los bots, una fila por posición.

Fuente de verdad: los deals de la cuenta en el MT5 (toda posición, la abra un bot o una persona). Cada fila se une con:
  - la bitácora de hashes (output/bitacora/bitacora.jsonl): señal, orden, precio y spread al decidir, multiplicador,
    filtros de la Fase 4, decisión de Hermes vigente;
  - las barras M15 del broker: la réplica del backtest con la MISMA señal (multiactivo/backtest.py: entrada a la
    apertura de la barra siguiente, mismas salidas y costos) para medir la desviación vivo − backtest;
  - las barras M1: excursiones (MAE/MFE) y lo que habría hecho la regla del bot desde el precio real si nadie hubiera
    intervenido (r_regla). En las salidas por regla r_regla ≈ r y sirve de control; en un cierre a mano es el
    contrafactual.
Y una tabla de señales: todas las que generó la estrategia de cada bot desde que corre (las mismas del backtest), con
su destino (operada, bloqueada y por qué, perdida y por qué) y el R que el backtest les asigna.

Archivos en output/bitacora/operaciones/:
  operaciones.jsonl      solo-anexar: una línea por posición cerrada (clave: ticket de la posición)
  operaciones.csv        la tabla completa (pandas)
  operaciones_excel.csv  la misma con ';' y coma decimal (Excel en español)
  senales.csv            (y senales_excel.csv) señales de las estrategias y su destino
  resumen.json           agregados (lo que citan el estudio, el gestor y Claude)
  BITACORA.md            fichas legibles por operación

Se mantiene sola: el gestor llama `sincronizar()` cuando un bot cierra una operación y en el informe de las 17:05 ET;
`hermes bitacora --operaciones [--rehacer]` la construye a mano. Solo lectura del MT5: no envía nada.

Convenciones: precios de las barras del MT5 = bid (en cortos se suma el spread de la barra para el ask); desvíos y
slippage en puntos de precio, positivo = en contra; R = pnl neto / riesgo inicial en USD medido desde el precio real.
Modo tubería: aquí se mide ejecución, fidelidad al backtest y gestión; no es evidencia de ventaja (regla 9).
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .. import conocimiento as K
from ..config import RAIZ
from ..core import data as D
from ..log import get
from ..multiactivo import backtest as BT
from ..multiactivo import datos as MD
from ..multiactivo.estrategias import HIPOTESIS, Entrada, dias_fomc, senales
from .bitacora import Bitacora
from .bot import ConfigBot, dia_operativo, motivo_de_salida

log = get("operaciones")
ET = "America/New_York"
COL = "America/Bogota"
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
INICIO = "2026-10-26"                  # la cuenta demo se abrió el 2026-10-26 (depósito inicial)
VENTANA_HERMES_MIN = 75                # sin ninguna entrada del gestor en ± esto alrededor de una señal → Hermes apagado

# Causas conocidas de señales que el bot no pudo ver y que la bitácora no registra por sí sola.
INCIDENCIAS = [
    {"bot": "xau_asia", "desde": "2026-10-27 18:00", "hasta": "2026-11-14 00:00",
     "causa": "defecto de paridad de la H20: la señal no era detectable en vivo (corregido, rules-changed 2026-11-13)"},
]

COLUMNAS = [
    "ticket", "bot", "hipotesis", "estrategia", "instrumento", "simbolo", "modo", "cuenta", "dia_operativo", "dia_semana",
    "sesion", "senal_id", "barra_senal_et", "cierre_barra_et", "hora_entrada_et", "hora_entrada_col", "latencia_s",
    "latencia_decision_s", "latencia_envio_s",
    "direccion", "volumen", "multiplicador", "riesgo_usd_objetivo", "cierre_senal", "precio_decision", "precio_entrada",
    "deriva_latencia_pts", "slippage_fill_pts", "spread_entrada", "spread_r", "stop_inicial", "objetivo", "riesgo_pts",
    "riesgo_usd", "uso_riesgo", "hora_salida_et", "hora_salida_col", "duracion_min", "precio_salida", "motivo_salida",
    "cerrado_por", "slippage_salida_pts", "pnl_pts", "pnl_bruto", "comision", "swap", "pnl_neto", "r", "resultado",
    "mae_pts", "mfe_pts", "mae_r", "mfe_r", "min_a_mfe", "r_regla", "motivo_regla", "hora_salida_regla",
    "entrada_backtest", "desvio_entrada_pts", "desvio_entrada_r", "desvio_tiempo_pts", "desvio_tiempo_r",
    "r_backtest_base", "r_backtest_estres",
    "motivo_backtest", "salida_backtest_et", "precio_salida_backtest", "desvio_r", "en_plan", "tamano_autorizado",
    "salida_por_regla", "calidad_proceso", "nota", "eventos_dia", "evento_cercano", "rango_orb_pts", "atr_m15",
    "filtros_fase4", "decision_vigente", "seq_senal", "seq_orden", "seq_trade", "evidencia_de_edge",
]


# =================================================================== fuente --
def _a_servidor(t: pd.Timestamp) -> datetime:
    """Hora ET → datetime con la hora de pared del servidor como epoch (así guarda el MT5 las barras y los deals)."""
    pared = pd.Timestamp(t).tz_convert(ET).tz_localize(None) + pd.Timedelta(hours=MD.DESFASE_SERVIDOR_H)
    return datetime.fromtimestamp(pared.value / 1e9, tz=UTC)


class FuenteMT5:
    """Lecturas del MT5 (solo lectura). Las pruebas pasan un doble con los mismos métodos."""

    def __init__(self, mt5=None):
        if mt5 is None:
            import MetaTrader5 as mt5  # type: ignore
            if not mt5.initialize():
                raise RuntimeError(f"MT5 no inicializa: {mt5.last_error()}")
        self.m = mt5
        self._specs: dict[str, dict] = {}

    def cuenta(self) -> str:
        ai = self.m.account_info()
        if ai is None:
            return "desconocida"
        return "DEMO" if int(ai.trade_mode) == int(self.m.ACCOUNT_TRADE_MODE_DEMO) else "REAL"

    def deals(self) -> list[dict]:
        ds = self.m.history_deals_get(datetime(2000, 1, 1), datetime.now() + pd.Timedelta(days=2)) or []
        out = []
        for x in ds:
            t = MD.servidor_a_et([int(x.time)])[0] + pd.Timedelta(milliseconds=int(getattr(x, "time_msc", 0)) % 1000)
            out.append({"ticket": int(x.ticket), "posicion": int(x.position_id), "orden": int(x.order), "hora_et": t,
                        "tipo": int(x.type), "entrada": int(x.entry), "razon": int(getattr(x, "reason", -1)),
                        "volumen": float(x.volume), "precio": float(x.price), "profit": float(x.profit),
                        "comision": float(x.commission), "swap": float(x.swap), "fee": float(getattr(x, "fee", 0.0)),
                        "magic": int(x.magic), "comentario": str(x.comment), "simbolo": str(x.symbol)})
        return out

    def ordenes(self, posicion: int) -> list[dict]:
        os_ = self.m.history_orders_get(position=int(posicion)) or []
        return [{"ticket": int(o.ticket), "sl": float(o.sl), "tp": float(o.tp), "comentario": str(o.comment),
                 "magic": int(o.magic)} for o in os_]

    def barras(self, simbolo: str, tf: str, desde: pd.Timestamp, hasta: pd.Timestamp) -> pd.DataFrame:
        m = self.m
        m.symbol_select(simbolo, True)
        info = m.symbol_info(simbolo)
        r = m.copy_rates_range(simbolo, getattr(m, f"TIMEFRAME_{tf}"), _a_servidor(desde), _a_servidor(hasta))
        if r is None or not len(r):
            return pd.DataFrame(columns=["open", "high", "low", "close", "spread"])
        df = pd.DataFrame(r)
        out = pd.DataFrame({"open": df["open"].to_numpy(), "high": df["high"].to_numpy(), "low": df["low"].to_numpy(),
                            "close": df["close"].to_numpy(), "spread": df["spread"].to_numpy(dtype=float) * float(info.point)},
                           index=MD.servidor_a_et(df["time"].to_numpy()))
        out = out[out.index.notna()]
        return out[~out.index.duplicated(keep="last")].sort_index()

    def spec(self, simbolo: str) -> dict:
        if simbolo not in self._specs:
            si = self.m.symbol_info(simbolo)
            tick = float(si.trade_tick_size) or float(si.point)
            self._specs[simbolo] = {"vol_min": float(si.volume_min), "vol_step": float(si.volume_step),
                                    "valor_punto": float(si.trade_tick_value) / tick if tick else 0.0}
        return self._specs[simbolo]


# ================================================================ utilidades --
def _num(x, nd: int = 6):
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, nd)


def _ts(x) -> pd.Timestamp | None:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    t = pd.Timestamp(x)
    return t.tz_localize(ET) if t.tzinfo is None else t.tz_convert(ET)


def _h(t: pd.Timestamp | None, fmt: str = "%Y-%m-%d %H:%M:%S") -> str | None:
    return None if t is None else f"{t:{fmt}}"


def _clave_de_simbolo(simbolo: str) -> str | None:
    return next((k for k, v in MD.INSTRUMENTOS.items() if v.simbolo_mt5 == simbolo), None)


def _params(cfg: ConfigBot, raiz: Path) -> dict:
    p = dict(cfg.params)
    if cfg.hipotesis == "H18":
        p["fomc"] = dias_fomc(raiz)
    return p


def volumen(riesgo_usd: float, riesgo_pts: float, spec: dict) -> float:
    """El mismo cálculo del bot (bot._volumen): lotes que caben en el riesgo, redondeados hacia abajo al paso."""
    vp = spec.get("valor_punto") or 0.0
    if riesgo_pts <= 0 or vp <= 0:
        return 0.0
    paso = spec.get("vol_step") or 0.01
    v = math.floor(riesgo_usd / (riesgo_pts * vp) / paso + 1e-9) * paso
    return round(v, 2) if v >= (spec.get("vol_min") or 0.01) - 1e-12 else 0.0


def _leer_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _escribir(p: Path, texto: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(texto, encoding="utf-8", newline="\n")
    tmp.replace(p)


# ============================================================ índice bitácora --
class Indice:
    """Lo que la bitácora de hashes dice de cada señal, orden y trade."""

    def __init__(self, bit: Bitacora):
        self.orden_por_ticket: dict[int, dict] = {}
        self.orden_por_senal: dict[str, dict] = {}
        self.senal: dict[str, dict] = {}
        self.bloqueadas: dict[str, list[dict]] = {}
        self.trade: dict[int, dict] = {}
        self.cierre_pedido: dict[int, dict] = {}
        self.errores: list[dict] = []
        self.decisiones: list[dict] = []
        self.hermes: list[pd.Timestamp] = []
        self.arranque: dict[str, pd.Timestamp] = {}
        for e in bit.leer():
            t, d = e["tipo"], e["datos"]
            ts = pd.Timestamp(e["ts_et"])
            if t == "orden" and d.get("ticket") is not None:
                self.orden_por_ticket[int(d["ticket"])] = e
                self.orden_por_senal.setdefault(str(d.get("senal_id")), e)
            elif t == "senal":
                self.senal[str(d.get("senal_id"))] = e
            elif t == "senal_bloqueada":
                self.bloqueadas.setdefault(str(d.get("senal_id")), []).append(e)
            elif t == "trade_cerrado" and d.get("ticket") is not None:
                self.trade[int(d["ticket"])] = e
            elif t == "cierre_pedido" and d.get("ticket") is not None:
                self.cierre_pedido[int(d["ticket"])] = e
            elif t == "error":
                self.errores.append(e)
            elif t == "decision":
                self.decisiones.append(e)
            elif t == "arranque":
                self.arranque.setdefault(e["actor"], ts)
            if e["actor"] == "hermes":
                self.hermes.append(ts)
        self.hermes.sort()

    def hermes_activo(self, t: pd.Timestamp) -> bool:
        a, b = t - pd.Timedelta(minutes=VENTANA_HERMES_MIN), t + pd.Timedelta(minutes=VENTANA_HERMES_MIN)
        i = int(np.searchsorted(np.array([x.value for x in self.hermes], dtype=np.int64), a.value)) if self.hermes else 0
        return i < len(self.hermes) and self.hermes[i] <= b

    def decision_vigente(self, bot: str, t: pd.Timestamp) -> str | None:
        prev = [e for e in self.decisiones if e["datos"].get("bot") == bot and pd.Timestamp(e["ts_et"]) <= t]
        if not prev:
            return None
        d = prev[-1]["datos"]
        return f"{prev[-1]['ts_et'][:16]} {d.get('accion')}: {str(d.get('razon', ''))[:160]}"


# ============================================================== constructor --
class Constructor:
    def __init__(self, fuente, bit: Bitacora, bots: list[ConfigBot], raiz: Path, ahora: pd.Timestamp, inicio: str = INICIO):
        self.inicio = pd.Timestamp(inicio, tz=ET)
        self.f = fuente
        self.bit = bit
        self.bots = bots
        self.por_magic = {b.magic: b for b in bots}
        self.raiz = raiz
        self.ahora = ahora
        self.idx = Indice(bit)
        self._b15: dict[str, pd.DataFrame] = {}
        self._sen: dict[str, list[Entrada]] = {}
        self._cuenta: str | None = None

    # ----------------------------------------------------------- datos --
    def cuenta(self) -> str:
        if self._cuenta is None:
            try:
                self._cuenta = self.f.cuenta()
            except Exception:  # noqa: BLE001
                self._cuenta = "desconocida"
        return self._cuenta

    def m15(self, simbolo: str) -> pd.DataFrame:
        if simbolo not in self._b15:
            desde = self.inicio - pd.Timedelta(days=10)                          # ATR(14) y el rango de apertura
            self._b15[simbolo] = self.f.barras(simbolo, "M15", desde, self.ahora + pd.Timedelta(hours=1))
        return self._b15[simbolo]

    def senales_bot(self, b: ConfigBot) -> list[Entrada]:
        if b.id not in self._sen:
            df = self.m15(b.simbolo)
            self._sen[b.id] = senales(b.hipotesis, df, _params(b, self.raiz)) if len(df) else []
        return self._sen[b.id]

    def _entrada_de(self, b: ConfigBot, barra: pd.Timestamp | None) -> Entrada | None:
        if barra is None:
            return None
        df = self.m15(b.simbolo)
        return next((e for e in self.senales_bot(b) if df.index[e.i] == barra), None)

    def _replica(self, b: ConfigBot, e: Entrada | None):
        if e is None:
            return None
        ops = BT.simular(self.m15(b.simbolo), [e])
        return ops[0] if ops else None

    # ----------------------------------------------------- operaciones --
    def operaciones(self, excluir: set[int]) -> tuple[list[dict], list[dict]]:
        por_pos: dict[int, list[dict]] = {}
        for d in self.f.deals():
            if d["posicion"] and d["hora_et"] >= self.inicio:
                por_pos.setdefault(d["posicion"], []).append(d)
        nuevas, abiertas = [], []
        for pid, ds in sorted(por_pos.items(), key=lambda kv: min(x["hora_et"] for x in kv[1])):
            ent = [d for d in ds if d["entrada"] == 0]
            sal = [d for d in ds if d["entrada"] in (1, 3)]
            if not ent:
                continue
            if not sal or sum(x["volumen"] for x in sal) + 1e-9 < sum(x["volumen"] for x in ent):
                abiertas.append({"ticket": pid, "simbolo": ent[0]["simbolo"], "magic": ent[0]["magic"],
                                 "hora_entrada_et": _h(ent[0]["hora_et"]), "precio_entrada": ent[0]["precio"],
                                 "volumen": sum(x["volumen"] for x in ent), "direccion": "largo" if ent[0]["tipo"] == 0 else "corto"})
                continue
            if pid in excluir:
                continue
            try:
                nuevas.append(self.fila(pid, ent, sal, ds))
            except Exception as ex:  # noqa: BLE001 — una posición rara no frena la bitácora; queda en el log
                log.exception(f"operación #{pid}: {type(ex).__name__}: {ex}")
        return nuevas, abiertas

    def fila(self, pid: int, ent: list[dict], sal: list[dict], ds: list[dict]) -> dict:
        e, s = ent[0], sal[-1]
        d = +1 if e["tipo"] == 0 else -1
        vol = sum(x["volumen"] for x in ent)
        p_in = sum(x["precio"] * x["volumen"] for x in ent) / vol
        vol_out = sum(x["volumen"] for x in sal)
        p_out = sum(x["precio"] * x["volumen"] for x in sal) / vol_out
        t_in, t_out = e["hora_et"], s["hora_et"]
        b = self.por_magic.get(e["magic"])
        simbolo = e["simbolo"]
        clave = b.instrumento if b else _clave_de_simbolo(simbolo)
        spec = self.f.spec(simbolo)
        vp = spec["valor_punto"] or (MD.INSTRUMENTOS[clave].usd_por_punto_lote if clave else 0.0)
        o_in = next((o for o in self.f.ordenes(pid) if o["ticket"] == e["orden"]), {})
        stop = o_in.get("sl") or None
        tp = o_in.get("tp") or None
        ob = self.idx.orden_por_ticket.get(pid)
        sid = (ob or {}).get("datos", {}).get("senal_id")
        sb = self.idx.senal.get(str(sid)) if sid else None
        tb = self.idx.trade.get(pid)
        sd = (sb or {}).get("datos", {})
        barra = _ts(sd.get("barra_et"))
        entrada = self._entrada_de(b, barra) if b else None
        op = self._replica(b, entrada) if b else None
        motivo, por = motivo_de_salida({"razon": s["razon"], "comentario": s["comentario"]})
        cp = self.idx.cierre_pedido.get(pid)
        if por in ("gestor", "programa") and cp is not None:          # bot y gestor comentan igual ("hermes:<motivo>")
            por = "gestor" if cp["actor"] == "hermes" else "bot"

        riesgo_pts = (p_in - stop) * d if stop else None
        riesgo_usd = vol * riesgo_pts * vp if riesgo_pts and riesgo_pts > 0 else None
        pnl_pts = (p_out - p_in) * d
        pnl_bruto = sum(x["profit"] for x in ds)
        comision = sum(x["comision"] + x["fee"] for x in ds)
        swap = sum(x["swap"] for x in ds)
        pnl_neto = pnl_bruto + comision + swap
        r = pnl_neto / riesgo_usd if riesgo_usd else None
        mult = sd.get("multiplicador")
        r_obj = b.riesgo_usd * float(mult) if b and mult is not None else (b.riesgo_usd if b else None)
        cierre_barra = barra + pd.Timedelta(minutes=15) if barra is not None else None
        spread = sd.get("spread")
        salida_plan = _ts(sd.get("salida_et")) or (entrada.salida if entrada else None)
        fin_plan = salida_plan + pd.Timedelta(minutes=15) if salida_plan is not None else None

        # M1: excursiones y la regla desde el precio real
        exc, regla = {}, {}
        if riesgo_pts and riesgo_pts > 0:
            fin_m1 = max(t_out, fin_plan) if fin_plan is not None else t_out
            m1 = self.f.barras(simbolo, "M1", t_in.floor("min"), fin_m1 + pd.Timedelta(minutes=2))
            exc = excursiones(m1, t_in, t_out, d, p_in, riesgo_pts)
            if fin_plan is not None:
                regla = regla_desde_fill(m1, t_in, d, p_in, stop, tp, fin_plan, riesgo_pts)

        en_plan = b is not None and entrada is not None
        tamano_ok = bool(b and riesgo_usd is not None and r_obj is not None and riesgo_usd <= r_obj * 1.02 + 0.01
                         and riesgo_usd <= b.riesgo_usd + 0.01)
        salida_regla = not por.startswith("manual")
        calidad = max(1, 5 - 2 * (not en_plan) - 2 * (not tamano_ok) - 2 * (not salida_regla))
        notas = []
        if not salida_regla:
            notas.append(f"cerrada a mano ({por})" + (f"; la regla habría dado {_f(regla['r_regla'], 2, True)} R ({regla['motivo_regla']})"
                                                       if regla.get("r_regla") is not None else ""))
        if not en_plan:
            notas.append("sin señal del bot que la respalde" if b else "abierta fuera de los bots (magic desconocido)")
        if b and not tamano_ok and riesgo_usd is not None:
            notas.append(f"riesgo {riesgo_usd:.2f} USD sobre lo autorizado {r_obj:.2f}")
        eventos, cercano = self._eventos(clave, t_in)
        df15 = self.m15(simbolo) if b else pd.DataFrame()
        rango, atr_v = self._contexto_barras(df15, barra, b)
        fil = sd.get("filtros_fase4")
        lat = (t_in - cierre_barra).total_seconds() if cierre_barra is not None else None
        t_dec = _ts(sd.get("decision_et"))          # desde 2026-11-13 el bot anota cuándo decidió
        bt_r = op.riesgo_pts if op else None
        tiempo_pts = ((p_in - op.entrada) * d - (float(spread or 0.0) if d > 0 else 0.0)) if op else None
        resultado = "ganadora" if pnl_neto > 0 else ("perdedora" if pnl_neto < 0 else "plana")
        return {
            "ticket": pid, "bot": b.id if b else "manual", "hipotesis": b.hipotesis if b else None,
            "estrategia": HIPOTESIS[b.hipotesis]["nombre"] if b else None, "instrumento": clave, "simbolo": simbolo,
            "modo": b.modo if b else "manual", "cuenta": self.cuenta(), "dia_operativo": dia_operativo(t_in),
            "dia_semana": DIAS[t_in.dayofweek], "sesion": D.sesion_de(t_in), "senal_id": sid,
            "barra_senal_et": _h(barra), "cierre_barra_et": _h(cierre_barra), "hora_entrada_et": f"{t_in:%Y-%m-%d %H:%M:%S.%f}"[:-3],
            "hora_entrada_col": _h(t_in.tz_convert(COL), "%Y-%m-%d %H:%M:%S"), "latencia_s": _num(lat, 3),
            "latencia_decision_s": _num((t_dec - cierre_barra).total_seconds(), 3) if t_dec is not None and cierre_barra is not None else None,
            "latencia_envio_s": _num((t_in - t_dec).total_seconds(), 3) if t_dec is not None else None,
            "direccion": "largo" if d > 0 else "corto", "volumen": _num(vol, 2), "multiplicador": _num(mult, 3),
            "riesgo_usd_objetivo": _num(r_obj, 2), "cierre_senal": _num(sd.get("cierre_senal")),
            "precio_decision": _num(sd.get("precio")), "precio_entrada": _num(p_in),
            "deriva_latencia_pts": _num((sd["precio"] - sd["cierre_senal"]) * d) if sd.get("precio") and sd.get("cierre_senal") else None,
            "slippage_fill_pts": _num((p_in - sd["precio"]) * d) if sd.get("precio") else None,
            "spread_entrada": _num(spread), "spread_r": _num(spread / riesgo_pts, 4) if spread and riesgo_pts else None,
            "stop_inicial": _num(stop), "objetivo": _num(tp), "riesgo_pts": _num(riesgo_pts), "riesgo_usd": _num(riesgo_usd, 2),
            "uso_riesgo": _num(riesgo_usd / r_obj, 3) if riesgo_usd and r_obj else None,
            "hora_salida_et": _h(t_out), "hora_salida_col": _h(t_out.tz_convert(COL)),
            "duracion_min": _num((t_out - t_in).total_seconds() / 60, 1), "precio_salida": _num(p_out), "motivo_salida": motivo,
            "cerrado_por": por,
            "slippage_salida_pts": _num(((stop if motivo == "stop" else tp) - p_out) * d) if (motivo == "stop" and stop) or (motivo == "objetivo" and tp) else None,
            "pnl_pts": _num(pnl_pts), "pnl_bruto": _num(pnl_bruto, 2), "comision": _num(comision, 2), "swap": _num(swap, 2),
            "pnl_neto": _num(pnl_neto, 2), "r": _num(r, 4), "resultado": resultado,
            "mae_pts": exc.get("mae_pts"), "mfe_pts": exc.get("mfe_pts"), "mae_r": exc.get("mae_r"), "mfe_r": exc.get("mfe_r"),
            "min_a_mfe": exc.get("min_a_mfe"), "r_regla": regla.get("r_regla"), "motivo_regla": regla.get("motivo_regla"),
            "hora_salida_regla": regla.get("hora_salida_regla"),
            "entrada_backtest": _num(op.entrada) if op else None,
            "desvio_entrada_pts": _num((p_in - op.entrada) * d) if op else None,
            "desvio_entrada_r": _num((p_in - op.entrada) * d / bt_r, 4) if op and bt_r else None,
            # sin el spread que paga un largo al entrar (el backtest lo cobra aparte): lo que costó llegar tarde
            "desvio_tiempo_pts": _num(tiempo_pts) if tiempo_pts is not None else None,
            "desvio_tiempo_r": _num(tiempo_pts / bt_r, 4) if tiempo_pts is not None and bt_r else None,
            "r_backtest_base": _num(op.r_base, 4) if op else None, "r_backtest_estres": _num(op.r_estres, 4) if op else None,
            "motivo_backtest": op.motivo if op else None,
            "salida_backtest_et": _h(_ts(op.salida_t) + pd.Timedelta(minutes=15)) if op and op.motivo == "tiempo" else (_h(_ts(op.salida_t)) if op else None),
            "precio_salida_backtest": _num(op.salida) if op else None,
            "desvio_r": _num(r - op.r_base, 4) if op and r is not None else None,
            "en_plan": en_plan, "tamano_autorizado": tamano_ok, "salida_por_regla": salida_regla, "calidad_proceso": calidad,
            "nota": "; ".join(notas) or None, "eventos_dia": eventos, "evento_cercano": cercano,
            "rango_orb_pts": rango, "atr_m15": atr_v,
            "filtros_fase4": " ".join(f"{k}{'✓' if v else '✗'}" for k, v in sorted(fil.items(), key=lambda kv: int(kv[0][1:]))) if isinstance(fil, dict) else None,
            "decision_vigente": self.idx.decision_vigente(b.id, t_in) if b else None,
            "seq_senal": (sb or {}).get("seq"), "seq_orden": (ob or {}).get("seq"), "seq_trade": (tb or {}).get("seq"),
            "evidencia_de_edge": bool(b and b.modo == "senal"),
        }

    def _eventos(self, clave: str | None, t: pd.Timestamp) -> tuple[str | None, str | None]:
        if not clave:
            return None, None
        fecha = f"{t:%Y-%m-%d}"
        evs = [x for x in K.eventos(fecha, fecha, ["alto", "medio"], raiz=self.raiz) if clave in str(x.get("instrumentos", "")).split(";")]
        txt = "; ".join(f"{x['hora_et']} {x['evento']} ({x['impacto']})" for x in evs) or None
        cerca = []
        for x in evs:
            try:
                te = pd.Timestamp(f"{x['fecha']} {x['hora_et']}", tz=ET)
            except (ValueError, TypeError):
                continue
            if abs((te - t).total_seconds()) <= 30 * 60:
                cerca.append(f"{x['evento']} {x['hora_et']}")
        return txt, ("; ".join(cerca) or None)

    @staticmethod
    def _contexto_barras(df: pd.DataFrame, barra: pd.Timestamp | None, b: ConfigBot | None):
        if barra is None or b is None or not len(df) or barra not in df.index:
            return None, None
        from ..multiactivo.estrategias import atr
        i = df.index.get_loc(barra)
        a = atr(df.iloc[max(0, i - 40):i + 1]).iloc[-1]
        rango = None
        if b.hipotesis == "H18":
            orb = df[(df.index.date == barra.date()) & (df.index.hour == 9) & (df.index.minute == 30)]
            if len(orb):
                rango = _num(orb["high"].iloc[0] - orb["low"].iloc[0])
        return rango, _num(a)

    # --------------------------------------------------------- señales --
    def senales(self) -> list[dict]:
        out = []
        for b in self.bots:
            desde = self.idx.arranque.get(b.id)
            if desde is None:
                continue
            df = self.m15(b.simbolo)
            if not len(df):
                continue
            prm = _params(b, self.raiz)
            spec = self.f.spec(b.simbolo)
            for e in self.senales_bot(b):
                barra = df.index[e.i]
                cierre = barra + pd.Timedelta(minutes=15)
                if cierre < desde or cierre > self.ahora:
                    continue
                sid = f"{b.id}-{barra:%Y%m%d%H%M}"
                op = self._replica(b, e)
                destino, detalle, ticket, mult = self._destino(b, sid, cierre)
                det_vivo = any(x.i == e.i for x in senales(b.hipotesis, df.iloc[:e.i + 1], prm))
                rp = op.riesgo_pts if op else None
                v1 = volumen(b.riesgo_usd, rp, spec) if rp else None
                v05 = volumen(b.riesgo_usd * 0.5, rp, spec) if rp else None
                tr = self.idx.trade.get(int(ticket)) if ticket else None
                out.append({
                    "senal_id": sid, "bot": b.id, "hipotesis": b.hipotesis, "instrumento": b.instrumento, "simbolo": b.simbolo,
                    "dia_operativo": dia_operativo(barra), "dia_semana": DIAS[barra.dayofweek], "barra_et": _h(barra),
                    "cierre_barra_et": _h(cierre), "direccion": "largo" if e.direccion > 0 else "corto", "stop": _num(e.stop),
                    "salida_plan_et": _h(e.salida), "destino": destino, "detalle": detalle, "ticket": ticket,
                    "multiplicador": _num(mult, 3), "riesgo_pts_backtest": _num(rp), "volumen_mult_1": v1, "volumen_mult_05": v05,
                    "operable_mult_1": bool(v1), "operable_mult_05": bool(v05),
                    "r_backtest_base": _num(op.r_base, 4) if op else None, "r_backtest_estres": _num(op.r_estres, 4) if op else None,
                    "motivo_backtest": op.motivo if op else None, "r_vivo": (tr or {}).get("datos", {}).get("r"),
                    "detectable_en_vivo": det_vivo,
                })
        out.sort(key=lambda x: (x["cierre_barra_et"], x["bot"]))
        return out

    def _destino(self, b: ConfigBot, sid: str, cierre: pd.Timestamp) -> tuple[str, str | None, int | None, float | None]:
        o = self.idx.orden_por_senal.get(sid)
        s = self.idx.senal.get(sid)
        mult = (s or {}).get("datos", {}).get("multiplicador")
        if o is not None:
            return "operada", None, int(o["datos"]["ticket"]), mult
        bl = self.idx.bloqueadas.get(sid)
        if bl:
            m = bl[0]["datos"]
            return "bloqueada", str(m.get("motivo")), None, m.get("multiplicador")
        errs = [e for e in self.idx.errores if e["actor"] == b.id and cierre <= pd.Timestamp(e["ts_et"]) <= cierre + pd.Timedelta(minutes=20)]
        if errs:
            return "perdida", f"error del bot: {errs[0]['datos'].get('error')}", None, None
        if not self.idx.hermes_activo(cierre):
            return "perdida", "Hermes apagado", None, None
        for inc in INCIDENCIAS:
            if inc["bot"] == b.id and pd.Timestamp(inc["desde"], tz=ET) <= cierre < pd.Timestamp(inc["hasta"], tz=ET):
                return "perdida", inc["causa"], None, None
        return "perdida", "Hermes encendido pero el bot no la registró (bot caído o sin datos)", None, None


# ============================================================ cálculos M1 --
def _ask(m1: pd.DataFrame, d: int) -> tuple[pd.Series, pd.Series, pd.Series]:
    """high, low, close del lado con el que se cierra la posición: bid en largos, ask (bid + spread) en cortos."""
    sp = m1["spread"].fillna(0.0) if d < 0 else 0.0
    return m1["high"] + sp, m1["low"] + sp, m1["close"] + sp


def excursiones(m1: pd.DataFrame, t_in: pd.Timestamp, t_out: pd.Timestamp, d: int, p_in: float, riesgo_pts: float) -> dict:
    """MAE/MFE entre la entrada y la salida (minutos completos; el de la entrada incluye segundos previos)."""
    sl = m1[(m1.index >= t_in.floor("min")) & (m1.index <= t_out.floor("min"))]
    if sl.empty:
        return {}
    hi, lo, _ = _ask(sl, d)
    fav = (hi - p_in) if d > 0 else (p_in - lo)
    adv = (p_in - lo) if d > 0 else (hi - p_in)
    mfe, mae = max(0.0, float(fav.max())), max(0.0, float(adv.max()))
    return {"mae_pts": _num(mae), "mfe_pts": _num(mfe), "mae_r": _num(mae / riesgo_pts, 4), "mfe_r": _num(mfe / riesgo_pts, 4),
            "min_a_mfe": _num((fav.idxmax() - t_in.floor("min")).total_seconds() / 60, 1) if mfe > 0 else None}


def regla_desde_fill(m1: pd.DataFrame, t_in: pd.Timestamp, d: int, p_in: float, stop: float | None, tp: float | None,
                     fin: pd.Timestamp, riesgo_pts: float) -> dict:
    """Qué habría hecho la regla del bot desde el precio real: stop, objetivo o tiempo (cierre del minuto anterior a
    `fin`). Si un minuto toca stop y objetivo, cuenta el stop (como el backtest). Empieza en el minuto siguiente a la
    entrada para no usar precios previos al fill."""
    sl = m1[(m1.index >= t_in.floor("min") + pd.Timedelta(minutes=1)) & (m1.index < fin)]
    if sl.empty:
        return {}
    hi, lo, cl = _ask(sl, d)
    for t, h, low in zip(sl.index, hi, lo):
        toca_stop = stop is not None and ((low <= stop) if d > 0 else (h >= stop))
        toca_tp = tp is not None and ((h >= tp) if d > 0 else (low <= tp))
        if toca_stop:
            return {"r_regla": _num((stop - p_in) * d / riesgo_pts, 4), "motivo_regla": "stop", "hora_salida_regla": _h(t, "%Y-%m-%d %H:%M")}
        if toca_tp:
            return {"r_regla": _num((tp - p_in) * d / riesgo_pts, 4), "motivo_regla": "objetivo", "hora_salida_regla": _h(t, "%Y-%m-%d %H:%M")}
    if sl.index[-1] < fin - pd.Timedelta(minutes=1):          # faltan barras hasta la salida: no se puede decir
        return {}
    return {"r_regla": _num((float(cl.iloc[-1]) - p_in) * d / riesgo_pts, 4), "motivo_regla": "tiempo",
            "hora_salida_regla": _h(fin, "%Y-%m-%d %H:%M")}


# ================================================================== resumen --
def _media(xs) -> float | None:
    v = [float(x) for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x))]
    return round(float(np.mean(v)), 4) if v else None


def _suma(xs) -> float:
    return round(float(sum(float(x) for x in xs if x is not None)), 4)


def resumir(ops: list[dict], sens: list[dict], bots: list[ConfigBot], ahora: pd.Timestamp) -> dict:
    esp = {b.id: (b.expectativa or {}) for b in bots}
    por_bot = {}
    for bid in sorted({o["bot"] for o in ops} | {b.id for b in bots}):
        g = [o for o in ops if o["bot"] == bid]
        regla = [o for o in g if o["salida_por_regla"]]
        por_bot[bid] = {
            "n": len(g), "ganadoras": sum(o["pnl_neto"] > 0 for o in g), "pnl_neto": round(sum(o["pnl_neto"] for o in g), 2),
            "r_total": _suma(o["r"] for o in g), "r_medio": _media(o["r"] for o in g),
            "r_medio_salida_por_regla": _media(o["r"] for o in regla), "n_salida_por_regla": len(regla),
            "r_backtest_medio_mismas_senales": _media(o["r_backtest_base"] for o in g),
            "desvio_r_medio": _media(o["desvio_r"] for o in g), "desvio_entrada_r_medio": _media(o["desvio_entrada_r"] for o in g),
            "desvio_tiempo_r_medio": _media(o.get("desvio_tiempo_r") for o in g),
            "latencia_media_s": _media(o["latencia_s"] for o in g), "spread_r_medio": _media(o["spread_r"] for o in g),
            "uso_riesgo_medio": _media(o["uso_riesgo"] for o in g), "mae_r_medio": _media(o["mae_r"] for o in g),
            "mfe_r_medio": _media(o["mfe_r"] for o in g), "manuales": sum(not o["salida_por_regla"] for o in g),
            "exp_base_backtest": esp.get(bid, {}).get("exp_base"), "exp_estres_backtest": esp.get(bid, {}).get("exp_estres"),
            "n_backtest": esp.get(bid, {}).get("n"),
        }
    man = [o for o in ops if not o["salida_por_regla"]]
    matriz = {"proceso_ok_gana": 0, "proceso_ok_pierde": 0, "proceso_mal_gana": 0, "proceso_mal_pierde": 0}
    for o in ops:
        k = ("proceso_ok" if o["calidad_proceso"] == 5 else "proceso_mal") + ("_gana" if o["pnl_neto"] > 0 else "_pierde")
        matriz[k] += 1
    sen_bot = {}
    for b in bots:
        g = [s for s in sens if s["bot"] == b.id]
        cat = {}
        for s in g:
            k = s["destino"] if s["destino"] == "operada" else f"{s['destino']}: {_corto(s['detalle'])}"
            c = cat.setdefault(k, {"n": 0, "r_backtest_base": 0.0, "r_backtest_estres": 0.0})
            c["n"] += 1
            c["r_backtest_base"] = round(c["r_backtest_base"] + (s["r_backtest_base"] or 0.0), 4)
            c["r_backtest_estres"] = round(c["r_backtest_estres"] + (s["r_backtest_estres"] or 0.0), 4)
        sen_bot[b.id] = {"total": len(g), "operadas": sum(s["destino"] == "operada" for s in g),
                         "r_backtest_base_todas": _suma(s["r_backtest_base"] for s in g),
                         "r_backtest_base_operadas": _suma(s["r_backtest_base"] for s in g if s["destino"] == "operada"),
                         "operables_mult_1": sum(s["operable_mult_1"] for s in g),
                         "operables_mult_05": sum(s["operable_mult_05"] for s in g),
                         "no_detectables_en_vivo": sum(not s["detectable_en_vivo"] for s in g), "por_destino": cat}
    tot = len(sens)
    return {
        "generado_et": f"{ahora:%Y-%m-%d %H:%M:%S}", "cuenta": ops[0]["cuenta"] if ops else None,
        "operaciones": {"n": len(ops), "pnl_neto": round(sum(o["pnl_neto"] for o in ops), 2), "r_total": _suma(o["r"] for o in ops),
                        "por_bot": por_bot},
        "intervenciones_manuales": {"n": len(man), "r_real": _suma(o["r"] for o in man), "r_regla": _suma(o["r_regla"] for o in man),
                                    "tickets": [o["ticket"] for o in man]},
        "matriz_proceso_resultado": matriz,
        "senales": {"total": tot, "operadas": sum(s["destino"] == "operada" for s in sens),
                    "bloqueadas": sum(s["destino"] == "bloqueada" for s in sens), "perdidas": sum(s["destino"] == "perdida" for s in sens),
                    "por_bot": sen_bot},
        "tuberia": indicadores_tuberia(ops, sens, esp),
        "nota": "Modo tubería en demo: mide ejecución, fidelidad al backtest y gestión. No es evidencia de ventaja (regla 9).",
    }


def _p_signo(k: int, n: int) -> float | None:
    """P(X ≥ k) con X ~ Binomial(n, 1/2): ¿hay más desvíos en contra de los que daría el azar?"""
    return None if n == 0 else round(sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n, 4)


def indicadores_tuberia(ops: list[dict], sens: list[dict], esp: dict) -> dict:
    """Lo que el estudio de la bitácora mira primero: cuánto mide la tubería, cuánto cuesta llegar tarde, qué hicieron
    los vetos de Hermes/Claude y si el costo en vivo cabe en el modelo del backtest. Se recalcula con cada operación."""
    tot = len(sens)
    causas: dict[str, int] = {}
    for s in sens:
        k = "operada" if s["destino"] == "operada" else f"{s['destino']}: {_corto(s['detalle'])}"
        causas[k] = causas.get(k, 0) + 1
    tarde = [float(o["desvio_tiempo_r"]) for o in ops if o.get("desvio_tiempo_r") is not None]
    contra = sum(x > 0 for x in tarde)
    vetos = [s for s in sens if s["destino"] == "bloqueada" and "pausado" in str(s["detalle"])]
    regla = [o for o in ops if o["salida_por_regla"] and o.get("r_backtest_base") is not None and o.get("r") is not None]
    spread = {}
    for bid in sorted({o["bot"] for o in ops}):
        vivo = _media(o["spread_r"] for o in ops if o["bot"] == bid)
        spread[bid] = {"vivo_r": vivo, "backtest_r": _num(esp.get(bid, {}).get("spread_medio_R"), 4)}
    return {
        "cobertura": {"senales": tot, "medidas": causas.get("operada", 0),
                      "pct_medidas": round(100 * causas.get("operada", 0) / tot, 1) if tot else None,
                      "por_causa": dict(sorted(causas.items(), key=lambda kv: -kv[1]))},
        "costo_de_llegar_tarde": {"n": len(tarde), "media_r": _media(tarde), "en_contra": contra,
                                  "p_signo": _p_signo(contra, len(tarde)),
                                  "latencia_media_s": _media(o["latencia_s"] for o in ops)},
        "vetos_hermes_claude": {"n": len(vetos), "r_backtest_base_evitado": _suma(s["r_backtest_base"] for s in vetos),
                                "senales": [s["senal_id"] for s in vetos]},
        "salidas_por_regla_vs_backtest": {"n": len(regla), "r_vivo_medio": _media(o["r"] for o in regla),
                                          "r_backtest_medio": _media(o["r_backtest_base"] for o in regla),
                                          "desvio_medio": _media(o["desvio_r"] for o in regla)},
        "spread_en_r": spread,
        "slippage_de_stops_r": _media(o["slippage_salida_pts"] / o["riesgo_pts"] for o in ops
                                      if o["motivo_salida"] == "stop" and o.get("slippage_salida_pts") is not None and o.get("riesgo_pts")),
        "stops": sum(o["motivo_salida"] == "stop" for o in ops),
    }


def _corto(txt: str | None) -> str:
    t = str(txt or "")
    for clave, corto in (("volumen bajo el mínimo", "volumen bajo el mínimo del broker"), ("bot pausado", "pausa de Hermes/Claude"),
                         ("spread anómalo", "spread anómalo"), ("error del bot", "error del bot"),
                         ("Hermes apagado", "Hermes apagado"), ("defecto de paridad", "defecto de la H20 (no detectable en vivo)"),
                         ("ya hay una posición", "ya había posición"), ("ventana", "ventana vencida"), ("ya se operó", "duplicada")):
        if clave in t:
            return corto
    return t[:60]


# ================================================================ informes --
def _f(x, nd: int = 2, signo: bool = False) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    s = f"{float(x):+,.{nd}f}" if signo else f"{float(x):,.{nd}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _p(x, simbolo: str) -> str:
    nd = 5 if simbolo == "EURUSD" else 2
    return _f(x, nd)


def markdown(ops: list[dict], abiertas: list[dict], sens: list[dict], res: dict) -> str:
    o = res["operaciones"]
    lin = ["# Bitácora de operaciones de Hermes", "",
           f"Generada {res['generado_et']} ET (= hora Colombia en invierno) · cuenta {res.get('cuenta') or '—'} · "
           f"{o['n']} operaciones cerradas · {_f(o['pnl_neto'], 2, True)} USD · {_f(o['r_total'], 2, True)} R", "",
           "> " + res["nota"], "",
           "Fuente: deals del MT5 (verdad), bitácora de hashes (señal y orden), barras M15 (réplica del backtest con la misma "
           "señal) y M1 (MAE/MFE y regla sin intervención). Tablas completas: `operaciones.csv`, `senales.csv`; agregados: "
           "`resumen.json`.", "", "## Por bot", "",
           "| Bot | Ops | Ganadoras | PnL USD | R total | R medio | R medio salida por regla | Backtest mismas señales (R medio) | "
           "Esperado backtest (R/op) | Desvío vivo − backtest (R) | Costo de llegar tarde (R) | Latencia (s) | Manuales |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for bid, g in o["por_bot"].items():
        lin.append(f"| {bid} | {g['n']} | {g['ganadoras']} | {_f(g['pnl_neto'], 2, True)} | {_f(g['r_total'], 2, True)} | "
                   f"{_f(g['r_medio'], 3, True)} | {_f(g['r_medio_salida_por_regla'], 3, True)} ({g['n_salida_por_regla']}) | "
                   f"{_f(g['r_backtest_medio_mismas_senales'], 3, True)} | {_f(g['exp_base_backtest'], 3, True)} | "
                   f"{_f(g['desvio_r_medio'], 3, True)} | {_f(g.get('desvio_tiempo_r_medio'), 3, True)} | "
                   f"{_f(g['latencia_media_s'], 1)} | {g['manuales']} |")
    m = res["matriz_proceso_resultado"]
    lin += ["", "## Proceso contra resultado", "",
            "Calidad del proceso = 5 si la operación tuvo señal del bot, tamaño autorizado y salida por regla; −2 por cada "
            "uno que falle. Se califica el proceso, nunca el PnL.", "",
            "| | Gana | Pierde |", "|---|---|---|",
            f"| Proceso completo (5/5) | {m['proceso_ok_gana']} | {m['proceso_ok_pierde']} |",
            f"| Proceso con fallas | {m['proceso_mal_gana']} | {m['proceso_mal_pierde']} |", ""]
    im = res["intervenciones_manuales"]
    if im["n"]:
        lin += [f"Intervenciones manuales: {im['n']} (tickets {', '.join('#' + str(t) for t in im['tickets'])}) · "
                f"R real {_f(im['r_real'], 2, True)} · lo que habría dado la regla {_f(im['r_regla'], 2, True)} R.", ""]
    tb = res.get("tuberia") or {}
    if tb:
        cb, ct, vt, sr = tb["cobertura"], tb["costo_de_llegar_tarde"], tb["vetos_hermes_claude"], tb["salidas_por_regla_vs_backtest"]
        lin += ["## Indicadores de la tubería", "",
                f"- Cobertura: {cb['medidas']} de {cb['senales']} señales medidas ({_f(cb['pct_medidas'], 1)} %). "
                + "; ".join(f"{k} {v}" for k, v in cb["por_causa"].items() if k != "operada") + ".",
                f"- Costo de llegar tarde (entrada real − apertura de la barra siguiente, sin el spread de los largos): "
                f"{_f(ct['media_r'], 3, True)} R de media en {ct['n']} operaciones, {ct['en_contra']} en contra "
                f"(p de signo {_f(ct['p_signo'], 3)}); latencia media {_f(ct['latencia_media_s'], 1)} s.",
                f"- Salidas por regla frente al backtest con la misma señal: {sr['n']} operaciones, vivo {_f(sr['r_vivo_medio'], 3, True)} R, "
                f"backtest {_f(sr['r_backtest_medio'], 3, True)} R (desvío {_f(sr['desvio_medio'], 3, True)} R).",
                f"- Vetos de Hermes/Claude: {vt['n']} señales; el backtest les da {_f(vt['r_backtest_base_evitado'], 2, True)} R "
                "(negativo = el veto evitó pérdida en el backtest).",
                "- Spread en R, vivo frente al backtest: " + "; ".join(f"{b} {_f(v['vivo_r'], 3)} / {_f(v['backtest_r'], 3)}"
                                                                      for b, v in tb["spread_en_r"].items())
                + f". Slippage medio de los {tb['stops']} stops: {_f(tb['slippage_de_stops_r'], 4, True)} R.", ""]
    s = res["senales"]
    lin += ["## Señales de las estrategias", "",
            f"{s['total']} señales desde que corren los bots: {s['operadas']} operadas, {s['bloqueadas']} bloqueadas, "
            f"{s['perdidas']} perdidas. El R es el del backtest para esa misma señal (base / estrés): lo que la tubería dejó "
            "de medir, no lo que se dejó de ganar.", "",
            "| Bot | Señales | Operadas | Operables a 1× | Operables a 0,5× | R backtest de todas (base) | R backtest de las operadas |",
            "|---|---|---|---|---|---|---|"]
    for bid, g in s["por_bot"].items():
        lin.append(f"| {bid} | {g['total']} | {g['operadas']} | {g['operables_mult_1']} | {g['operables_mult_05']} | "
                   f"{_f(g['r_backtest_base_todas'], 2, True)} | {_f(g['r_backtest_base_operadas'], 2, True)} |")
    lin += ["", "Operable = el volumen que da el riesgo (25 USD × multiplicador) con el stop de la señal llega al lote mínimo del "
            "broker. Destino de cada señal:", "",
            "| Bot | Destino | N | R backtest base | R backtest estrés |", "|---|---|---|---|---|"]
    for bid, g in s["por_bot"].items():
        for k, c in sorted(g["por_destino"].items(), key=lambda kv: -kv[1]["n"]):
            lin.append(f"| {bid} | {k} | {c['n']} | {_f(c['r_backtest_base'], 2, True)} | {_f(c['r_backtest_estres'], 2, True)} |")
    if abiertas:
        lin += ["", "## Posiciones abiertas", ""] + [f"- #{a['ticket']} {a['simbolo']} {a['direccion']} {a['volumen']} @ {a['precio_entrada']} "
                                                     f"desde {a['hora_entrada_et']} ET (magic {a['magic']})" for a in abiertas]
    lin += ["", "## Fichas por operación", ""]
    for x in sorted(ops, key=lambda r: r["hora_entrada_et"]):
        sim = x["simbolo"]
        lin += [f"### #{x['ticket']} · {x['bot']} · {sim} · {x['direccion']} · {x['dia_operativo']} ({x['dia_semana']})", "",
                "| | |", "|---|---|",
                f"| Señal | barra {str(x['barra_senal_et'] or '—')[11:16]} ET (cierre {str(x['cierre_barra_et'] or '—')[11:19]}) · "
                f"cierre {_p(x['cierre_senal'], sim)} · {x['senal_id'] or 'sin señal en la bitácora'} |",
                f"| Entrada | {x['hora_entrada_et'][11:]} ET / {str(x['hora_entrada_col'])[11:16]} COL · {_f(x['volumen'])} lotes @ "
                f"{_p(x['precio_entrada'], sim)} · latencia {_f(x['latencia_s'], 1)} s · deriva {_p(x['deriva_latencia_pts'], sim)} · "
                f"slippage del fill {_p(x['slippage_fill_pts'], sim)} · spread {_p(x['spread_entrada'], sim)} ({_f(x['spread_r'], 3)} R) |",
                f"| Riesgo | stop {_p(x['stop_inicial'], sim)} · objetivo {_p(x['objetivo'], sim)} · {_p(x['riesgo_pts'], sim)} pts · "
                f"{_f(x['riesgo_usd'])} USD (autorizado {_f(x['riesgo_usd_objetivo'])} = 25 × {_f(x['multiplicador'], 2)}) |",
                f"| Salida | {str(x['hora_salida_et'])[11:]} ET · {_p(x['precio_salida'], sim)} · **{x['motivo_salida']}** ({x['cerrado_por']}) · "
                f"{_f(x['duracion_min'], 0)} min |",
                f"| Resultado | {_f(x['pnl_neto'], 2, True)} USD (bruto {_f(x['pnl_bruto'], 2, True)}, comisión {_f(x['comision'], 2, True)}) · "
                f"**{_f(x['r'], 2, True)} R** · MFE {_f(x['mfe_r'], 2, True)} R · MAE {_f(x['mae_r'], 2, True)} R |",
                f"| Regla sin intervención | {_f(x['r_regla'], 2, True)} R ({x['motivo_regla'] or '—'} {str(x['hora_salida_regla'] or '')[11:16]}) |",
                f"| Backtest, misma señal | entrada {_p(x['entrada_backtest'], sim)} (desvío {_p(x['desvio_entrada_pts'], sim)} = "
                f"{_f(x['desvio_entrada_r'], 3, True)} R; sin spread {_f(x.get('desvio_tiempo_r'), 3, True)} R) · salida {x['motivo_backtest'] or '—'} {str(x['salida_backtest_et'] or '')[11:16]} @ "
                f"{_p(x['precio_salida_backtest'], sim)} · {_f(x['r_backtest_base'], 2, True)} R base / {_f(x['r_backtest_estres'], 2, True)} R estrés · "
                f"desvío vivo − backtest {_f(x['desvio_r'], 2, True)} R |",
                f"| Proceso | en plan {'✓' if x['en_plan'] else '✗'} · tamaño {'✓' if x['tamano_autorizado'] else '✗'} · "
                f"salida por regla {'✓' if x['salida_por_regla'] else '✗'} · calidad {x['calidad_proceso']}/5"
                + (f" · {x['nota']}" if x["nota"] else "") + " |",
                f"| Contexto | sesión {x['sesion'] or '—'} · eventos del día: {x['eventos_dia'] or 'ninguno'}"
                + (f" · **evento a ±30 min: {x['evento_cercano']}**" if x["evento_cercano"] else "")
                + f" · rango ORB {_p(x['rango_orb_pts'], sim)} · ATR M15 {_p(x['atr_m15'], sim)} · filtros Fase 4: {x['filtros_fase4'] or '—'} |",
                f"| Hermes | {x['decision_vigente'] or 'sin decisión previa'} |", ""]
    lin += ["## Señales una por una", "", "| Cierre barra ET | Bot | Dir. | Destino | Detalle | Mult. | Operable 1× / 0,5× | R backtest base |",
            "|---|---|---|---|---|---|---|---|"]
    for s_ in sens:
        lin.append(f"| {s_['cierre_barra_et'][:16]} | {s_['bot']} | {s_['direccion']} | {s_['destino']} | {_corto(s_['detalle']) if s_['detalle'] else (('#' + str(s_['ticket'])) if s_['ticket'] else '')} | "
                   f"{_f(s_['multiplicador'], 2)} | {'✓' if s_['operable_mult_1'] else '✗'} / {'✓' if s_['operable_mult_05'] else '✗'} | "
                   f"{_f(s_['r_backtest_base'], 2, True)} |")
    return "\n".join(lin) + "\n"


def _tabla(filas: list[dict], columnas: list[str] | None = None) -> pd.DataFrame:
    df = pd.DataFrame(filas)
    if columnas is not None:
        df = df.reindex(columns=columnas)
    return df


def escribir(carpeta: Path, ops: list[dict], abiertas: list[dict], sens: list[dict], res: dict) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    t = _tabla(sorted(ops, key=lambda r: r["hora_entrada_et"]), COLUMNAS)
    s = _tabla(sens)
    _escribir(carpeta / "operaciones.csv", t.to_csv(index=False))
    _escribir(carpeta / "senales.csv", s.to_csv(index=False))
    # Excel en español: ';' y coma decimal, con BOM para que abra bien las tildes
    for nombre, df in (("operaciones_excel.csv", t), ("senales_excel.csv", s)):
        (carpeta / nombre).write_text(df.to_csv(index=False, sep=";", decimal=","), encoding="utf-8-sig", newline="\n")
    _escribir(carpeta / "resumen.json", json.dumps(res, ensure_ascii=False, indent=1, default=str) + "\n")
    _escribir(carpeta / "BITACORA.md", markdown(ops, abiertas, sens, res))


# ============================================================== sincronizar --
def sincronizar(mt5=None, bit: Bitacora | None = None, bots: list[ConfigBot] | None = None, raiz: Path | None = None,
                rehacer: bool = False, fuente=None, ahora=None, inicio: str = INICIO) -> dict:
    """Agrega a la bitácora de operaciones las posiciones cerradas que aún no tiene (o la rehace entera) y regenera
    tablas, resumen y fichas. Devuelve un resumen corto. Solo lectura del MT5."""
    raiz = Path(raiz) if raiz else RAIZ
    bit = bit or Bitacora()
    if bots is None:
        from ..config import cargar
        from .gestor import bots_desde_config, expectativas_backtest
        c = cargar()
        bots = bots_desde_config(c, expectativas_backtest(c))
    fuente = fuente or FuenteMT5(mt5)
    ahora = _ts(ahora) if ahora is not None else pd.Timestamp.now(tz=ET)
    carpeta = bit.raiz / "operaciones"
    p = carpeta / "operaciones.jsonl"
    previas = [] if rehacer else _leer_jsonl(p)
    vistos = {int(f["ticket"]) for f in previas}
    c_ = Constructor(fuente, bit, bots, raiz, ahora, inicio)
    nuevas, abiertas = c_.operaciones(vistos)
    carpeta.mkdir(parents=True, exist_ok=True)
    if rehacer:
        _escribir(p, "".join(json.dumps(f, ensure_ascii=False, default=str) + "\n" for f in nuevas))
    elif nuevas:
        with open(p, "a", encoding="utf-8", newline="\n") as fh:
            for f in nuevas:
                fh.write(json.dumps(f, ensure_ascii=False, default=str) + "\n")
    ops = sorted(previas + nuevas, key=lambda r: r["hora_entrada_et"])
    sens = c_.senales()
    res = resumir(ops, sens, bots, ahora)
    escribir(carpeta, ops, abiertas, sens, res)
    if nuevas:
        log.info(f"bitácora de operaciones: {len(nuevas)} nuevas ({', '.join('#' + str(f['ticket']) for f in nuevas)})")
    return {"nuevas": len(nuevas), "total": len(ops), "abiertas": len(abiertas), "senales": len(sens), "carpeta": str(carpeta)}
