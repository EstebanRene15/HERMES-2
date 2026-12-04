"""v2.1: hermes/conocimiento.py — calendario, estudio de eventos, digest, contexto del protocolo y pronósticos que se
califican solos. Todo con archivos sintéticos en una raíz temporal: nada lee el MT5 ni escribe en el repo real."""
import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import autoinvestigacion as AI  # noqa: E402
from hermes import conocimiento as K  # noqa: E402
from hermes.config import cfg  # noqa: E402

ET = "America/New_York"
CABECERA = "fecha,hora_et,evento,pais,impacto,instrumentos,nombre,fuente,verificacion,nota\n"
FILAS = [
    "2026-10-28,14:00,FOMC,US,alto,NQ;ES;XAU;EUR,Decisión de tasas FOMC,https://www.federalreserve.gov,https://x.org,",
    "2026-10-28,08:30,CPI,US,alto,NQ;ES;XAU;EUR,IPC de EE. UU.,https://www.bls.gov,https://y.org,",
    "2026-10-28,10:00,ISM_SRV,US,medio,NQ;ES,ISM de servicios,https://www.ismworld.org,regla:tercer día hábil,",
    "2026-10-27,08:15,ECB,EZ,alto,EUR;XAU,Decisión del BCE,https://www.ecb.europa.eu,https://z.org,",
    "2026-10-30,8:30,NFP,US,alto,NQ;ES;XAU;EUR,Empleo no agrícola,https://www.bls.gov,https://w.org,",
    "fecha-mala,08:30,CPI,US,alto,NQ,,,,",
]


def _ts(txt):
    return pd.Timestamp(txt, tz=ET)


def _calendario(raiz, filas=FILAS):
    p = raiz / "datos" / "calendario" / "eventos_macro.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(CABECERA + "".join(f + "\n" for f in filas), encoding="utf-8")


def _bloque(ratio=3.2, hora="08:30"):
    m15 = [round(0.1 * i, 1) for i in range(1, 21)]           # 0,1 … 2,0 (20 muestras)
    return {"n": 20, "hora_et": hora,
            "mov_abs_pct": {"15m": {"p50": 1.0, "p80": 1.6, "p90": 1.8}, "60m": {"p50": 1.5, "p80": 2.4, "p90": 2.7}},
            "mov_abs_pct_normal": {"15m": {"p50": 0.3, "p80": 0.5, "p90": 0.6}, "60m": {"p50": 0.6, "p80": 0.9, "p90": 1.1}},
            "ratio_15m": ratio, "ratio_60m": 2.1, "persistencia": 0.55, "rango_dia_ratio": 1.4, "spread_ratio": None,
            "muestras_15m": m15, "muestras_60m": [round(1.5 * x, 2) for x in m15]}


def _estudio(raiz):
    est = {"generado": "2026-10-28T00:00:00-04:00", "calendario_sha256": "abc",
           "periodos": {"NQ": {"desde": "2019-05-06", "hasta": "2022-12-30", "fuente": "MNQ 1m"},
                        "ES": {"desde": "2019-05-06", "hasta": "2022-12-30", "fuente": "MES 1m"}},
           "eventos": {"CPI": {"NQ": _bloque(3.2), "ES": _bloque(2.5)}, "FOMC": {"NQ": _bloque(4.0, "14:00")}},
           "bots": {"nq_orb": {"estrategia": "H18 rr2.0", "instrumento": "NQ",
                               "dias_evento_alto": {"n": 30, "exp_base": -0.05, "exp_estres": -0.08, "acierto": 0.4},
                               "dias_normales": {"n": 300, "exp_base": 0.03, "exp_estres": 0.01, "acierto": 0.45},
                               "por_evento": {"CPI": {"n": 8, "exp_base": -0.1}}}}}
    p = raiz / "output" / "multiactivo" / "noticias" / "estudio_eventos.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(est), encoding="utf-8")
    return est


def _digest(raiz, texto="Hechos útiles. CPI y FOMC mueven el Nasdaq (Fed, 2019)."):
    p = raiz / "references" / "conocimiento" / "digest.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(texto, encoding="utf-8")


