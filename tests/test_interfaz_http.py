"""v2.0: servidor HTTP de la interfaz (el "agente" del orbe) con dobles: token, Host, tamaño, /api/estado, comandos,
voz, permisos, menú, avisos, saludo e hibernación. Todo sobre raíces temporales: nunca toca state/ real ni procesos."""
import http.client
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes import app as APP  # noqa: E402
from hermes.bots.bitacora import Bitacora  # noqa: E402
from hermes.ejecucion import orbe as O  # noqa: E402
from hermes.interfaz import servidor as S  # noqa: E402

CAMPOS = {"estado", "nivel", "detalle", "mensajes", "mostrar", "permiso", "escena", "carpeta_informes"}


# ------------------------------------------------------------------ dobles --
class ConvFalsa:
    def __init__(self, respuesta="Le cuento, señor, todo en orden.", error=""):
        self.respuesta = respuesta
        self.ultimo_error = error
        self.entorno_mcp: dict = {}
        self.textos: list[str] = []
        self.nuevas = 0
        self.durante = None

    def responder(self, texto, on_detalle=None):
        self.textos.append(texto)
        if on_detalle:
            on_detalle("Consultando el estado…")
        if self.durante:
            self.durante()
        return self.respuesta

    def nueva(self):
        self.nuevas += 1

    def disponible(self):
        return True


class VozFalsa:
    def __init__(self):
        self.dichos: list[str] = []
        self.calladas = 0
        self.ocupada = False
        self.cerrada = False

    def hablar(self, texto, bloquear=False):
        self.dichos.append(texto)

    def callar(self):
        self.calladas += 1

    def hablando(self):
        return self.ocupada

    def cerrar(self):
        self.cerrada = True


class EscuchaFalsa:
    def __init__(self):
        self.nivel = 0.42
        self._armado = False
        self.canceladas = 0
        self.pausada = False

    @property
    def armado(self):
        return self._armado

    def escuchar_ahora(self, segundos=None):
        self._armado = True
        return "Escuchando."

    def cancelar(self):
        self._armado = False
        self.canceladas += 1

    def detener(self):
        return "Escucha apagada."


def _estado_gestor(**cambios) -> dict:
    e = {"escrito_epoch": time.time(), "hora_et": "2026-10-27 10:00:00", "hora_col": "09:00", "pid": 11111, "ciclos": 3,
         "modo": "gestor de bots", "sesion": "ny",
         "cuenta": {"login": 937447, "servidor": "BlackBullMarkets-Demo", "tipo": "DEMO", "balance": 10000.0, "equity": 10012.4,
                    "moneda": "USD", "algo_trading": True},
         "pnl_dia": 12.4, "cerrados_hoy": 2,
         "limites": {"riesgo_por_operacion": 25, "max_perdida_diaria": 100, "piso_cuenta": 9500, "max_operaciones_dia": None},
         "kill_switch": False, "pausa": False, "piso_tocado": False, "posiciones": [],
         "agentes": [{"celda": f"{b}", "id": b, "modo": "tuberia", "resumen": "activo", "motivos": [], "activa": True}
                     for b in ("nq_orb", "es_orb", "xau_asia", "eur_orb")],
         "senales_recientes": [], "alertas": [], "ultimo_error": None}
    e.update(cambios)
    return e


