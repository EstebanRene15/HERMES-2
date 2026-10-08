"""Mapa de anomalías: corre en sintético, cuenta las pruebas y respeta el corte del tramo de exploración."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import exploracion as X  # noqa: E402
from hermes.core import data as D  # noqa: E402


def _csv(tmp_path, nombre, seed, dias=120):
    # mercado nulo: sin días de tendencia ni reversión (el generador con drift sí tiene "anomalías")
    raw = D.sintetico(n_dias=dias, seed=seed, prob_dia_tendencia=0.0, reversion=0.0)
    df = raw.reset_index().rename(columns={"dt": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    p = tmp_path / nombre
    df.to_csv(p, index=False)
    return p, raw


def test_efecto_cluster_y_bootstrap():
    rng = np.random.default_rng(1)
    v = rng.normal(0.5, 1.0, 2000)
    d = np.repeat(np.arange(100), 20)
    e = X._efecto(v, d, n_boot=100)
    assert abs(e["efecto"] - 0.5) < 0.1 and e["t"] > 10 and e["ic_lo"] < e["efecto"] < e["ic_hi"]
    assert np.isnan(X._efecto(v[:5], d[:5])["efecto"])


def test_mapa_sintetico_cuenta_pruebas_y_corta(tmp_path, monkeypatch):
    pm, raw = _csv(tmp_path, "mes_1m.csv", 5)
    pn, _ = _csv(tmp_path, "mnq_1m.csv", 6)
    from hermes import config as C
    monkeypatch.setattr(C.Config, "ruta", lambda self, k: {"exclusiones": tmp_path / "no.json", "carpeta": tmp_path,
                                                            "cache": tmp_path / "cache"}[k])
    fechas = sorted(set(raw.index.date))
    hasta = str(fechas[80])
    # el sintético vive en 2025 (> holdout): sin opt-in explícito se rechaza
    with pytest.raises(ValueError):
        X.correr({"MES": pm, "MNQ": pn}, tmp_path / "out", hasta=hasta)
    res = X.correr({"MES": pm, "MNQ": pn}, tmp_path / "out", hasta=hasta, forzar_holdout=True)
    info = json.loads((tmp_path / "out" / "resumen.json").read_text(encoding="utf-8"))
    assert info["datos"]["MES"]["hasta"] == hasta and info["holdout_forzado"] is True
    assert X.correr.__defaults__ is not None   # el default sigue siendo el tramo pre-registrado
    assert X.HASTA_EXPLORACION == "2022-12-30"
    assert set(res.item) == {"1_autocorr", "2_hora_dow", "3_condicionado", "4_gap", "5_primera_ultima", "6_lead_lag", "7_extremos"}
    assert 150 <= len(res) <= 210
    assert set(res.columns) >= {"efecto", "t", "ic_lo", "ic_hi", "operable", "efecto_neto_ticks", "candidata"}
    # en sintético nulo-ish, las candidatas deben ser pocas o ninguna
    assert res.candidata.sum() <= 3
    assert (tmp_path / "out" / "manifiesto.json").exists() and (tmp_path / "out" / "lead_lag.csv").exists()
    ll = pd.read_csv(tmp_path / "out" / "lead_lag.csv")
    assert list(ll.k) == list(range(-5, 6))