def _raiz_completa(tmp_path):
    _calendario(tmp_path)
    _estudio(tmp_path)
    _digest(tmp_path)
    return tmp_path


def _barras(desde="2026-10-28 00:00", hasta="2026-10-28 15:45", evento=("08:30", "14:00")):
    """M15 sintéticas: precio 100 plano; en cada evento la 1.ª barra cierra +0,5 % y la 4.ª +1,0 %."""
    idx = pd.date_range(desde, hasta, freq="15min", tz=ET)
    df = pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0}, index=idx)
    for h in evento:
        t0 = _ts(f"2026-10-28 {h}")
        if t0 in df.index:
            df.loc[t0, "close"] = 100.5
        if t0 + pd.Timedelta(minutes=45) in df.index:
            df.loc[t0 + pd.Timedelta(minutes=45), ["open", "close"]] = [100.0, 101.0]
    return df


# -------------------------------------------------------------- calendario --
def test_eventos_filtra_ordena_y_normaliza(tmp_path):
    _calendario(tmp_path)
    hoy = K.eventos("2026-10-28", "2026-10-28", raiz=tmp_path)
    assert [e["evento"] for e in hoy] == ["CPI", "ISM_SRV", "FOMC"]
    assert all(isinstance(e["fecha"], str) and isinstance(e["hora_et"], str) and "_ts" not in e for e in hoy)
    assert [e["evento"] for e in K.eventos("2026-10-28", "2026-10-28", impacto="alto", raiz=tmp_path)] == ["CPI", "FOMC"]
    todos = K.eventos(raiz=tmp_path)
    assert len(todos) == 5                                                  # la fila con fecha mala se descarta
    nfp = next(e for e in todos if e["evento"] == "NFP")
    assert nfp["hora_et"] == "08:30" and nfp["instrumentos"] == "NQ;ES;XAU;EUR"
    assert K.eventos(_ts("2026-10-27 12:00"), _ts("2026-10-27 23:00"), raiz=tmp_path)[0]["evento"] == "ECB"
    assert K.calendario_disponible(tmp_path) and not K.calendario_disponible(tmp_path / "otra")


def test_proximos_con_minutos_y_filtro(tmp_path):
    _calendario(tmp_path)
    ev = K.proximos(_ts("2026-10-28 08:00"), 3, raiz=tmp_path)
    assert [(e["evento"], e["en_min"]) for e in ev] == [("CPI", 30), ("ISM_SRV", 120)]
    assert [e["evento"] for e in K.proximos(_ts("2026-10-28 08:00"), 3, impacto="alto", raiz=tmp_path)] == ["CPI"]
    assert [e["evento"] for e in K.proximos(_ts("2026-10-28 08:00"), 24, impacto=["alto"], raiz=tmp_path)] == ["CPI", "FOMC"]
    # hora sin zona = Nueva York; el evento que ya pasó no está
    assert K.proximos(pd.Timestamp("2026-10-28 08:31"), 1, raiz=tmp_path) == []


def test_sin_archivos_o_rotos_nada_lanza(tmp_path):
    assert K.eventos(raiz=tmp_path) == [] and K.proximos(raiz=tmp_path) == []
    assert K.estudio(tmp_path) == {} and K.stats_evento("CPI", "NQ", tmp_path) is None
    assert K.digest(tmp_path) == "" and K.mercado(tmp_path) == {} and K.medido(tmp_path) == []
    assert K.pronosticar(_ts("2026-10-28 08:00"), tmp_path) == [] and K.registrar_pronosticos([], tmp_path) == 0
    ctx = K.contexto_protocolo(_ts("2026-10-28 07:00"), tmp_path)
    assert {"hora_et", "hora_col", "mercado", "eventos_hoy", "proximos_48h", "bots", "cuenta", "digest"} <= set(ctx)
    r = K.evaluar(tmp_path, barras_fn=lambda ins: _barras(), ahora=_ts("2026-10-28 16:00"))
    assert r["evaluados"] == 0 and r["calibracion"]["total"]["n"] == 0
    # archivos corruptos
    p = tmp_path / "datos" / "calendario" / "eventos_macro.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\xff\xfe\x00basura sin cabecera\n,,,\n")
    e = tmp_path / "output" / "multiactivo" / "noticias" / "estudio_eventos.json"
    e.parent.mkdir(parents=True, exist_ok=True)
    e.write_text("{no es json", encoding="utf-8")
    (tmp_path / "output" / "gestor").mkdir(parents=True)
    (tmp_path / "output" / "gestor" / "estado.json").write_text("[1, 2]", encoding="utf-8")
    assert K.eventos(raiz=tmp_path) == [] and K.estudio(tmp_path) == {} and K.mercado(tmp_path) == {}
    assert isinstance(K.contexto_protocolo(_ts("2026-10-28 07:00"), tmp_path), dict)


