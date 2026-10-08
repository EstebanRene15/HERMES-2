"""
Pruebas nacidas de la auditoría de la suite (gstack /test-audit, 2026-10-08): cada una
mata una mutación que la suite anterior no detectaba (puerta, Šidák, fuga IS→OOS,
[ejecucion] en el walk-forward, sizing, caché por hash, lock EOD, validación/señal,
descarga con tope, validación de datos con defectos, roll nocturno, CLI).
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import datos as DT  # noqa: E402
from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.core.engine import CostModel, Signal, backtest, metricas, resumen  # noqa: E402
from hermes.core.engine import test_permutacion as permutacion_signos  # noqa: E402  (pytest no debe recolectarla)
from hermes.core.prop_sim import CONTRACTS, MES, PropRules, montecarlo, simulate  # noqa: E402
from hermes.core.regime import regimen_reglas  # noqa: E402
from hermes.core.signal import EstadoCuenta, PresupuestoRiesgo, Validacion, _sizing, generar_senal  # noqa: E402
from hermes.core.strategies import opening_range  # noqa: E402
from hermes.core.walkforward import RegimenPorPliegue, fechas_pliegues, walk_forward  # noqa: E402
from hermes.fase1 import pasa  # noqa: E402

BARS = D.añadir_indicadores(D.filtrar_rth(D.sintetico(n_dias=200, seed=21)))
BASE = CostModel(MES, 0.5, 0.5)


# ------------------------------------------------------------------ puerta / estadística --
def test_pasa_umbrales_exactos():
    c = cfg()
    ok = {"n": 200, "expectancy_R": 1e-9, "p_corregido": 0.0499}
    assert pasa(ok, c)
    assert not pasa({**ok, "n": 199}, c)
    assert not pasa({**ok, "expectancy_R": 0.0}, c)
    assert not pasa({**ok, "p_corregido": 0.05}, c)
    assert not pasa({**ok, "p_corregido": None}, c)
    assert not pasa({**ok, "p_corregido": float("nan")}, c)
    assert not pasa({}, c)


def test_metricas_sidak_y_resumen():
    rng = np.random.default_rng(0)
    t = pd.DataFrame({"r_multiplo": rng.normal(0.12, 1, 400), "pnl": np.ones(400)})
    m1 = metricas(t, 1)
    assert abs(m1["p_corregido"] - m1["p_1cola"]) < 1e-12
    m50 = metricas(t, 50)
    assert abs(m50["p_corregido"] - (1 - (1 - m1["p_1cola"]) ** 50)) < 1e-12 and m50["p_corregido"] > m1["p_corregido"]
    base = {"n": 250, "win_rate": 0.5, "expectancy_R": 0.1, "expectancy_usd": 5, "pnl_total": 1, "profit_factor": 1.2,
            "max_dd_usd": 1, "sharpe_trade": 0.1, "t_stat": 2, "p_1cola": 0.01, "n_variantes": 1}
    assert "VEREDICTO ........... PASA" in resumen({**base, "p_corregido": 0.01})
    assert "NO PASA" in resumen({**base, "p_corregido": 0.051})
    assert "NO PASA" in resumen({**base, "p_corregido": 0.01, "n": 199})


def test_permutacion_propiedades():
    sim = pd.DataFrame({"r_multiplo": np.r_[np.ones(50), -np.ones(50)], "pnl": np.zeros(100)})
    assert 0.3 < permutacion_signos(sim) < 0.7
    pos = pd.DataFrame({"r_multiplo": np.ones(60), "pnl": np.zeros(60)})
    assert permutacion_signos(pos) == 0.0
    assert permutacion_signos(sim, seed=3) == permutacion_signos(sim, seed=3)
    assert np.isnan(permutacion_signos(sim.head(5)))


# ------------------------------------------------------------------ walk-forward --
def test_pliegues_is_termina_antes_del_oos_y_trades_dentro_de_ventana():
    r = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, verbose=False)
    tr = r["trades_oos"]
    reg = regimen_reglas(BARS)
    for p in r["pliegues"]:
        assert p.is_fin < p.oos_inicio
        t = tr[tr.pliegue == p.n]
        et = pd.DatetimeIndex(t.entry_time)
        assert ((et >= p.oos_inicio) & (et < p.oos_fin + pd.Timedelta(days=1))).all()
        b_is = BARS.loc[p.is_inicio:p.is_fin + pd.Timedelta(days=1)]
        n_is = len(backtest(b_is, opening_range(b_is, reg.loc[b_is.index], **p.params), BASE, 4))
        assert abs(n_is - p.n_is) <= 1


def test_seleccion_no_cambia_si_se_envenena_el_oos():
    r = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, verbose=False)
    k = 2
    p = r["pliegues"][k]
    bars2 = BARS.copy()
    win = (bars2.index >= p.oos_inicio) & (bars2.index < p.oos_fin + pd.Timedelta(days=1))
    cols = ["open", "high", "low", "close", "vwap", "vwap_up2", "vwap_dn2", "or_high", "or_low", "atr"]
    bars2.loc[win, cols] = bars2.loc[win, cols].to_numpy()[::-1]       # OOS del pliegue k invertido en el tiempo
    r2 = walk_forward(bars2, "opening_range", BASE, 4, 60, 20, verbose=False)
    p2 = r2["pliegues"][k]
    assert p2.params == p.params and abs(p2.exp_is - p.exp_is) < 1e-12 and p2.n_is == p.n_is


def test_walkforward_aplica_ejecucion():
    r_cons = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, verbose=False,
                          ejecucion={"redondeo_tick": True, "trade_through": True})
    r_opt = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, verbose=False,
                         ejecucion={"redondeo_tick": False, "trade_through": False})
    tc, to = r_cons["trades_oos"], r_opt["trades_oos"]
    assert len(tc) > 0 and len(to) > 0
    assert ((tc.stop * 4).round() == tc.stop * 4).all() and ((tc.target * 4).round() == tc.target * 4).all()
    assert not ((to.stop * 4).round() == to.stop * 4).all()
    assert tc.pnl.mean() <= to.pnl.mean() + 1e-9             # los fills conservadores nunca mejoran


def test_gmm_predice_igual_si_cambia_el_oos():
    pl = fechas_pliegues(BARS, 60, 20)
    is0, is1, oo0, oo1 = pl[1]
    b_is = BARS.loc[is0:is1 + pd.Timedelta(days=1)]
    b_oo = BARS.loc[oo0:oo1 + pd.Timedelta(days=1)]
    b_oo2 = b_oo.copy()
    b_oo2[["close", "atr", "vol_rel", "vwap", "vwap_sd"]] = b_oo2[["close", "atr", "vol_rel", "vwap", "vwap_sd"]].to_numpy()[::-1]
    a = RegimenPorPliegue(BARS, True, 60, 20, seed=0).regimen(1, b_is, b_oo)[0]
    b = RegimenPorPliegue(BARS, True, 60, 20, seed=0).regimen(1, b_is, b_oo2)[0]
    assert a.equals(b)


# ------------------------------------------------------------------ prop --
def _d(pnls, peaks=None, lows=None):
    return pd.DataFrame({"pnl": pnls, "intraday_peak": peaks or [max(0, x) for x in pnls],
                         "intraday_low": lows or [min(0, x) for x in pnls]})


def test_topstep_lock_congela_piso_y_mffu_tope_50100():
    r = PropRules.from_config("topstep_50k_combine")
    assert simulate(_d([2600.0, 0.0]), r).curva.floor.tolist() == [50000.0, 50000.0]
    r.lock_at_balance = None
    r.lock_floor_at = None
    assert simulate(_d([2600.0, 0.0]), r).curva.floor.tolist() == [50600.0, 50600.0]
    m = PropRules.from_config("mffu_50k_rapid_eod")
    assert simulate(_d([2600.0, 0.0]), m).curva.floor.tolist() == [50100.0, 50100.0]


def test_montecarlo_cuenta():
    r = PropRules.from_config("mffu_50k_rapid_eod")

    def sampler(seed):
        if seed % 2 == 0:
            return _d([800.0] * 6)                 # aprueba el día 4
        return _d([-2500.0])                       # muere el día 1
    st = montecarlo(sampler, r, 20)
    assert st["aprob_%"] == 50.0 and st["muere_antes_%"] == 50.0 and st["superv_%"] == 50.0


# ------------------------------------------------------------------ sizing / señal --
def test_sizing_manda_la_restriccion_mas_estricta():
    top = PropRules.from_config("topstep_50k_combine")
    cuenta = EstadoCuenta(top, 50000)
    assert cuenta.colchon == 2000
    assert _sizing(4.0, CONTRACTS["MES"], cuenta, PresupuestoRiesgo()) == (7, "presupuesto de riesgo", 140.0)
    cuenta2 = EstadoCuenta(top, 50000, pnl_dia=-900)
    assert _sizing(4.0, CONTRACTS["MES"], cuenta2, PresupuestoRiesgo()) == (2, "límite diario restante", 40.0)
    assert _sizing(4.0, CONTRACTS["MES"], cuenta, PresupuestoRiesgo(max_contratos=3))[:2] == (3, "tope de contratos")
    assert _sizing(0.0, CONTRACTS["MES"], cuenta, PresupuestoRiesgo()) == (0, "stop inválido", 0.0)
    assert _sizing(4.0, CONTRACTS["MES"], EstadoCuenta(top, 49000), PresupuestoRiesgo())[:2] == (5, "% del colchón")


def test_generar_senal_bloqueos_y_avisos():
    top = PropRules.from_config("topstep_50k_combine")
    val = Validacion("opening_range", n_oos=900, expectancy_R=0.3, p_corregido=0.001, veredicto="PASA", corrida="x")
    sig = Signal(100, 1, float(BARS["close"].iloc[100]) - 4.0, float(BARS["close"].iloc[100]) + 8.0, "opening_range")
    s = generar_senal(sig, BARS, EstadoCuenta(top, 50000), val, CONTRACTS["MES"])
    assert s.ejecutable and s.contratos == 7
    s2 = generar_senal(sig, BARS, EstadoCuenta(top, 50000, operaciones_dia=4), val, CONTRACTS["MES"])
    assert not s2.ejecutable and "tope de operaciones" in s2.motivo_bloqueo
    s3 = generar_senal(sig, BARS, EstadoCuenta(top, 50000, pnl_dia=-1000), val, CONTRACTS["MES"])
    assert not s3.ejecutable and "pérdida diaria" in s3.motivo_bloqueo
    s4 = generar_senal(sig, BARS, EstadoCuenta(top, 50000, pnl_dia=1600), val, CONTRACTS["MES"])
    assert any("consistencia" in a for a in s4.avisos)       # 1600 + 280 > 55 % × 3000


def test_validacion_sin_corrida_nunca_aprueba():
    assert not Validacion("x", n_oos=900, expectancy_R=0.3, p_corregido=0.001).aprobada
    assert not Validacion("x", n_oos=900, expectancy_R=0.3, p_corregido=0.001, veredicto="PASA").aprobada
    assert Validacion("x", n_oos=900, expectancy_R=0.3, p_corregido=0.001, veredicto="PASA", corrida="c").aprobada
    assert not Validacion("x", n_oos=900, expectancy_R=0.3, p_corregido=0.001, veredicto="NO PASA", corrida="c").aprobada


def test_cargar_validacion_desde_corrida(tmp_path):
    from hermes.senal import cargar_validacion
    d = {"MES_reglas_opening_range": {"n": 900, "expectancy_R": 0.3, "p_corregido": 0.001, "veredicto": "PASA",
                                      "params": {"atr_stop": 1.5, "rr": 3.0}},
         "MES_reglas_vwap_reversion": {"n": 900, "expectancy_R": 0.3, "p_corregido": None, "veredicto": "NO PASA", "params": {}}}
    (tmp_path / "validaciones.json").write_text(json.dumps(d), encoding="utf-8")
    v, ent = cargar_validacion("MES", "reglas", "opening_range", tmp_path)
    assert v.aprobada and v.corrida == str(tmp_path) and ent["params"] == {"atr_stop": 1.5, "rr": 3.0} and v.MIN_N == 200
    v2, _ = cargar_validacion("MES", "reglas", "vwap_reversion", tmp_path)
    assert not v2.aprobada and v2.p_corregido == 1.0
    v3, ent3 = cargar_validacion("MNQ", "gmm", "opening_range", tmp_path)
    assert not v3.aprobada and ent3 == {}


def test_main_senal_con_corrida_pasa_emite_tamano(tmp_path, capsys):
    from hermes.cli import main
    d = {"MES_reglas_opening_range": {"n": 900, "expectancy_R": 0.3, "p_corregido": 0.001, "veredicto": "PASA",
                                      "params": {"atr_stop": 1.5, "rr": 3.0}}}
    (tmp_path / "validaciones.json").write_text(json.dumps(d), encoding="utf-8")
    assert main(["senal", "--sintetico", "--dias", "40", "--corrida", str(tmp_path), "--firma", "mffu_50k_rapid_eod",
                 "--json", "--ultimas", "5000"]) == 0
    txt = capsys.readouterr().out
    senales = json.loads(txt[txt.find("["):])
    assert any(s["ejecutable"] and s["contratos"] > 0 for s in senales)
    assert all(abs(s["rr"] - 3.0) < 0.05 for s in senales)           # usa los params de la corrida, no la grilla
    d["MES_reglas_opening_range"]["veredicto"] = "NO PASA"
    (tmp_path / "validaciones.json").write_text(json.dumps(d), encoding="utf-8")
    main(["senal", "--sintetico", "--dias", "40", "--corrida", str(tmp_path), "--json", "--ultimas", "5000"])
    txt = capsys.readouterr().out
    assert all((not s["ejecutable"]) and s["contratos"] == 0 for s in json.loads(txt[txt.find("["):]))


def test_vigente_roundtrip(tmp_path, monkeypatch):
    from hermes import fase1 as F
    monkeypatch.setattr(F, "RAIZ", tmp_path)
    assert F.corrida_vigente() is None
    carpeta = tmp_path / "out" / "x"
    carpeta.mkdir(parents=True)
    F.marcar_vigente(carpeta)
    assert F.corrida_vigente() == carpeta.resolve()
    import shutil
    shutil.rmtree(carpeta)
    assert F.corrida_vigente() is None


# ------------------------------------------------------------------ datos --
def test_cache_se_invalida_por_hash_y_version(tmp_path):
    raw = D.sintetico(n_dias=12, seed=4)
    p = tmp_path / "mes_1m.csv"
    df = raw.reset_index().rename(columns={"dt": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    df.to_csv(p, index=False)
    cache = tmp_path / "cache"
    b1 = D.preparar(p, [], cache)
    df["close"] = df["close"] + 0.25
    df["high"] = df["high"] + 0.25
    df.to_csv(p, index=False)
    b2 = D.preparar(p, [], cache)
    assert len(list(cache.glob("ind_*.parquet"))) == 2 and not b1["close"].equals(b2["close"])
    assert (b2["close"] - b1["close"]).abs().max() > 0.2


class _FakeMeta:
    def get_cost(self, **kw):
        return 19.12

    def get_record_count(self, **kw):
        return 1000

    def get_billable_size(self, **kw):
        return 1.0e6


class _FakeTS:
    def __init__(self):
        self.llamadas = 0

    def get_range(self, **kw):
        self.llamadas += 1
        idx = pd.date_range("2024-01-02 14:30", periods=5, freq="1min", tz="UTC")
        df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1, "symbol": "MES.v.0",
                           "instrument_id": 1}, index=idx)
        df.index.name = "ts_event"

        class S:
            def to_df(self_inner):
                return df
        return S()


class _FakeCli:
    def __init__(self):
        self.metadata, self.timeseries = _FakeMeta(), _FakeTS()


def test_descargar_respeta_confirmar_y_tope(tmp_path, monkeypatch, capsys):
    cli = _FakeCli()
    monkeypatch.setattr(DT, "_cliente", lambda: cli)
    monkeypatch.setattr(DT, "RAIZ", tmp_path)
    (tmp_path / "state").mkdir()
    assert DT.descargar(["MES"], "2024-01-01", carpeta=tmp_path / "d") == 0 and cli.timeseries.llamadas == 0
    assert DT.descargar(["MES"], "2024-01-01", confirmar=True, carpeta=tmp_path / "d") == 2 and cli.timeseries.llamadas == 0
    assert DT.descargar(["MES"], "2024-01-01", confirmar=True, tope=10, carpeta=tmp_path / "d") == 2 and cli.timeseries.llamadas == 0
    assert DT.descargar(["MES"], "2024-01-01", confirmar=True, tope=25, carpeta=tmp_path / "d") == 0 and cli.timeseries.llamadas == 1
    assert (tmp_path / "d" / "mes_1m.csv").exists() and (tmp_path / "d" / "mes_1m.parquet").exists()
    gastos = (tmp_path / "state" / "gastos.md").read_text(encoding="utf-8")
    assert "19.12" in gastos and "db-" not in gastos


def test_validar_detecta_defectos(tmp_path, monkeypatch):
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    raw = D.sintetico(n_dias=3, seed=2)
    df = raw.reset_index().rename(columns={"dt": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    # defectos: fila duplicada, high < close, close fuera de tick, NaN, hueco de 7 min a las 11:00 del día 2
    df = pd.concat([df, df.iloc[[5]]], ignore_index=True)
    df.loc[10, "high"] = df.loc[10, "close"] - 1
    df.loc[20, "close"] = df.loc[20, "close"] + 0.10
    df.loc[30, "open"] = np.nan
    et = pd.to_datetime(df["datetime"]).dt.tz_convert("America/New_York")
    dia2 = sorted(set(et.dt.date))[1]
    hueco = (et.dt.date == dia2) & (et.dt.hour == 11) & (et.dt.minute.between(1, 7))
    df = df[~hueco]
    df.to_csv(tmp_path / "mes_1m.csv", index=False)
    r = DT.validar(tmp_path / "mes_1m.csv", reporte=False, consultar_databento=False)
    assert r["duplicados_ts"] == 1 and r["ohlc_invalido"] >= 1 and r["fuera_de_tick"] == 1 and r["nan"] == 1
    assert r["huecos_rth"]["mayores_5min"][0]["hora_et"] == "11:08" and r["huecos_rth"]["mayores_5min"][0]["min"] == 8


def test_roll_a_las_1900_afecta_el_dia_siguiente(tmp_path, monkeypatch):
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    raw = D.sintetico(n_dias=4, seed=2)
    dias = sorted(set(raw.index.date))
    noche = pd.DataFrame([(1, 1, 1, 1, 1)], columns=["open", "high", "low", "close", "volume"],
                         index=pd.DatetimeIndex([pd.Timestamp(f"{dias[1]} 19:00", tz="America/New_York")]))
    df = pd.concat([raw, noche]).sort_index().reset_index().rename(columns={"index": "datetime", "dt": "datetime"})
    df["datetime"] = pd.to_datetime(df["datetime"]).dt.tz_convert("UTC")
    df["instrument_id"] = np.where(pd.to_datetime(df["datetime"]) >= pd.Timestamp(f"{dias[1]} 19:00", tz="America/New_York"), 2, 1)
    df.to_csv(tmp_path / "mes_1m.csv", index=False)
    r = DT.validar(tmp_path / "mes_1m.csv", reporte=False, consultar_databento=False)
    assert r["dias_roll_rth"] == [str(dias[2])]


def test_dias_degradados_con_cliente_falso(monkeypatch):
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "x")

    class Cli:
        class metadata:
            @staticmethod
            def get_dataset_condition(ds, start_date, end_date):
                return [{"date": "2024-01-03", "condition": "degraded"}, {"date": "2024-01-04", "condition": "available"}]
    monkeypatch.setattr(DT, "_cliente", lambda: Cli())
    assert DT.dias_degradados("2024-01-01", "2024-01-10") == ["2024-01-03"]

    class CliRoto:
        class metadata:
            @staticmethod
            def get_dataset_condition(*a, **k):
                raise RuntimeError("red")
    monkeypatch.setattr(DT, "_cliente", lambda: CliRoto())
    assert DT.dias_degradados("2024-01-01", "2024-01-10") is None


# ------------------------------------------------------------------ CLI --
def test_cli_datos_sin_confirmar_es_vista_previa(monkeypatch, capsys):
    from hermes.cli import main
    cli = _FakeCli()
    monkeypatch.setattr(DT, "_cliente", lambda: cli)
    assert main(["datos", "--simbolos", "MES", "--desde", "2024-01-01"]) == 0
    assert cli.timeseries.llamadas == 0 and "VISTA PREVIA" in capsys.readouterr().out
    assert main(["datos", "--simbolos", "MES", "--desde", "2024-01-01", "--confirmar"]) == 2
    assert cli.timeseries.llamadas == 0


def test_cli_fase1_archivo_inexistente_rc_3(tmp_path):
    from hermes.cli import main
    assert main(["fase1", "--mes", str(tmp_path / "no.csv"), "--mnq", str(tmp_path / "no2.csv"), "--out", str(tmp_path / "o"),
                 "--rapido", "--no-vigente"]) == 3


def test_calibracion_nulo_y_potencia(tmp_path, monkeypatch):
    from hermes import calibracion as CAL
    monkeypatch.setattr(CAL, "ORIGINALES", ("opening_range",))
    out = tmp_path / "n.csv"
    df = CAL.nulo([0], 150, out, sin_costos=True)
    assert out.exists() and set(df.columns) >= {"seed", "estrategia", "n_oos", "exp_R", "p_1cola", "p_engine", "p_grilla",
                                                "p_celdas", "variantes", "pliegues", "costo_rt_usd"}
    assert (df.costo_rt_usd == 0).all() and (df.p_engine >= df.p_1cola - 1e-12).all() and (df.p_grilla >= df.p_1cola - 1e-12).all()
    df2 = CAL.nulo([0], 150, tmp_path / "n2.csv", sin_costos=False)
    assert abs(df2.costo_rt_usd.iloc[0] - 4 * (1.24 + 1.25)) < 1e-9
    assert CAL.potencia_binaria(0.10, 1500, 12, sims=150) > CAL.potencia_binaria(0.10, 200, 12, sims=150)
    assert CAL.potencia_binaria(0.10, 700, 12, sims=150) > CAL.potencia_binaria(0.10, 700, 276, sims=150)
    assert CAL.potencia_binaria(0.1, 300, 12, sims=50, seed=1) == CAL.potencia_binaria(0.1, 300, 12, sims=50, seed=1)


def test_gap_en_barra_de_entrada_no_da_pnl_positivo_en_stop():
    idx = pd.date_range("2025-03-03 10:00", periods=3, freq="1min", tz="America/New_York")
    b = pd.DataFrame([(100, 100, 100, 100), (98, 98.5, 97.5, 98), (98, 98.2, 97.8, 98)],
                     columns=["open", "high", "low", "close"], index=idx)
    # v1.4: la entrada abre más allá del stop → la señal se descarta (lectura conservadora del gap)
    assert len(backtest(b, [Signal(0, 1, 99, 102, "x")], BASE, 1)) == 0
    b2 = pd.DataFrame([(100, 100, 100, 100), (102, 102.5, 101.5, 102), (102, 102.2, 101.8, 102)],
                      columns=["open", "high", "low", "close"], index=idx)
    assert len(backtest(b2, [Signal(0, -1, 101, 98, "x")], BASE, 1)) == 0
    # v1.2 sí llenaba al stop (mejor que la entrada): el flag de compatibilidad lo conserva
    assert backtest(b, [Signal(0, 1, 99, 102, "x")], BASE, 1, compat_v12=True).iloc[0]["pnl"] > 0


def test_max_bars_borde():
    idx = pd.date_range("2025-03-03 10:00", periods=5, freq="1min", tz="America/New_York")
    b = pd.DataFrame([(100, 100.1, 99.9, 100)] * 5, columns=["open", "high", "low", "close"], index=idx)
    t = backtest(b, [Signal(0, 1, 90, 110, "x")], BASE, 1, max_bars=1)
    assert t.iloc[0]["bars_held"] == 0 and t.iloc[0]["motivo"] == "max_bars"
    t0 = backtest(b, [Signal(0, 1, 90, 110, "x")], BASE, 1, max_bars=0)        # se acota a 1
    assert t0.iloc[0]["bars_held"] == 0


def test_calendario_oos_incluye_pliegues_sin_combo():
    r = walk_forward(BARS, "opening_range", BASE, 4, 60, 20, min_trades_is=10**6, verbose=False)
    dias = set()
    for _, _, oo0, oo1 in fechas_pliegues(BARS, 60, 20):
        dias |= set(BARS.loc[oo0:oo1 + pd.Timedelta(days=1)].index.date)
    assert len(r["trades_oos"]) == 0 and set(r["calendario_oos"]) == dias


def test_bootstrap_propaga_n_trades_sin_escalar():
    from hermes.core.prop_sim import daily_from_trades, sampler_bloques
    t = pd.DataFrame({"exit_time": pd.to_datetime(["2025-01-02 10:00", "2025-01-06 10:00"]).tz_localize("America/New_York"),
                      "pnl": [100.0, -50.0], "mfe_usd": [120.0, 10.0], "mae_usd": [-10.0, -80.0]})
    cal = pd.to_datetime(["2025-01-02", "2025-01-03", "2025-01-06"]).date
    d = daily_from_trades(t, cal)
    fab = sampler_bloques(d, base=4, horizonte=10, bloque=2)
    x1, x2 = fab(4, 0), fab(8, 0)
    assert set(x1["n_trades"]) <= {0, 1} and 0 in set(x1["n_trades"])
    assert (x1["n_trades"].to_numpy() == x2["n_trades"].to_numpy()).all()


def test_dll_borra_la_recuperacion_en_dia_positivo():
    r = PropRules.from_config("topstep_50k_combine")
    d = pd.DataFrame({"pnl": [400.0], "intraday_peak": [500.0], "intraday_low": [-1100.0], "n_trades": [5]})
    res = simulate(d, r)
    assert res.sobrevivio and abs(res.pnl_neto + 1000) < 1e-9


def test_gmm_cache_se_reajusta_si_cambia_la_particion(tmp_path, monkeypatch):
    import hermes.core.walkforward as W
    fits = {"n": 0}
    orig = W.RegimeGMM.fit

    def contado(self, *a, **k):
        fits["n"] += 1
        return orig(self, *a, **k)
    monkeypatch.setattr(W.RegimeGMM, "fit", contado)
    p = tmp_path / "gmm.parquet"
    rc = RegimenPorPliegue(BARS, True, 60, 20, seed=0, cache_path=p)
    walk_forward(BARS, "opening_range", BASE, 4, 60, 20, usar_gmm=True, verbose=False, regimen_cache=rc)
    rc.guardar_cache()
    fits["n"] = 0
    rc2 = RegimenPorPliegue(BARS, True, 60, 20, seed=0, cache_path=p)
    walk_forward(BARS, "opening_range", BASE, 4, 60, 20, usar_gmm=True, verbose=False, regimen_cache=rc2)
    assert fits["n"] == 0                                           # caché reutilizada
    corte = BARS.iloc[390 * 10:]
    rc3 = RegimenPorPliegue(corte, True, 60, 20, seed=0, cache_path=p)
    walk_forward(corte, "opening_range", BASE, 4, 60, 20, usar_gmm=True, verbose=False, regimen_cache=rc3)
    assert fits["n"] == len(fechas_pliegues(corte, 60, 20))         # partición distinta: reajuste completo


def test_senales_invalidas_se_descartan():
    idx = pd.date_range("2025-03-03 10:00", periods=4, freq="1min", tz="America/New_York")
    b = pd.DataFrame([(100, 100.1, 99.9, 100), (104, 104.1, 103.9, 104), (104, 104.1, 103.9, 104), (104, 104.1, 103.9, 104)],
                     columns=["open", "high", "low", "close"], index=idx)
    assert len(backtest(b, [Signal(0, 1, np.nan, 110, "x")], BASE, 1)) == 0          # stop NaN
    assert len(backtest(b, [Signal(0, 1, 99, np.nan, "x")], BASE, 1)) == 0           # objetivo NaN
    assert len(backtest(b, [Signal(0, 1, 99, 103, "x")], BASE, 1)) == 0              # entra (104) más allá del objetivo
    assert len(backtest(b, [Signal(0, -1, 103.5, 90, "x")], BASE, 1)) == 0           # corto con stop del lado equivocado
    r = PropRules.from_config("topstep_50k_combine")
    d = pd.DataFrame({"pnl": [-1500.0], "intraday_peak": [0.0], "intraday_low": [np.nan], "n_trades": [1]})
    assert abs(simulate(d, r).pnl_neto + 1000) < 1e-9                                  # DLL aplica aunque falte el valle


def test_una_posicion_a_la_vez_y_stop_igual_entrada():
    rows = [(100, 100.1, 99.9, 100)] * 8
    idx = pd.date_range("2025-03-03 10:00", periods=8, freq="1min", tz="America/New_York")
    b = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)
    # 1.ª entra en la barra 1 y sale en la 3; la 2.ª (idx 1) cae dentro; la 3.ª (idx 4) entra en la 5
    t = backtest(b, [Signal(0, 1, 90, 110, "x"), Signal(1, 1, 90, 110, "x"), Signal(4, -1, 110, 90, "x")], BASE, 1, max_bars=3)
    assert len(t) == 2 and t.iloc[1]["direccion"] == -1 and t.iloc[0]["bars_held"] == 2
    assert len(backtest(b, [Signal(0, 1, 100, 110, "x")], BASE, 1)) == 0      # stop == entrada: descartada


@pytest.mark.parametrize("d", [1, -1])
def test_trade_through_y_gap_en_ambas_direcciones(d):
    if d > 0:
        rows = [(100, 100, 100, 100), (100, 102.0, 99.5, 101), (101, 102.25, 100.75, 102), (97, 97.5, 96.5, 97)]
        sig = Signal(0, 1, 99, 102, "x")
    else:
        rows = [(100, 100, 100, 100), (100, 100.5, 98.0, 99), (99, 99.25, 97.75, 98), (103, 103.5, 102.5, 103)]
        sig = Signal(0, -1, 101, 98, "x")
    idx = pd.date_range("2025-03-03 10:00", periods=4, freq="1min", tz="America/New_York")
    b = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)
    t = backtest(b, [sig], BASE, 1)
    assert t.iloc[0]["motivo"] == "target" and t.iloc[0]["exit_time"] == idx[2]      # toque en la barra 1, atraviesa en la 2
    sig_gap = Signal(0, d, 99 if d > 0 else 101, 110 if d > 0 else 90, "x")
    rows_gap = rows[:2] + [(97, 97.5, 96.5, 97) if d > 0 else (103, 103.5, 102.5, 103)]
    b2 = pd.DataFrame(rows_gap, columns=["open", "high", "low", "close"], index=idx[:3])
    t2 = backtest(b2, [sig_gap], BASE, 1)
    assert t2.iloc[0]["motivo"] == "stop" and t2.iloc[0]["salida"] == (97 if d > 0 else 103)   # gap: fill en la apertura
