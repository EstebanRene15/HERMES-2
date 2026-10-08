"""Validación de datos (sin red), exclusiones, VALIDACION.md, CLI de señal y calibración."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import datos as DT  # noqa: E402
from hermes.calibracion import potencia_binaria  # noqa: E402
from hermes.core import data as D  # noqa: E402


def _csv(tmp_path, dias=12):
    raw = D.sintetico(n_dias=dias, seed=2)
    # agregar barras fuera de RTH, un día de cierre temprano y un roll
    df = raw.reset_index().rename(columns={"dt": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    fechas = sorted(set(raw.index.date))
    corto = fechas[4]
    df = df[~((pd.to_datetime(df["datetime"]).dt.tz_convert("America/New_York").dt.date == corto)
              & (pd.to_datetime(df["datetime"]).dt.tz_convert("America/New_York").dt.hour >= 13))]
    df["instrument_id"] = np.where(pd.to_datetime(df["datetime"]).dt.tz_convert("America/New_York").dt.date >= fechas[8], 2, 1)
    df["symbol"] = "MES.v.0"
    p = tmp_path / "mes_1m.csv"
    df.to_csv(p, index=False)
    return p, fechas, corto


def test_validar_y_exclusiones(tmp_path, monkeypatch):
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    p, fechas, corto = _csv(tmp_path)
    r = DT.validar(p, reporte=False, consultar_databento=False)
    assert r["duplicados_ts"] == 0 and r["ohlc_invalido"] == 0 and r["fuera_de_tick"] == 0
    assert r["pct_dias_abren_0930"] == 1.0
    assert str(corto) in r["dias_rth_incompletos"]
    assert r["dias_roll_rth"] == [str(fechas[8])]
    assert r["dias_degradados"] is None
    e = DT.decidir_exclusiones(r)
    assert str(corto) in e["dias"] and str(fechas[8]) in e["dias"] and e["n"] == 2
    res = {"mes": {"validacion": r, "exclusiones": e}}
    px = DT.escribir_exclusiones(res, tmp_path / "exclusiones.json")
    d = json.loads(px.read_text(encoding="utf-8"))
    assert d["mes"]["dias"] == e["dias"]
    assert D.leer_exclusiones(px, p) == e["dias"]
    md = DT.escribir_validacion_md(res, tmp_path / "VALIDACION.md")
    txt = md.read_text(encoding="utf-8")
    assert "Decisión de exclusión" in txt and "mes_1m.csv" in txt


def test_cmd_validar_escribe_archivos(tmp_path, monkeypatch):
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    p, _, _ = _csv(tmp_path)
    # redirigir rutas de la config a tmp
    from hermes import config as C
    c = C.cfg()
    monkeypatch.setattr(C.Config, "ruta", lambda self, k: {"exclusiones": tmp_path / "ex.json", "carpeta": tmp_path,
                                                            "cache": tmp_path / "cache"}[k])
    assert DT.cmd_validar([str(p)], escribir=True, consultar_databento=False) == 0
    assert (tmp_path / "ex.json").exists() and (tmp_path / "VALIDACION.md").exists() and (tmp_path / "validacion.json").exists()
    assert c.puerta["min_n_oos"] == 200


def test_descargar_sin_key_falla_claro(monkeypatch):
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    with pytest.raises(SystemExit, match="DATABENTO_API_KEY"):
        DT.planear(["MES"], "2024-01-01")


def test_senal_cli_sintetico_no_ejecutable(capsys, tmp_path, monkeypatch):
    from hermes.cli import main
    # sin corrida vigente → NO EJECUTABLE siempre
    monkeypatch.setattr("hermes.senal.corrida_vigente", lambda: None)
    rc = main(["senal", "--sintetico", "--dias", "40", "--estrategia", "opening_range", "--ultimas", "5000", "--json"])
    assert rc == 0
    # salida JSON: todas las señales con ejecutable False y contratos 0
    txt = capsys.readouterr().out
    i = txt.find("[")
    senales = json.loads(txt[i:]) if i >= 0 else []
    assert len(senales) > 0 and all((not s["ejecutable"]) and s["contratos"] == 0 for s in senales)


def test_potencia_binaria_monotona():
    assert potencia_binaria(0.30, 700, 12, sims=200) > potencia_binaria(0.05, 200, 276, sims=200)
