"""v2.1: protocolo diario (especificación C.7). Disparador por texto y por voz (es_protocolo), flujo en Interfaz.comando
con detalle de progreso, turno de Claude Code con la instrucción fija y su propio tope, respuesta sin URL dicha y mostrada
a la vez, respaldo determinista si Claude falla, output/protocolo/<fecha>.md, registrar_pronosticos, herramientas MCP de
lectura nuevas y el panel del orbe que no se oculta mientras Hermes habla.

hermes/conocimiento.py (pieza C) se reemplaza aquí por un módulo falso en sys.modules: estas pruebas no dependen de él.
Todo sobre raíces temporales; ninguna prueba lanza la CLI real, habla con la voz real ni abre el micrófono."""
import http.client
import json
import re
import sys
import time
import types
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.bots.bitacora import Bitacora  # noqa: E402
from hermes.ejecucion import cerebro_cli as C  # noqa: E402
from hermes.ejecucion import conversacion as CV  # noqa: E402
from hermes.ejecucion import orbe as O  # noqa: E402
from hermes.interfaz import mcp_hermes as M  # noqa: E402
from hermes.interfaz import servidor as S  # noqa: E402

ET = ZoneInfo("America/New_York")
RAIZ_REPO = Path(__file__).resolve().parent.parent
# 2026-10-28 07:00 ET (todavía horario de verano en Nueva York: 06:00 en Bogotá)
AHORA = datetime(2026, 10, 28, 7, 0, tzinfo=ET).timestamp()
MERCADO = {"NQ": {"simbolo": "USTEC.f", "bid": 21000.0, "ask": 21001.0, "spread": 1.0, "ultimo": 21000.5,
                  "cambio_pct_dia": 0.3, "cambio_pct_cierre": 0.42, "max_dia": 21050, "min_dia": 20900},
           "ES": {"simbolo": "US500.f", "cambio_pct_dia": 0.1, "cambio_pct_cierre": 0.21},
           "XAU": {"simbolo": "XAUUSD", "cambio_pct_dia": -0.2, "cambio_pct_cierre": -0.31},
           "EUR": {"simbolo": "EURUSD", "cambio_pct_dia": 0.0, "cambio_pct_cierre": 0.01}}
STATS_CPI_NQ = {"n": 44, "hora_et": "08:30", "ratio_15m": 3.2, "ratio_60m": 1.8, "persistencia": 0.55,
                "mov_abs_pct": {"15m": {"p50": 0.31, "p80": 0.55, "p90": 0.7}, "60m": {"p50": 0.5, "p80": 0.9, "p90": 1.1}}}
CPI = {"fecha": "2026-10-28", "hora_et": "08:30", "evento": "CPI", "pais": "US", "impacto": "alto", "instrumentos": "NQ;ES;XAU;EUR",
       "nombre": "IPC de EE. UU.", "fuente": "https://www.bls.gov/schedule/news_release/cpi.htm"}
PRONOSTICO = {"id": "p1", "evento": "CPI", "fecha": "2026-10-28", "hora_et": "08:30", "instrumento": "NQ",
              "p50_15": 0.31, "p80_15": 0.55, "p50_60": 0.5, "p80_60": 0.9, "n_previo": 44, "n_forward": 0}
RESPUESTA = ("Le cuento, señor, el Nasdaq amanece arriba casi medio punto y el oro baja un poco según Reuters "
             "(https://www.reuters.com/markets/us/). Lo grande de hoy es el dato de inflación a las 8:30 de la mañana en "
             "Nueva York, 7:30 en Bogotá, que en mi estudio movió el Nasdaq unas tres veces lo normal.\n"
             "Pilas con el bot de apertura del Nasdaq, que arranca justo una hora después.\n"
             "FUENTES: https://www.reuters.com/markets/us/ https://www.bls.gov/cpi/")


