"""Config, datos (exclusiones y caché), manifiesto, fase1 end-to-end en sintético, senal NO EJECUTABLE, reporte."""
import json
import os
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import manifiesto  # noqa: E402
from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.core.signal import Validacion  # noqa: E402
from hermes.log import ocultar_secretos  # noqa: E402


def test_config_carga_y_secciones():
    c = cfg()
    assert c.puerta["min_n_oos"] == 200 and c.puerta["max_p"] == 0.05
    assert set(c.nombres_estrategias("original")) == {"vwap_reversion", "opening_range", "liquidity_sweep"}
    assert set(c.nombres_estrategias("reemplazo")) == {"momentum_intradia", "opening_range_5m", "vwap_target"}
    assert c.grilla("opening_range") == {"atr_stop": [1.0, 1.5], "rr": [1.5, 2.0, 3.0]}
    with pytest.raises(TypeError):
        c.raw["puerta"]["min_n_oos"] = 1     # inmutable


def test_log_oculta_secretos():
    assert "db-" in ocultar_secretos("key db-AbCdEfGh12345678 fin") and "AbCdEf" not in ocultar_secretos("db-AbCdEfGh12345678")


def _csv_sintetico(tmp_path, dias=30):
    raw = D.sintetico(n_dias=dias, seed=4)
    p = tmp_path / "mes_1m.csv"
    df = raw.reset_index().rename(columns={"dt": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    df.to_csv(p, index=False)
    return p


def test_exclusiones_y_cache(tmp_path):
    p = _csv_sintetico(tmp_path)
    bars = D.cargar_csv(p)
    dias = sorted(set(bars.index.date))
    excl = [str(dias[3]), str(dias[5])]
    b1 = D.preparar(p, excl, tmp_path / "cache")
    assert dias[3] not in set(b1.index.date) and dias[5] not in set(b1.index.date)
    assert len(list((tmp_path / "cache").glob("ind_*.parquet"))) == 1
    b2 = D.preparar(p, excl, tmp_path / "cache")          # desde caché
    pd.testing.assert_frame_equal(b1, b2)
    b3 = D.preparar(p, [], tmp_path / "cache")            # otra clave
    assert len(b3) > len(b1)
    ex = tmp_path / "exclusiones.json"
    ex.write_text(json.dumps({"mes": {"dias": excl}}), encoding="utf-8")
    assert D.leer_exclusiones(ex, p) == excl
    assert D.leer_exclusiones(tmp_path / "no_existe.json", p) == []


def test_contrato_desde_nombre():
    assert D.contrato_desde_nombre("datos/mnq_1m.csv") == "MNQ"
    assert D.contrato_desde_nombre("datos/es_1m.parquet") == "MES"
    assert D.contrato_desde_nombre("datos/nq_1m.csv") == "MNQ"
    assert D.contrato_desde_nombre("x.csv") == "MES"


def test_cargar_csv_inexistente_mensaje_claro(tmp_path):
    with pytest.raises(FileNotFoundError, match="hermes datos"):
        D.cargar_csv(tmp_path / "nada.csv")


def test_manifiesto(tmp_path):
    p = _csv_sintetico(tmp_path, 5)
    m = manifiesto.escribir(tmp_path / "out", "hermes fase1 --x db-SECRETO12345678", {"a": 1}, {"MES": p}, {"seed": 0})
    d = json.loads(m.read_text(encoding="utf-8"))
    assert d["motor"] and d["hermes"] and d["datos"]["MES"]["sha256"] and d["semillas"]["seed"] == 0
    assert "SECRETO" not in d["comando"]
    assert "commit" in d["git"]


def test_fase1_end_to_end_sintetico(tmp_path, monkeypatch):
    from hermes.fase1 import correr
    pm = _csv_sintetico(tmp_path, 100)
    pn = tmp_path / "mnq_1m.csv"
    pn.write_bytes(pm.read_bytes())
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    out = tmp_path / "out"
    ver = correr({"MES": pm, "MNQ": pn}, out, rapido=True, estrategias=["opening_range", "momentum_intradia"],
                 paths=20, horizonte=10, dias_is=40, dias_oos=10, vigente=False, usar_cache=False)
    assert set(ver.veredicto) <= {"PASA", "NO PASA"}
    for f in ("matriz.csv", "veredictos.csv", "prop_sizing.csv", "resumen.json", "manifiesto.json", "validaciones.json"):
        assert (out / f).exists(), f
    assert any(c.startswith("p_global_V") for c in ver.columns)
    # las estrategias sin régimen aparecen una sola vez por contrato
    assert (ver[ver.estrategia == "momentum_intradia"].clasif == "ninguno").all()
    assert len(ver[ver.estrategia == "momentum_intradia"]) == 2
    val = json.loads((out / "validaciones.json").read_text(encoding="utf-8"))
    assert "MES_reglas_opening_range" in val and "veredicto" in val["MES_reglas_opening_range"]
    # el reporte se genera desde esa carpeta y cada tabla sale de sus archivos
    from hermes.reporte import generar
    rep = generar(out, None, tmp_path / "REPORTE.md")
    txt = rep.read_text(encoding="utf-8")
    assert "## 2a. Veredictos" in txt and "momentum_intradia" in txt and "Supervivencia prop" in txt
    assert str(int(ver.n_oos.iloc[0])) in txt


def test_validacion_no_pasa_bloquea_senal():
    from hermes.core import data as D2
    from hermes.core.prop_sim import CONTRACTS, PropRules
    from hermes.core.regime import regimen_reglas
    from hermes.core.signal import EstadoCuenta, PresupuestoRiesgo, escanear
    from hermes.core.strategies import opening_range
    bars = D2.añadir_indicadores(D2.filtrar_rth(D2.sintetico(n_dias=30, seed=7)))
    cuenta = EstadoCuenta(PropRules.from_config("mffu_50k_rapid_eod"), 50000)
    v = Validacion("opening_range", n_oos=900, expectancy_R=0.3, p_corregido=0.001, veredicto="NO PASA", corrida="x")
    assert not v.aprobada
    s = escanear(bars, regimen_reglas(bars), opening_range, {"atr_stop": 1.0, "rr": 2.0}, cuenta, v,
                 CONTRACTS["MES"], PresupuestoRiesgo(), ultimas_n=len(bars))
    assert len(s) > 0
    assert all((not x.ejecutable) and x.contratos == 0 and "NO EJECUTABLE" in x.tarjeta() for x in s)
    v2 = Validacion("opening_range", n_oos=900, expectancy_R=0.3, p_corregido=0.001, veredicto="PASA", corrida="x")
    s2 = escanear(bars, regimen_reglas(bars), opening_range, {"atr_stop": 1.0, "rr": 2.0}, cuenta, v2,
                  CONTRACTS["MES"], PresupuestoRiesgo(), ultimas_n=len(bars))
    assert any(x.ejecutable for x in s2)
    v3 = Validacion("opening_range")      # sin corrida
    assert not v3.aprobada and "sin corrida" in v3.linea()


def test_cli_version_y_ayuda(capsys):
    from hermes.cli import main
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