# ------------------------------------------------------------ estudio y digest --
def test_stats_evento_sin_muestras_y_compacto(tmp_path):
    _estudio(tmp_path)
    st = K.stats_evento("cpi", "nq", tmp_path)
    assert st["n"] == 20 and st["ratio_15m"] == 3.2 and not any(k.startswith("muestras") for k in st)
    assert K.stats_evento("CPI", "XAU", tmp_path) is None
    c = K.compacto(st)
    assert c["p50_15m"] == 1.0 and c["p80_60m"] == 2.4 and c["spread_ratio"] is None
    assert K.estudio_bot("nq_orb", tmp_path)["dias_evento_alto"]["n"] == 30 and K.estudio_bot("x", tmp_path) is None


def test_digest_agrega_medido_y_respeta_el_maximo(tmp_path):
    _estudio(tmp_path)
    _digest(tmp_path, "\n".join(f"Hecho {i}: algo útil con números y fuente." for i in range(200)))
    d = K.digest(tmp_path, max_chars=1500)
    assert len(d) <= 1500 and "Medido por Hermes:" in d and d.startswith("Hecho 0")
    med = K.medido(tmp_path)
    assert 3 <= len(med) <= 6
    assert med[0].startswith("Nasdaq 100: FOMC") and "4,0 veces" in med[0] and "2019 a 2022" in med[0]
    assert any("nq_orb -0,05 R" in x and "+0,03 R en días normales" in x for x in med)
    assert any("todavía ninguno calificado" in x for x in med)
    assert d.endswith(med[-1])                                              # lo medido entra completo
    p = K.actualizar_medido(tmp_path)
    assert Path(p).read_text(encoding="utf-8").count("\n") >= 4


