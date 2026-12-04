"""Gráficos del MT5 (hermes/bots/graficos.py): hora del servidor, niveles del bot salidos del mismo código de señales
(rango 09:30, entrada, stop, objetivo 2 R, salida 15:45 o 13:45 con FOMC), panel con la Fase 4, escritura solo si
cambia, y el bot que registra en cada señal qué filtros la habrían dejado sin dejar de operar."""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.bots import graficos as G  # noqa: E402
from hermes.bots.bitacora import Bitacora  # noqa: E402
from hermes.bots.bot import Bot, ConfigBot  # noqa: E402
from hermes.ejecucion.broker import Especificacion, Fill, Posicion, Tick  # noqa: E402

ET = "America/New_York"


def _df() -> pd.DataFrame:
    idx = pd.date_range("2024-03-05 09:30", periods=4, freq="15min", tz=ET)
    return pd.DataFrame({"open": [100, 100.5, 101, 102.6], "high": [101, 101.2, 103, 103], "low": [99, 100, 100.8, 102.4],
                         "close": [100.5, 100.9, 102.5, 102.8], "volume": 1.0, "spread": 0.02}, index=idx)


def _cfg() -> ConfigBot:
    return ConfigBot("nq_test", "NQ", "H18", {"rr": 2.0}, magic=1, riesgo_usd=25.0,
                     expectativa={"n": 883, "exp_base": 0.03, "exp_estres": 0.007, "p": 0.19, "desde": "2019-05-06", "hasta": "2022-12-30"})


def test_hora_del_servidor_es_ny_mas_7():
    assert G.srv(pd.Timestamp("2026-10-29 09:30", tz=ET)) == "2026.10.29 16:30"
    assert G.srv(pd.Timestamp("2026-01-15 18:00", tz=ET)) == "2026.01.16 01:00"


def test_niveles_del_orb_salen_del_codigo_del_bot():
    filas = G.niveles(_df(), "H18", {"rr": 2.0})
    por = {f[0]: f for f in filas}
    assert por["RANGO"][1:5] == ("2024.03.05 16:30", "2024.03.05 18:45", 101.0, 99.0)
    assert por["SENAL"][1:5] == ("2024.03.05 17:15", "2024.03.05 22:45", 102.6, 1)      # entra 10:15, sigue en curso
    assert por["STOP"][3] == 99.0
    assert abs(por["OBJETIVO"][3] - (102.6 + 2 * 3.6)) < 1e-9
    assert por["SALIDA"][1] == "2024.03.05 22:45"                                        # 15:45 ET
    fomc = G.niveles(_df(), "H18", {"rr": 2.0, "fomc": frozenset({"2024-03-05"})})
    assert [f for f in fomc if f[0] == "SALIDA"][0][1] == "2024.03.05 20:45"            # 13:45 ET los días de FOMC


def test_exportador_codifica_y_solo_escribe_si_cambia(tmp_path, monkeypatch):
    f4 = tmp_path / "mt5.json"
    f4.write_text(json.dumps({"bots": {"nq_test": {"mejor": "F2", "aplicado": None,
                                                   "filtros": {"F2": {"exp_estres": 0.023, "piloto": False, "holdout": None}}}}}),
                  encoding="utf-8")
    monkeypatch.setattr(G, "FASE4", f4)
    ex = G.Exportador(carpeta=tmp_path / "Files")
    ahora = pd.Timestamp("2024-03-05 10:31", tz=ET)
    ind = {"barra_et": "2024-03-05 10:15:00-05:00", "rsi": 61.2, "adx": 24.0, "macd": 1.5, "macd_senal": 1.1,
           "largo": {k: True for k in G.I.filtros_de("H18")}, "corto": {k: False for k in G.I.filtros_de("H18")}}
    ex.exportar(_cfg(), _df(), {"rr": 2.0}, ind, {"multiplicador": 0.5}, {}, ahora)
    panel = (tmp_path / "Files" / "nq_test_panel.txt").read_bytes().decode("utf-16-le")
    assert panel.startswith("HERMES · nq_test") and "riesgo ×0.5" in panel and "EMA200" in panel and "no pasa el piloto" in panel
    assert "EMA50 L:sí C:no" in panel and "10:15 ET (10:15 COL)" in panel          # 5-mar-2024: sin horario de verano, NY = Bogotá
    assert "señal largo H18" in (tmp_path / "Files" / "nq_test_niveles.csv").read_bytes().decode("cp1252")
    (tmp_path / "Files" / "nq_test_panel.txt").unlink()
    ex.exportar(_cfg(), _df(), {"rr": 2.0}, ind, {"multiplicador": 0.5}, {}, ahora)
    assert not (tmp_path / "Files" / "nq_test_panel.txt").exists()                      # mismo contenido: no reescribe


