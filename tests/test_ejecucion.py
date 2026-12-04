"""Agente de ejecución: guardia, broker simulado, adaptador MT5 (con módulo falso), selección, vigilante, agente, cartera, orbe y CLI."""
import json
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
from hermes.ejecucion import orbe as O  # noqa: E402
from hermes.ejecucion import seleccion as S  # noqa: E402
from hermes.ejecucion.broker import BrokerMT5, BrokerSimulado, Especificacion, InfoCuenta, Orden, Tick  # noqa: E402
from hermes.ejecucion.guardia import Contexto, Guardia, Limites  # noqa: E402
from hermes.ejecucion.journal import Journal  # noqa: E402
from hermes.ejecucion.vigilante import Vigilante  # noqa: E402

ET = "America/New_York"
H = pd.Timestamp("2025-03-05 10:15", tz=ET)


def _lim(tmp_path, **kw) -> Limites:
    base = dict(kill_switch=tmp_path / "KILL_SWITCH", pausa=tmp_path / "PAUSA")
    base.update(kw)
    return Limites(**base)


def _ctx(**kw) -> Contexto:
    base = dict(hora=H, modo="tuberia", hay_senal=True, volumen_pedido=1.0, spread_ticks=1.0)
    base.update(kw)
    return Contexto(**base)


# ---------------------------------------------------------------- guardia --
def test_guardia_no_distingue_demo_de_real(tmp_path):
    g = Guardia(_lim(tmp_path))
    assert g.evaluar(_ctx(es_demo=False)).permitido and g.evaluar(_ctx(es_demo=True)).permitido


def test_guardia_kill_switch_cierra_todo(tmp_path):
    g = Guardia(_lim(tmp_path))
    assert g.evaluar(_ctx()).permitido
    (tmp_path / "KILL_SWITCH").write_text("stop")
    d = g.evaluar(_ctx())
    assert d.accion == "cerrar_todo" and d.cerrar and not d.permitido


def test_guardia_pausa_bloquea_nuevas_sin_cerrar(tmp_path):
    g = Guardia(_lim(tmp_path))
    (tmp_path / "PAUSA").write_text("x")
    d = g.evaluar(_ctx())
    assert d.accion == "bloquear" and any("pausa" in m for m in d.motivos)


def test_guardia_piso_de_cuenta_detiene_hasta_decision(tmp_path):
    g = Guardia(_lim(tmp_path, balance_referencia=100_000, max_perdida_total_usd=5000))
    assert g.lim.piso_cuenta == 95_000
    d = g.evaluar(_ctx(equity=94_999))
    assert d.accion == "cerrar_todo" and "piso" in d.motivos[0]
    assert g.evaluar(_ctx(equity=100_000)).accion == "cerrar_todo"      # se queda detenida aunque la equity suba


def test_guardia_perdida_diaria_bloquea_el_resto_del_dia(tmp_path):
    g = Guardia(_lim(tmp_path, max_perdida_diaria_usd=1000))
    d = g.evaluar(_ctx(pnl_dia=-1000))
    assert d.accion == "cerrar_todo"
    d2 = g.evaluar(_ctx(pnl_dia=-20, hora=H + pd.Timedelta(minutes=30)))
    assert d2.accion == "bloquear" and any("bloqueado" in m for m in d2.motivos)
    assert g.evaluar(_ctx(pnl_dia=0, hora=H + pd.Timedelta(days=1))).permitido


def test_guardia_cierre_forzado_y_ventana(tmp_path):
    g = Guardia(_lim(tmp_path))
    assert g.evaluar(_ctx(hora=pd.Timestamp("2025-03-05 15:55", tz=ET))).accion == "cerrar_todo"
    d = g.evaluar(_ctx(hora=pd.Timestamp("2025-03-05 15:40", tz=ET)))
    assert d.accion == "bloquear" and any("ventana" in m for m in d.motivos)


