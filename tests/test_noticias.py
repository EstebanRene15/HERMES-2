"""Fase 3 (noticias): precio en un instante, persistencia, H23 (ΔR después de las 13:45), H24 (entrada retrasada),
H27 (señal de reacción), ventana planeada de E3, el holdout solo para candidatas, H18 con salida de FOMC y el bot que
le pasa los días de FOMC."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import conocimiento as K  # noqa: E402
from hermes.bots.bot import Bot, ConfigBot  # noqa: E402
from hermes.multiactivo import estrategias as E  # noqa: E402
from hermes.multiactivo import noticias as N  # noqa: E402

ET = "America/New_York"
COLS = "fecha,hora_et,evento,pais,impacto,instrumentos,nombre,fuente,verificacion,nota\n"


def _barras(inicio: str, n: int, paso: str, precio=None) -> pd.DataFrame:
    idx = pd.date_range(inicio, periods=n, freq=paso, tz=ET)
    p = np.asarray(precio if precio is not None else np.arange(n, dtype=float) + 100.0)
    return pd.DataFrame({"open": p, "high": p + 0.5, "low": p - 0.5, "close": p + 0.25, "volume": 1.0, "spread": 0.01},
                        index=idx)


def _calendario(tmp_path: Path, filas: list[str]) -> Path:
    p = tmp_path / "eventos_macro.csv"
    p.write_text(COLS + "\n".join(filas) + "\n", encoding="utf-8")
    return p


def test_precio_en_un_instante_1m_y_m15():
    m1 = _barras("2021-03-01 08:00", 120, "1min")
    t = pd.DatetimeIndex([pd.Timestamp("2021-03-01 08:30", tz=ET)])
    paso, tol = N.resolucion(m1)
    assert paso == pd.Timedelta(minutes=1)
    assert N.precios_en(m1, t, paso, tol)[0] == m1.loc[pd.Timestamp("2021-03-01 08:29", tz=ET), "close"]  # minuto cerrado
    m15 = _barras("2021-03-01 00:00", 96, "15min")
    paso, tol = N.resolucion(m15)
    assert N.precios_en(m15, t, paso, tol)[0] == m15.loc[pd.Timestamp("2021-03-01 08:15", tz=ET), "close"]
    hueco = m15.drop(pd.Timestamp("2021-03-01 08:15", tz=ET))
    assert np.isnan(N.precios_en(hueco, t, paso, tol)[0])                                   # M15 exacto: sin barra → NaN


def test_coincidencia_y_wilson():
    r = N.coincidencia([1, 2, -1, 0, 3], [1, 1, -2, 5, -1])
    assert r["n"] == 4 and r["p"] == 0.75                                                    # los ceros no cuentan
    lo, hi = N.wilson(50, 100)
    assert lo < 0.5 < hi and N.wilson(0, 0) is None


def test_calendario_excluye_no_programadas_pero_las_marca_ocupadas(tmp_path):
    p = _calendario(tmp_path, ["2020-03-03,10:00,FOMC,US,alto,NQ;ES,x,u,v,no programada",
                               "2020-03-04,08:30,CPI,US,alto,NQ;ES,x,u,v,"])
    assert list(N.calendario(p)["evento"]) == ["CPI"]
    oc = N.ocupados(N.calendario(p, todo=True))
    assert oc["2020-03-03"] == [600] and not N._libre("2020-03-03", 10 * 60 + 30, oc)


def test_h27_senal_de_reaccion_stop_y_salida():
    df = _barras("2021-03-01 00:00", 96, "15min")
    t0 = pd.Timestamp("2021-03-01 08:30", tz=ET)
    i0 = df.index.get_loc(t0)
    df.iloc[i0, df.columns.get_loc("open")] = 100.0
    df.iloc[i0, df.columns.get_loc("close")] = 98.0                                          # reacción bajista
    df.iloc[i0, df.columns.get_loc("high")] = 101.0
    ents, pre = N.entradas_h27(df, [t0])
    e = ents[0]
    assert e.i == i0 and e.direccion == -1 and e.stop == 101.0 and e.objetivo is None
    assert e.salida == t0 + pd.Timedelta(minutes=45) and pre["n"] == 1
    sin_siguiente = df.drop(t0 + pd.Timedelta(minutes=15))
    assert N.entradas_h27(sin_siguiente, [t0])[0] == []                                      # sin la barra de entrada no hay operación


def test_h23_delta_post_solo_abiertas_a_las_1345():
    df = _barras("2021-03-17 09:30", 30, "15min")
    marca = pd.Timestamp("2021-03-17 13:30", tz=ET)
    df.loc[marca, "close"] = 110.0
    ops = pd.DataFrame({"entrada_t": [pd.Timestamp("2021-03-17 10:00", tz=ET)] * 2,
                        "salida_t": [pd.Timestamp("2021-03-17 15:30", tz=ET), marca],     # la 2.ª salió en la barra 13:30
                        "direccion": [1, 1], "entrada": [100.0, 100.0], "riesgo_pts": [5.0, 5.0], "pnl_pts": [20.0, -5.0]})
    d = N.delta_post(ops, df, "nq_orb")
    assert len(d) == 1 and d["r_marca"].iloc[0] == pytest.approx(2.0) and d["delta"].iloc[0] == pytest.approx(2.0)
    filas = pd.DataFrame({"bot": "x", "fecha": ["2021-03-17"] * 10 + ["2021-03-18"] * 200,
                          "delta": list(np.linspace(-3, 3, 10)) + list(np.linspace(-0.5, 0.5, 200))})
    r = N.prueba_h23(filas, {"2021-03-17"})
    assert r["confirmada"] and r["razon_sd"] > 1.5


def test_h24_retrasada_vale_cero_si_toca_antes():
    df1 = _barras("2021-03-01 09:30", 400, "1min", precio=np.full(400, 100.0))
    t = pd.Timestamp("2021-03-01 10:01", tz=ET)
    df1.loc[t, "low"] = 94.0                                                                 # toca el stop a las 10:01
    ops = pd.DataFrame({"entrada_t": [pd.Timestamp("2021-03-01 10:00", tz=ET)], "direccion": [1], "stop": [95.0],
                        "objetivo": [110.0], "riesgo_pts": [5.0]})
    d = N.delta_entrada(ops, df1)
    assert d["tocado_antes"].iloc[0] and d["r_retrasada"].iloc[0] == 0.0 and d["r_1000"].iloc[0] == pytest.approx(-1.0)
    assert N.tost(np.full(30, 0.001) + np.linspace(-0.001, 0.001, 30))["veredicto"] == "EQUIVALENTE"
    assert N.tost(np.full(30, -0.2) + np.linspace(-0.01, 0.01, 30))["veredicto"] == "DISTINTO"


def test_e3_usa_la_ventana_planeada(tmp_path):
    cal = N.calendario(_calendario(tmp_path, ["2021-03-17,14:00,FOMC,US,alto,NQ;ES;XAU;EUR,x,u,v,"]))
    ops = pd.DataFrame({"entrada_t": ["2021-03-17 10:00:00-04:00"], "salida_t": ["2021-03-17 10:30:00-04:00"],
                        "r_base": [-1.0], "r_estres": [-1.05]})                               # salió por stop a las 10:30
    ops.to_csv(tmp_path / "ops_exploracion_H18_NQ_rr2p0.csv", index=False)
    b = N.bots_en_eventos(cal, tmp_path)["nq_orb"]
    assert b["evento_en_operacion"]["n"] == 1                                                # el FOMC cae en la ventana planeada
    assert N.salida_planeada("H20", pd.DatetimeIndex([pd.Timestamp("2021-03-16 18:15", tz=ET)]))[0] == \
        pd.Timestamp("2021-03-17 02:45", tz=ET)


def _datos_tendencia(dias: int = 140):
    """M15 con subida constante: toda reacción de las 08:30 sigue igual 45 min más → H27 gana siempre."""
    idx = pd.date_range("2021-01-04", periods=dias * 96, freq="15min", tz=ET)
    idx = idx[idx.dayofweek < 5]
    p = np.arange(len(idx), dtype=float) * 0.1 + 1000
    df = pd.DataFrame({"open": p, "high": p + 0.12, "low": p - 0.02, "close": p + 0.1, "volume": 1.0, "spread": 0.001},
                      index=idx)
    fechas = sorted(set(idx.strftime("%Y-%m-%d")))
    return df, fechas


def test_estudio_eventos_mide_el_dato_contra_la_misma_hora_normal(tmp_path):
    df, fechas = _datos_tendencia(60)
    eventos = fechas[::3]
    for f in eventos:                                                       # la barra del dato se mueve 30 veces más
        t = pd.Timestamp(f"{f} 08:30", tz=ET)
        df.loc[t, "close"] = df.loc[t, "open"] + 3.0
    cal = N.calendario(_calendario(tmp_path, [f"{f},08:30,CPI,US,alto,XAU,x,u,v," for f in eventos]))
    est = N.estudio_eventos(cal, N.ocupados(cal), {"XAU": (df, None)}, {"XAU": None})
    b = est["eventos"]["CPI"]["XAU"]
    assert b["n"] == len(eventos) and b["hora_et"] == "08:30" and b["ratio_15m"] > 5
    assert len(b["muestras_15m"]) == len(eventos) and b["spread_ratio"] is None and b["solo"]["n"] == len(eventos)
    assert K.compacto(b)["ratio_15m"] == round(b["ratio_15m"], 2)                           # lo que ven los prompts
    assert est["por_impacto"]["XAU"]["alto"]["n"] == len(eventos) and est["periodos"]["XAU"]["desde"] == fechas[0]


def test_holdout_solo_para_candidatas(tmp_path, monkeypatch):
    df, fechas = _datos_tendencia()
    cal = N.calendario(_calendario(tmp_path, [f"{f},08:30,CLAIMS,US,medio,XAU,x,u,v," for f in fechas]))
    oc = N.ocupados(cal)
    llamadas = []

    def holdout(ins):
        llamadas.append(ins)
        return df
    monkeypatch.setattr(N, "precondicion_h26", lambda *a, **k: {"pasa": False})
    r = N.pruebas(cal, oc, {"XAU": (df, None)}, tmp_path, abrir_holdout=False, holdout_fn=holdout, fase2=tmp_path)
    assert r["candidatas"] == [["H27", "XAU"]] and llamadas == []                           # sin permiso no se abre
    r = N.pruebas(cal, oc, {"XAU": (df, None)}, tmp_path, abrir_holdout=True, holdout_fn=holdout, fase2=tmp_path)
    assert llamadas == ["XAU"] and r["holdout_ventaja"][0]["candidatas_k"] == 1              # solo la candidata
    p = next(x for x in r["piloto_ventaja"] if x["instrumento"] == "XAU")
    assert p["piloto"] and p["p_sidak"] >= p["p"]                                            # Šidák sobre V = 6


def test_precondicion_que_falla_no_corre_ni_abre_holdout(tmp_path):
    df, fechas = _datos_tendencia(30)
    cal = N.calendario(_calendario(tmp_path, [f"{f},08:30,CLAIMS,US,medio,XAU,x,u,v," for f in fechas[:3]]))
    llamadas = []
    r = N.pruebas(cal, N.ocupados(cal), {"XAU": (df, None)}, tmp_path, holdout_fn=lambda i: llamadas.append(i),
                  fase2=tmp_path)
    p = r["piloto_ventaja"][0]
    assert not p["corrida"] and not p["piloto"] and llamadas == [] and r["H23"]["veredicto"] == "sin muestra"


def test_h18_sale_a_las_1345_en_fomc_y_el_bot_le_pasa_los_dias(tmp_path):
    df = _barras("2021-03-17 09:30", 28, "15min")
    df.loc[pd.Timestamp("2021-03-17 09:30", tz=ET), ["high", "low"]] = [100.0, 99.0]
    normal = E.h18_orb_ny(df, rr=2.0)
    fomc = E.h18_orb_ny(df, rr=2.0, fomc=frozenset({"2021-03-17"}))
    assert normal[0].salida == pd.Timestamp("2021-03-17 15:30", tz=ET)
    assert fomc[0].salida == pd.Timestamp("2021-03-17 13:30", tz=ET) and fomc[0].i == normal[0].i
    (tmp_path / "datos" / "calendario").mkdir(parents=True)
    _calendario(tmp_path / "datos" / "calendario", ["2021-03-17,14:00,FOMC,US,alto,NQ,x,u,v,",
                                                    "2020-03-15,17:00,FOMC,US,alto,NQ,x,u,v,no programada"])
    assert E.dias_fomc(tmp_path) == frozenset({"2021-03-17"})
    assert E.dias_fomc(tmp_path / "no_existe") == frozenset()
    bot = Bot(ConfigBot("nq_orb", "NQ", "H18", {"rr": 2.0}, 27101), broker=None, bitacora=object(), raiz=tmp_path)
    assert bot.params() == {"rr": 2.0, "fomc": frozenset({"2021-03-17"})}
    xau = Bot(ConfigBot("xau_asia", "XAU", "H20", {}, 27103), broker=None, bitacora=object(), raiz=tmp_path)
    assert xau.params() == {}


def test_medido_avisa_cuando_la_diferencia_no_es_significativa(tmp_path):
    p = tmp_path / "output" / "multiactivo" / "noticias"
    p.mkdir(parents=True)
    est = {"bots": {"xau_asia": {"dias_evento_alto": {"n": 89, "exp_base": 0.10}, "dias_normales": {"exp_base": -0.11},
                                 "dif_alto_vs_normal_p": 0.21}}}
    (p / "estudio_eventos.json").write_text(__import__("json").dumps(est), encoding="utf-8")
    linea = next(x for x in K.medido(tmp_path) if "xau_asia" in x)
    assert "no significativo" in linea and "p 0,21" in linea
