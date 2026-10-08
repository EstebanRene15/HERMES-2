"""Ronda 3 (2026-10-08): atr_dia_prev, momentum_cierre (H11), fase1 --desde/--hasta, reporte --confirmacion."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.config import cfg  # noqa: E402
from hermes.core import data as D  # noqa: E402
from hermes.core import strategies as S  # noqa: E402
from hermes.core.engine import CostModel, backtest  # noqa: E402
from hermes.core.prop_sim import MES  # noqa: E402
from hermes.core.walkforward import fechas_pliegues  # noqa: E402
from hermes.fase1 import recortar_tramo  # noqa: E402

RAW = D.sintetico(n_dias=80, seed=11)
BARS = D.añadir_indicadores(D.filtrar_rth(RAW))
FECHAS = sorted(set(BARS.index.date))


# ------------------------------------------------------------ indicador --
def test_atr_dia_prev_es_media_14_del_rango_del_dia_previo():
    dia = BARS.groupby("fecha").agg(hi=("high", "max"), lo=("low", "min"))
    esperado = (dia.hi - dia.lo).rolling(14, min_periods=5).mean().shift(1)
    got = BARS.groupby("fecha")["atr_dia_prev"].first()
    pd.testing.assert_series_equal(got, esperado, check_names=False)
    assert np.isnan(got.iloc[:5]).all() and (got.iloc[6:] > 0).all()
    # constante dentro del día (es información del día previo)
    assert (BARS.groupby("fecha")["atr_dia_prev"].nunique(dropna=False) == 1).all()


def test_atr_dia_prev_es_causal():
    cort = D.añadir_indicadores(D.filtrar_rth(RAW.iloc[:390 * 40]))
    d = cort.index[-1].normalize()
    a = cort.loc[cort.index.normalize() == d, "atr_dia_prev"].iloc[0]
    b = BARS.loc[BARS.index.normalize() == d, "atr_dia_prev"].iloc[0]
    assert a == b


# ------------------------------------------------------ momentum_cierre --
def test_momentum_cierre_senal_1530_signo_umbral_y_stop():
    sigs = S.momentum_cierre(BARS, None, umbral_atr=0.5, stop_atr=0.5)
    assert len(sigs) > 0
    dias = pd.DatetimeIndex([BARS.index[s.idx] for s in sigs]).normalize()
    assert dias.is_unique
    con = {d.date() for d in dias}
    for s in sigs:
        t = BARS.index[s.idx]
        assert t.strftime("%H:%M") == "15:30"
        g = BARS[BARS.index.normalize() == t.normalize()]
        ap = g.loc[g.index.strftime("%H:%M") == "09:30", "open"].iloc[0]
        mov = BARS["close"].iloc[s.idx] - ap
        atr = BARS["atr_dia_prev"].iloc[s.idx]
        assert abs(mov) >= 0.5 * atr - 1e-9
        assert np.sign(mov) == s.direccion
        assert abs(abs(s.stop - BARS["close"].iloc[s.idx]) - 0.5 * atr) < 1e-9
        assert abs(s.target - BARS["close"].iloc[s.idx]) >= 50 * atr - 1e-9
    # exactamente los días que cumplen el umbral tienen señal (ni uno más ni uno menos)
    n_sin_0930 = 0
    for fecha, g in BARS.groupby("fecha"):
        fila = g[g.index.strftime("%H:%M") == "15:30"]
        ap = g.loc[g.index.strftime("%H:%M") == "09:30", "open"]
        atr = fila["atr_dia_prev"].iloc[0]
        if np.isnan(atr) or not len(ap):
            # sin ATR previo o sin barra 09:30 (el sintético cruza el cambio de horario): no se opera
            n_sin_0930 += int(not len(ap))
            assert fecha not in con, fecha
            continue
        mov = fila["close"].iloc[0] - ap.iloc[0]
        assert (fecha in con) == (abs(mov) >= 0.5 * atr), fecha
    assert n_sin_0930 > 0          # la prueba sí ejercita el camino "sin apertura exacta"


def test_momentum_cierre_umbral_mas_alto_es_subconjunto():
    a = {BARS.index[s.idx].date(): s.direccion for s in S.momentum_cierre(BARS, None, umbral_atr=0.5)}
    b = {BARS.index[s.idx].date(): s.direccion for s in S.momentum_cierre(BARS, None, umbral_atr=1.0)}
    assert set(b) <= set(a) and len(b) < len(a)
    assert all(a[k] == v for k, v in b.items())


def test_momentum_cierre_entra_1531_y_sale_fin_dia():
    sigs = S.momentum_cierre(BARS, None)
    t = backtest(BARS, sigs, CostModel(MES, 0.5, 0.5), 4, max_bars=60)
    assert len(t) == len(sigs)
    assert set(t["motivo"]) <= {"fin_dia", "stop"} and (t["motivo"] == "target").sum() == 0
    et = pd.DatetimeIndex(t["entry_time"]).strftime("%H:%M")
    assert (et == "15:31").all()
    xt = pd.DatetimeIndex(t.loc[t.motivo == "fin_dia", "exit_time"]).strftime("%H:%M")
    assert (xt == "15:59").all()
    # el riesgo por trade (R) es el stop de 0.5 ATR_d × 4 contratos × $5
    r_usd = (t["entrada"] - t["stop"]).abs() * 4 * 5
    assert (r_usd > 0).all() and np.allclose(t["pnl"] / r_usd, t["r_multiplo"])


def test_momentum_cierre_sin_barra_1530_o_0930_no_opera():
    sin_1530 = BARS[~((BARS.index.hour == 15) & (BARS.index.minute == 30))]
    assert S.momentum_cierre(sin_1530, None) == []
    sin_0930 = BARS[~((BARS.index.hour == 9) & (BARS.index.minute == 30))]
    assert S.momentum_cierre(sin_0930, None) == []
    assert S.momentum_cierre(BARS.iloc[:0], None) == []


def test_momentum_cierre_sin_regimen_y_config():
    assert "momentum_cierre" in S.SIN_REGIMEN
    reg = pd.Series("expansion", index=BARS.index, dtype=object)
    a = S.momentum_cierre(BARS, None)
    b = S.momentum_cierre(BARS, reg)
    assert [(s.idx, s.direccion) for s in a] == [(s.idx, s.direccion) for s in b]
    c = cfg()
    e = c.estrategias["momentum_cierre"]
    assert e["familia"] == "ronda3" and not e["requiere_regimen"] and e["max_bars"] == 60
    assert c.grilla("momentum_cierre") == {"umbral_atr": [0.5], "stop_atr": [0.5]}
    assert c.nombres_estrategias("ronda3") == ["momentum_cierre"]
    assert c.confirmacion["desde"] == "2023-01-03" and c.confirmacion["exploracion_hasta"] == "2022-12-30"


# ---------------------------------------------------------- --desde/--hasta --
def test_recortar_tramo_primer_oos_igual_desde():
    desde = str(FECHAS[50])
    b, info = recortar_tramo(BARS, desde, None, 40)
    assert min(b.index.date) == FECHAS[10] and max(b.index.date) == FECHAS[-1]
    assert info["oos_desde_efectivo"] == desde and info["sesiones"] == 70
    pl = fechas_pliegues(b, 40, 10)
    assert pl[0][2].date() == FECHAS[50]          # el primer OOS empieza exactamente en `desde`
    assert pl[0][0].date() == FECHAS[10]


def test_recortar_tramo_hasta_sin_calentamiento_y_errores():
    b2, info2 = recortar_tramo(BARS, None, str(FECHAS[30]), 40)
    assert min(b2.index.date) == FECHAS[0] and max(b2.index.date) == FECHAS[30] and info2["sesiones"] == 31
    # desde sin 40 sesiones previas: se usa lo que hay y el OOS efectivo se corre
    b3, info3 = recortar_tramo(BARS, str(FECHAS[5]), None, 40)
    assert min(b3.index.date) == FECHAS[0] and info3["oos_desde_efectivo"] == str(FECHAS[40])
    # un día que no es sesión (sábado) cae en la siguiente sesión
    sab = FECHAS[20] + pd.Timedelta(days=(5 - FECHAS[20].weekday()) % 7 or 7)
    b5, info5 = recortar_tramo(BARS, str(sab), None, 10)
    assert pd.Timestamp(info5["oos_desde_efectivo"]).date() > sab
    b4, info4 = recortar_tramo(BARS, None, None, 40)
    assert len(b4) == len(BARS) and info4["oos_desde_efectivo"] is None
    with pytest.raises(ValueError):
        recortar_tramo(BARS, "2099-01-01", None, 40)
    with pytest.raises(ValueError):
        recortar_tramo(BARS, None, "1990-01-01", 40)
    with pytest.raises(ValueError):
        recortar_tramo(BARS, str(FECHAS[60]), str(FECHAS[59]), 0)


def _csv_sintetico(tmp_path, dias):
    raw = D.sintetico(n_dias=dias, seed=5)
    # el generador suma días en tiempo absoluto: tras el cambio de horario de marzo la
    # sesión arranca a las 10:30 y no hay barra 09:30. Se reetiqueta a hora de pared
    # (09:30 → 15:59 cada día), como ocurre en los datos reales (100 % abren 09:30).
    fechas = pd.DatetimeIndex(raw.index).normalize().unique()
    idx = []
    for d in fechas:
        idx += list(pd.date_range(d.tz_localize(None).strftime("%Y-%m-%d") + " 09:30", periods=390, freq="1min",
                                  tz="America/New_York"))
    assert len(idx) == len(raw)
    raw = raw.set_index(pd.DatetimeIndex(idx, name="dt"))
    p = tmp_path / "mes_1m.csv"
    df = raw.reset_index().rename(columns={"dt": "datetime"})
    df["datetime"] = df["datetime"].dt.tz_convert("UTC")
    df.to_csv(p, index=False)
    return p


def test_fase1_desde_end_to_end_y_reporte_confirmacion(tmp_path, monkeypatch):
    from hermes import config as C
    from hermes.fase1 import correr
    from hermes.reporte import generar
    pm = _csv_sintetico(tmp_path, 100)
    pn = tmp_path / "mnq_1m.csv"
    pn.write_bytes(pm.read_bytes())
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    ex = tmp_path / "ex.json"
    ex.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(C.Config, "ruta", lambda self, k: {"exclusiones": ex, "carpeta": tmp_path, "cache": tmp_path / "cache"}[k])
    fechas = sorted(set(D.cargar_csv(pm).index.date))
    desde = str(fechas[50])
    out = tmp_path / "out"
    ver = correr({"MES": pm, "MNQ": pn}, out, rapido=True, estrategias=["momentum_cierre"], paths=20, horizonte=10,
                 dias_is=40, dias_oos=10, vigente=False, usar_cache=False, desde=desde, min_trades_is=5)
    assert len(ver) == 2 and (ver.clasif == "ninguno").all() and (ver.estrategia == "momentum_cierre").all()
    mat = pd.read_csv(out / "matriz.csv")
    assert (mat.combos == 1).all() and (ver.variantes >= ver.pliegues).all()   # 1 combinación: V = pliegues evaluados
    res = json.loads((out / "resumen.json").read_text(encoding="utf-8"))
    assert res["tramo_MES"]["oos_desde_efectivo"] == desde and res["tramo_MES"]["sesiones"] == 90
    assert res["datos_MES"]["dias"] == 90 and res["datos_MES"]["desde"] == str(fechas[10])
    man = json.loads((out / "manifiesto.json").read_text(encoding="utf-8"))
    assert man["parametros"]["desde"] == desde and man["parametros"]["hasta"] is None
    pl = pd.read_csv(out / "pliegues_MES_ninguno_base_momentum_cierre.csv")
    assert str(pl.oos_desde.iloc[0]) == desde
    tr = pd.read_csv(out / "trades_MES_ninguno_base_momentum_cierre.csv")
    assert (pd.to_datetime(tr.entry_time, utc=True).dt.tz_convert("America/New_York").dt.date >= fechas[50]).all()
    rep = generar(out, None, tmp_path / "REPORTE.md", confirmacion=out)
    txt = rep.read_text(encoding="utf-8")
    assert "## 2c. Veredictos — confirmación" in txt and f"primer OOS {desde}" in txt
    assert "### MES — confirmación" in txt and "**Confirmación**" in txt


def test_requiere_tramo_protege_el_holdout(tmp_path, monkeypatch):
    """Sin --desde/--hasta, momentum_cierre no corre: pedida por nombre falla; en el default se excluye."""
    from hermes import config as C
    from hermes.fase1 import correr
    pm = _csv_sintetico(tmp_path, 30)
    pn = tmp_path / "mnq_1m.csv"
    pn.write_bytes(pm.read_bytes())
    monkeypatch.setitem(os.environ, "DATABENTO_API_KEY", "")
    ex = tmp_path / "ex.json"
    ex.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(C.Config, "ruta", lambda self, k: {"exclusiones": ex, "carpeta": tmp_path, "cache": tmp_path / "cache"}[k])
    assert cfg().estrategias["momentum_cierre"]["requiere_tramo"] is True
    with pytest.raises(ValueError, match="requieren --desde/--hasta"):
        correr({"MES": pm, "MNQ": pn}, tmp_path / "o1", rapido=True, estrategias=["momentum_cierre"],
               paths=10, horizonte=5, dias_is=10, dias_oos=5, vigente=False, usar_cache=False)
    # default sin tramo: corre las demás y la excluye (se limita a una rápida para no tardar)
    import hermes.fase1 as F
    vistas = []
    orig = F.walk_forward_escenarios

    def espia(bars, est, *a, **k):
        vistas.append(est)
        return orig(bars, est, *a, **k)
    monkeypatch.setattr(F, "walk_forward_escenarios", espia)
    correr({"MES": pm}, tmp_path / "o2", rapido=True, estrategias=None, paths=10, horizonte=5,
           dias_is=10, dias_oos=5, vigente=False, usar_cache=False, min_trades_is=1)
    assert "momentum_cierre" not in vistas and "momentum_intradia" in vistas
    # con tramo, pedida por nombre, sí corre
    fechas = sorted(set(D.cargar_csv(pm).index.date))
    ver = correr({"MES": pm}, tmp_path / "o3", rapido=True, estrategias=["momentum_cierre"], paths=10, horizonte=5,
                 dias_is=10, dias_oos=5, vigente=False, usar_cache=False, min_trades_is=1, hasta=str(fechas[-1]))
    assert list(ver.estrategia) == ["momentum_cierre"]


def test_walkforward_estrategia_sin_senales_no_rompe():
    """Motor: una estrategia sin señales en toda la serie devuelve n=0, no TypeError (índice vacío con tz)."""
    from hermes.core.engine import CostModel
    from hermes.core.walkforward import walk_forward
    sin = BARS[~((BARS.index.hour == 15) & (BARS.index.minute == 30))]    # momentum_cierre no puede operar
    r = walk_forward(sin, "momentum_cierre", CostModel(MES, 0.5, 0.5), 4, 20, 10, verbose=False)
    assert r["metricas"]["n"] == 0 and r["n_pruebas"] > 0
