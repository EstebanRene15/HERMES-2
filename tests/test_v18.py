"""v1.8: sesiones en vivo (Asia / Londres / NY), día operativo 18:00→18:00, cerebro con presupuesto, lectura y briefing."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.ejecucion import agente as A  # noqa: E402
from hermes.ejecucion import cerebro as CB  # noqa: E402
from hermes.ejecucion import seleccion as S  # noqa: E402
from hermes.ejecucion.broker import BrokerSimulado, Posicion  # noqa: E402
from hermes.ejecucion.cerebro import Cerebro, costo_usd, leer_gasto, registrar_gasto  # noqa: E402
from hermes.ejecucion.cerebro_cli import Respuesta  # noqa: E402
from hermes.ejecucion.cli import celdas_de_cartera  # noqa: E402
from hermes.ejecucion.guardia import Contexto, Guardia, Limites  # noqa: E402
from hermes.ejecucion.journal import Journal, fecha_operativa  # noqa: E402

ET = "America/New_York"
SESIONES = {"asia": ("18:00", "02:30", "02:55"), "londres": ("03:00", "09:00", "09:25"), "ny": ("09:30", "15:30", "15:55")}


def _t(h: str) -> pd.Timestamp:
    return pd.Timestamp(h, tz=ET)


# ------------------------------------------------------------------ reloj --
def test_sesiones_y_dia_operativo():
    assert D.sesion_de(_t("2026-10-27 19:17")) == "asia"
    assert D.sesion_de(_t("2026-10-28 02:59")) == "asia"
    assert D.sesion_de(_t("2026-10-28 03:00")) == "londres"
    assert D.sesion_de(_t("2026-10-28 09:30")) == "ny"
    assert D.sesion_de(_t("2026-10-28 16:30")) is None
    assert D.inicio_sesion(_t("2026-10-28 01:10"), "asia") == _t("2026-10-27 18:00")
    assert D.inicio_dia_operativo(_t("2026-10-28 10:00")) == _t("2026-10-27 18:00")
    assert D.inicio_dia_operativo(_t("2026-10-28 18:05")) == _t("2026-10-28 18:00")
    assert fecha_operativa(_t("2026-10-27 19:00")) == "2026-10-28" and fecha_operativa(_t("2026-10-28 15:00")) == "2026-10-28"
    assert D.etiqueta_fase(_t("2026-10-28 08:20")) == "preapertura NY"
    assert D.etiqueta_fase(_t("2026-10-28 02:15")) == "preapertura Londres"
    assert D.ventana_equivalente("londres") == ("09:30", "15:59") and D.desfase_sesion("ny") == 0


# ---------------------------------------------------------------- guardia --
def _g(tmp_path, **kw):
    base = dict(kill_switch=tmp_path / "K", pausa=tmp_path / "P", sesiones=SESIONES, max_operaciones_sesion=2,
                max_operaciones_dia=10)
    base.update(kw)
    return Guardia(Limites(**base))


def _c(h, ses, **kw):
    base = dict(hora=_t(h), modo="tuberia", hay_senal=True, volumen_pedido=1.0, spread_ticks=1.0, sesion=ses)
    base.update(kw)
    return Contexto(**base)


def test_guardia_por_sesion(tmp_path):
    g = _g(tmp_path)
    assert g.evaluar(_c("2026-10-27 19:30", "asia")).accion == "operar"
    assert g.evaluar(_c("2026-10-28 01:00", "asia")).accion == "operar"             # cruza medianoche
    d = g.evaluar(_c("2026-10-28 02:40", "asia"))
    assert d.accion == "bloquear" and any("ventana de entradas de asia" in m for m in d.motivos)
    assert g.evaluar(_c("2026-10-28 02:56", "asia")).accion == "cerrar_todo"
    assert g.evaluar(_c("2026-10-28 03:10", "asia")).accion == "cerrar_todo"         # fuera de su sesión
    assert g.evaluar(_c("2026-10-28 08:15", "londres")).accion == "operar"          # preapertura NY
    assert g.evaluar(_c("2026-10-28 15:56", "ny")).accion == "cerrar_todo"
    d = g.evaluar(_c("2026-10-28 10:00", "ny", operaciones_sesion=2))
    assert any("tope de operaciones de la sesión ny" in m for m in d.motivos)


def test_perdida_diaria_bloquea_hasta_el_proximo_dia_operativo(tmp_path):
    g = _g(tmp_path, max_perdida_diaria_usd=100.0)
    assert g.evaluar(_c("2026-10-28 04:00", "londres", pnl_dia=-120.0)).accion == "cerrar_todo"
    assert g.bloqueado_hasta == _t("2026-10-28 18:00")
    assert any("día bloqueado" in m for m in g.evaluar(_c("2026-10-28 10:00", "ny")).motivos)
    assert g.evaluar(_c("2026-10-28 19:00", "asia")).accion == "operar"


def test_sin_sesion_en_contexto_conserva_la_ventana_unica(tmp_path):
    g = _g(tmp_path)
    assert g.evaluar(_c("2026-10-28 10:00", None)).accion == "operar"
    assert g.evaluar(_c("2026-10-28 19:00", None)).accion == "cerrar_todo"            # cierre forzado 15:55 de siempre
    assert any("fuera de la ventana" in m for m in g.evaluar(_c("2026-10-28 09:00", None)).motivos)


def test_config_trae_tres_sesiones():
    lim = Limites.desde_config(cfg().agente)
    assert set(lim.sesiones) == {"asia", "londres", "ny"} and lim.max_operaciones_sesion == 4


# --------------------------------------------------------------- selección --
def _celda(est, con, ses, exp=0.02, exp_e=0.01, n=400):
    return S.Celda(con, "reglas", est, n, exp, exp_e, 1.0, 1.0, "NO PASA", {}, "x", sesion=ses)


def test_seleccion_por_sesion():
    cs = [_celda("vwap_pullback", "MNQ", "ny"), _celda("opening_range_5m", "MNQ", "londres"),
          _celda("opening_range_5m", "MES", "asia", exp=-0.1)]
    el, _ = S.seleccionar(cs, sesion="londres")
    assert set(el) == {"MNQ"} and el["MNQ"].sesion == "londres"
    el, _ = S.seleccionar(cs, sesion="asia")
    assert el == {}                                                     # sin candidata: no opera esa sesión
    el, _ = S.seleccionar(cs)
    assert el["MNQ"].estrategia == "vwap_pullback"                       # por defecto NY, como antes


def test_cartera_explicita_con_sesion():
    out, _ = celdas_de_cartera(cfg(), "vwap_pullback:MNQ, opening_range_5m:MNQ@londres")
    assert [o[5] for o in out] == ["ny", "londres"]


# ------------------------------------------------------------ cerebro: gasto --
def _usage(i=1000, o=500, cr=0, cw=0, busquedas=0):
    return SimpleNamespace(input_tokens=i, output_tokens=o, cache_read_input_tokens=cr, cache_creation_input_tokens=cw,
                           server_tool_use=SimpleNamespace(web_search_requests=busquedas))


def test_costo_y_registro(tmp_path):
    assert abs(costo_usd("claude-opus-5-5", _usage()) - (1000 * 4 + 500 * 20) / 1e6) < 1e-12
    assert abs(costo_usd("claude-opus-5-5", _usage(0, 0, busquedas=3)) - 0.03) < 1e-12
    p = tmp_path / "g.json"
    registrar_gasto("claude-opus-5-5", _usage(), "lectura", p)
    registrar_gasto("claude-opus-5-5", _usage(), "orbe", p)
    g = leer_gasto(p)
    assert g["llamadas"] == 2 and abs(g["total_usd"] - 0.028) < 1e-9 and set(g["por_origen"]) == {"lectura", "orbe"}


def test_presupuesto_corta_lecturas_antes_que_vetos(tmp_path):
    p = tmp_path / "g.json"
    cb = Cerebro({"activo": True, "presupuesto_usd_dia": 1.0, "presupuesto_usd_total": 100.0, "gasto_path": str(p)},
                 cliente=object())
    assert cb.presupuesto_ok("lectura")
    registrar_gasto("claude-opus-5-5", _usage(i=0, o=45_000), "lectura", p)        # 0,90 USD
    assert not cb.presupuesto_ok("lectura") and cb.presupuesto_ok("veto")
    registrar_gasto("claude-opus-5-5", _usage(i=0, o=6_000), "veto", p)             # 1,02 USD
    assert not cb.presupuesto_ok("veto")


class _ClaudeFalso:
    """Ejecutor con la firma de cerebro_cli.preguntar; guion de textos (v2.0: Claude Code, sin API)."""

    def __init__(self, guion):
        self.guion, self.llamadas = list(guion), []

    def __call__(self, texto, sistema, **kw):
        self.llamadas.append({"texto": texto, "sistema": sistema, **kw})
        return Respuesta(texto=self.guion.pop(0), ok=True, usage={"input_tokens": 100, "output_tokens": 50})


def test_lectura_normaliza_y_respeta_poderes(tmp_path):
    js = json.dumps({"sesgo": "bajista", "confianza": 0.7, "permitir_entradas": False, "cerrar": [42, "x"],
                     "razon": "CPI en 8 min", "lectura": "...", "vigilar": "spread"})
    cb = Cerebro({"activo": True, "gasto_path": str(tmp_path / "g.json")}, cliente=_ClaudeFalso([js]))
    r = cb.lectura("2026-10-28", {"precio": 1})
    assert r["permitir_entradas"] is False and r["cerrar"] == [42] and r["sesgo"] == "bajista" and r["tokens"] == [100, 50]
    assert leer_gasto(tmp_path / "g.json")["llamadas"] == 0          # Claude Code (plan Max) no suma gasto en USD
    cb2 = Cerebro({"activo": True, "puede_bloquear": False, "puede_cerrar": False, "gasto_path": str(tmp_path / "h.json")},
                  cliente=_ClaudeFalso([js]))
    r2 = cb2.lectura("2026-10-28", {})
    assert r2["permitir_entradas"] is True and r2["cerrar"] == []


def test_briefing_usa_la_web_de_claude_code_y_filtra_ventanas(tmp_path):
    """Antes (API): pause_turn de web_search. Ahora: WebSearch/WebFetch de Claude Code en una sola llamada."""
    js = json.dumps({"eventos": [{"hora_et": "08:30", "evento": "CPI", "impacto": "alto"}],
                     "evitar": [{"desde": "08:20", "hasta": "08:40", "motivo": "CPI"}, {"desde": "mañana", "hasta": "x"}],
                     "sesgo": "neutral", "resumen": "CPI a las 08:30 ET."})
    cl = _ClaudeFalso(["Encontré esto:\n" + js])
    cb = Cerebro({"activo": True, "gasto_path": str(tmp_path / "g.json")}, cliente=cl)
    r = cb.briefing("2026-10-28", "londres", "03:00 ET", {})
    assert len(cl.llamadas) == 1 and cl.llamadas[0]["herramientas"] == ["WebSearch", "WebFetch"]
    assert cl.llamadas[0]["permitidas"] == ["WebSearch", "WebFetch"] and cl.llamadas[0]["effort"] == "medium"
    assert r["evitar"] == [{"desde": "08:20", "hasta": "08:40", "motivo": "CPI"}] and r["eventos"][0]["evento"] == "CPI"
    assert Cerebro({"activo": True, "briefing": False}, cliente=cl).briefing("2026-10-28", "ny", "09:30", {}) is None


def test_briefing_encuentra_el_json_entre_llaves_y_fuentes(tmp_path):
    """Claude Code con WebSearch responde con texto, el bloque ```json y una sección de fuentes; puede haber llaves sueltas."""
    js = json.dumps({"eventos": [], "evitar": [{"desde": "13:50", "hasta": "14:40", "motivo": "FOMC"}], "sesgo": "neutral",
                     "resumen": "FOMC a las 14:00 ET (Kiplinger)."})
    texto = "Revisé {el calendario} y {noticias}.\n```json\n" + js + "\n```\n\nSources:\n- [Kiplinger](https://www.kiplinger.com) {x}"
    r = Cerebro({"activo": True, "gasto_path": str(tmp_path / "g.json")}, cliente=_ClaudeFalso([texto])).briefing("d", "asia", "21:00 ET", {})
    assert r["evitar"] == [{"desde": "13:50", "hasta": "14:40", "motivo": "FOMC"}] and "Kiplinger" in r["resumen"]
    assert Cerebro({"activo": True}, cliente=_ClaudeFalso(["No encontré nada fiable."])).briefing("d", "asia", "x", {}) is None


# ------------------------------------------------------------ cartera viva --
class _BrokerFalso:
    def __init__(self, posiciones):
        self._p, self.cerradas = posiciones, []

    def cerrar(self, p, motivo):
        self.cerradas.append((p.ticket, motivo))
        return SimpleNamespace(ok=True, precio=p.precio, mensaje="ok")


def _cartera(tmp_path, broker):
    g = Guardia(Limites(kill_switch=tmp_path / "K", pausa=tmp_path / "P", sesiones=SESIONES))
    return A.Cartera(broker, [], g, Journal(tmp_path / "j"), tmp_path / "estado.json")


def test_lectura_del_cerebro_cierra_solo_los_tickets_pedidos(tmp_path):
    h = _t("2026-10-28 04:00")
    pos = [Posicion(42, "USTEC.f", 1, 0.1, 100.0, 90.0, 130.0, h), Posicion(43, "USTEC.f", -1, 0.1, 100.0, 110.0, 70.0, h)]
    br = _BrokerFalso(pos)
    cart = _cartera(tmp_path, br)
    q = A.Cuadro(SimpleNamespace(), pos, [])
    cart._resultados.put(("lectura", {"sesgo": "bajista", "permitir_entradas": False, "cerrar": [42], "razon": "dato"}))
    cart._consumir_cerebro(h, q)
    assert br.cerradas == [(42, "cerebro")] and cart.lectura["permitir_entradas"] is False
    assert pd.Timestamp(cart.lectura["vigente_hasta"]) > h


def test_ventana_evitar_del_briefing_bloquea_entradas(tmp_path):
    cart = _cartera(tmp_path, _BrokerFalso([]))
    cart.briefing = {"evitar": [{"desde": "08:20", "hasta": "08:40", "motivo": "CPI"}], "modelo": "m"}
    lec = cart._lectura_efectiva(_t("2026-10-28 08:30"))
    assert lec["permitir_entradas"] is False and "CPI" in lec["razon"]
    assert cart._lectura_efectiva(_t("2026-10-28 09:00")) is None


def test_agente_de_londres_corre_con_reloj_desplazado(tmp_path):
    c = cfg()
    raw = D.filtrar_rth(D.sintetico(n_dias=40, seed=11))[["open", "high", "low", "close", "volume"]]
    raw = raw.set_axis(raw.index - pd.Timedelta(minutes=390))             # 09:30 → 03:00: datos en horario de Londres
    br = BrokerSimulado(raw, cursor=len(raw) - 391, simbolo="US500", balance_inicial=100_000.0)
    g = Guardia(Limites(kill_switch=tmp_path / "K", pausa=tmp_path / "P", sesiones=SESIONES,
                        riesgo_por_operacion_usd=250, max_perdida_diaria_usd=1000, max_perdida_total_usd=5000))
    j = Journal(tmp_path / "agente")
    ag = A.construir(c, br, "opening_range", "MES", "tuberia", barras_historia=2500, reloj=lambda: br.ahora,
                     guardia=g, journal=j, sesion="londres", cerebro=False)
    ag.cerebro = None
    cart = A.Cartera(br, [ag], g, j, tmp_path / "estado.json", "tuberia", reloj=lambda: br.ahora)
    r = cart.replay()[0]
    assert r["ciclos"] > 300 and "[londres]" in ag.nombre
    ev = Journal.leer(r["carpeta"], "eventos.jsonl")
    assert any(e["tipo"] == "inicio_sesion" and e.get("sesion") == "londres" for e in ev)
    senales = [e for e in ev if e["tipo"] == "senal"]
    assert all(e["guardia"] in ("operar", "bloquear") for e in senales)
    assert br.posiciones() == []                                          # nada pasa de Londres a NY
    e = json.loads((tmp_path / "estado.json").read_text(encoding="utf-8"))
    assert e["agentes"][0]["sesion"] == "londres"


def test_gasto_aislado_en_pruebas():
    assert "pytest" in str(CB.GASTO_PATH) or "tmp" in str(CB.GASTO_PATH).lower()
