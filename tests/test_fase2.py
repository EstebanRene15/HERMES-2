"""Fase 2: estrategias multiactivo, simulador, bitácora auditable, bots y Hermes como gestor (con MT5 falso)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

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


# ------------------------------------------- correcciones del 2026-11-05 --
class _CerebroRepite(_CerebroFalso):
    """Claude que en cada lectura repite el multiplicador vigente (lo que hacía cada hora con nq_orb y es_orb)."""

    def revisar_bots(self, hoy, ctx):
        return {"bots": {"b1": {"accion": "reducir", "multiplicador": 0.5, "razon": "mantengo 0,5"}},
                "resumen": "r", "aprendizaje": "", "modelo": "falso"}


def test_claude_que_repite_el_multiplicador_no_genera_decision_ni_aviso(tmp_path):
    reloj = {"t": pd.Timestamp("2024-03-05 11:00", tz=ET)}
    g = _gestor(tmp_path, _Mt5Gestor(), reloj=lambda: reloj["t"], cerebro=_CerebroRepite())
    g.fijar("b1", reloj["t"], "pausar", "Claude: FOMC a las 14:00", hasta="2024-03-05 15:00:00-05:00")
    g.fijar("b1", reloj["t"], "reanudar", "terminó la pausa temporal (FOMC)")
    g.ciclo()                                                    # primera lectura: 1,0 → 0,5, cambio real
    ctl = g.control("b1")
    assert ctl["multiplicador"] == 0.5 and ctl["motivo"] == "Claude: mantengo 0,5"   # el motivo ya no es el de la pausa vieja
    n_dec, fecha = len(g.bit.leer(tipo="decision")), ctl["actualizado_et"]
    for h in ("12:00", "13:00", "14:00"):                       # lecturas siguientes: mismo 0,5
        reloj["t"] = pd.Timestamp(f"2024-03-05 {h}", tz=ET)
        g.ciclo()
    assert len(g.bit.leer(tipo="decision")) == n_dec             # sin "Reduje el tamaño del bot…" cada hora
    assert g.control("b1")["actualizado_et"] == fecha            # ni fecha nueva sobre un motivo viejo
    assert len(g.bit.leer(tipo="revision")) >= 2                 # la lectura de Claude sigue quedando en la bitácora
    assert not (tmp_path / "state" / "bots" / "b1" / "control.tmp").exists()


def test_reducir_no_pisa_el_motivo_de_una_pausa(tmp_path):
    g = _gestor(tmp_path, _Mt5Gestor(), reloj=lambda: pd.Timestamp("2024-03-05 11:00", tz=ET))
    ahora = pd.Timestamp("2024-03-05 11:00", tz=ET)
    g.fijar("b1", ahora, "pausar", "racha de 5 pérdidas seguidas", hasta="2024-03-06 18:00:00-05:00")
    g.fijar("b1", ahora, "reducir", "slippage", multiplicador=0.5)
    ctl = g.control("b1")
    assert ctl["pausado"] and ctl["motivo"] == "racha de 5 pérdidas seguidas" and ctl["multiplicador"] == 0.5


def test_informe_de_las_17_05_registra_la_cuenta_sin_romper_el_ciclo(tmp_path):
    g = _gestor(tmp_path, _Mt5Gestor(), reloj=lambda: pd.Timestamp("2024-03-05 17:06", tz=ET))
    e = g.ciclo()
    assert e["ultimo_error"] is None
    cuenta = g.bit.leer(tipo="estado_cuenta")
    assert len(cuenta) == 1 and cuenta[0]["datos"]["tipo_cuenta"] == "DEMO" and cuenta[0]["datos"]["equity"] == 10_000.0
    assert g.bit.leer(tipo="informe")                            # el aviso "Ya quedó el informe del día" sale de esta entrada


class _ProcesoVivo:
    pid = 4242

    def poll(self):
        return None

    def terminate(self):
        raise AssertionError("no debía matar un bot vivo")


def test_latido_ilegible_un_instante_o_bot_recien_lanzado_no_se_relanza(tmp_path, monkeypatch):
    g = _gestor(tmp_path, _Mt5Gestor(), reloj=lambda: pd.Timestamp("2024-03-05 11:00", tz=ET))
    g.lanzar_bots = True
    lanzados = []
    monkeypatch.setattr(g, "lanzar", lambda b: lanzados.append(b.id))
    est = tmp_path / "output" / "bots"
    import time as _t
    for bid in ("b1", "b2"):
        (est / bid).mkdir(parents=True)
        (est / bid / "estado.json").write_text(json.dumps({"escrito_epoch": _t.time()}), encoding="utf-8")
        g.procesos[bid] = _ProcesoVivo()
    assert g._latidos(pd.Timestamp("2024-03-05 11:00", tz=ET)) == [] and lanzados == []
    (est / "b1" / "estado.json").write_text("{", encoding="utf-8")       # a medio reemplazar: ilegible
    monkeypatch.setattr("hermes.bots.gestor.time.sleep", lambda s: None)
    assert g._latidos(pd.Timestamp("2024-03-05 11:00", tz=ET)) == [] and lanzados == []
    # recién lanzado por el gestor con un estado de hace días: se le da tiempo a su primer latido
    (est / "b2" / "estado.json").write_text(json.dumps({"escrito_epoch": _t.time() - 450_000}), encoding="utf-8")
    g.lanzado_en["b2"] = _t.time()
    g._latidos(pd.Timestamp("2024-03-05 11:00", tz=ET))
    assert lanzados == [] and not g.bit.leer(tipo="alerta")


# ------------------------------------------------- arreglos 2026-11-13 --
def test_paridad_vivo_backtest_de_las_hipotesis_de_los_bots():
    """Lo que el bot ve barra a barra (señal en la última barra cerrada) = lo que genera el backtest. La H20 anterior
    fechaba la señal en la barra previa a la 18:15 y en vivo nunca se veía (xau_asia, 2026-10-27 → 11-13)."""
    from hermes.multiactivo.estrategias import senales
    df = _barras(dias=6)
    for h, p in (("H18", {"rr": 2.0, "fomc": frozenset()}), ("H20", {})):
        bt = {e.i for e in senales(h, df, p)}
        vivo = {k for k in range(len(df)) if any(e.i == k for e in senales(h, df.iloc[:k + 1], p))}
        assert bt and vivo == bt, h
    for e in h20_deriva_asia(df):
        assert (df.index[e.i].hour, df.index[e.i].minute) == (18, 0) and (e.salida.hour, e.salida.minute) == (2, 30)


def test_bot_no_repite_una_senal_ya_operada_al_relanzarse(tmp_path):
    df = _df_con_ruptura()
    bot, br = _bot(tmp_path, df, reloj=lambda: pd.Timestamp("2024-03-05 10:15:05", tz=ET))
    br.precio = 102.5
    bot.ciclo()
    assert len(br.ordenes) == 1
    br.pos = []                                                       # el stop la cerró a los pocos minutos
    br.mt5.deals[555] = [SimpleNamespace(entry=0, price=102.51, volume=0.35, profit=0.0, commission=0.0, swap=0.0, fee=0.0, comment="b:",
                                         reason=3, magic=1, time=int(pd.Timestamp("2024-03-05 17:15").timestamp())),
                         SimpleNamespace(entry=1, price=99.0, volume=0.35, profit=-24.6, commission=0.0, swap=0.0, fee=0.0, comment="[sl 99.00]",
                                         reason=4, magic=1, time=int(pd.Timestamp("2024-03-05 17:18").timestamp()))]
    otro = Bot(bot.cfg, br, bot.bit, reloj=lambda: pd.Timestamp("2024-03-05 10:19:00", tz=ET), barras_fn=lambda: df, raiz=tmp_path)
    otro._tabla_spread = None
    otro.ciclo()                                                      # relanzado: vuelve a ver la barra 10:00
    assert len(br.ordenes) == 1
    tr = otro.bit.leer(tipo="trade_cerrado")
    assert tr[0]["datos"]["motivo_salida"] == "stop" and tr[0]["datos"]["cerrado_por"] == "broker_sl"
    assert otro.bit.leer()[-1]["tipo"] == "senal_bloqueada" and "ya se operó" in otro.bit.leer()[-1]["datos"]["motivo"]


def test_cierre_a_mano_queda_marcado_y_avisa(tmp_path):
    df = _df_con_ruptura()
    ahora = {"t": pd.Timestamp("2024-03-05 10:15:05", tz=ET)}
    bot, br = _bot(tmp_path, df, reloj=lambda: ahora["t"])
    br.precio = 102.5
    bot.ciclo()
    br.pos = []
    br.mt5.deals[555] = [SimpleNamespace(entry=0, price=102.51, volume=0.35, profit=0.0, commission=0.0, swap=0.0, fee=0.0, comment="b:",
                                         reason=3, magic=1, time=int(pd.Timestamp("2024-03-05 17:15").timestamp())),
                         SimpleNamespace(entry=1, price=103.5, volume=0.35, profit=6.93, commission=0.0, swap=0.0, fee=0.0, comment="",
                                         reason=0, magic=0, time=int(pd.Timestamp("2024-03-05 18:11").timestamp()))]
    ahora["t"] = pd.Timestamp("2024-03-05 11:12", tz=ET)
    bot.ciclo()
    t = bot.bit.leer(tipo="trade_cerrado")[0]["datos"]
    assert t["motivo_salida"] == "manual" and t["cerrado_por"] == "manual_terminal" and t["salida_por_regla"] is False
    assert any("a mano" in e["datos"].get("texto", "") for e in bot.bit.leer(tipo="alerta"))


def test_bot_sigue_vivo_si_no_puede_escribir_el_estado(tmp_path, monkeypatch):
    import hermes.bots.bot as B
    df = _df_con_ruptura()
    bot, br = _bot(tmp_path, df, reloj=lambda: pd.Timestamp("2024-03-05 12:00", tz=ET))

    def negado(a, b):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(B.os, "replace", negado)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    est = bot.ciclo()                                                 # antes: PermissionError tumbaba el proceso
    assert est["id"] == "nq_test"


def test_el_bot_despierta_al_cierre_de_cada_barra():
    from hermes.bots.bot import Bot as _B
    b = 1_700_000_100.0 - (1_700_000_100.0 % 900)                    # un cierre de barra M15 (epoch múltiplo de 900 s)
    assert _B.espera(20, b - 5) == pytest.approx(7.0)                # 5 s al cierre + 2 s de margen
    assert _B.espera(20, b + 1) == pytest.approx(1.0)                # dentro del margen: espera a b + 2
    assert _B.espera(20, b + 3) == pytest.approx(20.0)               # ciclo normal
    assert _B.espera(20, b + 890) == pytest.approx(12.0)