# ------------------------------------------------------------------ dobles --
class ConvProtocolo:
    """Como la Conversacion real para la interfaz: responder(texto, on_detalle, timeout_s) y entradas_herramientas."""

    def __init__(self, respuesta=RESPUESTA, error=""):
        self.respuesta, self.error = respuesta, error
        self.ultimo_error = None
        self.entorno_mcp: dict = {}
        self.llamadas: list[dict] = []
        self.entradas_herramientas: list[dict] = []
        self.durante = []
        self.nuevas = 0

    def responder(self, texto, on_detalle=None, timeout_s=None):
        self.llamadas.append({"texto": texto, "timeout_s": timeout_s})
        for paso in self.durante:
            paso("antes")
        if on_detalle:
            on_detalle("Buscando en la web…")
        for paso in self.durante:
            paso("web")
        self.entradas_herramientas = [{"nombre": "WebSearch", "entrada": {"query": "noticias Nasdaq oro hoy"}},
                                      {"nombre": "WebFetch", "entrada": {"url": "https://www.reuters.com/markets/us/"}}]
        self.ultimo_error = self.error or None
        return self.respuesta

    def nueva(self):
        self.nuevas += 1

    def disponible(self):
        return True


class ConvVieja:
    """Una conversación sin timeout_s (como las de antes): el protocolo igual funciona."""

    def __init__(self):
        self.textos: list[str] = []
        self.entorno_mcp: dict = {}
        self.ultimo_error = None

    def responder(self, texto, on_detalle=None):
        self.textos.append(texto)
        return "Listo, señor, hoy el mercado está tranquilo y no hay datos grandes."


class VozFalsa:
    def __init__(self):
        self.dichos: list[str] = []
        self.ocupada = False

    def hablar(self, texto, bloquear=False):
        self.dichos.append(texto)

    def hablando(self):
        return self.ocupada

    def callar(self):
        pass

    def cerrar(self):
        pass


def _conocimiento_falso(llamadas: list, con_estudio: bool = True) -> types.ModuleType:
    m = types.ModuleType("hermes.conocimiento")

    def contexto_protocolo(ahora, raiz=None):
        llamadas.append(("contexto", ahora, raiz))
        ev = dict(CPI)
        if con_estudio:
            ev["stats"] = {"NQ": STATS_CPI_NQ}
        return {"hora_et": f"{ahora:%Y-%m-%d %H:%M}", "hora_col": f"{ahora.astimezone(ZoneInfo('America/Bogota')):%H:%M}",
                "mercado": MERCADO, "eventos_hoy": [ev],
                "proximos_48h": [{**CPI, "en_min": 90}, {**CPI, "fecha": "2026-10-29", "evento": "GDP_ADV", "nombre": "PIB",
                                                         "en_min": 1530}],
                "bots": {"nq_orb": {"estado": "activo", "control": {"pausado": False}, "ultima_senal": None},
                         "xau_asia": {"estado": "pausado", "control": {"pausado": True}, "ultima_senal": None}},
                "cuenta": {"tipo": "DEMO"}, "digest": "Medido por Hermes: el CPI mueve el Nasdaq 3 veces lo normal a 15 min."}

    def pronosticar(ahora, raiz=None):
        llamadas.append(("pronosticar", ahora, raiz))
        return [dict(PRONOSTICO)]

    def registrar_pronosticos(lista, raiz=None):
        llamadas.append(("registrar", lista, raiz))

    def stats_evento(evento, instrumento, raiz=None):
        return dict(STATS_CPI_NQ) if (evento, instrumento) == ("CPI", "NQ") else None

    def proximos(ahora, horas=24, impacto=None, raiz=None):
        llamadas.append(("proximos", ahora, horas, raiz))
        return [{**CPI, "fecha": f"{ahora:%Y-%m-%d}", "en_min": 510}]

    def mercado(raiz=None):
        return MERCADO

    def digest(raiz=None, max_chars=5000):
        return "Hallazgos con números (Fed, BIS). Medido por Hermes: cobertura del p80 en 78 %."

    for f in (contexto_protocolo, pronosticar, registrar_pronosticos, stats_evento, proximos, mercado, digest):
        setattr(m, f.__name__, f)
    return m


@pytest.fixture
def conocimiento(monkeypatch):
    llamadas: list = []
    monkeypatch.setitem(sys.modules, "hermes.conocimiento", _conocimiento_falso(llamadas))
    return llamadas