@pytest.mark.parametrize("kw,frag", [
    (dict(operaciones_dia=4), "tope de operaciones"),
    (dict(posiciones_simbolo=1), "posición en este símbolo"),
    (dict(posiciones_cuenta=2), "posiciones en la cuenta"),
    (dict(spread_ticks=5.0), "spread"),
    (dict(volumen_pedido=60.0), "volumen 60"),
    (dict(volumen_pedido=0.0), "volumen 0"),
    (dict(barras_sin_datos=5), "atrasados"),
    (dict(operable=False), "no operable"),
    (dict(algo_trading=False), "Algo Trading"),
    (dict(modo="observar"), "observar"),
    (dict(modo="senal", puerta_aprobada=False), "PASA"),
])
def test_guardia_bloqueos(tmp_path, kw, frag):
    d = Guardia(_lim(tmp_path)).evaluar(_ctx(**kw))
    assert d.accion == "bloquear" and any(frag in m for m in d.motivos), d.motivos


def test_limites_desde_config_10k():
    lim = Limites.desde_config(cfg().agente)
    assert lim.riesgo_por_operacion_usd == 25 and lim.max_perdida_diaria_usd == 100 and lim.piso_cuenta == 9_500
    assert lim.kill_switch.name == "KILL_SWITCH" and lim.pausa.name == "PAUSA" and lim.max_posiciones_cuenta == 2
    assert cfg().agente["spread_max_ticks"]["MNQ"] == 16.0 and cfg().agente["tz_broker"] == "auto"


def test_guardia_tope_de_spread_por_contrato(tmp_path):
    g = Guardia(_lim(tmp_path, max_spread_ticks=4.0))
    assert g.evaluar(_ctx(spread_ticks=10.0)).accion == "bloquear"
    assert g.evaluar(_ctx(spread_ticks=10.0, max_spread_ticks=16.0)).permitido
    assert g.evaluar(_ctx(spread_ticks=20.0, max_spread_ticks=16.0)).accion == "bloquear"


# ------------------------------------------------------- especificación --
def test_especificacion_redondea_volumen_y_precio():
    sp = Especificacion("US500", 1.0, 0.01, 0.1, 250.0, 0.1)
    assert sp.redondear_volumen(50.0) == 50.0 and sp.redondear_volumen(0.05) == 0.0 and sp.redondear_volumen(3.27) == pytest.approx(3.2)
    assert sp.redondear_volumen(1000.0) == 250.0 and sp.redondear_precio(7681.333) == pytest.approx(7681.33)
    mes = Especificacion("MES", 5.0, 0.25, 1.0, 100.0, 1.0)
    assert mes.redondear_volumen(2.9) == 2.0 and mes.redondear_precio(5000.13) == 5000.25


# ------------------------------------------------------- broker simulado --
def _bars_simples(n=10):
    idx = pd.date_range("2025-03-05 09:30", periods=n, freq="1min", tz=ET)
    o = np.full(n, 100.0)
    return pd.DataFrame({"open": o, "high": o + 1, "low": o - 1, "close": o, "volume": 1.0}, index=idx)


def test_broker_simulado_llena_en_apertura_siguiente_y_stop_primero():
    b = _bars_simples(6)
    b.loc[b.index[3], ["high", "low"]] = [110.0, 90.0]     # toca stop y objetivo: stop manda
    br = BrokerSimulado(b, tick_size=0.25, point_value=5.0, slippage_ticks=0.5, comision_rt=1.0, cursor=1)
    f = br.enviar(Orden("MES", +1, 2.0, sl=98.0, tp=104.0, comentario="x", precio_esperado=100.0))
    assert f.ok and br.posiciones("MES") == []
    assert not br.enviar(Orden("MES", +1, 1.0, 98.0, 104.0)).ok
    br.avanzar()
    p = br.posiciones()[0]
    assert p.precio == pytest.approx(100.125) and p.hora_apertura == b.index[2] and p.volumen == 2.0
    br.avanzar()
    assert br.posiciones() == []
    t = br.cerrados_hoy()[0]
    assert t.motivo == "stop" and t.salida == pytest.approx(97.875)
    assert t.pnl == pytest.approx((97.875 - 100.125) * 5 * 2 - 2.0)
    assert t.slippage_pts == pytest.approx(0.125)
    assert br.cuenta().balance == pytest.approx(50_000 + t.pnl)
    assert br.especificacion("MES").valor_punto_lote == 5.0


