"""Fase 4 (indicadores): definiciones iguales a las del MT5 (RSI y ADX de Wilder, MACD con señal SMA), sin mirar
adelante (SMA20 diaria, rango de referencia), las 39 celdas pre-registradas, filtros que parten la muestra, el holdout
solo para candidatas, la regla de aplicación y la lectura en vivo que usan los bots."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.multiactivo import indicadores as I  # noqa: E402

ET = "America/New_York"


def _m15(dias: int = 40, semilla: int = 7) -> pd.DataFrame:
    """Barras M15 de 24 h (días hábiles) con camino aleatorio, volumen y spread."""
    rng = np.random.default_rng(semilla)
    idx = pd.date_range("2024-01-01 18:00", periods=dias * 96, freq="15min", tz=ET)
    idx = idx[idx.dayofweek < 5]
    p = 100 + np.cumsum(rng.normal(0, 0.2, len(idx)))
    ab = np.r_[p[0], p[:-1]]
    return pd.DataFrame({"open": ab, "high": np.maximum(ab, p) + 0.1, "low": np.minimum(ab, p) - 0.1, "close": p,
                         "volume": rng.integers(1, 50, len(idx)).astype(float), "spread": 0.01}, index=idx)


def _rsi_mt5(c: np.ndarray, n: int = 14) -> np.ndarray:
    """RSI.mq5: semilla = media simple de las n primeras diferencias, después Wilder."""
    d = np.diff(c)
    out = np.full(len(c), np.nan)
    sube, baja = np.clip(d[:n], 0, None).mean(), np.clip(-d[:n], 0, None).mean()
    for i in range(n, len(c)):
        if i > n:
            sube = (sube * (n - 1) + max(d[i - 1], 0)) / n
            baja = (baja * (n - 1) + max(-d[i - 1], 0)) / n
        out[i] = 100 - 100 / (1 + sube / baja)
    return out


def test_rsi_igual_al_del_mt5_despues_del_calentamiento():
    df = _m15(10)
    mio, mt5 = I.rsi(df["close"]).to_numpy(), _rsi_mt5(df["close"].to_numpy())
    assert np.allclose(mio[300:], mt5[300:], atol=1e-6)


def test_adx_alto_en_tendencia_y_bajo_en_vaiven():
    idx = pd.date_range("2024-01-02", periods=400, freq="15min", tz=ET)
    sube = pd.DataFrame({"high": np.arange(400.0) + 1, "low": np.arange(400.0), "close": np.arange(400.0) + 0.5}, index=idx)
    vaiven = np.where(np.arange(400) % 2, 101.0, 100.0)
    lado = pd.DataFrame({"high": vaiven + 0.5, "low": vaiven - 0.5, "close": vaiven}, index=idx)
    assert I.adx_wilder(sube).iloc[-1] > 90
    assert I.adx_wilder(lado).iloc[-1] < 20


def test_macd_con_senal_sma9_como_el_mt5():
    df = _m15(5)
    principal, senal = I.macd(df["close"])
    assert np.allclose((I.ema(df["close"], 12) - I.ema(df["close"], 26)).to_numpy(), principal.to_numpy())
    assert senal.iloc[-1] == pytest.approx(principal.iloc[-9:].mean())


def test_sma_diaria_solo_con_dias_completos():
    df = _m15(30)
    base = I.sma_diaria(df)
    otro = df.copy()
    otro.iloc[-1, otro.columns.get_loc("close")] += 50.0          # el día en curso no entra en su propia media
    assert base.iloc[-1] == pytest.approx(I.sma_diaria(otro).iloc[-1])
    assert base.iloc[: 96 * 15].isna().all()                       # sin 20 días completos no hay media


def test_rango_de_referencia_sin_mirar_adelante():
    df = _m15(45)
    ref, med = I.rango_referencia(df, "H18")
    dia = df.index[df.index.date == df.index[-200].date()]
    antes = dia[(dia.hour * 60 + dia.minute) < 9 * 60 + 30]
    assert ref.loc[antes].isna().all()                             # antes de cerrar la barra 09:30 no se conoce
    b0930 = dia[(dia.hour == 9) & (dia.minute == 30)][0]
    assert ref.loc[b0930] == pytest.approx(df.loc[b0930, "high"] - df.loc[b0930, "low"])
    previos = df[(df.index.hour == 9) & (df.index.minute == 30) & (df.index < b0930)]
    assert med.loc[b0930] == pytest.approx((previos["high"] - previos["low"]).iloc[-20:].median())


def test_las_39_celdas_pre_registradas():
    assert I.V == 39 and len(I.celdas()) == 39
    assert ("xau_asia", "F10") not in I.celdas()                   # VWAP solo en los bots ORB
    assert sum(1 for b, f in I.celdas() if f == "F10") == 3


def test_cada_filtro_parte_la_muestra_del_bot(monkeypatch):
    monkeypatch.setattr(I, "dias_fomc", lambda raiz: frozenset())
    df = _m15(40)
    r = I.evaluar(df, "nq_orb", "2024-01-01")
    assert r["base"]["n"] > 10
    for k, f in r["filtros"].items():
        assert f["n"] + f["n_quitadas"] == r["base"]["n"], k        # una señal por día: dejar + quitar = base
    assert r["filtros"]["F8"]["n"] + r["filtros"]["F9"]["n"] <= r["base"]["n"]


def _falso_evaluar(piloto: set):
    def ev(df, bot, desde, hasta=None, filtros=None, v_total=I.V):
        h = I.BOTS[bot][0]
        fs = {k: {"hipotesis": I.FILTROS[k][0], "nombre": I.FILTROS[k][1], "n": 300, "exp_base": 0.1, "exp_estres": 0.05,
                  "p": 0.001, "p_sidak": 0.01, "acierto": 0.5, "dif_R": 0.1, "p_dif": 0.2, "n_quitadas": 300,
                  "exp_quitadas": 0.0, "piloto": (bot, k) in piloto} for k in (filtros or I.filtros_de(h))}
        return {"bot": bot, "hipotesis": h, "instrumento": I.BOTS[bot][1], "desde": desde, "hasta": hasta or "2026-10-28",
                "senales": 600, "base": {"n": 600, "exp_base": 0.0, "exp_estres": -0.05, "p": 0.5}, "filtros": fs,
                "_ops": {"base": [], **{k: [] for k in fs}}}
    return ev


def test_holdout_solo_para_candidatas_y_regla_de_aplicacion(monkeypatch, tmp_path):
    llamadas = []
    monkeypatch.setattr(I, "evaluar", _falso_evaluar(set()))
    r = I.correr(tmp_path, exploracion_fn=lambda ins: None, holdout_fn=lambda ins: llamadas.append(ins))
    assert llamadas == [] and r["holdout"] == [] and r["aplicar"] == {}

    monkeypatch.setattr(I, "evaluar", _falso_evaluar({("es_orb", "F2"), ("es_orb", "F6")}))
    r = I.correr(tmp_path, exploracion_fn=lambda ins: None, holdout_fn=lambda ins: llamadas.append(ins))
    assert llamadas == ["ES"]                                       # un solo CFD, abierto solo por las candidatas
    assert {(x["bot"], x["filtro"]) for x in r["holdout"]} == {("es_orb", "F2"), ("es_orb", "F6")}
    assert all(x["candidatas_k"] == 2 and x["veredicto"] == "PASA" for x in r["holdout"])
    assert set(r["aplicar"]) == {"es_orb"}                          # un filtro por bot, aunque pasen dos
    m = (tmp_path / "mt5.json").read_text(encoding="utf-8")
    assert '"aplicado": "F2"' in m or '"aplicado": "F6"' in m


def test_lectura_en_vivo_con_filtros():
    df = _m15(30)
    lec = I.lectura(df, "H18", -1, +1)
    assert set(lec["filtros"]) == set(I.filtros_de("H18"))
    assert all(isinstance(v["deja"], bool) for v in lec["filtros"].values())
    assert lec["filtros"]["F1"]["deja"] == (lec["cierre"] > lec["ema50"])
    assert "F10" not in I.lectura(df, "H20", -1, +1)["filtros"]
    assert "filtros" not in I.lectura(df, "H18")                    # sin dirección: solo valores
