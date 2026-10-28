"""v1.7: sesiones (Fase 1d), cerebro (Claude como segunda cabeza; desde v2.0 por Claude Code), voz, orbe con agente
externo, auto-mejora."""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import autoinvestigacion as AI  # noqa: E402
from hermes import sesiones as SE  # noqa: E402
from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.ejecucion import agente as A  # noqa: E402
from hermes.ejecucion import orbe as O  # noqa: E402
from hermes.ejecucion.broker import BrokerSimulado  # noqa: E402
from hermes.ejecucion.cerebro import Cerebro  # noqa: E402
from hermes.ejecucion.cerebro_cli import Respuesta  # noqa: E402
from hermes.ejecucion.guardia import Guardia, Limites  # noqa: E402
from hermes.ejecucion.journal import Journal  # noqa: E402
from hermes.ejecucion.voz import normalizar  # noqa: E402

ET = "America/New_York"


# ---------------------------------------------------------------- sesiones --
def _globex(n_dias=6, seed=1):
    """Barras de 1 min las 23 h (18:00 → 16:59 ET) con un índice continuo."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2021-03-01 18:00", periods=n_dias * 23 * 60, freq="1min", tz=ET)
    idx = idx[(idx.hour != 17)]
    p = 4000 + np.cumsum(rng.normal(0, 0.5, len(idx)))
    return pd.DataFrame({"open": p, "high": p + 0.5, "low": p - 0.5, "close": p, "volume": 10.0}, index=idx)


def test_desplazar_sesion_pone_la_sesion_en_0930_y_en_una_fecha():
    b = _globex()
    asia, vent = D.desplazar_sesion(b, "asia")
    assert vent == ("09:30", "18:29")
    s = D.filtrar_rth(asia, *vent)
    assert s.index.min().strftime("%H:%M") == "09:30"
    # cada sesión desplazada cae en una sola fecha y empieza a las 09:30 de esa fecha
    primera = s[s.index.date == s.index[0].date()]
    assert primera.index[0].strftime("%H:%M") == "09:30" and len(primera) >= 500
    lon, vent2 = D.desplazar_sesion(b, "londres")
    assert vent2 == ("09:30", "15:59")
    assert D.filtrar_rth(lon, *vent2).index[0].strftime("%H:%M") == "09:30"


def test_preparar_sesion_cache_y_ny_equivale_a_preparar(tmp_path):
    b = _globex()
    df = b.reset_index().rename(columns={"index": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    p = tmp_path / "mes_1m.parquet"
    df.to_parquet(p)
    a1 = D.preparar_sesion(p, [], tmp_path / "cache", sesion="asia")
    a2 = D.preparar_sesion(p, [], tmp_path / "cache", sesion="asia")      # desde caché
    assert len(a1) == len(a2) and "vwap" in a1 and "or_high" in a1
    ny = D.preparar_sesion(p, [], tmp_path / "cache", sesion="ny")
    assert ny.index[0].strftime("%H:%M") == "09:30" and len(ny) < len(a1)


def test_sesiones_tablas_y_etiquetas():
    b = _globex(40)      # ≥ 200 barras por celda hora × día de la semana
    hd, fs = SE.tablas("MES", b, 0.25, 1.99)
    assert set(fs.sesion) >= {"asia", "londres", "ny"}
    assert (fs.n_barras > 0).all() and (fs.rango_sesion_ticks > 0).all()
    assert {"abs_ret_ticks", "share_gt_costo", "t_ret"} <= set(hd.columns) and hd.hora_et.between(0, 23).all()
    assert list(SE.etiqueta_sesion(np.array([18 * 60, 3 * 60, 9 * 60 + 30, 17 * 60]))) == ["asia", "londres", "ny", "otro"]


def test_sesiones_archivadas_todas_no_pasan():
    for s in ("londres", "asia"):
        p = Path(__file__).resolve().parent.parent / "output" / f"sesion_{s}_piloto" / "veredictos.csv"
        if not p.exists():
            pytest.skip("sin corrida archivada")
        v = pd.read_csv(p)
        assert len(v) == 8 and (v.veredicto == "NO PASA").all()


# ----------------------------------------------------------------- cerebro --
class _ClaudeFalso:
    """Ejecutor con la firma de cerebro_cli.preguntar (v2.0: el cerebro es Claude Code, sin API)."""

    def __init__(self, texto, ok=True):
        self.texto, self.ok, self.llamadas = texto, ok, []

    def __call__(self, texto, sistema, **kw):
        self.llamadas.append({"texto": texto, "sistema": sistema, **kw})
        if not self.ok:
            return Respuesta(error="error_during_execution: la CLI falló")
        return Respuesta(texto=self.texto, ok=True, usage={"input_tokens": 10, "output_tokens": 5})


def test_cerebro_inactivo_o_sin_cli_devuelve_none(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert Cerebro({"activo": False}).segunda_opinion("2026-10-27", {}, {}, []) is None
    assert Cerebro({"activo": True}).segunda_opinion("2026-10-27", {}, {}, []) is None      # conftest: sin CLI
    assert Cerebro({"activo": False}, cliente=_ClaudeFalso("{}")).segunda_opinion("d", {}, {}, []) is None


def test_cerebro_veta_y_respeta_el_cupo():
    cl = _ClaudeFalso('{"accion": "pausar", "razon": "spread muy ancho"}')
    cb = Cerebro({"activo": True, "max_llamadas_dia": 1}, cliente=cl)
    op = cb.segunda_opinion("2026-10-27", {"id": "X"}, {"pnl_dia": 0}, ["10:00 ET → CONTINUAR"])
    assert op.accion == "pausar" and "spread" in op.razon and op.tokens_in == 10
    assert cl.llamadas[0]["modelo"] == "claude-opus-5-5" and not cl.llamadas[0].get("herramientas")   # veto sin herramientas
    assert cb.segunda_opinion("2026-10-27", {}, {}, []) is None                         # cupo agotado
    assert Cerebro({"activo": True}, cliente=_ClaudeFalso("no es json")).segunda_opinion("d", {}, {}, []) is None
    assert Cerebro({"activo": True}, cliente=_ClaudeFalso("x", ok=False)).segunda_opinion("d", {}, {}, []) is None


def test_cerebro_auditoria_escribe_md_y_propuesta(tmp_path, monkeypatch):
    monkeypatch.setattr("hermes.ejecucion.cerebro.RAIZ", tmp_path)
    carpeta = tmp_path / "2026-10-27"
    carpeta.mkdir()
    (carpeta / "trades.jsonl").write_text('{"pnl_neto": -3.0, "slippage_pts": 0.5}\n', encoding="utf-8")
    cb = Cerebro({"activo": True}, cliente=_ClaudeFalso("## Qué pasó\n1 trade.\n## Propuestas\n- nada"))
    p = cb.auditoria_diaria(carpeta, {"pnl_dia": -3.0})
    assert p.exists() and "Qué pasó" in p.read_text(encoding="utf-8")
    assert (tmp_path / "state" / "propuestas" / "2026-10-27.md").exists()


def _agente(tmp_path, modo, cerebro=None):
    c = cfg()
    raw = D.filtrar_rth(D.sintetico(n_dias=40, seed=11))[["open", "high", "low", "close", "volume"]]
    br = BrokerSimulado(raw, cursor=len(raw) - 391, simbolo="US500.f", balance_inicial=100_000.0)
    # el simulado es un MES de 5 USD/pt con lote mínimo 1: con 25 USD de riesgo el volumen redondea a 0 (eso lo cubre
    # test_ejecucion); acá interesa el veto del cerebro, así que el riesgo se deja en 250
    g = Guardia(Limites(kill_switch=tmp_path / "K", pausa=tmp_path / "P", riesgo_por_operacion_usd=250, max_perdida_diaria_usd=1000,
                        max_perdida_total_usd=5000, balance_referencia=100_000))
    j = Journal(tmp_path / "agente")
    ag = A.construir(c, br, "opening_range", "MES", modo, barras_historia=2500, reloj=lambda: br.ahora, guardia=g, journal=j,
                     cerebro=cerebro)
    ag.vigilante.lim = g.lim
    return ag, br, A.Cartera(br, [ag], g, j, tmp_path / "estado.json", modo, reloj=lambda: br.ahora)


def test_agente_con_cerebro_que_veta_no_envia_y_lo_registra(tmp_path, monkeypatch):
    monkeypatch.setattr("hermes.ejecucion.cerebro.RAIZ", tmp_path)      # la auditoría de prueba no escribe en state/
    cb = Cerebro({"activo": True, "max_llamadas_dia": 100}, cliente=_ClaudeFalso('{"accion":"pausar","razon":"veto de prueba"}'))
    ag, br, cart = _agente(tmp_path, "tuberia", cerebro=cb)
    r = cart.replay()[0]
    assert r["ordenes"] == 0 and r["bloqueadas"] >= 1
    ev = Journal.leer(r["carpeta"], "eventos.jsonl")
    assert any(e["tipo"] == "cerebro" and e["accion"] == "pausar" for e in ev)


def test_agente_con_cerebro_que_continua_envia(tmp_path, monkeypatch):
    monkeypatch.setattr("hermes.ejecucion.cerebro.RAIZ", tmp_path)
    cb = Cerebro({"activo": True, "max_llamadas_dia": 100}, cliente=_ClaudeFalso('{"accion":"continuar","razon":"ok"}'))
    ag, br, cart = _agente(tmp_path, "tuberia", cerebro=cb)
    r = cart.replay()[0]
    assert r["ordenes"] >= 1


# ------------------------------------------------------------------- voz --
def test_normalizar_comandos_de_voz():
    assert normalizar("como va") == "estado" and normalizar("porque no opera hoy") == "por qué no opera"
    assert normalizar("iniciar tuberia") == "iniciar tuberia" and normalizar("cerrar todo") == "kill"
    assert normalizar("qué opinas del mercado") == "qué opinas del mercado"


# ------------------------------------------------------------------ orbe --
def test_orbe_reconoce_agente_externo_por_estado_fresco(tmp_path):
    est = tmp_path / "estado.json"
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P", estado_path=est)
    assert not acc.corriendo()
    est.write_text(json.dumps({"escrito_epoch": time.time(), "pid": 1, "modo": "tuberia"}), encoding="utf-8")
    assert acc.corriendo() and "Ya hay un agente" in acc.iniciar()
    est.write_text(json.dumps({"escrito_epoch": time.time() - 1000}), encoding="utf-8")
    assert not acc.corriendo()


# ---------------------------------------------------------- auto-mejora --
def test_generar_mutaciones_vecinas_no_probadas_y_tope():
    c = cfg()
    props = AI.generar_mutaciones(c, max_variantes=1000, ya_probadas=set())
    assert props and all(p["estrategia"] in c.nombres_estrategias() for p in props)
    assert not any(c.estrategias[p["estrategia"]].get("requiere_tramo") for p in props)       # rondas 3-4 no se afinan
    g = c.grilla("opening_range")
    rr = [p for p in props if p["estrategia"] == "opening_range" and p["parametro"] == "rr"]
    assert {p["valor"] for p in rr} == {min(g["rr"]) - 0.5, max(g["rr"]) + 0.5}
    pocas = AI.generar_mutaciones(c, max_variantes=5, ya_probadas=set())
    assert sum(p["variantes"] for p in pocas) <= 5
    ya = {(p["estrategia"], f"{p['parametro']}={p['valor']}") for p in props}
    assert AI.generar_mutaciones(c, 1000, ya) == []


def test_auditoria_tuberia_y_ciclo_sin_pilotos(tmp_path, monkeypatch):
    monkeypatch.setattr(AI, "RAIZ", tmp_path)
    d = tmp_path / "output" / "agente" / "2026-10-27"
    d.mkdir(parents=True)
    (d / "trades.jsonl").write_text('{"pnl_neto": 4.0, "slippage_pts": 0.25, "r_multiplo": 0.5, "motivo_salida": "objetivo", "modo": "tuberia"}\n'
                                     '{"pnl_neto": -6.0, "slippage_pts": 0.75, "r_multiplo": -1.0, "motivo_salida": "stop", "modo": "tuberia"}\n', encoding="utf-8")
    (d / "eventos.jsonl").write_text('{"tipo": "senal", "guardia": "bloquear", "motivos": ["spread 20.0 ticks > máx 16.0"]}\n'
                                      '{"tipo": "senal", "guardia": "operar", "motivos": []}\n{"tipo": "orden", "ok": true}\n', encoding="utf-8")
    (d / "vigilia.jsonl").write_text('{"observaciones": [{"nivel": "alerta", "tema": "datos"}]}\n', encoding="utf-8")
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "edge-log.md").write_text("# log\n", encoding="utf-8")
    a = AI.auditoria_tuberia(tmp_path / "output" / "agente")
    assert a["n_trades"] == 2 and a["pnl_total"] == -2.0 and a["slippage_pts_medio"] == 0.5 and a["bloqueos"] == {"spread 20.0 ticks > máx 16.0": 1}
    assert a["alertas"] == {"datos": 1} and a["ordenes_ok"] == 1 and a["senales"] == 2
    inf = AI.ciclo(cfg(), correr_pilotos=False, raiz_out=tmp_path / "mejora")
    out = tmp_path / "mejora" / inf["fecha"]
    assert (out / "informe.md").exists() and (out / "auditoria_tuberia.md").exists()
    assert inf["tuberia"]["n_trades"] == 2 and inf["mutaciones"] and "MNQ" in inf["seleccion"]
    assert (tmp_path / "state" / "mejoras.md").exists()
    assert "mutación:" not in (tmp_path / "state" / "edge-log.md").read_text(encoding="utf-8")   # sin pilotos no se pre-registra


def test_config_v17():
    r = cfg().raw
    assert r["orbe"]["claude"] is True and r["cerebro"]["activo"] is True and r["cerebro"]["modelo"] == "claude-opus-5-5"
    assert r["voz"]["activa"] is True and r["voz"]["palabra"] == "hermes"