def test_broker_simulado_objetivo_y_cierre_manual():
    b = _bars_simples(6)
    b.loc[b.index[3], "high"] = 104.5
    br = BrokerSimulado(b, cursor=1)
    br.enviar(Orden("MES", +1, 1.0, sl=90.0, tp=104.0))
    br.avanzar()
    br.avanzar()
    assert br.cerrados_hoy()[0].motivo == "objetivo"
    br.enviar(Orden("MES", -1, 1.0, sl=200.0, tp=0.0))
    br.avanzar()
    f = br.cerrar(br.posiciones()[0], "tiempo")
    assert f.ok and br.cerrados_hoy()[-1].motivo == "tiempo"
    assert br.avanzar() and not br.avanzar()


# ------------------------------------------------------------ MT5 falso --
class _MT5Falso:
    ACCOUNT_TRADE_MODE_DEMO = 0
    SYMBOL_TRADE_MODE_FULL = 4
    TIMEFRAME_M1 = 1
    POSITION_TYPE_BUY = 0
    TRADE_ACTION_DEAL = 1
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    ORDER_TIME_GTC, ORDER_FILLING_FOK, ORDER_FILLING_IOC = 0, 0, 1
    TRADE_RETCODE_DONE = 10009
    DEAL_ENTRY_IN, DEAL_ENTRY_OUT, DEAL_TYPE_BUY = 0, 1, 0

    def __init__(self, trade_mode, algo=True, sym_mode=4):
        self.trade_mode, self.algo, self.sym_mode = trade_mode, algo, sym_mode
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
                               balance=100000.0, equity=100000.0, currency="USD")

    def terminal_info(self):
        return SimpleNamespace(trade_allowed=self.algo, connected=True)

    def symbol_info(self, s):
        return SimpleNamespace(visible=True, trade_tick_size=0.01, point=0.01, trade_tick_value=0.01, trade_mode=self.sym_mode,
                               volume_min=0.1, volume_max=250.0, volume_step=0.1, description="US SPX 500 Index",
                               trade_stops_level=0, filling_mode=2)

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
    m = _MT5Falso(trade_mode=2, algo=False)
    br = BrokerMT5(mt5=m)
    with caplog.at_level("WARNING", logger="hermes.broker"):
        info = br.conectar()
    assert info.es_demo is False and info.tipo == "REAL" and info.algo_trading is False and m.shutdowns == 0
    msgs = [r.getMessage() for r in caplog.records]
    assert any("CUENTA REAL" in x for x in msgs) and any("Algo Trading" in x for x in msgs)


def test_mt5_demo_barras_en_et_especificacion_y_orden():
    m = _MT5Falso(trade_mode=0)
    br = BrokerMT5(mt5=m, tz_broker="Etc/UTC")
    info = br.conectar()
    assert isinstance(info, InfoCuenta) and info.es_demo and info.login == 123 and info.algo_trading
    b = br.barras("US500", 5)
    assert len(b) == 5 and str(b.index.tz) == ET and b.index[0] == pd.Timestamp("2025-03-05 09:30", tz=ET)
    sp = br.especificacion("US500")
    assert sp.valor_punto_lote == pytest.approx(1.0) and sp.vol_step == 0.1 and sp.operable
    assert not BrokerMT5(mt5=_MT5Falso(0, sym_mode=0)).especificacion("US500").operable
    t = br.tick("US500")
    assert isinstance(t, Tick) and t.spread == pytest.approx(0.25)
    f = br.enviar(Orden("US500", -1, 2.5, sl=105.0, tp=95.0, comentario="h:ABC:tub", precio_esperado=100.1))
    assert f.ok and f.ticket == 77
    req = m.enviadas[0]
    assert req["type"] == m.ORDER_TYPE_SELL and req["magic"] == br.magic and req["volume"] == 2.5 and req["type_filling"] == m.ORDER_FILLING_IOC
    br.desconectar()
    assert m.shutdowns == 1