@pytest.fixture
def sin_conocimiento(monkeypatch):
    monkeypatch.setitem(sys.modules, "hermes.conocimiento", None)        # import → ImportError


@pytest.fixture
def armar(tmp_path):
    creadas = []

    def _armar(conv=None, voz="defecto", reloj=lambda: AHORA, **kw):
        acc = O.Acciones(tmp_path, tmp_path / "state" / "KILL_SWITCH", tmp_path / "state" / "PAUSA",
                         estado_path=tmp_path / "output" / "agente" / "estado.json", subcomando="gestor")
        itf = S.Interfaz(tmp_path, 0, conversacion=ConvProtocolo() if conv is None else conv,
                         voz=VozFalsa() if voz == "defecto" else voz, escucha=None, acciones=acc, reloj=reloj,
                         bitacora=Bitacora(tmp_path / "output" / "bitacora"), cfg_voz={"hablar_eventos": True},
                         cfg_interfaz={"saludo": False}, **kw)
        itf.iniciar(avisos=False, saludo=False, en_hilo=True)
        creadas.append(itf)
        return itf

    yield _armar
    for itf in creadas:
        itf.detener()


def _pedir(itf, ruta, cuerpo):
    conn = http.client.HTTPConnection("127.0.0.1", itf.puerto, timeout=15)
    conn.request("POST", ruta, body=json.dumps(cuerpo).encode("utf-8"),
                 headers={"Host": f"127.0.0.1:{itf.puerto}", "X-Hermes-Token": itf.token, "Content-Type": "application/json"})
    r = conn.getresponse()
    datos = json.loads(r.read().decode("utf-8"))
    conn.close()
    return r.status, datos


