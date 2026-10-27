"""Fase 1c: exploración de alta frecuencia (72 pruebas, costos, descriptivo, guard del holdout)."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.exploracion import HASTA_EXPLORACION  # noqa: E402
from hermes.exploracion_hf import HORIZONTES, correr  # noqa: E402


def _parquet(tmp_path, nombre, seed, dias=30):
    raw = D.sintetico(n_dias=dias, seed=seed)
    # tramo de exploración: fechas dentro de 2021
    idx = pd.DatetimeIndex(raw.index)
    desplaz = pd.Timestamp("2021-03-01", tz=idx.tz) - idx[0].normalize()
    raw.index = idx + desplaz
    raw.index.name = "dt"
    p = tmp_path / nombre
    df = raw.reset_index()
    df["dt"] = df["dt"].dt.tz_convert("UTC")
    df.rename(columns={"dt": "datetime"}).to_parquet(p)
    return p


def test_hf_72_pruebas_netas_de_costo_y_descriptivo(tmp_path, monkeypatch):
    from hermes import config as C
    c = C.cfg()
    raw = dict(c.como_dict())
    raw["datos"] = {**raw["datos"], "cache": str(tmp_path / "cache"), "exclusiones": str(tmp_path / "ex.json")}
    monkeypatch.setattr(C, "RAIZ", tmp_path)
    cc = C.Config(raw=C._congelar(raw), origen=c.origen)
    mes, mnq = _parquet(tmp_path, "mes_1m.parquet", 5), _parquet(tmp_path, "mnq_1m.parquet", 6)
    out = tmp_path / "hf"
    res = correr({"MES": mes, "MNQ": mnq}, out, cc, comando="test")
    assert len(res) == 4 * 9 * 2 == 72
    assert set(res.contrato) == {"MES", "MNQ"} and res.operable.all()
    # neto = efecto − costo RT del contrato (MES 1,99 ticks; MNQ 3,48)
    fila = res[(res.contrato == "MES") & (res.prueba == "incondicional_h1")].iloc[0]
    assert fila.costo_ticks == pytest.approx(1.992, abs=1e-3) and fila.efecto_neto_ticks == pytest.approx(fila.efecto - 1.992, abs=1e-6)
    assert all(f"_h{h}" in " ".join(res.prueba) for h in HORIZONTES)
    j = json.loads((out / "resumen.json").read_text(encoding="utf-8"))
    d = j["descriptivo"]["MNQ"]
    assert d["costo_rt_ticks_futuro"] == pytest.approx(3.48) and d["costo_rt_ticks_cfd_spread"] == pytest.approx(3.6)
    assert d["p_minima_objetivo_simetrico"]["k8"]["futuro"] == pytest.approx(0.5 + 3.48 / 16)
    assert (out / "hf_continuacion_MES.csv").exists() and (out / "manifiesto.json").exists()
    # la regla de candidata es exactamente |t| ≥ 3,5 y neto ≥ +1 tick (el sintético tiene días de tendencia
    # con deriva, así que SÍ puede producir candidatas: eso no dice nada del mercado real)
    esperado = (res.t.abs() >= 3.5) & (res.efecto_neto_ticks >= 1.0)
    assert (res.candidata.astype(bool) == esperado.fillna(False)).all()


def test_hf_no_invade_el_holdout(tmp_path):
    with pytest.raises(ValueError):
        correr({"MES": tmp_path / "x.parquet"}, tmp_path / "o", cfg(), hasta="2023-06-01")
    assert HASTA_EXPLORACION == "2022-12-30"


def test_hf_corrida_real_archivada_cero_candidatas():
    """La corrida del 2026-10-26 está versionada: ninguna celda pasa el umbral; la señal más fuerte no cubre el costo."""
    p = Path(__file__).resolve().parent.parent / "output" / "exploracion_hf" / "resumen.csv"
    if not p.exists():
        pytest.skip("sin corrida archivada")
    r = pd.read_csv(p)
    assert len(r) == 72 and int(r.candidata.sum()) == 0
    top = r.iloc[0]
    assert top.contrato == "MNQ" and top.prueba == "incondicional_h1" and top.efecto_neto_ticks < 0
