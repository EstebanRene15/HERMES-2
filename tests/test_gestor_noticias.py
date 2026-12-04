"""v2.1: el gestor con mercado, eventos y conocimiento; el cerebro con pausar_hasta y el digest en sus prompts.
MT5 falso, calendario/estudio/digest sintéticos en una raíz temporal: nada toca el MT5 real ni el state/ real."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.bots.bitacora import Bitacora  # noqa: E402
from hermes.bots.bot import ConfigBot  # noqa: E402
from hermes.bots.gestor import Gestor, ReglasGestor  # noqa: E402
from hermes.ejecucion.cerebro import Cerebro, acotar_hasta, cerebro_desde_config  # noqa: E402
from hermes.ejecucion.cerebro_cli import Respuesta  # noqa: E402

ET = "America/New_York"
CABECERA = "fecha,hora_et,evento,pais,impacto,instrumentos,nombre,fuente,verificacion,nota\n"


def _ts(txt):
    return pd.Timestamp(txt, tz=ET)


def _srv(txt) -> int:
    """Hora ET → segundos del reloj del servidor (NY + 7 h), como los devuelve MT5."""
    return int((pd.Timestamp(txt) + pd.Timedelta(hours=7)).timestamp())


def _conocimiento(raiz):
    p = raiz / "datos" / "calendario" / "eventos_macro.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(CABECERA
                 + "2026-10-28,08:30,CPI,US,alto,NQ;ES;XAU;EUR,IPC de EE. UU.,https://www.bls.gov,https://x.org,\n"
                 + "2026-10-28,09:00,ECB,EZ,alto,EUR,Decisión del BCE,https://www.ecb.europa.eu,https://y.org,\n"
                 + "2026-10-28,10:00,ISM_SRV,US,medio,NQ;ES,ISM de servicios,https://www.ismworld.org,regla:x,\n",
                 encoding="utf-8")
    bloque = {"n": 40, "hora_et": "08:30", "mov_abs_pct": {"15m": {"p50": 0.4, "p80": 0.7, "p90": 0.9},
                                                           "60m": {"p50": 0.6, "p80": 1.0, "p90": 1.3}},
              "ratio_15m": 3.5, "ratio_60m": 2.0, "persistencia": 0.6, "rango_dia_ratio": 1.5, "spread_ratio": 2.2,
              "muestras_15m": [0.1 * i for i in range(1, 41)], "muestras_60m": [0.15 * i for i in range(1, 41)]}
    est = {"periodos": {"NQ": {"desde": "2019-05-06", "hasta": "2022-12-30"}},
           "eventos": {"CPI": {"NQ": bloque, "XAU": dict(bloque, ratio_15m=2.0)}},
           "bots": {"b1": {"estrategia": "H18 rr2.0", "instrumento": "NQ", "dias_evento_alto": {"n": 25, "exp_base": -0.04},
                           "dias_normales": {"n": 250, "exp_base": 0.03}, "por_evento": {"CPI": {"n": 9}, "FOMC": {"n": 8}}}}}
    e = raiz / "output" / "multiactivo" / "noticias" / "estudio_eventos.json"
    e.parent.mkdir(parents=True, exist_ok=True)
    e.write_text(json.dumps(est), encoding="utf-8")
    d = raiz / "references" / "conocimiento" / "digest.md"
    d.parent.mkdir(parents=True, exist_ok=True)
    d.write_text("DIGEST-SINTETICO: el CPI multiplica el movimiento del Nasdaq (Fed, 2020).", encoding="utf-8")


def _rates():
    """Barras M15 del 2026-10-27 12:00 al 2026-10-28 07:45 ET: 100 hasta las 16:00, 100,5 entre 16:00 y 18:00; el día
    operativo abre en 101 (18:00), máximo 105 (02:00), mínimo 99 (03:00)."""
    filas = []
    for t in pd.date_range("2026-10-27 12:00", "2026-10-28 07:45", freq="15min"):
        if t < pd.Timestamp("2026-10-27 16:00"):
            o = c = 100.0
        elif t < pd.Timestamp("2026-10-27 18:00"):
            o = c = 100.5
        else:
            o = c = 101.5
        h, lo = max(o, c) + 0.2, min(o, c) - 0.2
        if t == pd.Timestamp("2026-10-27 18:00"):
            o = 101.0
        if t == pd.Timestamp("2026-10-28 02:00"):
            h = 105.0
        if t == pd.Timestamp("2026-10-28 03:00"):
            lo = 99.0
        filas.append({"time": _srv(t), "open": o, "high": h, "low": lo, "close": c, "tick_volume": 10, "spread": 5, "real_volume": 0})
    return filas


class _Mt5:
    POSITION_TYPE_BUY, DEAL_ENTRY_IN, ACCOUNT_TRADE_MODE_DEMO, TIMEFRAME_M15 = 0, 0, 0, 15

    def __init__(self, roto=()):
        self.roto, self.lecturas, self.enviadas = set(roto), [], []

    def account_info(self):
        return SimpleNamespace(login=1, server="demo", trade_mode=0, balance=10_000.0, equity=10_000.0, currency="USD")

    def terminal_info(self):
        return SimpleNamespace(trade_allowed=True)

    def positions_get(self, **kw):
        return []

    def history_deals_get(self, *a, **kw):
        return []

    def symbol_info_tick(self, s):
        return SimpleNamespace(bid=102.0, ask=102.1, last=0.0, time=_srv("2026-10-28 07:59:58"))

    def symbol_select(self, s, on):
        return True

    def copy_rates_from_pos(self, s, tf, pos, n):
        self.lecturas.append(s)
        if s in self.roto:
            raise RuntimeError("símbolo roto")
        return _rates()

    def order_send(self, req):                       # el gestor no debe enviar nada en estas pruebas
        self.enviadas.append(req)
        return SimpleNamespace(retcode=10009)


class _CerebroFalso:
    modelo = "falso"

    def __init__(self, respuesta=None):
        self.llamadas, self.respuesta = [], respuesta

    def disponible(self):
        return True

    def gasto(self):
        return {}

    def reflexion_trade(self, *a):
        return None

    def auditoria_bots(self, *a):
        return None

    def revisar_bots(self, hoy, ctx):
        self.llamadas.append(ctx)
        return self.respuesta


def _gestor(tmp_path, reloj, mt5=None, cerebro=None, conocimiento=None):
    bots = [ConfigBot("b1", "NQ", "H18", {"rr": 2.0}, magic=11), ConfigBot("b2", "XAU", "H20", {}, magic=12)]
    g = Gestor(bots, ReglasGestor(), mt5=mt5 or _Mt5(), bitacora=Bitacora(tmp_path / "bit"), cerebro=cerebro, reloj=reloj,
               raiz=tmp_path, lanzar_bots=False, conocimiento={} if conocimiento is None else conocimiento)
    return g


# ----------------------------------------------------------------- mercado --
def test_mercado_en_el_estado_con_cambios_del_dia_y_del_cierre(tmp_path):
    reloj = {"t": _ts("2026-10-28 08:00")}
    mt5 = _Mt5()
    g = _gestor(tmp_path, lambda: reloj["t"], mt5=mt5)
    e = g.ciclo()
    nq, xau = e["mercado"]["NQ"], e["mercado"]["XAU"]
    assert nq["simbolo"] == "USTEC.f" and nq["bid"] == 102.0 and nq["ask"] == 102.1 and abs(nq["spread"] - 0.1) < 1e-9
    assert nq["ultimo"] == 102.0 and nq["max_dia"] == 105.0 and nq["min_dia"] == 99.0
    assert nq["cambio_pct_dia"] == round((102 / 101 - 1) * 100, 3)          # apertura 18:00 ET
    assert nq["cambio_pct_cierre"] == 2.0 and nq["cierre_ref_et"] == "2026-10-27 16:00"   # índices: 16:00 ET
    assert xau["cambio_pct_cierre"] == round((102 / 100.5 - 1) * 100, 3)     # oro y EUR: 17:00 ET
    assert nq["actualizado"] == "2026-10-28 08:00:00" and nq["tick_et"] == "2026-10-28 07:59:58"
    guardado = json.loads((tmp_path / "output" / "gestor" / "estado.json").read_text(encoding="utf-8"))
    assert guardado["mercado"]["ES"]["simbolo"] == "US500.f" and "mercado" in json.loads(
        (tmp_path / "output" / "agente" / "estado.json").read_text(encoding="utf-8"))
    # cada ≥ 60 s: un ciclo a los 30 s no vuelve a leer el MT5; a los 61 s sí
    assert len(mt5.lecturas) == 4
    reloj["t"] += pd.Timedelta(seconds=30)
    g.ciclo()
    assert len(mt5.lecturas) == 4
    reloj["t"] += pd.Timedelta(seconds=31)
    g.ciclo()
    assert len(mt5.lecturas) == 8 and not mt5.enviadas


def test_mercado_roto_no_tumba_el_ciclo(tmp_path):
    g = _gestor(tmp_path, lambda: _ts("2026-10-28 08:00"), mt5=_Mt5(roto={"EURUSD"}))
    e = g.ciclo()
    assert "error" in e["mercado"]["EUR"] and e["mercado"]["NQ"]["cambio_pct_dia"] is not None and e["ultimo_error"] is None
    # un MT5 sin copy_rates_from_pos (como el doble de test_fase2) tampoco
    class SinBarras(_Mt5):
        copy_rates_from_pos = None
    e = _gestor(tmp_path / "otro", lambda: _ts("2026-10-28 08:00"), mt5=SinBarras()).ciclo()
    assert e["agentes"] and all("error" in v for v in e["mercado"].values())


def test_cierre_anterior_salta_fines_de_semana_y_cambio_de_hora():
    c = Gestor._cierre_anterior
    assert c(_ts("2026-11-02 10:00"), "16:00") == _ts("2026-10-30 16:00")    # lunes → viernes (EDT)
    assert c(_ts("2026-11-01 19:00"), "17:00") == _ts("2026-10-30 17:00")    # domingo de cambio de hora → viernes
    assert c(_ts("2026-11-03 16:30"), "16:00") == _ts("2026-11-03 16:00")    # mismo día (EST)
    assert c(_ts("2026-11-03 15:59"), "16:00") == _ts("2026-11-02 16:00")


# ------------------------------------------------------- eventos y revisión --
def test_contexto_trae_eventos_proximos_con_stats_y_la_revision_el_digest(tmp_path):
    _conocimiento(tmp_path)
    cb = _CerebroFalso({"bots": {}, "resumen": "r", "aprendizaje": "a"})
    g = _gestor(tmp_path, lambda: _ts("2026-10-28 07:00"), cerebro=cb)
    g.ciclo()
    assert len(cb.llamadas) == 1                                             # revisión normal (sesión de Londres)
    ctx = cb.llamadas[0]
    ev = {e["evento"]: e for e in ctx["eventos_proximos"]}
    assert set(ev) == {"CPI", "ISM_SRV"}                                     # el BCE solo mueve EUR: ningún bot
    assert ev["CPI"]["en_min"] == 90 and ev["CPI"]["bots"] == ["b1", "b2"]
    assert ev["CPI"]["stats"]["NQ"]["ratio_15m"] == 3.5 and ev["CPI"]["stats"]["NQ"]["p80_15m"] == 0.7
    assert "muestras_15m" not in json.dumps(ctx["eventos_proximos"])
    assert "DIGEST-SINTETICO" in ctx["digest"] and "Medido por Hermes" in ctx["digest"]
    assert set(ctx["estudio_bots"]["b1"]["por_evento"]) == {"CPI"} and ctx["pausa_max_h"] == 6.0
    assert "revision_previa" not in ctx and ctx["mercado"]["NQ"]["simbolo"] == "USTEC.f"


def test_sin_calendario_los_eventos_no_se_dan_por_vacios(tmp_path):
    g = _gestor(tmp_path, lambda: _ts("2026-10-28 07:00"))
    assert g._eventos_proximos(_ts("2026-10-28 07:00")) is None


def test_revision_previa_20_min_antes_una_vez_por_evento(tmp_path):
    _conocimiento(tmp_path)
    reloj = {"t": _ts("2026-10-28 08:05")}
    cb = _CerebroFalso({"bots": {}, "resumen": "r", "aprendizaje": "a"})
    g = _gestor(tmp_path, lambda: reloj["t"], cerebro=cb)
    g.ultima_revision = _ts("2026-10-28 08:00")                             # la normal no toca hasta las 09:00
    g.ciclo()
    assert cb.llamadas == []                                                 # faltan 25 min
    reloj["t"] = _ts("2026-10-28 08:11")
    g.ciclo()
    assert len(cb.llamadas) == 1
    previa = cb.llamadas[0]["revision_previa"]
    assert [p["evento"] for p in previa] == ["CPI"] and previa[0]["bots"] == ["b1", "b2"] and previa[0]["en_min"] == 19
    reloj["t"] = _ts("2026-10-28 08:12")
    g.ciclo()
    assert len(cb.llamadas) == 1                                             # una vez por evento
    assert g.bit.leer(tipo="revision")[-1]["datos"]["previa"] == ["2026-10-28 08:30 CPI"]


def test_revision_previa_solo_si_toca_un_bot_activo(tmp_path):
    _conocimiento(tmp_path)
    cb = _CerebroFalso({"bots": {}, "resumen": "r", "aprendizaje": "a"})
    g = _gestor(tmp_path, lambda: _ts("2026-10-28 08:45"), cerebro=cb)      # el BCE de las 09:00 solo mueve EUR
    g.ultima_revision = _ts("2026-10-28 08:40")
    g.ciclo()
    assert cb.llamadas == []
    g2 = _gestor(tmp_path / "pausados", lambda: _ts("2026-10-28 08:11"), cerebro=cb)
    _conocimiento(tmp_path / "pausados")
    for bid in ("b1", "b2"):
        g2.fijar(bid, _ts("2026-10-28 08:00"), "pausar", "racha", hasta="2026-10-28 18:00:00-04:00")
    g2.ultima_revision = _ts("2026-10-28 08:00")
    g2.ciclo()
    assert cb.llamadas == []                                                 # todos pausados: nada que revisar


# ------------------------------------------------------------ pausar_hasta --
def test_pausar_hasta_aplica_la_pausa_temporal_y_se_levanta_sola(tmp_path):
    _conocimiento(tmp_path)
    reloj = {"t": _ts("2026-10-28 08:11")}
    cb = _CerebroFalso({"bots": {"b1": {"accion": "pausar_hasta", "hasta": "08:45", "razon": "CPI a las 08:30, ratio 3,5"},
                                 "b2": {"accion": "pausar_hasta", "hasta": "07:00", "razon": "hora ya pasada"}},
                        "resumen": "r", "aprendizaje": "a"})
    g = _gestor(tmp_path, lambda: reloj["t"], cerebro=cb)
    g.ciclo()
    c1 = g.control("b1")
    assert c1["pausado"] and c1["por"] == "hermes" and pd.Timestamp(c1["hasta"]) == _ts("2026-10-28 08:45")
    assert "hasta las 08:45 ET" in c1["motivo"] and c1["motivo"].startswith("Claude: ")
    assert not g.control("b2").get("pausado")
    rev = g.bit.leer(tipo="revision")[-1]["datos"]
    assert rev["ignoradas"] and "b2" in rev["ignoradas"][0]
    dec = [d["datos"] for d in g.bit.leer(tipo="decision")]
    assert dec[-1]["accion"] == "pausar" and dec[-1]["bot"] == "b1"        # la interfaz lo narra como "Pausé el bot…"
    reloj["t"] = _ts("2026-10-28 08:46")
    cb.respuesta = None
    g.ciclo()
    c1 = g.control("b1")
    assert not c1["pausado"] and "terminó la pausa temporal" in c1["motivo"]


def test_pausar_hasta_se_acota_y_nunca_acorta_otra_pausa(tmp_path):
    cb = _CerebroFalso({"bots": {"b1": {"accion": "pausar_hasta", "hasta": "17:30", "razon": "x"},
                                 "b2": {"accion": "pausar_hasta", "hasta": "09:00", "razon": "y"}},
                        "resumen": "r", "aprendizaje": "a"})
    g = _gestor(tmp_path, lambda: _ts("2026-10-28 08:11"), cerebro=cb, conocimiento={"pausa_max_h": 6})
    g.fijar("b2", _ts("2026-10-28 08:00"), "pausar", "R medio bajo lo esperado en estrés", hasta=None)   # indefinida
    g.ciclo()
    assert pd.Timestamp(g.control("b1")["hasta"]) == _ts("2026-10-28 14:11")       # 6 h como máximo
    c2 = g.control("b2")
    assert c2["pausado"] and c2["hasta"] is None and "estrés" in c2["motivo"]       # la indefinida queda igual
    # un "pausar" de Claude tampoco acorta la indefinida ni una pausa más larga
    cb.respuesta = {"bots": {"b2": {"accion": "pausar", "razon": "z"}}, "resumen": "r", "aprendizaje": "a"}
    g.ultima_revision = None
    g.ciclo()
    assert g.control("b2")["hasta"] is None and "estrés" in g.control("b2")["motivo"]


def test_acotar_hasta():
    a = _ts("2026-10-28 08:11")
    assert acotar_hasta(a, "08:45") == _ts("2026-10-28 08:45")
    assert acotar_hasta(a, "8:45") == _ts("2026-10-28 08:45")
    assert acotar_hasta(a, "17:30", 6) == _ts("2026-10-28 14:11")
    assert acotar_hasta(_ts("2026-10-28 16:00"), "19:00", 6) == _ts("2026-10-28 18:00")   # mismo día operativo
    assert acotar_hasta(_ts("2026-10-28 23:00"), "01:30", 6) == _ts("2026-10-29 01:30")   # pasada la medianoche
    assert acotar_hasta(_ts("2026-10-28 17:50"), "18:30", 6) == _ts("2026-10-28 18:00")
    assert acotar_hasta(a, "2026-10-28 09:00") == _ts("2026-10-28 09:00")
    for malo in ("07:00", "25:00", "08:61", "", None, "mañana", "08:11"):
        assert acotar_hasta(a, malo) is None, malo
    assert acotar_hasta(pd.Timestamp("2026-10-28 08:11"), "09:00") == _ts("2026-10-28 09:00")   # sin zona = ET


# ---------------------------------------------------------------- cerebro --
class _Claude:
    """Ejecutor con la firma de cerebro_cli.preguntar (v2.0: Claude Code, sin API)."""

    def __init__(self, guion):
        self.guion, self.llamadas = list(guion), []

    def __call__(self, texto, sistema, **kw):
        self.llamadas.append({"texto": texto, "sistema": sistema, **kw})
        return Respuesta(texto=self.guion.pop(0), ok=True, usage={"input_tokens": 10, "output_tokens": 5})


def test_cerebro_revisar_bots_normaliza_pausar_hasta_y_arma_el_prompt(tmp_path):
    _conocimiento(tmp_path)
    js = json.dumps({"bots": {"b1": {"accion": "pausar_hasta", "hasta": "09:00", "razon": "CPI"},
                              "b2": {"accion": "pausar_hasta", "hasta": "16:30", "razon": "lejos"},
                              "b3": {"accion": "pausar_hasta", "hasta": "25:00", "razon": "mala"},
                              "b4": {"accion": "PAUSAR_HASTA", "razon": "sin hora"},
                              "b5": "no es un objeto"}, "resumen": "r", "aprendizaje": "a"})
    cl = _Claude([js])
    cb = Cerebro({"activo": True, "raiz_conocimiento": str(tmp_path)}, cliente=cl)
    ctx = {"hora_et": "2026-10-28 08:11:00-04:00", "bots": {"b1": {}}, "digest": "DIGEST-DEL-GESTOR",
           "eventos_proximos": [{"evento": "CPI", "en_min": 19}], "estudio_bots": {"b1": {"dias_evento_alto": {"n": 25}}},
           "revision_previa": [{"evento": "CPI", "en_min": 19, "bots": ["b1"]}], "pausa_max_h": 6}
    r = cb.revisar_bots("2026-10-28", ctx)
    assert r["bots"]["b1"] == {"accion": "pausar_hasta", "multiplicador": 1.0, "razon": "CPI", "hasta": "09:00"}
    assert r["bots"]["b2"]["hasta"] == "14:11"                                # acotada a 6 h
    assert r["bots"]["b3"]["accion"] == "continuar" and "sin hora válida" in r["bots"]["b3"]["razon"]
    assert r["bots"]["b4"]["accion"] == "continuar" and "b5" not in r["bots"]
    txt = cl.llamadas[0]["texto"]
    assert txt.count("DIGEST-DEL-GESTOR") == 1 and "EVENTOS PRÓXIMOS" in txt and "REVISIÓN PREVIA" in txt
    assert "DÍAS CON DATO ALTO" in txt and "pausar_hasta" in txt and "prudencia estadística" in txt
    estado = txt.split("EVENTOS PRÓXIMOS")[0]
    assert "revision_previa" not in estado and "estudio_bots" not in estado
    assert "prudencia estadística" in cl.llamadas[0]["sistema"]


def test_cerebro_lee_el_digest_en_lectura_briefing_y_auditoria_pero_no_en_el_veto(tmp_path):
    _conocimiento(tmp_path)
    lect = json.dumps({"sesgo": "neutral", "confianza": 0.5, "permitir_entradas": True, "cerrar": [], "razon": "x"})
    brief = json.dumps({"eventos": [], "evitar": [], "sesgo": "neutral", "resumen": "nada"})
    veto = json.dumps({"accion": "continuar", "razon": "ok"})
    cl = _Claude([lect, brief, "auditoría", veto, json.dumps({"bots": {}, "resumen": "r", "aprendizaje": "a"})])
    cb = Cerebro({"activo": True, "raiz_conocimiento": str(tmp_path), "digest_max": 3000}, cliente=cl)
    assert cb.lectura("2026-10-28", {"precio": 1}) is not None
    assert cb.briefing("2026-10-28", "ny", "09:30", {}) is not None
    assert cb.auditoria_bots("2026-10-28", "INFORME") == "auditoría"
    assert cb.segunda_opinion("2026-10-28", {"senal": 1}, {}, []) is not None
    assert cb.revisar_bots("2026-10-28", {"hora_et": "2026-10-28 08:11:00-04:00"}) is not None   # sin digest: lo lee
    lectura, briefing, auditoria, veto_txt, revision = (x["texto"] for x in cl.llamadas)
    for t in (lectura, briefing, auditoria, revision):
        assert "DIGEST-SINTETICO" in t and "Medido por Hermes" in t
    assert "DIGEST-SINTETICO" not in veto_txt and "CONOCIMIENTO" not in veto_txt
    assert "CPI" in auditoria and "IPC de EE. UU." in auditoria                # eventos del día operativo con lo medido
    assert "CALENDARIO DEL REPO" in briefing and "Contrasta" in briefing


def test_cerebro_desde_config_toma_conocimiento():
    c = SimpleNamespace(raw={"cerebro": {"activo": False}, "conocimiento": {"digest_max": 1234, "pausa_max_h": 3}})
    cb = cerebro_desde_config(c)
    assert cb.digest_max == 1234 and cb.pausa_max_h == 3.0
    cb = cerebro_desde_config(SimpleNamespace(raw={"cerebro": {"activo": False}}))
    assert cb.digest_max == 5000 and cb.pausa_max_h == 6.0