def _escribir(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def armar(tmp_path):
    creadas = []

    def _armar(conv="defecto", voz="defecto", escucha="defecto", iniciar=True, saludo=False, **kw):
        acc = O.Acciones(tmp_path, tmp_path / "state" / "KILL_SWITCH", tmp_path / "state" / "PAUSA",
                         estado_path=tmp_path / "output" / "agente" / "estado.json", subcomando="gestor")
        itf = S.Interfaz(tmp_path, 0, conversacion=ConvFalsa() if conv == "defecto" else conv,
                         voz=VozFalsa() if voz == "defecto" else voz, escucha=EscuchaFalsa() if escucha == "defecto" else escucha,
                         acciones=acc, bitacora=Bitacora(tmp_path / "output" / "bitacora"), cfg_voz={"hablar_eventos": True},
                         cfg_interfaz={"saludo": saludo}, **kw)
        if iniciar:
            itf.iniciar(avisos=False, saludo=saludo, en_hilo=True)
        creadas.append(itf)
        return itf

    yield _armar
    for itf in creadas:
        itf.detener()


def _pedir(itf, metodo, ruta, cuerpo=None, token=True, host=None, crudo=None):
    conn = http.client.HTTPConnection("127.0.0.1", itf.puerto, timeout=15)
    cab = {"Host": host or f"127.0.0.1:{itf.puerto}"}
    if token is True:
        cab["X-Hermes-Token"] = itf.token
    elif token:
        cab["X-Hermes-Token"] = token
    datos = crudo if crudo is not None else (json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None)
    if datos is not None:
        cab["Content-Type"] = "application/json; charset=utf-8"
    conn.request(metodo, ruta, body=datos, headers=cab)
    r = conn.getresponse()
    cuerpo_r = r.read()
    conn.close()
    try:
        return r.status, json.loads(cuerpo_r.decode("utf-8"))
    except ValueError:
        return r.status, cuerpo_r.decode("utf-8")


def _esperar(cond, segundos=5.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


# --------------------------------------------------------- token y Host --
def test_get_raiz_trae_el_token_y_cambia_en_cada_arranque(armar):
    itf = armar()
    st, html = _pedir(itf, "GET", "/", token=None)
    assert st == 200 and f'const TOKEN = "{itf.token}";' in html
    assert re.search(r'const TOKEN = "([^"]+)"', html).group(1) == itf.token
    otra = armar()
    assert otra.token != itf.token and otra.puerto != itf.puerto


def test_post_sin_token_o_con_token_malo_es_403(armar):
    itf = armar()
    assert _pedir(itf, "POST", "/api/comando", {"texto": "hola", "hablar": False}, token=None)[0] == 403
    assert _pedir(itf, "POST", "/api/comando", {"texto": "hola", "hablar": False}, token="malo")[0] == 403
    assert _pedir(itf, "POST", "/api/silencio", {}, token=itf.token + "x")[0] == 403
    assert itf.conversacion.textos == [] and itf.mensajes == []


def test_host_ajeno_403_y_localhost_valido(armar):
    itf = armar()
    assert _pedir(itf, "GET", "/", token=None, host="evil.example:80")[0] == 403
    assert _pedir(itf, "GET", "/api/estado", token=None, host=f"127.0.0.1:{itf.puerto + 1}")[0] == 403
    assert _pedir(itf, "POST", "/api/comando", {"texto": "x"}, host="hermes.local")[0] == 403
    st, html = _pedir(itf, "GET", "/", token=None, host=f"localhost:{itf.puerto}")
    assert st == 200 and itf.token in html
    assert _pedir(itf, "POST", "/api/silencio", {}, host=f"localhost:{itf.puerto}")[0] == 200


def test_cuerpo_de_mas_de_64_kb_es_413_y_json_malo_400(armar):
    itf = armar()
    grande = json.dumps({"texto": "x" * (70 * 1024)}).encode("utf-8")
    assert _pedir(itf, "POST", "/api/comando", crudo=grande)[0] == 413
    assert itf.conversacion.textos == []
    assert _pedir(itf, "POST", "/api/comando", crudo=b"{no es json")[0] == 400
    assert _pedir(itf, "POST", "/api/comando", crudo=b"[1, 2]")[0] == 400
    assert _pedir(itf, "POST", "/api/no_existe", {})[0] == 404
    assert _pedir(itf, "GET", "/api/no_existe", token=None)[0] == 404


def test_el_puerto_ocupado_es_instancia_unica(armar):
    itf = armar()
    otra = S.Interfaz(itf.raiz, itf.puerto)
    with pytest.raises(OSError):
        otra.abrir()
    assert S.correr(puerto=itf.puerto, saludo=False) == 0       # sale sin tocar nada


# --------------------------------------------------------------- estado --
def test_api_estado_campos_e_incremental(armar):
    itf = armar()
    st, e = _pedir(itf, "GET", "/api/estado", token=None)
    assert st == 200 and set(e) == CAMPOS
    assert e["estado"] == "reposo" and e["nivel"] == 0.42 and e["detalle"] == "" and e["mensajes"] == []
    assert e["mostrar"] == 0 and e["permiso"] is None and e["escena"] == "" and e["carpeta_informes"] == ""
    st, r = _pedir(itf, "POST", "/api/comando", {"texto": "¿cómo va todo?", "hablar": False})
    assert st == 200 and r == {"respuesta": "Le cuento, señor, todo en orden."}
    e = _pedir(itf, "GET", "/api/estado?desde=0", token=None)[1]
    assert [(m["rol"], m["texto"]) for m in e["mensajes"]] == [("esteban", "¿cómo va todo?"), ("hermes", "Le cuento, señor, todo en orden.")]
    ids = [m["id"] for m in e["mensajes"]]
    assert ids == sorted(ids) and ids[0] >= 1 and all(re.fullmatch(r"\d\d:\d\d", m["t"]) and m["tipo"] == "" for m in e["mensajes"])
    assert _pedir(itf, "GET", f"/api/estado?desde={ids[-1]}", token=None)[1]["mensajes"] == []
    assert [m["rol"] for m in _pedir(itf, "GET", f"/api/estado?desde={ids[0]}", token=None)[1]["mensajes"]] == ["hermes"]
    assert e["mostrar"] == 0                                    # responder a Esteban no "llama" al orbe


def test_estado_pensando_con_detalle_hablando_y_escuchando(armar):
    itf = armar()
    vistos = []
    itf.conversacion.durante = lambda: vistos.append(itf.estado())
    _pedir(itf, "POST", "/api/comando", {"texto": "qué tal la sesión", "hablar": True})
    assert vistos[0]["estado"] == "pensando" and vistos[0]["detalle"] == "Consultando el estado…"
    assert itf.estado()["detalle"] == ""
    itf.voz.ocupada = True
    assert itf.estado()["estado"] == "hablando"
    itf.voz.ocupada = False
    assert _pedir(itf, "POST", "/api/escuchar", {"ok": True})[1]["ok"] is True
    assert itf.estado()["estado"] == "escuchando"
    _pedir(itf, "POST", "/api/escuchar", {"ok": False})
    assert itf.estado()["estado"] == "reposo" and itf.escucha.canceladas == 1
    itf._on_voz_estado("hablando")
    assert itf.escucha.pausada is True and itf.estado()["estado"] == "hablando"
    itf._on_voz_estado("reposo")
    assert itf.escucha.pausada is False


# -------------------------------------------------------------- comandos --
def test_comando_agrega_pregunta_y_respuesta_y_habla_si_hablar(armar):
    itf = armar()
    _pedir(itf, "POST", "/api/comando", {"texto": "hola Hermes", "hablar": True})
    assert itf.voz.dichos == ["Le cuento, señor, todo en orden."]
    _pedir(itf, "POST", "/api/comando", {"texto": "otra cosa", "hablar": False})
    assert len(itf.voz.dichos) == 1 and len(itf.mensajes) == 4          # el texto aparece aunque no se hable
    assert itf.conversacion.textos == ["hola Hermes", "otra cosa"]


def test_comando_cae_a_lo_determinista_y_luego_dice_por_que(armar, tmp_path):
    itf = armar(conv=ConvFalsa(respuesta="", error="timeout de 220 s"))
    assert "Comandos" in _pedir(itf, "POST", "/api/comando", {"texto": "ayuda", "hablar": False})[1]["respuesta"]
    r = _pedir(itf, "POST", "/api/comando", {"texto": "qué opina del mercado", "hablar": False})[1]["respuesta"]
    assert r.startswith("Claude Code no respondió (timeout de 220 s).")
    _escribir(tmp_path / "output" / "agente" / "estado.json", _estado_gestor())
    r = _pedir(itf, "POST", "/api/comando", {"texto": "qué opina del mercado", "hablar": False})[1]["respuesta"]
    assert r == "Claude Code no respondió (timeout de 220 s)."
    assert "DEMO" in _pedir(itf, "POST", "/api/comando", {"texto": "estado", "hablar": False})[1]["respuesta"]
    sin = armar(conv=None)
    assert "sin conversación" in sin.comando("qué opina del mercado", hablar=False)


def test_comando_por_voz_sigue_el_mismo_camino_y_responde_con_voz(armar, tmp_path):
    itf = armar(conv=ConvFalsa(respuesta=""))
    _escribir(tmp_path / "output" / "agente" / "estado.json", _estado_gestor())
    itf.comando("x", hablar=False)                                     # el orbe tiene la voz apagada
    itf.comando_voz("como va")                                         # Vosk no pone tildes: normalizar → estado
    assert _esperar(lambda: len(itf.voz.dichos) == 1)
    assert itf.mensajes[-2]["rol"] == "esteban" and itf.mensajes[-2]["texto"] == "como va"
    assert "DEMO" in itf.mensajes[-1]["texto"] and itf.voz.dichos[0] == itf.mensajes[-1]["texto"]
    assert itf.hablar_pref is False                                    # la voz no cambia la preferencia del orbe


def test_nueva_y_silencio(armar):
    itf = armar()
    st, r = _pedir(itf, "POST", "/api/nueva", {"hablar": True})
    assert st == 200 and r == {"respuesta": "Conversación nueva, señor."}
    assert itf.conversacion.nuevas == 1 and itf.mensajes[-1]["texto"] == "Conversación nueva, señor."
    assert itf.estado()["mostrar"] == 1 and itf.voz.dichos == ["Conversación nueva, señor."]
    assert _pedir(itf, "POST", "/api/silencio")[1] == {"ok": True}
    assert itf.voz.calladas == 1 and itf.escucha.canceladas == 1


class ConvConSesion(ConvFalsa):
    """Como la Conversacion real: responder() fija session_id al terminar (con la sesión que tenía al empezar)."""

    def __init__(self):
        super().__init__()
        self.session_id = "sesion-vieja"
        self.empezo = threading.Event()
        self.seguir = threading.Event()

    def responder(self, texto, on_detalle=None):
        sesion = self.session_id or "sesion-nueva"
        self.textos.append(texto)
        self.empezo.set()
        self.seguir.wait(10)
        self.session_id = sesion
        return "Listo, señor."

    def nueva(self):
        self.nuevas += 1
        self.session_id = None


def test_nueva_con_un_comando_en_curso_no_vuelve_a_la_sesion_vieja(armar):
    conv = ConvConSesion()
    itf = armar(conv=conv)
    t = threading.Thread(target=itf.comando, args=("una respuesta larga", False))
    t.start()
    assert conv.empezo.wait(5)
    assert _pedir(itf, "POST", "/api/nueva", {"hablar": False})[1] == {"respuesta": "Conversación nueva, señor."}
    assert conv.session_id is None
    conv.seguir.set()                                                  # el comando en curso termina y restaura la vieja…
    t.join(10)
    assert conv.session_id is None and conv.nuevas == 2                # …pero se olvida otra vez antes del siguiente turno
    assert itf._nueva_pendiente is False and itf.estado()["estado"] == "reposo"


def test_respuestas_json_en_utf8(armar):
    itf = armar()
    conn = http.client.HTTPConnection("127.0.0.1", itf.puerto, timeout=10)
    conn.request("POST", "/api/nueva", body=b"{}", headers={"Host": f"127.0.0.1:{itf.puerto}", "X-Hermes-Token": itf.token})
    r = conn.getresponse()
    crudo = r.read()
    conn.close()
    assert r.getheader("Content-Type") == "application/json; charset=utf-8" and "señor".encode() in crudo


# --------------------------------------------------------------- permisos --
def test_permiso_solicitar_consultar_responder_y_estado_alerta(armar):
    itf = armar()
    pid = _pedir(itf, "POST", "/api/permiso/solicitar", {"herramienta": "Cerrar todo (kill switch)", "texto": "Cierra todo.",
                                                        "entrada": {"confirmado": True}})[1]["id"]
    e = itf.estado()
    assert e["estado"] == "alerta" and e["permiso"] == {"id": pid, "herramienta": "Cerrar todo (kill switch)", "texto": "Cierra todo."}
    assert _pedir(itf, "POST", "/api/permiso/consultar", {"id": pid})[1] == {"estado": "pendiente"}
    assert _pedir(itf, "POST", "/api/permiso/respuesta", {"id": pid, "permitir": True})[1] == {"ok": True}
    assert _pedir(itf, "POST", "/api/permiso/consultar", {"id": pid})[1] == {"estado": "permitido"}
    assert _pedir(itf, "POST", "/api/permiso/respuesta", {"id": pid, "permitir": False})[1] == {"ok": False}
    assert itf.estado()["estado"] == "reposo" and itf.estado()["permiso"] is None
    assert _pedir(itf, "POST", "/api/permiso/consultar", {"id": "no-existe"})[1] == {"estado": "denegado"}


def test_permiso_por_si_o_no_sin_pasar_por_claude_y_en_cola(armar):
    itf = armar()
    a = itf.solicitar_permiso("Arrancar el gestor y los bots", "lanza el gestor")
    b = itf.solicitar_permiso("Detener el gestor", "detiene el gestor")
    assert itf.estado()["permiso"]["id"] == a                          # uno visible; el otro espera
    r = _pedir(itf, "POST", "/api/comando", {"texto": "Sí, dale", "hablar": False})[1]["respuesta"]
    assert itf.consultar_permiso(a) == "permitido" and "autorizado" in r
    assert itf.estado()["permiso"]["id"] == b
    _pedir(itf, "POST", "/api/comando", {"texto": "no", "hablar": False})
    assert itf.consultar_permiso(b) == "denegado" and itf.conversacion.textos == []
    assert [m["rol"] for m in itf.mensajes] == ["esteban", "hermes", "esteban", "hermes"]
    c = itf.solicitar_permiso("Detener el gestor", "x")
    _pedir(itf, "POST", "/api/comando", {"texto": "si el mercado se cae qué hace usted ahí", "hablar": False})
    assert itf.consultar_permiso(c) == "pendiente" and len(itf.conversacion.textos) == 1


def test_permiso_sin_respuesta_en_120_s_queda_denegado(armar):
    t = [1_000_000.0]
    itf = armar(reloj=lambda: t[0])
    pid = itf.solicitar_permiso("Detener el gestor", "x")
    t[0] += 119
    assert itf.consultar_permiso(pid) == "pendiente"
    t[0] += 2
    assert itf.consultar_permiso(pid) == "denegado" and itf.estado()["permiso"] is None


def test_decision_permiso():
    assert S.decision_permiso("sí") is True and S.decision_permiso("Sí, dale") is True and S.decision_permiso("hágale pues") is True
    assert S.decision_permiso("autorizo") is True and S.decision_permiso("permitir") is True
    assert S.decision_permiso("no") is False and S.decision_permiso("cancela eso") is False and S.decision_permiso("Niega") is False
    assert S.decision_permiso("si el mercado cae qué hace usted") is None and S.decision_permiso("qué tal") is None
    assert S.decision_permiso("") is None
    # El comando tiene que SER el sí o el no: una frase que solo empieza por "si" o "dale" va a Claude.
    for frase in ("si cierro qué pasa", "si cierro qué pasa?", "si el mercado cae", "dale contexto primero",
                  "si quiere que", "no sé qué hacer", "permitir qué cosa", "sí, no", "ok", "claro"):
        assert S.decision_permiso(frase) is None, frase
    assert S.decision_permiso("Sí, señor") is True and S.decision_permiso("dale, Hermes") is True
    assert S.decision_permiso("sí, por favor") is True and S.decision_permiso("lo autorizo") is True
    assert S.decision_permiso("no, señor") is False and S.decision_permiso("no lo autorizo") is False
    assert S.decision_permiso("no permito") is False and S.decision_permiso("Denegar.") is False


def test_frase_que_empieza_por_si_no_concede_el_permiso(armar):
    itf = armar()
    pid = itf.solicitar_permiso("Cerrar todo (kill switch)", "Cierra todas las posiciones de los bots y bloquea nuevas.")
    for frase in ("si cierro qué pasa?", "dale contexto primero"):
        _pedir(itf, "POST", "/api/comando", {"texto": frase, "hablar": False})
    assert itf.consultar_permiso(pid) == "pendiente"
    assert itf.conversacion.textos == ["si cierro qué pasa?", "dale contexto primero"]


# ------------------------------------------------------------------ menú --
def test_acciones_del_menu_sobre_rutas_temporales(armar, tmp_path):
    itf = armar()
    _escribir(tmp_path / "output" / "agente" / "estado.json", _estado_gestor())
    r = _pedir(itf, "POST", "/api/estado_cuenta", {"hablar": True})[1]["respuesta"]
    assert "10012 dólares" in r and "ganando 12" in r and "4 bots" in r and itf.voz.dichos[-1] == r
    assert _pedir(itf, "POST", "/api/pausar", {"hablar": False})[1]["respuesta"].startswith("Pausa activada")
    assert (tmp_path / "state" / "PAUSA").exists()
    assert "Quitados" in _pedir(itf, "POST", "/api/reanudar", {"hablar": False})[1]["respuesta"]
    assert not (tmp_path / "state" / "PAUSA").exists()
    bit = itf._bitacora()
    bit.registrar("trade_cerrado", "nq_orb", dia_operativo=itf._dia_operativo(), pnl_usd=30.0, r=1.2, slippage_pts=0.1)
    inf = tmp_path / "output" / "bitacora" / itf._dia_operativo() / "informe.md"
    inf.parent.mkdir(parents=True, exist_ok=True)
    inf.write_text("# viejo\n\n## Auditoría de Claude\n\nla auditoría del gestor\n", encoding="utf-8")
    r = _pedir(itf, "POST", "/api/informe", {"hablar": False})[1]["respuesta"]
    assert itf._dia_operativo() in r and "una operación" in r and "ganando 30" in r
    txt = inf.read_text(encoding="utf-8")
    assert "# Bitácora Hermes" in txt and txt.count("## Auditoría de Claude") == 1 and "la auditoría del gestor" in txt
    assert "íntegra" in _pedir(itf, "POST", "/api/verificar_bitacora", {"hablar": False})[1]["respuesta"]
    e = itf.estado()
    assert e["mostrar"] == 5 and e["carpeta_informes"] == str((tmp_path / "output" / "bitacora").resolve())
    assert itf.hablar_pref is False


def test_kill_del_menu_pide_permiso_antes_de_cerrar(armar, tmp_path):
    itf = armar()
    ks = tmp_path / "state" / "KILL_SWITCH"
    r = _pedir(itf, "POST", "/api/kill", {"hablar": False})[1]["respuesta"]
    assert "autorización" in r and not ks.exists()
    p = itf.estado()["permiso"]
    assert p["herramienta"] == "Cerrar todo (kill switch)" and p["texto"] == "Cierra todas las posiciones de los bots y bloquea nuevas."
    assert itf.estado()["estado"] == "alerta"
    _pedir(itf, "POST", "/api/permiso/respuesta", {"id": p["id"], "permitir": True})
    assert _esperar(lambda: ks.exists() and "KILL SWITCH" in itf.mensajes[-1]["texto"])
    assert itf.mensajes[-1]["tipo"] == "alerta"
    ks.unlink()
    _pedir(itf, "POST", "/api/kill", {"hablar": False})
    itf.comando("no", hablar=False)
    assert _esperar(lambda: itf.mensajes[-1]["texto"] == "Listo, señor, no cierro nada.")
    assert not ks.exists()


# ----------------------------------------------------------------- avisos --
def test_avisos_de_la_bitacora_y_del_gestor(armar, tmp_path):
    bit = Bitacora(tmp_path / "output" / "bitacora")
    bit.registrar("orden", "nq_orb", senal_id="viejo", ticket=1, precio=1.0, volumen=0.1)     # lo viejo no se anuncia
    gestor = tmp_path / "output" / "gestor" / "estado.json"
    _escribir(gestor, _estado_gestor(alertas=["eur_orb sin latido hace 200 s"]))
    itf = armar()
    assert itf.revisar_avisos() == []
    bit.registrar("senal", "nq_orb", senal_id="s1", direccion="largo", precio=21000.25, volumen=0.5)
    bit.registrar("orden", "nq_orb", senal_id="s1", ticket=7, precio=21000.25, volumen=0.5, stop=20990.0, objetivo=21020.0)
    bit.registrar("trade_cerrado", "nq_orb", ticket=7, r=1.5, pnl_usd=37.5, motivo_salida="objetivo", dia_operativo="2026-10-27")
    bit.registrar("decision", "hermes", bot="es_orb", accion="pausar", razon="racha de 5 pérdidas seguidas", por="hermes")
    bit.registrar("decision", "hermes", accion="fin_pausa_global", razon="nuevo día")                    # sin aviso
    bit.registrar("alerta", "hermes", bot="xau_asia", texto="sin latido hace 200 s: relanzado")
    bit.registrar("informe", "hermes", dia_operativo="2026-10-27", ruta="x")
    _escribir(gestor, _estado_gestor(alertas=["eur_orb sin latido hace 230 s", "xau_asia sin latido hace 200 s",
                                              "límite diario tocado"]))
    avisos = itf.revisar_avisos()
    assert [a["tipo"] for a in avisos] == ["orden", "cierre", "alerta", "alerta", "brief", "alerta"]
    textos = [a["texto"].lower() for a in avisos]
    assert "orden enviada en nq_orb, largo de 0,5 lotes a 21000,25" in textos[0]
    assert "posición cerrada en nq_orb" in textos[1] and "1,5 r" in textos[1] and "37,5" in textos[1]
    assert "es_orb" in textos[2] and "racha de 5 pérdidas" in textos[2]
    assert "xau_asia" in textos[3] and "informe del día 2026-10-27" in textos[4] and "límite de pérdida diaria" in textos[5]
    assert all(a["rol"] == "hermes" for a in avisos) and itf.estado()["mostrar"] == 6 and len(itf.voz.dichos) == 6
    assert itf.estado()["estado"] == "alerta"                           # un aviso de alerta hace < 4 s
    _escribir(gestor, _estado_gestor(alertas=["límite diario tocado"]))
    assert itf.revisar_avisos() == []                                   # la misma alerta no se repite
    itf.comando("x", hablar=False)                                      # el orbe apagó la voz
    bit.registrar("decision", "hermes", accion="kill_switch", razon="piso")
    av = itf.revisar_avisos()
    assert len(av) == 1 and "kill switch" in av[0]["texto"] and len(itf.voz.dichos) == 6


def test_saludo_al_arrancar_con_resumen_real(armar, tmp_path):
    _escribir(tmp_path / "output" / "gestor" / "estado.json", _estado_gestor())
    (tmp_path / "state").mkdir(parents=True, exist_ok=True)
    (tmp_path / "state" / "hibernando.json").write_text("{}", encoding="utf-8")
    t = [time.time()]
    itf = armar(saludo=True, reloj=lambda: t[0])
    e = itf.estado()
    assert e["escena"] == "saludo" and e["mostrar"] == 1 and e["mensajes"][0]["tipo"] == "brief"
    txt = e["mensajes"][0]["texto"]
    assert "4 bots están activos" in txt and "10012 dólares" in txt and "Nueva York" in txt and "señor" in txt
    assert itf.voz.dichos == [txt]
    assert not (tmp_path / "state" / "hibernando.json").exists()       # al arrancar se borra
    assert itf.conversacion.entorno_mcp == {"HERMES_URL": f"http://127.0.0.1:{itf.puerto}", "HERMES_TOKEN": itf.token}
    t[0] += 7
    assert itf.estado()["escena"] == ""


def test_resumenes_en_lenguaje_natural():
    assert S.resumen_natural(None).startswith("No tengo estado")
    r = S.resumen_natural(_estado_gestor(pausa=True, posiciones=[{"simbolo": "USTEC.f", "direccion": "long"}]))
    assert "una posición abierta" in r and "pausa" in r and ";" not in r
    assert "hace" in S.resumen_natural(_estado_gestor(escrito_epoch=time.time() - 3600))
    assert S.resumen_saludo(None).startswith("Estoy arrancando")
    assert "sesión de Asia" in S.resumen_saludo(_estado_gestor(sesion="asia"))


# --------------------------------------------------------------- hibernar --
def test_hibernar_cierra_detiene_y_no_deja_kill_switch(armar, tmp_path):
    gestor = tmp_path / "output" / "gestor" / "estado.json"
    _escribir(gestor, _estado_gestor(pid=11111, posiciones=[{"ticket": 1, "simbolo": "USTEC.f"}]))
    _escribir(tmp_path / "output" / "bots" / "nq_orb" / "estado.json", {"pid": 22222})
    _escribir(tmp_path / "output" / "bots" / "es_orb" / "estado.json", {"pid": 11111})      # repetido: una sola vez
    ks = tmp_path / "state" / "KILL_SWITCH"
    matados, ks_al_matar, salio = [], [], threading.Event()

    def matar(pid):
        matados.append(pid)
        ks_al_matar.append(ks.read_text(encoding="utf-8") if ks.exists() else "")
        return True

    def cerrar_posiciones():                                           # el gestor cierra por el kill switch
        assert _esperar(ks.exists, 5)
        time.sleep(0.2)
        _escribir(gestor, _estado_gestor(pid=11111, posiciones=[], escrito_epoch=time.time() + 1))

    itf = armar(matar=matar, salir=salio.set, espera_posiciones_s=5, espera_salida_s=0.05)
    threading.Thread(target=cerrar_posiciones, daemon=True).start()
    st, r = _pedir(itf, "POST", "/api/hibernar", {"hablar": True})
    assert st == 200 and r["respuesta"].startswith("Listo, señor. Detuve el gestor y un bot.")
    assert itf.voz.dichos[0] == "Hibernando, señor. Cierro lo abierto, detengo el gestor y los bots."
    assert matados == [11111, 22222] and all(t.startswith("hermes-hibernar") for t in ks_al_matar)
    assert not ks.exists()                                              # no queda un kill switch de la hibernación
    h = json.loads((tmp_path / "state" / "hibernando.json").read_text(encoding="utf-8"))
    assert h["motivo"] == "menu" and h["desde"]
    dec = [e for e in Bitacora(tmp_path / "output" / "bitacora").leer(tipo="decision") if e["datos"].get("accion") == "hibernar"]
    assert len(dec) == 1 and dec[0]["datos"]["detenidos"] == ["gestor", "nq_orb"]
    assert salio.wait(5) and itf.voz.cerrada
    with pytest.raises(OSError):
        _pedir(itf, "GET", "/", token=None)                             # el servidor ya cerró


def test_hibernar_respeta_un_kill_switch_de_esteban(armar, tmp_path):
    ks = tmp_path / "state" / "KILL_SWITCH"
    ks.parent.mkdir(parents=True)
    ks.write_text("kill desde el orbe 2026-10-27 10:00:00\n", encoding="utf-8")
    _escribir(tmp_path / "output" / "gestor" / "estado.json", _estado_gestor(pid=33333, posiciones=[{"ticket": 1}]))
    matados, salio = [], threading.Event()
    itf = armar(matar=lambda pid: matados.append(pid) or False, salir=salio.set, espera_posiciones_s=0.3, espera_salida_s=0.05)
    r = itf.hibernar(hablar=False)
    assert matados == [33333] and ks.read_text(encoding="utf-8").startswith("kill desde el orbe")
    assert "quedó una posición abierta" in r and "No encontré vivos" in r
    assert (tmp_path / "state" / "hibernando.json").exists() and itf.voz.dichos == []
    assert itf.hibernar() == "Ya estoy hibernando, señor." and itf.comando("hola") == "Estoy hibernando, señor."
    assert salio.wait(5)


def test_gestor_corriendo_mira_el_pid_y_no_solo_el_estado(tmp_path):
    p = tmp_path / "output" / "gestor" / "estado.json"
    assert S.gestor_corriendo(tmp_path, es_python=lambda pid: True) is False            # sin estado
    _escribir(p, _estado_gestor(pid=4242))
    assert S.gestor_corriendo(tmp_path, es_python=lambda pid: pid == 4242) is True
    assert S.gestor_corriendo(tmp_path, es_python=lambda pid: False) is False           # recién hibernado: estado fresco, proceso muerto
    _escribir(p, _estado_gestor(pid=4242, escrito_epoch=time.time() - 600))
    assert S.gestor_corriendo(tmp_path, es_python=lambda pid: True) is False
    assert S._es_python(os.getpid()) is True                                            # solo lee (tasklist), no termina nada


def test_si_la_hibernacion_falla_sigue_despierto_y_limpia(armar, tmp_path):
    _escribir(tmp_path / "output" / "gestor" / "estado.json", _estado_gestor(pid=44444, posiciones=[{"ticket": 1}]))
    salio = threading.Event()

    def matar(pid):
        raise RuntimeError("taskkill roto")

    itf = armar(matar=matar, salir=salio.set, espera_posiciones_s=0.2, espera_salida_s=0.05)
    r = itf.hibernar(hablar=False)
    assert "no pude hibernar" in r and itf.mensajes[-1]["tipo"] == "alerta"
    assert not (tmp_path / "state" / "KILL_SWITCH").exists() and not (tmp_path / "state" / "hibernando.json").exists()
    assert not salio.wait(0.5) and _pedir(itf, "GET", "/", token=None)[0] == 200
    assert itf.comando("hola", hablar=False) == "Le cuento, señor, todo en orden."


# ---------------------------------------------------------- app y orbe.py --
def test_app_lanza_la_interfaz_solo_si_no_responde(armar, monkeypatch, tmp_path):
    abrir_orbe = APP.abrir_orbe
    itf = armar()
    assert APP.interfaz_viva(itf.url) is True
    libre = S.Interfaz(tmp_path, 0)
    libre.abrir()
    puerto_cerrado = libre.puerto
    libre.detener()
    assert APP.interfaz_viva(f"http://127.0.0.1:{puerto_cerrado}", timeout=0.5) is False
    llamadas = []
    monkeypatch.setattr(APP, "lanzar_interfaz", lambda raiz=None: llamadas.append("interfaz"))
    monkeypatch.setattr(APP, "abrir_orbe", lambda raiz=None, url=None: llamadas.append(("orbe", url)) or object())
    monkeypatch.setattr(APP, "interfaz_viva", lambda url, timeout=1.0: True)
    assert APP.main(SimpleNamespace(raw={"interfaz": {"puerto": 8791}})) == 0
    assert llamadas == [("orbe", "http://127.0.0.1:8791")]
    llamadas.clear()
    monkeypatch.setattr(APP, "interfaz_viva", lambda url, timeout=1.0: False)
    assert APP.main(SimpleNamespace(raw={"interfaz": {"puerto": 8791}}), sin_orbe=True) == 0
    assert llamadas == ["interfaz"]
    monkeypatch.setattr(APP, "compilar_orbe", lambda raiz=None: False)
    assert abrir_orbe(tmp_path, "http://127.0.0.1:8791") is None                     # sin .exe y sin compilar: nada
    assert APP.exe_orbe(tmp_path) == tmp_path / "orbe" / "HermesOrbe.exe"


def test_orbe_sin_gui_y_con_el_prompt_de_como_habla(monkeypatch):
    fuente = Path(O.__file__).read_text(encoding="utf-8")
    assert "import tkinter" not in fuente and not hasattr(O, "lanzar")
    assert "ANTHROPIC_API_KEY" not in O.AYUDA and "Comandos" in O.AYUDA
    from hermes.ejecucion import cerebro_cli
    vistos = {}

    def preguntar(texto, sistema, **kw):
        vistos["sistema"] = sistema
        return SimpleNamespace(ok=True, texto="Listo, señor.", session_id="s1", error="")

    monkeypatch.setattr(cerebro_cli, "preguntar", preguntar)
    monkeypatch.setitem(O._SESION_ORBE, "id", None)
    assert O.preguntar_claude("¿cómo va?", {"pnl_dia": 1}, [], "claude-opus-5-5") == "Listo, señor."
    assert vistos["sistema"].startswith(O.COMO_HABLA) and "señor" in O.COMO_HABLA and "bogotano" in O.COMO_HABLA
    assert "p corregido" in vistos["sistema"]                           # las reglas duras siguen


def test_cli_interfaz_y_orbe_registrados(monkeypatch):
    from hermes.cli import main
    with pytest.raises(SystemExit) as ex:
        main(["interfaz", "--help"])
    assert ex.value.code == 0
    llamadas = []
    monkeypatch.setattr(APP, "main", lambda c=None, sin_orbe=False: llamadas.append(sin_orbe) or 0)
    assert main(["orbe", "--sin-orbe"]) == 0 and main(["app"]) == 0
    assert llamadas == [True, False]
