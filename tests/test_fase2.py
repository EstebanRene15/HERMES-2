"""Fase 2: estrategias multiactivo, simulador, bitácora auditable, bots y Hermes como gestor (con MT5 falso)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.bots.bitacora import Bitacora  # noqa: E402
from hermes.bots.bot import Bot, ConfigBot  # noqa: E402
from hermes.bots.gestor import Gestor, ReglasGestor  # noqa: E402
from hermes.ejecucion.broker import Especificacion, Fill, Posicion, Tick  # noqa: E402
from hermes.ejecucion.orbe import resumen_estado  # noqa: E402
from hermes.multiactivo import diario as DI  # noqa: E402
from hermes.multiactivo.backtest import metricas, simular  # noqa: E402
from hermes.multiactivo.datos import servidor_a_et  # noqa: E402
from hermes.multiactivo.estrategias import (  # noqa: E402
    Entrada,
    h16_rango_asiatico,
    h18_orb_ny,
    h20_deriva_asia,
    variantes,
)

ET = "America/New_York"


def _barras(dias=6, seed=3, desde="2024-03-04 00:00"):
    idx = pd.date_range(desde, periods=dias * 96, freq="15min", tz=ET)
    idx = idx[idx.dayofweek < 5]
    rng = np.random.default_rng(seed)
    c = 100 + np.cumsum(rng.normal(0, 0.3, len(idx)))
    o = np.r_[c[0], c[:-1]]
    hi = np.maximum(o, c) + rng.uniform(0, 0.2, len(idx))
    lo = np.minimum(o, c) - rng.uniform(0, 0.2, len(idx))
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "volume": 1.0, "spread": 0.05}, index=idx)


# --------------------------------------------------------------- research --
def test_31_variantes_preregistradas():
    vs = variantes()
    assert len(vs) == 31
    assert sum(1 for h, _, _ in vs if h == "H16") == 8 and sum(1 for h, _, _ in vs if h == "H20") == 3


def test_estrategias_respetan_ventanas():
    df = _barras()
    for e in h16_rango_asiatico(df):
        t = df.index[e.i]
        assert 3 <= t.hour < 8 and e.salida.hour == 10 and e.salida.minute == 45
    for e in h18_orb_ny(df, rr=2.0):
        t = df.index[e.i]
        assert (t.hour, t.minute) >= (9, 45) and (t.hour, t.minute) <= (11, 30)
    for e in h20_deriva_asia(df):
        assert df.index[e.i].hour == 18 and e.direccion == 1 and e.salida.hour == 2


def test_simulador_y_metricas():
    idx = pd.date_range("2024-01-02 03:00", periods=6, freq="15min", tz=ET)
    df = pd.DataFrame({"open": [100, 101, 102, 103, 104, 105], "high": [101, 102, 104, 104, 105, 106],
                       "low": [99, 100, 101, 102, 103, 104], "close": [101, 102, 103, 104, 105, 105], "spread": [0.2] * 6}, index=idx)
    o = simular(df, [Entrada(0, +1, 99.5, None, idx[-1], "T", 1.0)])[0]
    assert o.motivo == "objetivo" and abs(o.r_base - (1.5 - 0.24) / 1.5) < 1e-9
    m = metricas([o, o, o], v_total=31)
    assert m["n"] == 3 and m["p_sidak"] >= m["p"]


def test_h21_aplica_costos_y_swap(monkeypatch):
    idx = pd.date_range("2024-01-01 16:00", periods=80, freq="B", tz=ET)
    d = pd.DataFrame({"high": np.linspace(101, 180, 80), "low": np.linspace(99, 178, 80), "close": np.linspace(100, 179, 80)}, index=idx)
    d["atr"] = 2.0
    d["en_tramo"] = True
    monkeypatch.setattr(DI.MD, "tabla_spread", lambda k: pd.Series({15: 0.5}))
    monkeypatch.setattr(DI, "_swaps", lambda k: {"largo": -0.1, "corto": 0.05, "triple_dia": 2})
    t = DI.h21(d, "XAU", 20)
    assert len(t) > 0 and (t["pos"] == 1).all()
    assert (t["r_estres"] <= t["r_base"]).all()


def test_hora_del_servidor_a_et_respeta_horario_de_verano():
    # 00:00 del servidor = 17:00 ET en invierno y en verano
    for f in ("2025-01-15 00:00", "2025-07-15 00:00"):
        s = int(pd.Timestamp(f).timestamp())
        assert servidor_a_et(np.array([s]))[0].hour == 17


# --------------------------------------------------------------- bitácora --
def test_bitacora_encadenada_detecta_alteraciones(tmp_path):
    b = Bitacora(tmp_path)
    for i in range(5):
        b.registrar("senal", "bot1", i=i)
    ok, n, _ = b.verificar()
    assert ok and n == 5
    lineas = b.archivo.read_text(encoding="utf-8").splitlines()
    e = json.loads(lineas[2])
    e["datos"]["i"] = 99
    lineas[2] = json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    b.archivo.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    ok, _, msg = b.verificar()
    assert not ok and "alterado" in msg
    b2 = Bitacora(tmp_path / "otra")
    for i in range(3):
        b2.registrar("x", "a", i=i)
    lineas = b2.archivo.read_text(encoding="utf-8").splitlines()
    b2.archivo.write_text("\n".join([lineas[0], lineas[2]]) + "\n", encoding="utf-8")       # borrar una línea
    assert not b2.verificar()[0]


# -------------------------------------------------------------------- bot --
class _Mt5Deals:
    DEAL_ENTRY_IN = 0

    def __init__(self):
        self.deals = {}

    def history_deals_get(self, position=None, *a):
        return self.deals.get(position, [])


class _BrokerFalso:
    def __init__(self):
        self.pos: list[Posicion] = []
        self.ordenes = []
        self.cierres = []
        self.mt5 = _Mt5Deals()
        self.precio = 100.0

    def especificacion(self, s):
        return Especificacion(s, 20.0, 0.01, 0.01, 10.0, 0.01, True, "falso")

    def tick(self, s):
        return Tick(self.precio - 0.01, self.precio + 0.01, pd.Timestamp.now(tz=ET))

    def posiciones(self, s=None):
        return list(self.pos)

    def enviar(self, o):
        self.ordenes.append(o)
        self.pos.append(Posicion(555, o.simbolo, o.direccion, o.volumen, self.precio, o.sl, o.tp, pd.Timestamp.now(tz=ET)))
        return Fill(True, 555, self.precio, None, "ok")

    def cerrar(self, p, motivo):
        self.cierres.append((p.ticket, motivo))
        self.pos = [x for x in self.pos if x.ticket != p.ticket]
        return Fill(True, p.ticket, self.precio, None, "ok")


def _bot(tmp_path, df, reloj, **kw):
    cfg = ConfigBot("nq_test", "NQ", "H18", {"rr": 2.0}, magic=1, riesgo_usd=25.0, **kw)
    br = _BrokerFalso()
    bot = Bot(cfg, br, Bitacora(tmp_path / "bit"), reloj=reloj, barras_fn=lambda: df, raiz=tmp_path)
    bot._tabla_spread = None
    return bot, br


def _df_con_ruptura():
    idx = pd.date_range("2024-03-05 09:30", periods=3, freq="15min", tz=ET)
    return pd.DataFrame({"open": [100, 100.5, 101], "high": [101, 101.2, 103], "low": [99, 100, 100.8],
                         "close": [100.5, 100.9, 102.5], "volume": 1.0, "spread": 0.02}, index=idx)


def test_bot_entra_con_tamano_por_riesgo_y_registra(tmp_path):
    df = _df_con_ruptura()
    bot, br = _bot(tmp_path, df, reloj=lambda: pd.Timestamp("2024-03-05 10:15:05", tz=ET))
    br.precio = 102.5
    bot.ciclo()
    assert len(br.ordenes) == 1
    o = br.ordenes[0]
    assert o.direccion == 1 and o.sl == 99.0                      # stop al otro lado del rango de apertura
    riesgo = 102.51 - 99.0
    assert abs(o.volumen - np.floor(25 / (riesgo * 20) / 0.01) * 0.01) < 1e-9
    tipos = [e["tipo"] for e in bot.bit.leer()]
    assert tipos == ["senal", "orden"]
    assert json.loads((tmp_path / "output" / "bots" / "nq_test" / "estado.json").read_text(encoding="utf-8"))["abiertas"]


def test_bot_pausado_por_hermes_no_entra(tmp_path):
    df = _df_con_ruptura()
    bot, br = _bot(tmp_path, df, reloj=lambda: pd.Timestamp("2024-03-05 10:15:05", tz=ET))
    ctl = tmp_path / "state" / "bots" / "nq_test" / "control.json"
    ctl.parent.mkdir(parents=True)
    ctl.write_text(json.dumps({"pausado": True, "motivo": "racha", "por": "hermes"}), encoding="utf-8")
    bot.ciclo()
    assert not br.ordenes and bot.bit.leer()[-1]["tipo"] == "senal_bloqueada"


def test_bot_sale_por_tiempo_y_anota_el_trade(tmp_path):
    df = _df_con_ruptura()
    ahora = {"t": pd.Timestamp("2024-03-05 10:15:05", tz=ET)}
    bot, br = _bot(tmp_path, df, reloj=lambda: ahora["t"])
    br.precio = 102.5
    bot.ciclo()
    ahora["t"] = pd.Timestamp("2024-03-05 15:46", tz=ET)                 # salida H18: cierre de la barra 15:30
    br.mt5.deals[555] = [SimpleNamespace(entry=0, price=102.51, volume=0.35, profit=0.0, commission=0.0, swap=0.0, fee=0.0, comment="b:", time=int(pd.Timestamp("2024-03-05 17:15").timestamp())),
                         SimpleNamespace(entry=1, price=103.0, volume=0.35, profit=3.43, commission=0.0, swap=0.0, fee=0.0, comment="hermes:tiempo", time=int(pd.Timestamp("2024-03-05 22:46").timestamp()))]
    bot.ciclo()
    assert br.cierres == [(555, "tiempo")]
    tr = bot.bit.leer(tipo="trade_cerrado")
    assert len(tr) == 1 and tr[0]["datos"]["motivo_salida"] == "tiempo" and tr[0]["datos"]["r"] > 0
    assert tr[0]["datos"]["evidencia_de_edge"] is False


# ----------------------------------------------------------------- gestor --
class _Mt5Gestor:
    POSITION_TYPE_BUY, DEAL_ENTRY_IN, ACCOUNT_TRADE_MODE_DEMO = 0, 0, 0
    TRADE_ACTION_DEAL, ORDER_TYPE_BUY, ORDER_TYPE_SELL, ORDER_TIME_GTC, ORDER_FILLING_IOC, ORDER_FILLING_FOK = 1, 0, 1, 0, 1, 0

    def __init__(self, equity=10_000.0, deals=None, posiciones=None):
        self.equity, self._deals, self._pos, self.enviadas = equity, deals or [], posiciones or [], []

    def account_info(self):
        return SimpleNamespace(login=1, server="demo", trade_mode=0, balance=10_000.0, equity=self.equity, currency="USD")

    def terminal_info(self):
        return SimpleNamespace(trade_allowed=True)

    def positions_get(self, **kw):
        return self._pos

    def history_deals_get(self, *a, **kw):
        return self._deals

    def symbol_info_tick(self, s):
        return SimpleNamespace(bid=100.0, ask=100.1)

    def symbol_info(self, s):
        return SimpleNamespace(filling_mode=2)

    def order_send(self, req):
        self.enviadas.append(req)
        return SimpleNamespace(retcode=10009)


def _gestor(tmp_path, mt5, reloj, cerebro=None):
    bots = [ConfigBot("b1", "NQ", "H18", {"rr": 2.0}, magic=11, expectativa={"exp_base": 0.03, "exp_estres": 0.007}),
            ConfigBot("b2", "XAU", "H20", {}, magic=12)]
    return Gestor(bots, ReglasGestor(), mt5=mt5, bitacora=Bitacora(tmp_path / "bit"), cerebro=cerebro, reloj=reloj,
                  raiz=tmp_path, lanzar_bots=False)


def _deal(pid, entry, profit, magic=11, t="2024-03-05 17:00"):
    return SimpleNamespace(position_id=pid, entry=entry, profit=profit, commission=0.0, swap=0.0, fee=0.0, magic=magic,
                           time=int(pd.Timestamp(t).timestamp()))


def test_gestor_limite_diario_pausa_y_cierra(tmp_path):
    pos = [SimpleNamespace(ticket=9, magic=11, symbol="USTEC.f", type=0, volume=0.1, price_open=100.0, sl=90.0, tp=0.0,
                           time=int(pd.Timestamp("2024-03-05 17:00").timestamp()), profit=-30.0)]
    mt5 = _Mt5Gestor(deals=[_deal(1, 0, 0.0), _deal(1, 1, -80.0)], posiciones=pos)
    g = _gestor(tmp_path, mt5, reloj=lambda: pd.Timestamp("2024-03-05 11:00", tz=ET))
    e = g.ciclo()
    assert (tmp_path / "state" / "PAUSA").read_text(encoding="utf-8").startswith("hermes-limite-diario")
    assert mt5.enviadas and mt5.enviadas[0]["position"] == 9
    assert any(x["datos"].get("accion") == "pausa_global" for x in g.bit.leer(tipo="decision"))
    assert "límite diario tocado" in e["alertas"]
    # día operativo siguiente: la pausa propia se levanta sola
    mt5._deals, mt5._pos = [], []
    g.reloj = lambda: pd.Timestamp("2024-03-05 18:30", tz=ET)
    g.ciclo()
    assert not (tmp_path / "state" / "PAUSA").exists()


def test_gestor_pausa_bot_en_racha_y_escribe_estado_para_el_orbe(tmp_path):
    g = _gestor(tmp_path, _Mt5Gestor(), reloj=lambda: pd.Timestamp("2024-03-05 11:00", tz=ET))
    for i in range(5):
        g.bit.registrar("trade_cerrado", "b1", r=-1.0, pnl_usd=-25.0, dia_operativo="2024-03-04", ticket=i)
    e = g.ciclo()
    ctl = g.control("b1")
    assert ctl["pausado"] and "racha" in ctl["motivo"] and ctl["hasta"]
    assert len(g.bit.leer(tipo="leccion")) == 5
    assert e["agentes"][0]["control"]["pausado"] and "Sin estado" not in resumen_estado(e)
    assert json.loads((tmp_path / "output" / "agente" / "estado.json").read_text(encoding="utf-8"))["modo"] == "gestor de bots"


class _CerebroFalso:
    modelo = "falso"

    def disponible(self):
        return True

    def gasto(self):
        return {}

    def reflexion_trade(self, *a):
        return "ok"

    def revisar_bots(self, hoy, ctx):
        return {"bots": {"b1": {"accion": "reducir", "multiplicador": 0.4, "razon": "spread alto"},
                         "b2": {"accion": "subir", "multiplicador": 5, "razon": "x"}, "fantasma": {"accion": "pausar"}},
                "resumen": "r", "aprendizaje": "a", "modelo": "falso"}

    def auditoria_bots(self, *a):
        return None


def test_revision_de_claude_se_aplica_dentro_de_los_topes(tmp_path):
    g = _gestor(tmp_path, _Mt5Gestor(), reloj=lambda: pd.Timestamp("2024-03-05 11:00", tz=ET), cerebro=_CerebroFalso())
    g.ciclo()
    assert g.control("b1")["multiplicador"] == 0.4
    assert g.control("b2").get("multiplicador", 1.0) == 1.0                # acción desconocida y riesgo > 1: ignorados
    assert not (tmp_path / "state" / "bots" / "fantasma").exists()
    assert g.bit.leer(tipo="revision")