# ------------------------------------------------------------- selección --
def test_seleccion_prefiere_pasa_luego_tuberia_y_excluye_gmm(tmp_path):
    def celda(c, cl, e, n, eb, es, p, v):
        return dict(contrato=c, clasif=cl, estrategia=e, n=n, expectancy_R=eb, exp_R_estres=es, p_corregido=p,
                    p_corr_estres=p, veredicto=v, params={"rr": 2.0}, corrida="output\\x")
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "validaciones.json").write_text(json.dumps({
        "a": celda("MES", "reglas", "opening_range", 900, 0.02, 0.01, 0.9, "NO PASA"),
        "b": celda("MES", "gmm", "opening_range", 900, 0.30, 0.20, 0.01, "PASA"),           # gmm: fuera aunque pase
        "c": celda("MES", "reglas", "vwap_reversion", 150, 0.50, 0.40, 0.2, "NO PASA"),      # n < 200
        "d": celda("MNQ", "ninguno", "vwap_pullback", 780, 0.05, 0.03, 0.99, "NO PASA"),
        "e": celda("MNQ", "ninguno", "momentum_cierre", 329, 0.004, 0.001, 1.0, "NO PASA"),
        "f": celda("MNQ", "reglas", "liquidity_sweep", 800, 0.01, -0.01, 0.5, "NO PASA"),   # estrés negativo
    }), encoding="utf-8")
    celdas = S.leer_celdas(tmp_path)
    elegidas, ranking = S.seleccionar(celdas)
    assert elegidas["MES"].estrategia == "opening_range" and elegidas["MES"].clasif == "reglas"
    assert elegidas["MNQ"].estrategia == "vwap_pullback"
    motivos = {c.clave: c.motivo for c in ranking}
    assert motivos["MES_gmm_opening_range"].startswith("excluida: gmm")
    assert motivos["MES_reglas_vwap_reversion"] == "excluida: n < 200"
    assert "estrés" in motivos["MNQ_reglas_liquidity_sweep"]
    txt = S.tabla(ranking, elegidas)
    assert "Ninguna celda operable pasa" in txt and txt.count("→ ") == 2


def test_seleccion_real_del_repo_elige_vwap_pullback_mnq():
    elegidas, ranking = S.seleccionar(S.leer_celdas())
    assert "MES" not in elegidas                       # ninguna celda MES con expectancy > 0 en base y estrés
    assert elegidas["MNQ"].estrategia == "vwap_pullback" and not elegidas["MNQ"].pasa


# --------------------------------------------------------------- vigilante --
RAW = D.filtrar_rth(D.sintetico(n_dias=12, seed=3))
BARS = D.añadir_indicadores(RAW)


def _vig(tmp_path, modo="tuberia", **kw):
    val = Validacion(setup="opening_range", n_oos=500, expectancy_R=-0.1, p_corregido=1.0, veredicto="NO PASA", corrida="x")
    return Vigilante(MES, _lim(tmp_path, **kw), val, modo, max_bars=60, eventos={"cpi": {"2025-03-05"}})


def _obs(v, hora, raw=RAW, spread=0.25, cerrados=(), posiciones=(), senal=None, decision=None):
    from hermes.core.regime import regimen_reglas
    reg = regimen_reglas(BARS)
    info = InfoCuenta(0, "sim", True, 100000, 100000)
    return v.observar(hora, raw, BARS, reg, Tick(100.0, 100.0 + spread, hora), info, list(cerrados), list(posiciones), senal, decision)


def test_vigilante_continua_y_detecta_evento(tmp_path):
    v = _vig(tmp_path)
    ver = _obs(v, pd.Timestamp(RAW.index[-1]) + pd.Timedelta(minutes=1))
    assert ver.accion == "continuar" and "→ CONTINUAR" in ver.resumen
    assert any(o.tema == "puerta" and "no edge" in o.texto for o in ver.observaciones)
    raw2 = RAW.copy()
    raw2.index = raw2.index.map(lambda t: t.replace(year=2025, month=3, day=5))
    ver2 = _obs(v, pd.Timestamp("2025-03-05 16:00", tz=ET), raw=raw2.iloc[-390:])
    assert any(o.tema == "eventos" and "CPI" in o.texto for o in ver2.observaciones)


def test_vigilante_pausa_por_atraso_futuro_spread_y_slippage(tmp_path):
    v = _vig(tmp_path)
    ok = pd.Timestamp(RAW.index[-1]) + pd.Timedelta(minutes=1)
    assert _obs(v, ok + pd.Timedelta(minutes=9)).accion == "pausar"
    assert _obs(v, ok + pd.Timedelta(minutes=44)).accion == "detener"
    futuro = _obs(v, ok - pd.Timedelta(minutes=60))
    assert futuro.accion == "detener" and any("FUTURO" in o.texto for o in futuro.observaciones)
    assert _obs(v, ok, spread=1.25).accion == "pausar"
    from hermes.ejecucion.broker import TradeCerrado
    t = [TradeCerrado(i, "MES", 1, 1.0, 100.5, 101.0, ok, ok, -5.0, "stop", "", precio_esperado=100.0) for i in range(2)]
    ver3 = _obs(v, ok, cerrados=t)
    assert ver3.accion == "pausar" and any(o.tema == "costos" and o.nivel == "alerta" for o in ver3.observaciones)


