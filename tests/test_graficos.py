"""Gráficos: se generan desde carpetas de output sin tocar números (smoke test en sintético)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import exploracion as X  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.fase1 import correr  # noqa: E402
from hermes.graficos import graficos_exploracion, graficos_fase1  # noqa: E402


def _csv(tmp_path, nombre, seed, dias):
    raw = D.sintetico(n_dias=dias, seed=seed, prob_dia_tendencia=0.0, reversion=0.0)
    df = raw.reset_index().rename(columns={"dt": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    p = tmp_path / nombre
    df.to_csv(p, index=False)
    return p


def test_graficos_desde_output(tmp_path, monkeypatch):
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    from hermes import config as C
    monkeypatch.setattr(C.Config, "ruta", lambda self, k: {"exclusiones": tmp_path / "no.json", "carpeta": tmp_path,
                                                            "cache": tmp_path / "cache"}[k])
    pm, pn = _csv(tmp_path, "mes_1m.csv", 8, 100), _csv(tmp_path, "mnq_1m.csv", 9, 100)
    X.correr({"MES": pm, "MNQ": pn}, tmp_path / "expl", hasta="2025-04-01", forzar_holdout=True)
    correr({"MES": pm, "MNQ": pn}, tmp_path / "f1", rapido=True, estrategias=["opening_range", "momentum_intradia"],
           paths=10, horizonte=10, dias_is=40, dias_oos=10, vigente=False, usar_cache=False)
    g1 = graficos_exploracion(tmp_path / "expl", tmp_path / "g")
    g2 = graficos_fase1(tmp_path / "f1", tmp_path / "g")
    nombres = {p.name for p in g1 + g2}
    assert {"exploracion_lead_lag.png", "exploracion_autocorrelacion.png", "exploracion_hora_dow_MES.png",
            "exploracion_condicionado_MNQ.png", "fase1_expectancy_celdas.png", "fase1_equity_oos_MES.png"} <= nombres
    assert all(p.exists() and p.stat().st_size > 5000 for p in g1 + g2)
    # las notas al pie salen de los archivos, no de literales
    import pandas as pd
    ver = pd.read_csv(tmp_path / "f1" / "veredictos.csv")
    from hermes.graficos import nota_puerta_de
    assert nota_puerta_de(ver) == ("ninguna celda pasa la puerta" if (ver.veredicto == "PASA").sum() == 0
                                   else f"{int((ver.veredicto == 'PASA').sum())} celda(s) pasan la puerta")
    ver2 = ver.copy()
    ver2.loc[0, "veredicto"] = "PASA"
    assert nota_puerta_de(ver2) == "1 celda(s) pasan la puerta"


def test_graficos_con_carpetas_vacias(tmp_path):
    assert graficos_exploracion(tmp_path / "vacia_expl", tmp_path / "g") == []
    assert graficos_fase1(tmp_path / "vacia_f1", tmp_path / "g") == []