def _esperar(cond, segundos=5.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def _escribir_gestor(raiz: Path, **cambios) -> None:
    e = {"escrito_epoch": time.time(), "pid": 1, "sesion": "ny", "cuenta": {"login": 937447, "tipo": "DEMO", "balance": 10000.0,
                                                                            "equity": 10000.0, "moneda": "USD"},
         "agentes": [{"id": b, "activa": True, "control": {"pausado": False, "multiplicador": 1.0}}
                     for b in ("nq_orb", "es_orb", "xau_asia", "eur_orb")], "alertas": []}
    e.update(cambios)
    p = raiz / "output" / "gestor" / "estado.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------ disparador --
@pytest.mark.parametrize("texto", [
    "comience el protocolo diario", "Comience el protocolo diario, por favor.", "protocolo diario", "inicia el protocolo",
    "arranca el protocolo del día", "Hermes, comience el protocolo diario", "¿Puede comenzar el protocolo diario?",
    "protocolo", "buenos dias hermes protocolo", "dame el protocolo de hoy", "hágame el protocolo diario",
    "empiece el protocolo", "corra el protocolo diario", "vamos con el protocolo diario", "quiero el protocolo diario",
    "mejor comience el protocolo diario", "inicie el protocolo diario para que me cuente las noticias",
    # como lo transcribe Vosk: minúsculas, sin tildes ni signos, a veces partido o mal oído
    "comience el protocolo diario", "arranca el protocolo del dia", "inicia el protocol", "proto colo diario",
    "comience los protocolos diarios", "hermes inicielo el protocolo de hoy", "por tocolo diario",
])
def test_es_protocolo_lo_que_lo_pide(texto):
    assert S.es_protocolo(texto) is True


@pytest.mark.parametrize("texto", [
    "¿qué es el protocolo?", "que es el protocolo diario", "explíqueme el protocolo diario", "cómo funciona el protocolo",
    "¿para qué sirve el protocolo?", "¿cuándo corre el protocolo?", "cambie el protocolo para que sea más corto",
    "no inicie el protocolo todavía", "no quiero el protocolo diario", "¿ya corrió el protocolo de hoy?",
    "ya corrio el protocolo de hoy", "¿protocolo diario?", "¿qué dijo el protocolo de hoy?", "cancele el protocolo diario",
    "protocolos de seguridad de la cuenta", "qué opina del mercado", "hola", "estado", "", None,
    "por todo lo que hablamos ayer inicie la sesión", "¿cómo va el pronóstico de hoy?",
    "quiero que me expliques con calma todo lo que hace el protocolo diario y por qué lo hace así, con ejemplos de "
    "cada parte y de cada fuente que usa para armarlo cada mañana",
])
def test_es_protocolo_no_se_dispara_con_preguntas_ni_negaciones(texto):
    assert S.es_protocolo(texto) is False


# --------------------------------------------------------------- el flujo --
def test_protocolo_por_texto_de_punta_a_punta(armar, conocimiento, tmp_path):
    itf = armar()
    vistos = []
    itf.conversacion.durante = [lambda fase: vistos.append((fase, itf.estado()))]
    st, r = _pedir(itf, "/api/comando", {"texto": "Comience el protocolo diario", "hablar": True})
    assert st == 200
    texto = r["respuesta"]
    # progreso: pensando, primero "Revisando…" y luego lo de la herramienta con el giro del protocolo
    assert vistos[0][1]["estado"] == "pensando" and vistos[0][1]["detalle"] == "Revisando el mercado y las noticias…"
    assert vistos[1][1]["detalle"] == "Buscando las noticias de hoy…"
    assert itf.estado()["detalle"] == "" and itf.estado()["estado"] == "reposo"
    # la respuesta: sin URL ni la línea FUENTES, mensaje de "hermes" tipo "" (el orbe la empareja con "Tú: …")
    assert "http" not in texto and "FUENTES" not in texto and "según Reuters" in texto and texto.endswith("después.")
    assert [(m["rol"], m["tipo"]) for m in itf.mensajes] == [("esteban", ""), ("hermes", "")]
    assert itf.mensajes[-1]["texto"] == texto and itf.voz.dichos == [texto]          # dicha y mostrada, el mismo texto
    assert itf.estado()["mostrar"] == 0                                             # es respuesta, no aviso
    # el turno a Claude: instrucción fija + contexto, con su propio tope (300 s por defecto)
    ll = itf.conversacion.llamadas
    assert len(ll) == 1 and ll[0]["timeout_s"] == 300.0
    msg = ll[0]["texto"]
    assert msg.startswith("PROTOCOLO DIARIO") and "90 a 140 palabras" in msg and "Bogotá" in msg and "FUENTES" in msg
    ctx = json.loads(msg.split("CONTEXTO (archivos de Hermes, JSON):\n", 1)[1])
    assert ctx["eventos_hoy"][0]["evento"] == "CPI" and ctx["mercado"]["NQ"]["cambio_pct_cierre"] == 0.42
    assert ctx["pronosticos"] == [{k: PRONOSTICO[k] for k in ("evento", "instrumento", "hora_et", "p50_15", "p80_15",
                                                              "p50_60", "p80_60", "n_previo", "n_forward")}]
    assert itf.conversacion.nuevas == 0                                             # misma sesión de Claude Code
    # conocimiento: contexto con pd.Timestamp en Nueva York y pronósticos registrados en la raíz de la interfaz
    tipo, ahora, raiz = conocimiento[0]
    assert tipo == "contexto" and isinstance(ahora, pd.Timestamp) and f"{ahora:%Y-%m-%d %H:%M}" == "2026-10-28 07:00"
    assert ahora.utcoffset().total_seconds() == -4 * 3600 and raiz == tmp_path
    reg = [x for x in conocimiento if x[0] == "registrar"]
    assert reg == [("registrar", [PRONOSTICO], tmp_path)]
    # output/protocolo/<fecha ET>.md con la hora, el contexto y las fuentes
    md = (tmp_path / "output" / "protocolo" / "2026-10-28.md").read_text(encoding="utf-8")
    assert md.startswith("# Protocolo diario · 2026-10-28") and "## 07:00 ET (06:00 Bogotá) · claude" in md
    assert "- https://www.reuters.com/markets/us/" in md and "- https://www.bls.gov/cpi/" in md
    assert "WebSearch: noticias Nasdaq oro hoy" in md and "pronósticos registrados: 1" in md and texto in md
    assert '"evento": "CPI"' in md and "\r" not in md
    assert itf.ultimo_protocolo["origen"] == "claude" and itf.ultimo_protocolo["palabras"] == len(texto.split())


def test_protocolo_por_voz_mismo_camino_y_con_voz(armar, conocimiento, tmp_path):
    itf = armar()
    itf.comando("hola", hablar=False)                       # el orbe tiene la voz apagada; la voz igual responde con voz
    itf.conversacion.respuesta = RESPUESTA
    itf.comando_voz("comience el protocolo diario")         # Vosk: sin tildes ni signos
    assert _esperar(lambda: len(itf.voz.dichos) == 1)
    assert itf.mensajes[-2]["rol"] == "esteban" and itf.mensajes[-2]["texto"] == "comience el protocolo diario"
    assert itf.mensajes[-1]["rol"] == "hermes" and itf.mensajes[-1]["tipo"] == "" and itf.voz.dichos[0] == itf.mensajes[-1]["texto"]
    assert itf.conversacion.llamadas[-1]["texto"].startswith("PROTOCOLO DIARIO")
    assert itf.hablar_pref is False
    assert (tmp_path / "output" / "protocolo" / "2026-10-28.md").exists()


def test_respaldo_determinista_si_claude_code_falla(armar, conocimiento, tmp_path):
    itf = armar(conv=ConvProtocolo(respuesta="", error="timeout de 300 s: proceso terminado"))
    r = itf.comando("inicia el protocolo", hablar=True)
    assert r == itf.mensajes[-1]["texto"] and itf.voz.dichos == [r] and itf.mensajes[-1]["tipo"] == ""
    assert "no alcancé a revisar las noticias" in r and "según" not in r and "http" not in r
    assert "el Nasdaq sube 0,4 %" in r and "el oro baja 0,3 %" in r and "el euro dólar está plano" in r
    assert "el dato de inflación de Estados Unidos a las 8:30 de la mañana en Nueva York, 7:30 en Bogotá" in r
    assert "unas 3 veces lo normal en los primeros 15 minutos" in r and "Uno de los 2 bots está activo" in r
    assert ":" not in r.replace("8:30", "").replace("7:30", "") and ";" not in r
    assert 30 <= len(r.split()) <= 140
    md = (tmp_path / "output" / "protocolo" / "2026-10-28.md").read_text(encoding="utf-8")
    assert "· respaldo" in md and "timeout de 300 s" in md and "- (ninguna)" in md
    assert [x for x in conocimiento if x[0] == "registrar"]                      # los pronósticos se registran igual
    assert itf.ultimo_protocolo["origen"] == "respaldo"


def test_respaldo_sin_eventos_hoy_dice_el_proximo_y_sin_cambio_de_hora(tmp_path):
    # en enero Nueva York y Bogotá tienen la misma hora
    ahora = pd.Timestamp(datetime(2027, 1, 12, 7, 0, tzinfo=ET))
    ctx = {"mercado": {}, "eventos_hoy": [], "bots": {},
           "proximos_48h": [{"fecha": "2027-01-13", "hora_et": "08:30", "evento": "CPI", "impacto": "alto"}]}
    r = S.respaldo_protocolo(ctx, ahora)
    assert "no hay eventos de alto impacto para hoy" in r and "no tengo precios frescos" in r
    assert "El próximo es el dato de inflación de Estados Unidos, el miércoles a las 8:30 de la mañana, en Nueva York y en Bogotá." in r
    pasado = S.respaldo_protocolo({"eventos_hoy": [{"fecha": "2027-01-12", "hora_et": "06:00", "evento": "ECB"}]}, ahora)
    assert "Hoy ya pasó la decisión de tasas del BCE" in pasado


def test_sin_modulo_de_conocimiento_usa_un_contexto_minimo(armar, sin_conocimiento, tmp_path):
    _escribir_gestor(tmp_path, mercado=MERCADO)
    itf = armar()
    r = itf.comando("protocolo diario", hablar=False)
    assert r.startswith("Le cuento, señor") and itf.voz.dichos == []                # hablar=False: solo texto
    ctx = json.loads(itf.conversacion.llamadas[0]["texto"].split("JSON):\n", 1)[1])
    assert set(ctx) >= {"hora_et", "hora_col", "mercado", "eventos_hoy", "proximos_48h", "bots", "cuenta", "digest", "aviso"}
    assert ctx["hora_et"] == "2026-10-28 07:00" and ctx["hora_col"] == "06:00" and ctx["mercado"]["NQ"]["simbolo"] == "USTEC.f"
    assert set(ctx["bots"]) == {"nq_orb", "es_orb", "xau_asia", "eur_orb"} and "login" not in ctx["cuenta"]
    assert "pronosticos" not in ctx
    md = (tmp_path / "output" / "protocolo" / "2026-10-28.md").read_text(encoding="utf-8")
    assert "mínimo (sin hermes/conocimiento.py)" in md
    # y si además Claude falla: el respaldo lo dice sin inventar el calendario
    itf.conversacion.respuesta = ""
    r = itf.comando("protocolo diario", hablar=False)
    assert "todavía no lo tengo cargado" in r and "el Nasdaq sube 0,4 %" in r and "Los 4 bots están activos." in r
    assert md.count("## 07:00 ET") == 1 and (tmp_path / "output" / "protocolo" / "2026-10-28.md").read_text(
        encoding="utf-8").count("## 07:00 ET") == 2                                 # dos corridas, dos secciones


def test_no_duplica_los_pronosticos_que_ya_trae_el_contexto(armar, conocimiento, monkeypatch):
    k = sys.modules["hermes.conocimiento"]
    original = k.contexto_protocolo
    monkeypatch.setattr(k, "contexto_protocolo", lambda ahora, raiz=None: {**original(ahora, raiz), "pronosticos": ["de C"]})
    itf = armar()
    itf.comando("protocolo diario", hablar=False)
    ctx = json.loads(itf.conversacion.llamadas[0]["texto"].split("JSON):\n", 1)[1])
    assert ctx["pronosticos"] == ["de C"] and [x[0] for x in conocimiento].count("registrar") == 1


def test_conversacion_sin_timeout_s_y_sin_conversacion(armar, conocimiento):
    vieja = ConvVieja()
    itf = armar(conv=vieja)
    assert itf.comando("comience el protocolo diario", hablar=True).startswith("Listo, señor")
    assert vieja.textos[0].startswith("PROTOCOLO DIARIO")
    sin = armar(conv=None)
    sin.conversacion = None
    r = sin.comando("comience el protocolo diario", hablar=True)
    assert "no alcancé a revisar las noticias" in r and sin.ultimo_protocolo["error"] == "sin conversación"


def test_preguntas_sobre_el_protocolo_y_protocolo_apagado_van_a_la_conversacion(armar, conocimiento, tmp_path):
    itf = armar()
    itf.comando("¿qué es el protocolo diario?", hablar=False)
    assert itf.conversacion.llamadas[0]["texto"] == "¿qué es el protocolo diario?"
    apagado = armar(cfg_protocolo={"activo": False})
    apagado.comando("comience el protocolo diario", hablar=False)
    assert apagado.conversacion.llamadas[0]["texto"] == "comience el protocolo diario"
    assert not (tmp_path / "output" / "protocolo").exists() and conocimiento == []
    otro = armar(cfg_protocolo={"timeout_s": 120, "palabras_min": 60, "palabras_max": 100})
    otro.comando("comience el protocolo diario", hablar=False)
    assert otro.conversacion.llamadas[0]["timeout_s"] == 120.0 and "60 a 100 palabras" in otro.conversacion.llamadas[0]["texto"]


def test_separar_fuentes():
    t, f = S.separar_fuentes("**Le cuento**, señor, todo tranquilo ([Reuters](https://reuters.com/a)).\n\n"
                             "- El oro baja según Kitco https://kitco.com/b\nFuentes: https://reuters.com/a | https://x.org/c")
    assert t == "Le cuento, señor, todo tranquilo (Reuters). El oro baja según Kitco"
    assert f == ["https://reuters.com/a", "https://kitco.com/b", "https://x.org/c"]
    assert S.separar_fuentes("FUENTES: Reuters, CME") == ("", ["Reuters", "CME"])
    assert S.separar_fuentes("") == ("", [])


# ------------------------------------------------------- conversación y MCP --
class _ClaudeFalso:
    """Ejecutor con la firma de cerebro_cli.preguntar."""

    def __init__(self, respuestas):
        self.respuestas, self.llamadas = list(respuestas), []

    def __call__(self, texto, sistema, **kw):
        self.llamadas.append({"texto": texto, **kw})
        kw["on_evento"]({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "t", "name": "WebSearch", "input": {"query": "CPI hoy"}}]}})
        return C.Respuesta(texto=self.respuestas.pop(0), session_id="s-1", ok=True)