class _Mt5SinTerminal:
    DEAL_ENTRY_IN = 0

    def history_deals_get(self, position=None, *a):
        return []


class _Broker:
    def __init__(self):
        self.pos, self.ordenes, self.mt5, self.precio = [], [], _Mt5SinTerminal(), 102.5

    def especificacion(self, s):
        return Especificacion(s, 20.0, 0.01, 0.01, 10.0, 0.01, True, "falso")

    def tick(self, s):
        return Tick(self.precio - 0.01, self.precio + 0.01, pd.Timestamp.now(tz=ET))

    def posiciones(self, s=None):
        return list(self.pos)

    def enviar(self, o):
        self.ordenes.append(o)
        self.pos.append(Posicion(555, o.simbolo, o.direccion, o.volumen, self.precio, o.sl, o.tp, pd.Timestamp.now(tz=ET)))
        return Fill(True, 555, self.precio, None, "ok")


def test_el_bot_registra_los_filtros_y_opera_igual(tmp_path):
    df = _df().iloc[:3]
    br = _Broker()
    bot = Bot(_cfg(), br, Bitacora(tmp_path / "bit"), reloj=lambda: pd.Timestamp("2024-03-05 10:15:05", tz=ET),
              barras_fn=lambda: df, raiz=tmp_path)
    bot._tabla_spread = None
    bot.ciclo()
    assert len(br.ordenes) == 1                                  # el gráfico sin terminal no frena la orden
    senal = [e for e in bot.bit.leer() if e["tipo"] == "senal"][0]["datos"]
    assert set(senal["filtros_fase4"]) == set(G.I.filtros_de("H18"))
    estado = json.loads((tmp_path / "output" / "bots" / "nq_test" / "estado.json").read_text(encoding="utf-8"))
    assert estado["indicadores"]["barra_et"].startswith("2024-03-05 10:00")


def test_el_panel_cabe_en_las_etiquetas_del_mt5():
    largo = ["HERMES · nq_orb · Nasdaq 100 (USTEC.f) · H18 · modo TUBERIA (no es evidencia de ventaja)",
             "Filtros (L = largo, C = corto) · " + " · ".join(f"F{i} L:sí C:no" for i in range(10)), "x" * 130]
    out = G.envolver(largo)
    assert all(len(x) <= 60 for x in out)
    assert "modo TUBERIA (no es evidencia de ventaja)" in " ".join(out)          # no parte una frase por la mitad


def test_script_e_indicador_del_mt5_estan_sincronizados():
    """HermesGraficos pasa a iCustom un argumento por cada input de HermesBots (en orden; v1.10 añadió el historial)
    y los fuentes son ASCII: MetaEditor lee mal el UTF-8 sin BOM, los caracteres especiales van por ShortToString."""
    import re
    raiz = Path(__file__).resolve().parent.parent / "mt5"
    ind = (raiz / "Indicators" / "Hermes" / "HermesBots.mq5").read_bytes()
    scr = (raiz / "Scripts" / "Hermes" / "HermesGraficos.mq5").read_bytes()
    assert ind.isascii() and scr.isascii()
    inputs = re.findall(rb"^input\s+\w+\s+(\w+)", ind, flags=re.M)
    assert b"MostrarHistorial" in inputs and b"DiasHistorial" in inputs
    args = re.search(rb'iCustom\(sim, per, "Hermes\\\\HermesBots", ([^)]*)\)', scr).group(1).split(b",")
    assert len(args) == len(inputs)
