"""Bitácora de operaciones (hermes/bots/operaciones.py) con un MT5 falso: deals, órdenes y barras sintéticas."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.bots import operaciones as OP  # noqa: E402
from hermes.bots.bitacora import Bitacora  # noqa: E402
from hermes.bots.bot import ConfigBot, motivo_de_salida  # noqa: E402

ET = "America/New_York"
BOT = ConfigBot("nq_test", "NQ", "H18", {"rr": 2.0}, magic=27101, riesgo_usd=25.0, expectativa={"exp_base": 0.03, "n": 883})
SIM = BOT.simbolo


def _dia(fecha: str, patron: str) -> pd.DataFrame:
    """Minutos de un día: rango de apertura 100–101 (09:30), ruptura al alza con cierre 101,5 en la barra 09:45 y después
    "stop" (cae a 99,5 a las 10:40) o "sube" (sube a 105 a las 13:00)."""
    idx = pd.date_range(f"{fecha} 00:00", f"{fecha} 23:59", freq="1min", tz=ET)
    m = idx.hour * 60 + idx.minute
    c = np.full(len(idx), 100.5)
    rampa = (m >= 9 * 60 + 45) & (m < 10 * 60)
    c[rampa] = 100.6 + (m[rampa] - (9 * 60 + 45)) * (0.9 / 14)
    t = (m - 10 * 60).astype(float)
    if patron == "stop":
        c[m >= 10 * 60] = np.maximum(99.5, 101.5 - 0.05 * t[m >= 10 * 60])
    else:
        c[m >= 10 * 60] = np.minimum(105.0, 101.5 + (3.5 / 180) * t[m >= 10 * 60])
    o = np.r_[c[0], c[:-1]]
    hi, lo = np.maximum(o, c) + 0.02, np.minimum(o, c) - 0.02
    orb = (m >= 9 * 60 + 30) & (m < 9 * 60 + 45)
    hi[orb], lo[orb] = 100.6, 100.4
    hi[m == 9 * 60 + 31], lo[m == 9 * 60 + 33] = 101.0, 100.0
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "spread": 0.02}, index=idx)


M1 = pd.concat([_dia("2024-03-05", "stop"), _dia("2024-03-06", "sube"), _dia("2024-03-07", "sube"), _dia("2024-03-08", "stop")])
M15 = M1.resample("15min").agg({"open": "first", "high": "max", "low": "min", "close": "last", "spread": "mean"}).dropna()


def _t(x: str) -> pd.Timestamp:
    return pd.Timestamp(x, tz=ET)


def _deal(ticket, pid, t, tipo, entrada, razon, vol, precio, profit=0.0, comentario="", magic=27101):
    return {"ticket": ticket, "posicion": pid, "orden": ticket, "hora_et": _t(t), "tipo": tipo, "entrada": entrada, "razon": razon,
            "volumen": vol, "precio": precio, "profit": profit, "comision": 0.0, "swap": 0.0, "fee": 0.0, "magic": magic,
            "comentario": comentario, "simbolo": SIM}


class _Fuente:
    def __init__(self):
        self.lista = [
            # día 1: largo 0,82 @ 101,52, stop 100 tocado (razón 4 = SL del broker)
            _deal(1, 1001, "2024-03-05 10:00:05", 0, 0, 3, 0.82, 101.52, comentario="b:nq_test:050945"),
            _deal(2, 1001, "2024-03-05 10:30:10", 1, 1, 4, 0.82, 100.0, profit=-24.93, comentario="[sl 100.00]"),
            # día 2: misma ruptura; cerrada a mano a las 11:00 (razón 0) antes de tocar el objetivo
            _deal(3, 1002, "2024-03-06 10:00:05", 0, 0, 3, 0.82, 101.52, comentario="b:nq_test:060945"),
            _deal(4, 1002, "2024-03-06 11:00:00", 1, 1, 0, 0.82, 102.6, profit=17.71, magic=0),
        ]
        self.sltp = {1001: (100.0, 104.56), 1002: (100.0, 104.56), 1003: (100.0, 104.56)}

    def cuenta(self):
        return "DEMO"

    def deals(self):
        return list(self.lista)

    def ordenes(self, pid):
        sl, tp = self.sltp.get(pid, (0.0, 0.0))
        primero = min(d["ticket"] for d in self.lista if d["posicion"] == pid)
        return [{"ticket": primero, "sl": sl, "tp": tp, "comentario": "", "magic": 27101}]

    def barras(self, simbolo, tf, desde, hasta):
        df = M1 if tf == "M1" else M15
        return df[(df.index >= desde) & (df.index <= hasta)]

    def spec(self, simbolo):
        return {"vol_min": 0.01, "vol_step": 0.01, "valor_punto": 20.0}


def _bitacora(tmp_path) -> Bitacora:
    reloj = {"t": _t("2024-03-04 20:00")}
    bit = Bitacora(tmp_path / "bit", reloj=lambda: reloj["t"])

    def en(t, tipo, actor, **d):
        reloj["t"] = _t(t)
        bit.registrar(tipo, actor, **d)

    en("2024-03-04 20:00", "arranque", "nq_test", pid=1)
    for dia, tk in (("2024-03-05", 1001), ("2024-03-06", 1002)):
        sid = f"nq_test-{dia.replace('-', '')}0945"
        en(f"{dia} 09:30", "revision", "hermes", resumen="ok")
        en(f"{dia} 10:00:03", "senal", "nq_test", senal_id=sid, barra_et=f"{dia} 09:45:00-05:00", direccion="largo",
           cierre_senal=101.5, stop=100.0, salida_et=f"{dia} 15:30:00-05:00", rr=2.0, precio=101.52, volumen=0.82,
           riesgo_pts=1.52, riesgo_usd=24.93, objetivo=104.56, spread=0.02, multiplicador=1.0,
           filtros_fase4={"F1": True, "F2": False}, decision_et=f"{dia} 10:00:03.500")
        en(f"{dia} 10:00:05", "orden", "nq_test", senal_id=sid, ticket=tk, precio=101.52, volumen=0.82)
    # día 3: Hermes apagado (ninguna entrada); día 4: señal bloqueada por volumen
    en("2024-03-08 09:30", "revision", "hermes", resumen="ok")
    en("2024-03-08 10:00:03", "senal_bloqueada", "nq_test", senal_id="nq_test-202403080945", motivo="volumen bajo el mínimo del broker con este riesgo",
       multiplicador=0.5, barra_et="2024-03-08 09:45:00-05:00", direccion="largo")
    return bit


def _sinc(tmp_path, fuente, **kw):
    return OP.sincronizar(bit=kw.pop("bit"), bots=[BOT], raiz=tmp_path, fuente=fuente, ahora=_t("2024-03-09 12:00"),
                          inicio="2024-03-01", **kw)


def test_motivo_de_salida_sale_de_la_razon_del_broker():
    assert motivo_de_salida({"razon": 0, "comentario": ""}) == ("manual", "manual_terminal")
    assert motivo_de_salida({"razon": 1, "comentario": ""}) == ("manual", "manual_movil")
    assert motivo_de_salida({"razon": 4, "comentario": "[sl 1.1]"}) == ("stop", "broker_sl")
    assert motivo_de_salida({"razon": 5, "comentario": "[tp 1.2]"}) == ("objetivo", "broker_tp")
    assert motivo_de_salida({"razon": 3, "comentario": "hermes:tiempo"}, "tiempo") == ("tiempo", "bot")
    assert motivo_de_salida({"razon": 3, "comentario": "hermes:limite_diario"}) == ("limite_diario", "gestor")
    assert motivo_de_salida({"comentario": "[sl 1.1]"}) == ("stop", "broker_sl")            # deal sin razón legible


def test_operaciones_unen_mt5_bitacora_backtest_y_m1(tmp_path):
    bit = _bitacora(tmp_path)
    r = _sinc(tmp_path, _Fuente(), bit=bit)
    assert r["nuevas"] == 2 and r["total"] == 2 and r["abiertas"] == 0
    ops = {f["ticket"]: f for f in OP._leer_jsonl(bit.raiz / "operaciones" / "operaciones.jsonl")}
    a, b = ops[1001], ops[1002]
    # salida por stop del broker: R ≈ −1, la regla desde el fill da lo mismo (control) y el backtest replica la señal
    assert a["motivo_salida"] == "stop" and a["cerrado_por"] == "broker_sl" and a["r"] == pytest.approx(-1.0, abs=0.01)
    assert a["r_regla"] == pytest.approx(-1.0, abs=1e-6) and a["motivo_regla"] == "stop"
    assert a["motivo_backtest"] == "stop" and a["entrada_backtest"] == pytest.approx(101.5)
    assert a["desvio_entrada_pts"] == pytest.approx(0.02) and a["desvio_tiempo_pts"] == pytest.approx(0.0, abs=1e-9)
    assert a["latencia_s"] == pytest.approx(5.0) and a["latencia_decision_s"] == pytest.approx(3.5)
    assert a["en_plan"] and a["tamano_autorizado"] and a["salida_por_regla"] and a["calidad_proceso"] == 5
    assert a["mae_r"] > 0.9 and a["filtros_fase4"] == "F1✓ F2✗" and a["cuenta"] == "DEMO"
    # cierre a mano: marcado, calidad 3 y el contrafactual de la regla (el objetivo se tocaba después)
    assert b["motivo_salida"] == "manual" and b["cerrado_por"] == "manual_terminal" and not b["salida_por_regla"]
    assert b["calidad_proceso"] == 3 and "a mano" in b["nota"]
    assert b["r_regla"] == pytest.approx(2.0, abs=1e-6) and b["motivo_regla"] == "objetivo"
    res = json.loads((bit.raiz / "operaciones" / "resumen.json").read_text(encoding="utf-8"))
    assert res["intervenciones_manuales"]["n"] == 1 and res["intervenciones_manuales"]["r_regla"] == pytest.approx(2.0, abs=1e-6)
    assert res["matriz_proceso_resultado"] == {"proceso_ok_gana": 0, "proceso_ok_pierde": 1, "proceso_mal_gana": 1, "proceso_mal_pierde": 0}


def test_senales_con_destino_y_r_del_backtest(tmp_path):
    bit = _bitacora(tmp_path)
    _sinc(tmp_path, _Fuente(), bit=bit)
    s = pd.read_csv(bit.raiz / "operaciones" / "senales.csv")
    d = dict(zip(s["barra_et"].str[:10], s["destino"]))
    assert d == {"2024-03-05": "operada", "2024-03-06": "operada", "2024-03-07": "perdida", "2024-03-08": "bloqueada"}
    det = dict(zip(s["barra_et"].str[:10], s["detalle"].fillna("")))
    assert det["2024-03-07"] == "Hermes apagado" and "volumen" in det["2024-03-08"]
    assert s["detectable_en_vivo"].all() and s["r_backtest_base"].notna().all()
    assert s.loc[s["barra_et"].str[:10] == "2024-03-06", "motivo_backtest"].item() == "objetivo"


def test_solo_anexa_lo_nuevo_y_rehacer_reescribe(tmp_path):
    bit = _bitacora(tmp_path)
    f = _Fuente()
    _sinc(tmp_path, f, bit=bit)
    p = bit.raiz / "operaciones" / "operaciones.jsonl"
    assert _sinc(tmp_path, f, bit=bit)["nuevas"] == 0 and len(p.read_text(encoding="utf-8").splitlines()) == 2
    f.lista += [_deal(5, 1003, "2024-03-07 10:00:05", 0, 0, 3, 0.82, 101.52, magic=27101),
                _deal(6, 1003, "2024-03-07 12:30:00", 1, 1, 5, 0.82, 104.56, profit=49.86)]
    r = _sinc(tmp_path, f, bit=bit)
    assert r["nuevas"] == 1 and len(p.read_text(encoding="utf-8").splitlines()) == 3
    fila = OP._leer_jsonl(p)[-1]
    assert fila["motivo_salida"] == "objetivo" and fila["senal_id"] is None and not fila["en_plan"]   # sin orden en la bitácora
    assert _sinc(tmp_path, f, bit=bit, rehacer=True)["nuevas"] == 3 and len(p.read_text(encoding="utf-8").splitlines()) == 3
    car = bit.raiz / "operaciones"
    excel = (car / "operaciones_excel.csv").read_bytes()
    assert excel.startswith(b"\xef\xbb\xbf") and b";" in excel.splitlines()[0]
    md = (car / "BITACORA.md").read_text(encoding="utf-8")
    assert "#1001" in md and "#1002" in md and "manual_terminal" in md and "No es evidencia de ventaja" in md


def test_una_posicion_abierta_no_entra_y_se_lista(tmp_path):
    bit = _bitacora(tmp_path)
    f = _Fuente()
    f.lista.append(_deal(7, 1004, "2024-03-08 10:00:05", 0, 0, 3, 0.5, 101.52))
    r = _sinc(tmp_path, f, bit=bit)
    assert r["abiertas"] == 1 and r["total"] == 2
    assert "Posiciones abiertas" in (bit.raiz / "operaciones" / "BITACORA.md").read_text(encoding="utf-8")


def test_volumen_igual_que_el_bot():
    spec = {"vol_min": 0.01, "vol_step": 0.01, "valor_punto": 20.0}
    assert OP.volumen(25.0, 125.0, spec) == 0.01 and OP.volumen(25.0, 126.0, spec) == 0.0
    assert OP.volumen(12.5, 62.5, spec) == 0.01 and OP.volumen(12.5, 63.0, spec) == 0.0