# ------------------------------------------------------------ protocolo --
def test_mercado_y_contexto_protocolo(tmp_path):
    _raiz_completa(tmp_path)
    g = tmp_path / "output" / "gestor"
    g.mkdir(parents=True)
    mercado = {"NQ": {"simbolo": "USTEC.f", "bid": 100.0, "cambio_pct_dia": 0.5}}
    g.joinpath("estado.json").write_text(json.dumps({
        "hora_et": "2026-10-28 06:59:50", "escrito_epoch": time.time(), "mercado": mercado, "pnl_dia": -3.0,
        "cuenta": {"tipo": "DEMO", "balance": 10000.0, "equity": 9997.0},
        "agentes": [{"id": "nq_orb", "control": {"pausado": True, "multiplicador": 1.0, "motivo": "racha", "por": "hermes"},
                     "resumen": "PAUSADO"}]}), encoding="utf-8")
    b = tmp_path / "output" / "bots" / "xau_asia"
    b.mkdir(parents=True)
    b.joinpath("estado.json").write_text(json.dumps({"escrito_epoch": time.time(), "config": {"instrumento": "XAU"},
                                                     "control": {"pausado": False}, "ultima_senal": {"direccion": "largo"}}),
                                         encoding="utf-8")
    assert K.mercado(tmp_path) == mercado
    ctx = K.contexto_protocolo(_ts("2026-10-28 07:00"), tmp_path)
    assert ctx["hora_et"] == "2026-10-28 07:00" and ctx["hora_col"] == "06:00" and ctx["dia_operativo"] == "2026-10-28"
    assert [e["evento"] for e in ctx["eventos_hoy"]] == ["CPI", "ISM_SRV", "FOMC"]          # el BCE de ayer no
    cpi = ctx["eventos_hoy"][0]
    assert cpi["en_min"] == 90 and cpi["ya_paso"] is False and set(cpi["stats"]) == {"NQ", "ES"}
    assert "muestras_15m" not in cpi["stats"]["NQ"]
    assert [e["evento"] for e in ctx["proximos_48h"]] == ["CPI", "ISM_SRV", "FOMC"]
    assert ctx["bots"]["nq_orb"]["estado"] == "pausado" and ctx["bots"]["xau_asia"]["instrumento"] == "XAU"
    assert ctx["bots"]["xau_asia"]["sin_latido"] is False and ctx["bots"]["xau_asia"]["ultima_senal"]["direccion"] == "largo"
    assert ctx["cuenta"]["tipo"] == "DEMO" and ctx["cuenta"]["pnl_dia"] == -3.0 and ctx["estado_gestor"]["fresco"]
    assert "Medido por Hermes" in ctx["digest"] and {p["evento"] for p in ctx["pronosticos"]} == {"CPI", "FOMC"}
    json.dumps(ctx, ensure_ascii=False)                                     # serializable tal cual


# ------------------------------------------------------------ pronósticos --
def test_cuantil_ponderado():
    assert K.cuantil_ponderado([4, 1, 3, 2], [1, 1, 1, 1], 0.5) == 2
    assert K.cuantil_ponderado([1, 2, 3, 4], [1, 1, 1, 2], 0.5) == 3
    assert K.cuantil_ponderado([1, 2, 3, 4], [1, 1, 1, 1], 0.8) == 4
    assert K.cuantil_ponderado([], [], 0.5) is None and K.cuantil_ponderado([None, float("nan")], [1, 1], 0.5) is None


def test_pronosticar_mezcla_exploracion_y_forward_con_peso(tmp_path):
    _raiz_completa(tmp_path)
    ps = K.pronosticar(_ts("2026-10-28 08:00"), tmp_path)
    assert sorted(p["id"] for p in ps) == ["2026-10-28 08:30 CPI ES", "2026-10-28 08:30 CPI NQ", "2026-10-28 14:00 FOMC NQ"]
    cpi = next(p for p in ps if p["id"].endswith("CPI NQ"))
    assert (cpi["p50_15"], cpi["p80_15"], cpi["p50_60"], cpi["p80_60"]) == (1.0, 1.6, 1.5, 2.4)
    assert cpi["n_previo"] == 20 and cpi["n_forward"] == 0
    assert {"id", "creado", "evento", "fecha", "hora_et", "instrumento", "p50_15", "p80_15", "p50_60", "p80_60", "n_previo",
            "n_forward"} <= set(cpi)
    # 5 observaciones forward de 5 % con peso 2: total 30, el p80 cae en ellas y el p50 sube a 1,5
    obs = tmp_path / "state" / "pronosticos_obs.jsonl"
    obs.parent.mkdir(parents=True, exist_ok=True)
    obs.write_text("".join(json.dumps({"id": f"x{i}", "evento": "CPI", "instrumento": "NQ", "mov_15": 5.0, "mov_60": 5.0}) + "\n"
                           for i in range(5)) + json.dumps({"id": "y", "evento": "CPI", "instrumento": "NQ", "sin_datos": True}) + "\n",
                   encoding="utf-8")
    cpi = next(p for p in K.pronosticar(_ts("2026-10-28 08:00"), tmp_path) if p["id"].endswith("CPI NQ"))
    assert cpi["n_forward"] == 5 and cpi["p50_15"] == 1.5 and cpi["p80_15"] == 5.0
    # después del dato ya no se pronostica (sería mirar el resultado); fuera del día operativo tampoco
    assert [p["evento"] for p in K.pronosticar(_ts("2026-10-28 09:00"), tmp_path)] == ["FOMC"]
    assert K.pronosticar(_ts("2026-10-28 18:30"), tmp_path) == []