# ------------------------------------------------------------------ agente --
def _agente(tmp_path, modo, seed=11, cursor=None, historia=2500, **lim):
    c = cfg()
    raw = D.filtrar_rth(D.sintetico(n_dias=40, seed=seed))[["open", "high", "low", "close", "volume"]]
    br = BrokerSimulado(raw, cursor=cursor if cursor is not None else len(raw) - 391, simbolo="US500",
                        balance_inicial=100_000.0)
    g = Guardia(_lim(tmp_path, **lim))
    j = Journal(tmp_path / "agente")
    ag = A.construir(c, br, "opening_range", "MES", modo, barras_historia=historia, reloj=lambda: br.ahora, guardia=g, journal=j)
    ag.vigilante.lim = g.lim
    cart = A.Cartera(br, [ag], g, j, tmp_path / "estado.json", modo, reloj=lambda: br.ahora)
    return ag, br, cart


@pytest.fixture(scope="module")
def replay_tuberia(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("tub")
    ag, br, cart = _agente(tmp, "tuberia")
    r = cart.replay()[0]
    return ag, br, cart, r, tmp


def test_agente_tuberia_dimensiona_por_riesgo_y_etiqueta(replay_tuberia):
    ag, br, cart, r, tmp = replay_tuberia
    assert r["ordenes"] >= 1 and len(r["cerrados"]) >= 1
    trades = Journal.leer(r["carpeta"], "trades.jsonl")
    assert trades and all(t["modo"] == "tuberia" and t["evidencia_de_edge"] is False for t in trades)
    t0 = trades[0]
    riesgo = abs(t0["precio_entrada"] - t0["stop_inicial"]) * 5.0 * t0["contratos"]
    assert t0["contratos"] >= 1 and riesgo <= 250 + abs(t0["precio_entrada"] - t0["stop_inicial"]) * 5.0 + 1.0   # ≤ riesgo fijo + 1 contrato de redondeo + slippage
    ev = Journal.leer(r["carpeta"], "eventos.jsonl")
    tipos = [e["tipo"] for e in ev]
    assert tipos[0] == "inicio_sesion" and ev[0]["cuenta"]["tipo"] == "DEMO" and "especificacion" in ev[0]
    assert "senal" in tipos and "orden" in tipos and tipos[-1] == "resumen_sesion"
    assert "MODO TUBERÍA" in r["texto"]
    vig = Journal.leer(r["carpeta"], "vigilia.jsonl")
    assert len(vig) == r["ciclos"] and all(v["celda"] == ag.nombre for v in vig)
    assert br.posiciones() == []                                       # nunca overnight
    e = json.loads((tmp / "estado.json").read_text(encoding="utf-8"))
    assert e["cuenta"]["tipo"] == "DEMO" and e["ciclos"] == r["ciclos"] and e["agentes"][0]["celda"] == ag.nombre
    assert e["limites"]["piso_cuenta"] == 95_000 and isinstance(e["senales_recientes"], list) and e["senales_recientes"]


def test_agente_observar_nunca_envia(tmp_path):
    ag, br, cart = _agente(tmp_path, "observar")
    r = cart.replay()[0]
    assert r["ordenes"] == 0 and r["bloqueadas"] >= 1 and len(r["cerrados"]) == 0
    ev = [e for e in Journal.leer(r["carpeta"], "eventos.jsonl") if e["tipo"] == "senal"]
    assert ev and all(e["guardia"] == "bloquear" and "observar" in " ".join(e["motivos"]) for e in ev)


def test_agente_senal_sin_puerta_no_envia(tmp_path):
    ag, br, cart = _agente(tmp_path, "senal")
    assert not ag.val.aprobada
    r = cart.replay()[0]
    assert r["ordenes"] == 0 and r["bloqueadas"] >= 1


def test_agente_kill_switch_cierra_posicion(tmp_path):
    ag, br, cart = _agente(tmp_path, "tuberia")
    while br.avanzar():
        cart.ciclo()
        if br.posiciones():
            break
    assert br.posiciones(), "la reproducción debería abrir una posición"
    (tmp_path / "KILL_SWITCH").write_text("x")
    br.avanzar()
    out = cart.ciclo()[0]
    assert br.posiciones() == [] and out["decision"].accion == "cerrar_todo"
    ev = Journal.leer(ag.journal.carpeta, "eventos.jsonl")
    assert any(e["tipo"] == "cierre" and e["motivo"] == "guardia" for e in ev)
    e = json.loads((tmp_path / "estado.json").read_text(encoding="utf-8"))
    assert e["kill_switch"] is True and O.color_de(e) == "rojo"


def test_agente_cuenta_real_opera_y_queda_registrada(tmp_path):
    ag, br, cart = _agente(tmp_path, "tuberia")
    br.es_demo = False
    r = cart.replay()[0]
    assert r["ordenes"] >= 1
    ini = [e for e in Journal.leer(r["carpeta"], "eventos.jsonl") if e["tipo"] == "inicio_sesion"][0]
    assert ini["cuenta"]["tipo"] == "REAL"


def test_agente_salida_por_tiempo(tmp_path):
    ag, br, cart = _agente(tmp_path, "tuberia")
    ag.ca.max_bars = 3
    ag.vigilante.max_bars = 3
    abierta = False
    while br.avanzar():
        cart.ciclo()
        if br.posiciones():
            abierta = True
        if abierta and not br.posiciones():
            break
    t = br.cerrados_hoy() or br._cerrados
    assert t and (t[0].hora_salida - t[0].hora_entrada) <= pd.Timedelta(minutes=4)


# -------------------------------------------------------------------- orbe --
def _estado():
    return {"escrito_epoch": __import__("time").time(), "hora_et": "2026-10-26 10:00:00", "hora_col": "09:00", "modo": "tuberia",
            "ciclos": 5, "cuenta": {"login": 1, "servidor": "Demo", "tipo": "DEMO", "balance": 100000, "equity": 99950, "algo_trading": True},
            "pnl_dia": -50.0, "cerrados_hoy": 1, "limites": {"riesgo_por_operacion": 250, "max_perdida_diaria": 1000, "piso_cuenta": 95000, "max_operaciones_dia": 4},
            "kill_switch": False, "pausa": False, "piso_tocado": False,
            "posiciones": [{"ticket": 9, "simbolo": "USTEC", "direccion": "long", "volumen": 2.5, "precio": 29300.0, "sl": 29280.0, "tp": 29360.0, "desde": "09:58", "no_realizado": 12.5}],
            "agentes": [{"celda": "vwap_pullback/MNQ→USTEC", "modo": "tuberia", "accion": "continuar", "resumen": "10:00 ET · rango → CONTINUAR",
                         "observaciones": [{"nivel": "info", "tema": "datos", "texto": "barra 09:59 al día"}], "guardia": "bloquear",
                         "motivos": ["ya hay una posición en este símbolo (una a la vez)"], "regimen": "rango", "puerta": "✗ PUERTA NO PASA", "senal": None}],
            "senales_recientes": [{"hora": "09:57", "celda": "x", "direccion": "long", "entrada": 29300.0, "volumen": 2.5, "enviada": True, "guardia": "operar", "vigilante": "continuar", "motivos": []}],
            "ultimo_error": None, "journal": None}


def test_orbe_colores_y_respuestas(tmp_path):
    e = _estado()
    assert O.color_de(None) == "gris" and O.color_de(e) == "verde"
    e2 = dict(e, pausa=True)
    assert O.color_de(e2) == "ambar"
    e3 = dict(e, escrito_epoch=0)
    assert O.color_de(e3) == "gris"
    assert "DEMO" in O.responder("estado", e) and "USTEC long 2.5" in O.responder("posiciones", e)
    assert "-50.00" in O.responder("pnl", e) and "una posición" in O.responder("por qué no opera", e)
    assert "Ninguna celda ha pasado" in O.responder("hay edge?", e)
    assert "250" in O.responder("límites", e) and "ENVIADA" in O.responder("señales", e)
    assert O.responder("qué opinas del mercado", e) == ""          # libre → Claude (si está activo)
    assert "Comandos" in O.responder("ayuda", e)
    acc = O.Acciones(tmp_path, tmp_path / "KILL_SWITCH", tmp_path / "PAUSA")
    assert "Pausa activada" in O.responder("pausar", e, acc) and (tmp_path / "PAUSA").exists()
    assert "KILL SWITCH" in O.responder("kill", e, acc) and (tmp_path / "KILL_SWITCH").exists()
    assert "Quitados" in O.responder("reanudar", e, acc) and not (tmp_path / "PAUSA").exists() and not (tmp_path / "KILL_SWITCH").exists()
    assert "no está corriendo" in O.responder("detener", e, acc)


def test_cli_ejecutar_simulado_y_ranking(tmp_path):
    from hermes.cli import main
    rc = main(["ejecutar", "--broker", "simulado", "--sintetico", "--estrategia", "opening_range", "--contrato", "MES",
               "--modo", "observar", "--dias", "1", "--historia", "2000", "--journal", str(tmp_path / "j")])
    assert rc == 0
    assert (tmp_path / "j" / "estado.json").exists()
    assert main(["ejecutar", "--ranking"]) == 0


def test_config_agente_sin_solo_demo_modo_default_observar_y_orbe_apagado():
    d = cfg().agente
    assert "solo_demo" not in d and d["modo_default"] == "observar" and d["broker"] == "mt5"
    assert d["cartera"]["estrategias"] == "auto" and d["simbolos"]["MNQ"] == "USTEC.f" and d["simbolos"]["MES"] == "US500.f"
    assert cfg().raw["orbe"]["claude"] is True


def test_mt5_tz_auto_mide_el_desfase_del_servidor():
    class _Falso(_MT5Falso):
        def symbol_info_tick(self, s):
            import time as _t
            return SimpleNamespace(bid=100.0, ask=100.25, time=int(_t.time()) + 3 * 3600)   # servidor UTC+3

    br = BrokerMT5(mt5=_Falso(trade_mode=0))
    assert br.tz_broker == "auto"
    sp = br.especificacion("US500.f")
    assert sp.operable and br.tz_broker == "Etc/GMT-3"
    t = br.tick("US500.f")
    assert (t.hora - pd.Timestamp.now(tz=ET)).total_seconds() < 90       # el tick convertido a ET es "ahora"


def test_cartera_sobrevive_a_un_broker_caido(tmp_path):
    ag, br, cart = _agente(tmp_path, "observar")
    br.avanzar()
    cart.ciclo()
    assert cart.ultimo_error is None
    original = br.cuenta
    br.cuenta = lambda: (_ for _ in ()).throw(RuntimeError("conexión perdida"))
    br.avanzar()
    assert cart.ciclo() == [] and "conexión perdida" in cart.ultimo_error
    br.cuenta = original
    br.avanzar()
    assert len(cart.ciclo()) == 1 and cart.ultimo_error is None


def test_mt5_tz_auto_no_mide_con_un_tick_viejo_y_ny7_es_exacto():
    """Fin de semana: el último tick es del viernes. Antes se medía UTC−36 → Etc/GMT+36 y el ciclo caía en la barra de la
    señal (2026-11-09/10). Ahora no se fija nada, se usa NY+7 y se mide con el primer tick vivo."""
    import time as _t
    viejo = {"t": int(_t.time()) + 2 * 3600 - 40 * 3600 - 1234}           # servidor UTC+2, último tick hace ~40 h

    class _Falso(_MT5Falso):
        def symbol_info_tick(self, s):
            return SimpleNamespace(bid=100.0, ask=100.25, time=viejo["t"])

    br = BrokerMT5(mt5=_Falso(trade_mode=0))
    t = br.tick("US500.f")
    assert br.tz_broker == "auto" and isinstance(t, Tick)                   # sin excepción y sin fijar basura
    viejo["t"] = int(_t.time()) + 2 * 3600                                  # llega un tick vivo
    br.tick("US500.f")
    assert br.tz_broker == "Etc/GMT-2"
    ny7 = BrokerMT5(mt5=_Falso(trade_mode=0), tz_broker="NY+7")
    srv = int(pd.Timestamp("2026-11-09 17:00").timestamp())                  # 17:00 en el reloj del servidor
    assert ny7._a_et([srv])[0] == pd.Timestamp("2026-11-09 10:00", tz=ET)
    srv_verano = int(pd.Timestamp("2026-10-28 17:00").timestamp())
    assert ny7._a_et([srv_verano])[0] == pd.Timestamp("2026-10-28 10:00", tz=ET)