def test_conversacion_real_misma_sesion_y_tope_propio_del_protocolo(armar, conocimiento, tmp_path):
    cl = _ClaudeFalso(["Hola, señor.", "Le cuento, señor, día con dato de inflación.\nFUENTES: https://www.bls.gov/cpi/"])
    acc = O.Acciones(tmp_path, tmp_path / "K", tmp_path / "P")
    conv = CV.Conversacion(acc, lambda: None, {"modelo": "claude-opus-5-5", "timeout_conversacion_s": 220}, cliente=cl,
                           journal_raiz=tmp_path, raiz=tmp_path)
    itf = armar(conv=conv)
    itf.comando("hola", hablar=False)
    r = itf.comando("comience el protocolo diario", hablar=False)
    assert r == "Le cuento, señor, día con dato de inflación."
    assert [x["timeout_s"] for x in cl.llamadas] == [220.0, 300.0] and cl.llamadas[1]["session_id"] == "s-1"
    assert "PROTOCOLO DIARIO" in cl.llamadas[1]["texto"] and cl.llamadas[1]["herramientas"] == ["WebSearch", "WebFetch"]
    assert {"mcp__hermes__ver_mercado", "mcp__hermes__ver_calendario", "mcp__hermes__ver_conocimiento"} <= set(cl.llamadas[1]["permitidas"])
    assert conv.timeout_s == 220.0 and conv.entradas_herramientas == [{"nombre": "WebSearch", "entrada": {"query": "CPI hoy"}}]
    md = (tmp_path / "output" / "protocolo" / "2026-10-28.md").read_text(encoding="utf-8")
    assert "WebSearch: CPI hoy" in md and "- https://www.bls.gov/cpi/" in md