def test_registrar_sin_duplicados(tmp_path):
    _raiz_completa(tmp_path)
    ps = K.pronosticar(_ts("2026-10-28 08:00"), tmp_path)
    assert K.registrar_pronosticos(ps, tmp_path) == 3
    assert K.registrar_pronosticos(ps + [{"sin": "id"}, "x"], tmp_path) == 0
    assert len((tmp_path / "state" / "pronosticos.jsonl").read_text(encoding="utf-8").splitlines()) == 3


def test_evaluar_califica_con_barras_y_escribe_calibracion(tmp_path):
    _raiz_completa(tmp_path)
    K.registrar_pronosticos(K.pronosticar(_ts("2026-10-28 08:00"), tmp_path), tmp_path)
    pedidas = []

    def barras(ins):
        pedidas.append(ins)
        return _barras()
    # 09:00: nada vencido todavía (hacen falta 65 min)
    assert K.evaluar(tmp_path, barras_fn=barras, ahora=_ts("2026-10-28 09:00"))["evaluados"] == 0 and pedidas == []
    r = K.evaluar(tmp_path, barras_fn=barras, ahora=_ts("2026-10-28 09:40"))
    assert r["evaluados"] == 2 and sorted(pedidas) == ["ES", "NQ"] and r["pendientes"] == 0
    obs = [json.loads(x) for x in (tmp_path / "state" / "pronosticos_obs.jsonl").read_text(encoding="utf-8").splitlines()]
    o = next(x for x in obs if x["instrumento"] == "NQ")
    assert abs(o["mov_15"] - 0.5) < 1e-9 and abs(o["mov_60"] - 1.0) < 1e-9 and o["completo"]
    assert o["dentro_p50_15"] is True and o["dentro_p80_60"] is True and o["fuente"] == "MT5 M15 USTEC.f"
    r2 = K.evaluar(tmp_path, barras_fn=barras, ahora=_ts("2026-10-28 15:10"))
    assert r2["evaluados"] == 1 and r2["calibracion"]["total"]["n"] == 3
    assert K.evaluar(tmp_path, barras_fn=barras, ahora=_ts("2026-10-28 16:00"))["evaluados"] == 0      # sin duplicados
    cal = json.loads((tmp_path / "output" / "conocimiento" / "calibracion.json").read_text(encoding="utf-8"))
    assert cal["total"]["cobertura_p80_15"] == 1.0 and "2026-10" in cal["por_mes"] and cal["diagnostico"]
    md = (tmp_path / "output" / "conocimiento" / "calibracion.md").read_text(encoding="utf-8")
    assert "Cobertura p80" in md and "no es evidencia de edge" in md
    assert any("Pronósticos propios calificados: 3" in x for x in K.medido(tmp_path))


def test_evaluar_espera_reintenta_y_marca_sin_datos(tmp_path):
    _raiz_completa(tmp_path)
    K.registrar_pronosticos(K.pronosticar(_ts("2026-10-28 08:00"), tmp_path), tmp_path)

    def roto(ins):
        raise RuntimeError("MT5 cerrado")
    r = K.evaluar(tmp_path, barras_fn=roto, ahora=_ts("2026-10-28 09:40"))
    assert r["evaluados"] == 0 and r["pendientes"] == 2 and len(r["errores"]) == 2
    # las barras todavía no llegan a la hora del evento: se espera
    r = K.evaluar(tmp_path, barras_fn=lambda ins: _barras(hasta="2026-10-28 08:00"), ahora=_ts("2026-10-28 09:40"))
    assert r["evaluados"] == 0 and r["pendientes"] == 2
    # 4.ª barra incompleta y sin datos posteriores: se espera
    r = K.evaluar(tmp_path, barras_fn=lambda ins: _barras(hasta="2026-10-28 08:45"), ahora=_ts("2026-10-28 09:40"))
    assert r["evaluados"] == 0 and r["pendientes"] == 2
    # pasadas 3 semanas sin la barra del evento → sin datos (no se reintenta para siempre)
    r = K.evaluar(tmp_path, barras_fn=lambda ins: _barras(hasta="2026-10-28 08:00"), ahora=_ts("2026-11-20 12:00"))
    assert r["sin_datos"] == 3 and r["calibracion"]["sin_datos"] == 3 and r["calibracion"]["total"]["n"] == 0


