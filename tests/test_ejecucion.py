"""Agente de ejecución: guardia, broker simulado, adaptador MT5 (con módulo falso), vigilante, agente y CLI."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.core.prop_sim import MES  # noqa: E402
from hermes.core.signal import Validacion  # noqa: E402
from hermes.ejecucion import agente as A  # noqa: E402
from hermes.ejecucion.broker import BrokerMT5, BrokerSimulado, InfoCuenta, Orden, Tick  # noqa: E402
from hermes.ejecucion.guardia import Contexto, Guardia, Limites  # noqa: E402
from hermes.ejecucion.journal import Journal  # noqa: E402
from hermes.ejecucion.vigilante import Vigilante  # noqa: E402

ET = "America/New_York"
H = pd.Timestamp("2025-03-05 10:15", tz=ET)


def _lim(tmp_path, **kw) -> Limites:
    base = dict(kill_switch=tmp_path / "KILL_SWITCH")
    base.update(kw)
    return Limites(**base)


def _ctx(**kw) -> Contexto:
    base = dict(hora=H, es_demo=True, modo="tuberia", hay_senal=True, contratos_pedidos=1, spread_ticks=1.0)
    base.update(kw)
    return Contexto(**base)


# ---------------------------------------------------------------- guardia --
def test_guardia_no_distingue_demo_de_real(tmp_path):
    # Decisión de Esteban (rules-changed 2026-10-26, segunda entrada): el tipo de cuenta no bloquea.
    g = Guardia(_lim(tmp_path))
    assert g.evaluar(_ctx(es_demo=False)).permitido and g.evaluar(_ctx(es_demo=True)).permitido


def test_guardia_kill_switch_cierra_todo(tmp_path):
    g = Guardia(_lim(tmp_path))
    assert g.evaluar(_ctx()).permitido
    (tmp_path / "KILL_SWITCH").write_text("stop")
    d = g.evaluar(_ctx())
    assert d.accion == "cerrar_todo" and d.cerrar and not d.permitido


def test_guardia_perdida_diaria_bloquea_el_resto_del_dia(tmp_path):
    g = Guardia(_lim(tmp_path, max_perdida_diaria_usd=100))
    d = g.evaluar(_ctx(pnl_dia=-100))
    assert d.accion == "cerrar_todo"
    d2 = g.evaluar(_ctx(pnl_dia=-20, hora=H + pd.Timedelta(minutes=30)))
    assert d2.accion == "bloquear" and any("bloqueado" in m for m in d2.motivos)
    d3 = g.evaluar(_ctx(pnl_dia=0, hora=H + pd.Timedelta(days=1)))
    assert d3.permitido


def test_guardia_cierre_forzado_y_ventana(tmp_path):
    g = Guardia(_lim(tmp_path))
    assert g.evaluar(_ctx(hora=pd.Timestamp("2025-03-05 15:55", tz=ET))).accion == "cerrar_todo"
    d = g.evaluar(_ctx(hora=pd.Timestamp("2025-03-05 15:40", tz=ET)))
    assert d.accion == "bloquear" and any("ventana" in m for m in d.motivos)
    assert g.evaluar(_ctx(hora=pd.Timestamp("2025-03-05 09:20", tz=ET))).accion == "bloquear"


@pytest.mark.parametrize("kw,frag", [
    (dict(operaciones_dia=3), "tope de operaciones"),
    (dict(posiciones_abiertas=1), "posición abierta"),
    (dict(spread_ticks=3.0), "spread"),
    (dict(contratos_pedidos=2), "contratos"),
    (dict(barras_sin_datos=5), "atrasados"),
    (dict(modo="observar"), "observar"),
    (dict(modo="senal", puerta_aprobada=False), "PASA"),
])
def test_guardia_bloqueos(tmp_path, kw, frag):
    d = Guardia(_lim(tmp_path)).evaluar(_ctx(**kw))
    assert d.accion == "bloquear" and any(frag in m for m in d.motivos), d.motivos


def test_guardia_modo_senal_con_puerta_pasa_permite(tmp_path):
    assert Guardia(_lim(tmp_path)).evaluar(_ctx(modo="senal", puerta_aprobada=True)).permitido


def test_limites_desde_config():
    lim = Limites.desde_config(cfg().agente)
    assert lim.max_contratos == 1 and lim.kill_switch.name == "KILL_SWITCH"


# ------------------------------------------------------- broker simulado --
def _bars_simples(n=10):
    idx = pd.date_range("2025-03-05 09:30", periods=n, freq="1min", tz=ET)
    o = np.full(n, 100.0)
    return pd.DataFrame({"open": o, "high": o + 1, "low": o - 1, "close": o, "volume": 1.0}, index=idx)


def test_broker_simulado_llena_en_apertura_siguiente_y_stop_primero():
    b = _bars_simples(6)
    b.loc[b.index[3], ["high", "low"]] = [110.0, 90.0]     # toca stop y objetivo: stop manda
    br = BrokerSimulado(b, tick_size=0.25, point_value=5.0, slippage_ticks=0.5, comision_rt=1.0, cursor=1)
    f = br.enviar(Orden("MES", +1, 1.0, sl=98.0, tp=104.0, comentario="x", precio_esperado=100.0))
    assert f.ok and br.posiciones("MES") == []
    assert not br.enviar(Orden("MES", +1, 1.0, 98.0, 104.0)).ok      # ya hay pendiente
    br.avanzar()
    p = br.posiciones("MES")[0]
    assert p.precio == pytest.approx(100.125) and p.hora_apertura == b.index[2]
    br.avanzar()                                                     # barra 3: toca ambos
    assert br.posiciones("MES") == []
    t = br.cerrados_hoy("MES")[0]
    assert t.motivo == "stop" and t.salida == pytest.approx(97.875)
    assert t.pnl == pytest.approx((97.875 - 100.125) * 5 - 1.0)
    assert t.slippage_pts == pytest.approx(0.125)
    assert br.cuenta().balance == pytest.approx(50_000 + t.pnl)


def test_broker_simulado_objetivo_y_cierre_manual():
    b = _bars_simples(6)
    b.loc[b.index[3], "high"] = 104.5
    br = BrokerSimulado(b, cursor=1)
    br.enviar(Orden("MES", +1, 1.0, sl=90.0, tp=104.0))
    br.avanzar()
    br.avanzar()
    assert br.cerrados_hoy("MES")[0].motivo == "objetivo"
    br.enviar(Orden("MES", -1, 1.0, sl=200.0, tp=0.0))
    br.avanzar()
    f = br.cerrar(br.posiciones("MES")[0], "tiempo")
    assert f.ok and br.cerrados_hoy("MES")[-1].motivo == "tiempo"
    assert br.avanzar() and not br.avanzar()                          # se acaban los datos


# ------------------------------------------------------------ MT5 falso --
class _MT5Falso:
    ACCOUNT_TRADE_MODE_DEMO = 0
    TIMEFRAME_M1 = 1
    POSITION_TYPE_BUY = 0
    TRADE_ACTION_DEAL = 1
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    ORDER_TIME_GTC, ORDER_FILLING_IOC = 0, 1
    TRADE_RETCODE_DONE = 10009
    DEAL_ENTRY_IN, DEAL_ENTRY_OUT, DEAL_TYPE_BUY = 0, 1, 0

    def __init__(self, trade_mode):
        self.trade_mode = trade_mode
        self.shutdowns = 0
        self.enviadas = []

    def initialize(self, **kw):
        return True

    def shutdown(self):
        self.shutdowns += 1

    def last_error(self):
        return (0, "")

    def account_info(self):
        return SimpleNamespace(login=123, server="Demo-Server", trade_mode=self.trade_mode,
                               balance=50000.0, equity=50000.0, currency="USD")

    def symbol_select(self, s, v):
        return True

    def copy_rates_from_pos(self, s, tf, pos, n):
        t0 = int(pd.Timestamp("2025-03-05 14:30", tz="UTC").timestamp())   # 09:30 ET
        return [dict(time=t0 + 60 * i, open=1.0, high=2.0, low=0.5, close=1.5, tick_volume=3, real_volume=0, spread=1)
                for i in range(n)]

    def symbol_info_tick(self, s):
        return SimpleNamespace(bid=100.0, ask=100.25, time=int(pd.Timestamp("2025-03-05 15:00", tz="UTC").timestamp()))

    def positions_get(self, symbol=None):
        return []

    def order_send(self, req):
        self.enviadas.append(req)
        return SimpleNamespace(retcode=self.TRADE_RETCODE_DONE, order=77, price=req["price"], comment="ok")

    def history_deals_get(self, a, b):
        return []


def test_mt5_cuenta_real_conecta_y_se_informa(caplog):
    m = _MT5Falso(trade_mode=2)
    br = BrokerMT5(mt5=m)
    with caplog.at_level("WARNING", logger="hermes.broker"):
        info = br.conectar()
    assert info.es_demo is False and m.shutdowns == 0
    assert any("CUENTA REAL" in r.getMessage() for r in caplog.records)


def test_mt5_demo_barras_en_et_sin_la_barra_en_formacion_y_orden():
    m = _MT5Falso(trade_mode=0)
    br = BrokerMT5(mt5=m, tz_broker="Etc/UTC")
    info = br.conectar()
    assert isinstance(info, InfoCuenta) and info.es_demo and info.login == 123
    b = br.barras("MES", 5)
    assert len(b) == 5 and str(b.index.tz) == ET and b.index[0] == pd.Timestamp("2025-03-05 09:30", tz=ET)
    assert list(b.columns) == ["open", "high", "low", "close", "volume"] and b["volume"].iloc[0] == 3
    t = br.tick("MES")
    assert isinstance(t, Tick) and t.spread == pytest.approx(0.25)
    f = br.enviar(Orden("MES", -1, 1.0, sl=105.0, tp=95.0, comentario="h:ABC:tub", precio_esperado=100.1))
    assert f.ok and f.ticket == 77
    req = m.enviadas[0]
    assert req["type"] == m.ORDER_TYPE_SELL and req["magic"] == br.magic and req["sl"] == 105.0 and req["price"] == 100.0
    br.desconectar()
    assert m.shutdowns == 1


# --------------------------------------------------------------- vigilante --
RAW = D.filtrar_rth(D.sintetico(n_dias=12, seed=3))
BARS = D.añadir_indicadores(RAW)


def _vig(tmp_path, modo="tuberia", **kw):
    val = Validacion(setup="opening_range", n_oos=500, expectancy_R=-0.1, p_corregido=1.0, veredicto="NO PASA", corrida="x")
    return Vigilante(MES, _lim(tmp_path, **kw), val, modo, max_bars=60, eventos={"cpi": {"2025-03-05"}})


def _obs(v, hora, raw=RAW, spread=0.25, cerrados=(), posiciones=(), senal=None, decision=None):
    from hermes.core.regime import regimen_reglas
    reg = regimen_reglas(BARS)
    info = InfoCuenta(0, "sim", True, 50000, 50000)
    return v.observar(hora, raw, BARS, reg, Tick(100.0, 100.0 + spread, hora), info, list(cerrados), list(posiciones), senal, decision)


def test_vigilante_continua_y_detecta_evento(tmp_path):
    hora = pd.Timestamp(RAW.index[-1]) + pd.Timedelta(minutes=1)
    hora = hora.replace(year=2025, month=3, day=5)
    v = _vig(tmp_path)
    ver = _obs(v, pd.Timestamp(RAW.index[-1]) + pd.Timedelta(minutes=1))
    assert ver.accion == "continuar" and "→ CONTINUAR" in ver.resumen
    assert any(o.tema == "puerta" and "no edge" in o.texto for o in ver.observaciones)
    raw2 = RAW.copy()
    raw2.index = raw2.index.map(lambda t: t.replace(year=2025, month=3, day=5))
    ver2 = _obs(v, pd.Timestamp("2025-03-05 15:59", tz=ET) + pd.Timedelta(minutes=1), raw=raw2.iloc[-390:])
    assert any(o.tema == "eventos" and "CPI" in o.texto for o in ver2.observaciones)


def test_vigilante_pausa_por_atraso_spread_y_slippage(tmp_path):
    v = _vig(tmp_path)
    tarde = pd.Timestamp(RAW.index[-1]) + pd.Timedelta(minutes=10)
    ver = _obs(v, tarde)
    assert ver.accion == "pausar" and any(o.tema == "datos" and o.nivel == "alerta" for o in ver.observaciones)
    assert _obs(v, pd.Timestamp(RAW.index[-1]) + pd.Timedelta(minutes=45)).accion == "detener"
    ok = pd.Timestamp(RAW.index[-1]) + pd.Timedelta(minutes=1)
    assert _obs(v, ok, spread=1.0).accion == "pausar"
    from hermes.ejecucion.broker import TradeCerrado
    t = [TradeCerrado(i, "MES", 1, 1.0, 100.5, 101.0, ok, ok, -5.0, "stop", "", precio_esperado=100.0) for i in range(2)]
    ver3 = _obs(v, ok, cerrados=t)
    assert ver3.accion == "pausar" and any(o.tema == "costos" and o.nivel == "alerta" for o in ver3.observaciones)


# ------------------------------------------------------------------ agente --
def _agente(tmp_path, modo, seed=11, cursor=None, historia=2500, **lim):
    c = cfg()
    raw = D.filtrar_rth(D.sintetico(n_dias=40, seed=seed))[["open", "high", "low", "close", "volume"]]
    br = BrokerSimulado(raw, cursor=cursor if cursor is not None else len(raw) - 391, simbolo="MES")
    ag = A.construir(c, br, "opening_range", "MES", modo, journal_raiz=tmp_path / "agente", barras_historia=historia,
                     reloj=lambda: br.ahora)
    ag.guardia = Guardia(_lim(tmp_path, **lim))
    ag.vigilante.lim = ag.guardia.lim
    return ag, br


@pytest.fixture(scope="module")
def replay_tuberia(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("tub")
    ag, br = _agente(tmp, "tuberia")
    r = ag.replay()
    return ag, br, r, tmp


def test_agente_tuberia_opera_1_contrato_y_lo_etiqueta(replay_tuberia):
    ag, br, r, tmp = replay_tuberia
    assert r["ordenes"] >= 1 and len(r["cerrados"]) >= 1
    carpeta = r["carpeta"]
    trades = Journal.leer(carpeta, "trades.jsonl")
    assert trades and all(t["modo"] == "tuberia" and t["evidencia_de_edge"] is False and t["contratos"] == 1.0 for t in trades)
    assert all(t["stop_inicial"] and t["objetivo"] and t["setup"] == "opening_range" for t in trades)
    ev = Journal.leer(carpeta, "eventos.jsonl")
    tipos = [e["tipo"] for e in ev]
    assert tipos[0] == "inicio_sesion" and "senal" in tipos and "orden" in tipos and tipos[-1] == "resumen_sesion"
    assert "MODO TUBERÍA" in r["texto"] and "no" in r["texto"].lower()
    vig = Journal.leer(carpeta, "vigilia.jsonl")
    assert len(vig) == r["ciclos"] and all("→" in v["resumen"] for v in vig)
    assert br.posiciones("MES") == []                                  # nunca overnight


def test_agente_observar_nunca_envia(tmp_path):
    ag, br, = _agente(tmp_path, "observar")
    r = ag.replay()
    assert r["ordenes"] == 0 and r["bloqueadas"] >= 1 and len(r["cerrados"]) == 0
    ev = [e for e in Journal.leer(r["carpeta"], "eventos.jsonl") if e["tipo"] == "senal"]
    assert ev and all(e["guardia"] == "bloquear" and "observar" in " ".join(e["motivos"]) for e in ev)


def test_agente_senal_sin_puerta_no_envia(tmp_path):
    ag, br = _agente(tmp_path, "senal")
    assert not ag.val.aprobada
    r = ag.replay()
    assert r["ordenes"] == 0 and r["bloqueadas"] >= 1


def test_agente_kill_switch_cierra_posicion(tmp_path):
    ag, br = _agente(tmp_path, "tuberia")
    while br.avanzar():
        ag.ciclo()
        if br.posiciones("MES"):
            break
    assert br.posiciones("MES"), "la reproducción debería abrir una posición"
    (tmp_path / "KILL_SWITCH").write_text("x")
    br.avanzar()
    out = ag.ciclo()
    assert br.posiciones("MES") == [] and out["decision"].accion == "cerrar_todo"
    ev = Journal.leer(ag.journal.carpeta, "eventos.jsonl")
    assert any(e["tipo"] == "cierre" and e["motivo"] == "guardia" for e in ev)
    br.avanzar()
    assert ag.ciclo()["enviada"] is False


def test_agente_cuenta_real_opera_y_queda_registrada(tmp_path):
    ag, br = _agente(tmp_path, "tuberia")
    br.es_demo = False
    r = ag.replay()
    assert r["ordenes"] >= 1
    ini = [e for e in Journal.leer(r["carpeta"], "eventos.jsonl") if e["tipo"] == "inicio_sesion"][0]
    assert ini["cuenta"]["tipo"] == "REAL"


def test_agente_salida_por_tiempo(tmp_path):
    ag, br = _agente(tmp_path, "tuberia")
    ag.ca.max_bars = 3
    ag.vigilante.max_bars = 3
    abierta = False
    while br.avanzar():
        ag.ciclo()
        if br.posiciones("MES"):
            abierta = True
        if abierta and not br.posiciones("MES"):
            break
    t = br.cerrados_hoy("MES") or br._cerrados
    assert t and t[0].motivo in ("tiempo", "stop", "objetivo")
    assert (t[0].hora_salida - t[0].hora_entrada) <= pd.Timedelta(minutes=4)


def test_cli_ejecutar_simulado(tmp_path):
    from hermes.cli import main
    rc = main(["ejecutar", "--broker", "simulado", "--sintetico", "--modo", "observar", "--dias", "1",
               "--historia", "2000", "--journal", str(tmp_path / "j")])
    assert rc == 0
    assert any(p.name == "vigilia.jsonl" for p in (tmp_path / "j").rglob("*.jsonl"))


def test_config_agente_modo_default_observar():
    d = cfg().agente
    assert "solo_demo" not in d and d["modo_default"] == "observar" and d["broker"] == "mt5"