def test_mensaje_protocolo():
    m = CV.mensaje_protocolo({"mercado": {"NQ": {"ultimo": 1}}}, 90, 140)
    assert m.startswith(CV.INSTRUCCION_PROTOCOLO.format(pmin=90, pmax=140))
    for frase in ("NQ", "S&P 500", "oro", "EUR/USD", "Nueva York y en Bogotá", "90 a 140 palabras", "4 a 7 frases",
                  "promesas de rentabilidad", "comprar o vender", "FUENTES", "WebSearch", "ver_calendario"):
        assert frase in m
    assert json.loads(m.split("JSON):\n", 1)[1]) == {"mercado": {"NQ": {"ultimo": 1}}}
    assert "100 a 120 palabras" in CV.mensaje_protocolo({}, 120, 100)


def test_herramientas_nuevas_de_lectura_sin_permiso(tmp_path):
    nombres = [h["name"] for h in CV._herramientas()]
    nuevas = {"ver_mercado", "ver_calendario", "ver_conocimiento"}
    assert len(nombres) == 19 and nuevas <= set(nombres) and nuevas <= set(CV.PERMITIDAS) and not nuevas & set(CV.CON_PERMISO)
    cal = next(h for h in CV._herramientas() if h["name"] == "ver_calendario")["input_schema"]
    assert cal["properties"]["dias"]["type"] == "integer" and cal["required"] == ["dias"] and cal["additionalProperties"] is False
    assert CV.detalle_de("mcp__hermes__ver_mercado") == "Mirando el mercado…"
    assert CV.detalle_de("mcp__hermes__ver_calendario") == "Revisando el calendario económico…"
    assert CV.detalle_de("mcp__hermes__ver_conocimiento") == "Repasando lo que he medido…"
    (tmp_path / "output" / "agente").mkdir(parents=True)
    tools = M.ServidorMCP(M.construir_conversacion(tmp_path)).manejar({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    mcp = [t["name"] for t in tools["result"]["tools"]]
    assert len(mcp) == 20 and nuevas <= set(mcp) and mcp[-1] == "permiso"


def _llamar_mcp(raiz, nombre, args=None):
    srv = M.ServidorMCP(M.construir_conversacion(raiz))
    r = srv.manejar({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": nombre, "arguments": args or {}}})
    return r["result"]["content"][0]["text"], r["result"].get("isError")


def test_herramientas_nuevas_con_conocimiento(conocimiento, tmp_path):
    (tmp_path / "output" / "agente").mkdir(parents=True)
    texto, err = _llamar_mcp(tmp_path, "ver_mercado")
    assert not err and json.loads(texto)["NQ"]["simbolo"] == "USTEC.f"
    texto, err = _llamar_mcp(tmp_path, "ver_calendario", {"dias": 2})
    d = json.loads(texto)
    assert not err and d["dias"] == 2 and d["eventos"][0]["evento"] == "CPI"
    assert d["eventos"][0]["medido_exploracion"] == {"NQ": {"n": 44, "hora_et": "08:30", "ratio_15m": 3.2, "ratio_60m": 1.8,
                                                            "persistencia": 0.55, "mov_p50_15m_pct": 0.31,
                                                            "mov_p80_15m_pct": 0.55, "mov_p50_60m_pct": 0.5,
                                                            "mov_p80_60m_pct": 0.9}}
    _, inicio, horas, raiz = next(x for x in conocimiento if x[0] == "proximos")
    assert (inicio.hour, inicio.minute) == (0, 0) and str(inicio.tz) == "America/New_York" and horas == 48.0 and raiz == tmp_path
    ahora = datetime.now(ET)
    assert abs(d["eventos"][0]["en_min"] - (510 - (ahora.hour * 60 + ahora.minute))) <= 2       # desde ahora, no desde las 00:00
    assert "Medido por Hermes" in _llamar_mcp(tmp_path, "ver_conocimiento")[0]
    assert json.loads(_llamar_mcp(tmp_path, "ver_calendario", {"dias": 99})[0])["dias"] == 14


def test_herramientas_nuevas_sin_conocimiento(sin_conocimiento, tmp_path):
    (tmp_path / "output" / "agente").mkdir(parents=True)
    assert "Sin datos de mercado" in _llamar_mcp(tmp_path, "ver_mercado")[0]
    _escribir_gestor(tmp_path, mercado={"EUR": {"simbolo": "EURUSD", "ultimo": 1.08}})
    assert json.loads(_llamar_mcp(tmp_path, "ver_mercado")[0])["EUR"]["ultimo"] == 1.08    # del estado del gestor
    texto, err = _llamar_mcp(tmp_path, "ver_calendario", {"dias": 1})
    assert "falta hermes/conocimiento.py" in texto and not err
    assert "falta hermes/conocimiento.py" in _llamar_mcp(tmp_path, "ver_conocimiento")[0]


# -------------------------------------------------------------------- orbe --
def test_orbe_no_oculta_el_panel_mientras_hermes_habla():
    fuente = (RAIZ_REPO / "orbe" / "HermesOrbe.cs").read_text(encoding="utf-8")
    assert re.search(r'public bool Hablando \{ get \{ return estado == "hablando"; \} \}', fuente)
    revisar = re.search(r"void Revisar\(\)\s*\{(.*?)\n        \}", fuente, re.S).group(1)
    i_habla, i_oculta = revisar.index("orbe.Hablando"), revisar.index("DateTime.UtcNow >= ocultarEn")
    assert i_habla < i_oculta and "ocultarEn = DateTime.UtcNow.AddSeconds(segundosTexto)" in revisar
    assert "Math.Max(14, Math.Min(60, texto.Length / 14.0))" in fuente                 # el mismo temporizador de siempre
    assert re.search(r"void Presentar\(double segundos\)\s*\{\s*fijado = false;\s*segundosTexto = segundos;", fuente)