def test_calibracion_dice_si_se_aleja():
    base = {"p50_15": 1.0, "p80_15": 2.0, "p50_60": 1.0, "p80_60": 2.0, "instrumento": "NQ"}
    anchos = [base | {"fecha": f"2026-11-0{1 + i % 9}", "mov_15": 0.5, "mov_60": 0.5} for i in range(20)]
    cal = K.calibracion(anchos)
    assert cal["total"]["cobertura_p80_15"] == 1.0 and any("anchos" in d for d in cal["diagnostico"])
    estrechos = [base | {"fecha": "2026-12-01", "mov_15": 3.0, "mov_60": 3.0} for _ in range(20)]
    cal = K.calibracion(anchos + estrechos)
    assert cal["por_mes"]["2026-12"]["cobertura_p80_15"] == 0.0 and any("empeoró" in d for d in cal["diagnostico"])
    assert "al menos 10" in K.calibracion(anchos[:3])["diagnostico"][0]


# --------------------------------------------------------- aislamiento --
def test_la_raiz_real_se_redirige_en_las_pruebas(tmp_path):
    reales = [K.RAIZ / "state" / "pronosticos.jsonl", K.RAIZ / "state" / "pronosticos_obs.jsonl",
              K.RAIZ / "output" / "conocimiento" / "calibracion.json", K.RAIZ / "output" / "conocimiento" / "digest_medido.md"]

    def huella():
        return [p.stat().st_mtime_ns if p.exists() else None for p in reales]
    antes = huella()
    assert K.registrar_pronosticos([{"id": "2026-10-01 08:30 CPI NQ", "evento": "CPI", "fecha": "2026-10-01",
                                     "hora_et": "08:30", "instrumento": "NQ", "p50_15": 1.0, "p80_15": 2.0}]) == 1
    assert (tmp_path / "_raiz_real" / "state" / "pronosticos.jsonl").exists()
    r = K.evaluar()                                       # sin barras_fn: el MT5 real está bloqueado por conftest
    assert r["evaluados"] == 0 and r["pendientes"] == 1 and "pruebas: el MT5 real no se lee" in r["errores"][0]
    assert K.actualizar_medido() and (tmp_path / "_raiz_real" / "output" / "conocimiento" / "calibracion.json").exists()
    assert huella() == antes


# ------------------------------------------------------------ hermes mejorar --
def test_mejorar_califica_y_cita_el_conocimiento(tmp_path, monkeypatch):
    _raiz_completa(tmp_path)
    (tmp_path / "state").mkdir(exist_ok=True)
    K.registrar_pronosticos(K.pronosticar(_ts("2026-10-28 08:00"), tmp_path), tmp_path)
    k = AI.conocimiento(tmp_path, barras_fn=lambda ins: _barras(), ahora=_ts("2026-10-28 16:00"))
    assert k["evaluados"] == 3 and k["total"]["n"] == 3 and Path(k["digest_medido"]).exists() and k["medido"]
    assert any("cobertura del p80 100 %" in x for x in AI._md_conocimiento(k))
    # el ciclo completo (sin pilotos) cita la sección aunque el broker no responda
    monkeypatch.setattr(AI, "RAIZ", tmp_path)
    inf = AI.ciclo(cfg(), correr_pilotos=False, raiz_out=tmp_path / "mejora")
    txt = (tmp_path / "mejora" / inf["fecha"] / "informe.md").read_text(encoding="utf-8")
    assert "## 5. Pronósticos propios y conocimiento" in txt and "Total calificados 3" in txt and "digest_medido.md" in txt
