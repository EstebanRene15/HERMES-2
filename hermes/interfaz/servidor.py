"""
Hermes — interfaz/servidor.py
El "agente" que ve el orbe (orbe/HermesOrbe.exe): un servidor HTTP local que expone el estado, recibe lo que
Esteban escribe o dice, habla con Claude Code, dice las respuestas con la voz de Hermes, avisa solo de lo
importante (órdenes, cierres, decisiones y alertas del gestor, informe diario), atiende el menú, administra los
permisos que pide Claude Code y sabe hibernar (detener el gestor, los bots y a sí mismo).

Contrato (especificación de la interfaz v2.0, sección 2):
  - Solo 127.0.0.1:<puerto>. Cabecera Host distinta de 127.0.0.1:<puerto> y localhost:<puerto> → 403.
  - GET /                → HTML mínimo con  const TOKEN = "<token>";  (token nuevo en cada arranque)
  - GET /api/estado?desde=<id>  → estado, nivel, detalle, mensajes (id > desde), mostrar, permiso, escena,
                                  carpeta_informes
  - Todo POST exige X-Hermes-Token (compare_digest) → si no, 403. Cuerpo máximo 64 KB → si no, 413. JSON UTF-8.
  - POST /api/comando {texto, hablar} · /api/escuchar {ok} · /api/silencio · /api/nueva
    (v2.1: si el texto o lo dicho pide el protocolo diario, es_protocolo → Interfaz._protocolo, ver más abajo)
    /api/permiso/solicitar {herramienta, texto, entrada} · /api/permiso/consultar {id} · /api/permiso/respuesta {id, permitir}
    /api/estado_cuenta · /api/pausar · /api/reanudar · /api/informe · /api/verificar_bitacora · /api/kill · /api/hibernar
    (las del menú reciben {"hablar": bool} y devuelven {"respuesta": texto})

El servidor no decide nada de trading: la lógica sigue en el gestor, los bots, la guardia y Acciones (orbe.py).

Protocolo diario (v2.1, especificación C.7): "comience el protocolo diario" por texto o por voz (mismo camino,
Interfaz.comando) → estado "pensando" con detalle "Revisando el mercado y las noticias…" → contexto de
hermes/conocimiento.py (contexto_protocolo; sin ese módulo, uno mínimo del estado del gestor) → registrar_pronosticos
(pronosticar(ahora)) → un turno de Claude Code en la misma sesión con la instrucción fija (conversacion.mensaje_protocolo)
y su propio tope ([protocolo] timeout_s) → la respuesta, sin URL ni la línea FUENTES, se agrega como mensaje de "hermes"
(tipo "") y se dice con la voz en el mismo instante. Si Claude Code falla, respaldo determinista con el calendario y el
mercado (sin inventar noticias). Todo queda en output/protocolo/<fecha ET>.md (hora, origen, fuentes, contexto).
"""

from __future__ import annotations

import hmac
import importlib
import inspect
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import unicodedata
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from ..config import RAIZ
from ..ejecucion.orbe import _SESION_ORBE, SIN_ESTADO, Acciones, leer_estado, responder
from ..log import get

log = get("interfaz")

ET = ZoneInfo("America/New_York")
COL = ZoneInfo("America/Bogota")
PUERTO = 8791
MAX_CUERPO = 64 * 1024
MAX_MENSAJES = 200
PERMISO_VENCE_S = 120.0          # un permiso sin respuesta en 120 s queda denegado
ALERTA_S = 4.0                   # un aviso tipo "alerta" deja el orbe en alerta durante 4 s
SALUDO_S = 6.0                   # escena "saludo" al arrancar
INTERVALO_AVISOS_S = 2.0
ESPERA_POSICIONES_S = 90.0       # hibernar: espera a que el kill switch cierre lo abierto
VIEJO_S = 180.0                  # estado del gestor más viejo que esto = gestor caído
ACCIONES_MENU = ("estado_cuenta", "pausar", "reanudar", "informe", "verificar_bitacora", "kill", "hibernar")
MARCA_HIBERNAR = "hermes-hibernar"
CONVERSACION_NUEVA = "Conversación nueva, señor."

_SI = {"si", "dale", "permitir", "permito", "autorizo", "hagale"}
_NO = {"no", "niega", "niego", "negar", "denegar", "deniego", "deniega", "cancela", "cancelar"}
# Palabras que pueden acompañar el sí o el no sin cambiar su sentido ("sí señor", "dale pues", "cancela eso").
_RELLENO = {"pues", "senor", "hermes", "claro", "por", "favor", "ok", "okey", "okay", "eso", "lo", "ya"}
_VERBOS_SI = {"permitir", "permito", "autorizo"}   # "no lo autorizo" / "no permito" = denegar
_SESIONES = {"asia": "Asia", "londres": "Londres", "ny": "Nueva York"}


# ------------------------------------------------------------------ utilidades --
def _sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def decision_permiso(texto: str) -> bool | None:
    """True = permitir, False = denegar, None = no es una respuesta a un permiso (va a Claude).

    El comando ES la autorización: todas sus palabras (sin signos ni tildes) tienen que ser de sí o de no, más unos
    pocos rellenos ("sí señor", "dale pues", "cancela eso", "no lo autorizo"). Una frase que solo empieza por sí o
    por dale ("si cierro qué pasa", "dale contexto primero") NO concede nada. Mezclar sí y no también es None."""
    t = re.sub(r"[^\w\s]", " ", _sin_tildes(str(texto or "").lower()))
    palabras = t.split()
    if not palabras or len(palabras) > 8 or any(w not in _SI | _NO | _RELLENO for w in palabras):
        return None
    si = [w for w in palabras if w in _SI]
    no = [w for w in palabras if w in _NO]
    if no and si:
        # "no lo autorizo", "no permito": negación de un verbo de autorización.
        if palabras[0] == "no" and all(w in _VERBOS_SI for w in si):
            return False
        return None
    if si:
        return True
    if no:
        return False
    return None                                   # solo rellenos ("ok", "claro"): no basta para decidir


def _estilo_jarvis(texto: str, tipo: str) -> str:
    """estilo_jarvis de habla.py (pieza de voz); si aún no está, el texto sale tal cual."""
    try:
        from .habla import estilo_jarvis
    except ImportError:
        return texto
    try:
        return estilo_jarvis(texto, tipo)
    except Exception as e:  # noqa: BLE001 — un aviso nunca se pierde por el estilo
        log.warning(f"estilo_jarvis falló: {type(e).__name__}: {e}")
        return texto


def _dec(x, nd: int = 2) -> str:
    """Número como lo escribiría Esteban: coma decimal, sin ceros de sobra, sin separador de miles."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "?"
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".") if nd else f"{v:.0f}"
    return s.replace(".", ",")


def _plural(n: int, uno: str, varios: str) -> str:
    return f"una {uno}" if n == 1 else f"{n} {varios}"


def _dia_en_palabras(pnl) -> str:
    try:
        x = round(float(pnl))
    except (TypeError, ValueError):
        return "sin dato"
    if x > 0:
        return f"ganando {x} dólares"
    if x < 0:
        return f"perdiendo {-x} dólares"
    return "en cero"


def _limpiar(texto, maximo: int = 220) -> str:
    """Quita lo que suena a máquina (dos puntos, punto y coma, símbolos) de un motivo del gestor."""
    t = str(texto or "").strip()
    t = re.sub(r"^Claude:\s*", "según Claude, ", t)
    t = t.replace("≤", "menor o igual a").replace("≥", "mayor o igual a").replace("−", "-")
    t = t.replace(": ", ", ").replace("; ", ", ").replace(";", ",")
    t = " ".join(t.split()).rstrip(".")
    return t[:maximo]


def _duracion(seg) -> str:
    try:
        s = int(float(seg))
    except (TypeError, ValueError):
        return "un rato"
    if s < 120:
        return f"{s} segundos"
    return f"{round(s / 60)} minutos"


def _clave_alerta(texto: str) -> str:
    return re.sub(r"\d+", "#", str(texto))


def _fresco(e: dict | None, ahora: float, viejo_s: float = VIEJO_S) -> bool:
    try:
        return bool(e) and ahora - float(e.get("escrito_epoch", 0)) <= viejo_s
    except (TypeError, ValueError):
        return False


def _frase_bots(e: dict) -> str:
    agentes = e.get("agentes") or []
    if not agentes:
        return "no veo bots en el estado"
    activos = sum(1 for a in agentes if a.get("activa", True))
    if len(agentes) == 1:
        return "el bot está activo" if activos else "el bot está pausado"
    if activos == len(agentes):
        return f"los {len(agentes)} bots están activos"
    if activos == 0:
        return f"los {len(agentes)} bots están pausados"
    return f"{activos} de {len(agentes)} bots están activos"


def _frase_cuenta(e: dict) -> str:
    c = e.get("cuenta") or {}
    tipo = str(c.get("tipo") or "").lower()
    eq = c.get("equity", c.get("balance"))
    try:
        return f"la cuenta {tipo} está en {round(float(eq))} dólares".replace("  ", " ")
    except (TypeError, ValueError):
        return "no tengo el saldo de la cuenta"


def resumen_natural(e: dict | None, ahora: float | None = None) -> str:
    """El estado de la cuenta y los bots en dos o tres frases, como lo contaría una persona."""
    if not e:
        return "No tengo estado del gestor, señor. Parece que no está corriendo."
    ahora = time.time() if ahora is None else ahora
    n = int(e.get("cerrados_hoy") or 0)
    ops = ", sin operaciones cerradas" if n == 0 else f" con {_plural(n, 'operación cerrada', 'operaciones cerradas')}"
    frases = [f"Le cuento, señor, {_frase_cuenta(e)} y el día va {_dia_en_palabras(e.get('pnl_dia'))}{ops}."]
    pos = e.get("posiciones") or []
    if not pos:
        txt_pos = "no hay posiciones abiertas"
    elif len(pos) == 1:
        p = pos[0]
        txt_pos = f"hay una posición abierta, {p.get('direccion', '')} en {p.get('simbolo', '')}".replace("  ", " ")
    else:
        txt_pos = f"hay {len(pos)} posiciones abiertas"
    b = _frase_bots(e)
    frases.append(b[0].upper() + b[1:] + " y " + txt_pos + ".")
    if e.get("kill_switch"):
        frases.append("Ojo, el kill switch está puesto.")
    elif e.get("pausa"):
        frases.append("Ojo, la pausa está activa y no se abren posiciones nuevas.")
    if e.get("piso_tocado"):
        frases.append("Pilas, la cuenta tocó el piso.")
    if not _fresco(e, ahora):
        try:
            hace = _duracion(ahora - float(e.get("escrito_epoch", 0)))
        except (TypeError, ValueError):
            hace = "un rato"
        frases.append(f"Eso sí, el último estado del gestor es de hace {hace}, puede estar caído.")
    return " ".join(frases)


def resumen_saludo(e: dict | None, ahora: float | None = None) -> str:
    """Resumen corto y real para el saludo: bots activos, cuenta y sesión."""
    ahora = time.time() if ahora is None else ahora
    if not _fresco(e, ahora):
        return "Estoy arrancando el gestor y los bots. En un momento los tengo a la vista."
    s = _SESIONES.get(str(e.get("sesion") or ""))
    sesion = f"estamos en la sesión de {s}" if s else "ahora no hay sesión abierta"
    b = _frase_bots(e)
    return f"{b[0].upper() + b[1:]}, {_frase_cuenta(e)} y {sesion}."


# ------------------------------------------------------------ protocolo diario (C.7) --
DETALLE_PROTOCOLO = "Revisando el mercado y las noticias…"
DETALLE_RESPALDO = "Armando el resumen con mi calendario…"
PROTOCOLO_DEF = {"activo": True, "timeout_s": 300.0, "palabras_min": 90, "palabras_max": 140}
_DETALLES_PROTOCOLO = {"Buscando en la web…": "Buscando las noticias de hoy…",
                       "Leyendo una página web…": "Leyendo una noticia…"}
_NOMBRES_INS = {"NQ": "el Nasdaq", "ES": "el S&P 500", "XAU": "el oro", "EUR": "el euro dólar"}
_NOMBRES_EVENTO = {
    "CPI": "el dato de inflación de Estados Unidos", "NFP": "el informe de empleo de Estados Unidos",
    "PPI": "los precios al productor de Estados Unidos", "RETAIL": "las ventas minoristas de Estados Unidos",
    "GDP_ADV": "el PIB adelantado de Estados Unidos", "PCE": "el PCE, la inflación que mira la Fed",
    "FOMC": "la decisión de tasas de la Fed", "FOMC_PC": "la rueda de prensa de la Fed", "FOMC_MIN": "las minutas de la Fed",
    "ISM_MFG": "el ISM manufacturero", "ISM_SRV": "el ISM de servicios", "JOLTS": "las vacantes laborales JOLTS",
    "UMICH": "la confianza del consumidor de Michigan", "CLAIMS": "las solicitudes de subsidio por desempleo",
    "ECB": "la decisión de tasas del BCE", "ECB_PC": "la rueda de prensa del BCE",
    "EZ_HICP": "la inflación adelantada de la zona euro",
}
_DIAS_SEMANA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")

# es_protocolo: verbos de pedido (sin tildes, con pronombre pegado: "inicielo", "hagame", "arranquelo")
_RE_VERBO = re.compile(
    r"(?:comien(?:za|ce|cen|ces)|comenz(?:ar|amos|a)|comencemos|empie(?:za|ce|cen|ces)|empez(?:ar|amos|a)|empecemos|"
    r"inici(?:a|e|ar|en|es|emos|amos)|arranc(?:a|ar|amos)|arranqu(?:e|en|emos)|corr(?:e|a|er|amos|an)|"
    r"ejecut(?:a|e|ar|emos|en)|lanz(?:a|ar)|lanc(?:e|emos)|activ(?:a|e|ar|emos)|haz|hag(?:a|amos|an)|hacer|hace|haces|"
    r"dame|deme|dale|dele|darme|da|das|pon|ponga|abr(?:e|a|ir)|proced(?:a|e|er)|repit(?:e|a|ir|amos)|quiero|quisiera|"
    r"necesito|vamos)(?:lo|la|me|nos|le)?")
# preguntas o comentarios SOBRE el protocolo (qué es, cómo funciona, cámbielo, ¿ya corrió?): no lo disparan
_RE_META = re.compile(
    r"\b(?:que (?:es|son|significa|hace|hara|incluye|trae|contiene|tiene|dice|dijo|paso)|que tal(?! si)|en que consiste|"
    r"de que (?:se )?trata|como (?:funciona|es|se|hago|lo|va)|por que|cuando|cual|cuales|a que hora|donde|"
    r"explic\w*|expliqu\w*|describ\w*|sirve|funciona\w*|cambi\w*|modific\w*|ajust\w*|configur\w*|edit\w*|agreg\w*|"
    r"quit\w*|program\w*|cancel\w*|deten\w*|olvid\w*|borr\w*|elimin\w*|mejor(?:a|e|ar|en|emos)|corrio|corrimos|"
    r"corriendo|hizo|hiciste|"
    r"hicimos|hice|haciendo|salio|fue|estuvo|estaba|diste|dijiste|termin\w*|acab\w*|guard\w*|todavia no|aun no|"
    r"ahorita no|mas tarde)\b")
_DIARIO = {"diario", "diaria", "dia", "hoy", "matutino", "matinal", "mananero", "cotidiano"}
_RELLENO_PROTOCOLO = {"hermes", "senor", "por", "favor", "porfa", "el", "la", "lo", "de", "del", "ya", "ok", "okey", "bueno",
                      "buenos", "buenas", "dias", "tardes", "noches", "hola", "listo", "entonces", "pues", "ahora",
                      "ahorita", "mi", "nuestro", "su", "un", "una", "y", "a", "ver"}
_NEGACION = {"no", "nunca", "jamas"}


def _parece_protocolo(w: str) -> bool:
    """'protocolo' con lo que puede transcribir Vosk ("protocol", "protocolos", "proto colo", "portocolo")."""
    if w.startswith("protocol"):
        return True
    if not 6 <= len(w) <= 12:
        return False
    from difflib import SequenceMatcher
    return SequenceMatcher(None, w, "protocolo").ratio() >= 0.8


def es_protocolo(texto: str) -> bool:
    """True si el texto PIDE el protocolo diario ("comience el protocolo diario", "protocolo diario", "inicia el
    protocolo", "arranca el protocolo del día", también como lo transcribe Vosk: sin tildes ni signos). Una pregunta o
    un comentario SOBRE el protocolo ("¿qué es el protocolo?", "cambie el protocolo", "¿ya corrió el protocolo de
    hoy?") y una negación ("no inicie el protocolo") devuelven False. Función pura."""
    crudo = str(texto or "")
    pregunta = "?" in crudo or "¿" in crudo
    t = re.sub(r"[^\w\s]", " ", _sin_tildes(crudo.lower())).replace("_", " ")
    tokens = t.split()
    if not tokens or len(tokens) > 24:
        return False
    usados = {j for j, w in enumerate(tokens) if _parece_protocolo(w)}
    if not usados:                                           # partido en dos o tres: "proto colo", "por tocolo"
        for n in (2, 3):
            for i in range(len(tokens) - n + 1):
                if tokens[i][:3] in ("pro", "por", "pot") and _parece_protocolo("".join(tokens[i:i + n])):
                    usados.update(range(i, i + n))
    if not usados:
        return False
    if _RE_META.search(" ".join(tokens)):
        return False
    verbos = [j for j, w in enumerate(tokens) if j not in usados and _RE_VERBO.fullmatch(w)]
    negado = any(w in _NEGACION for w in tokens)
    if verbos:
        return not any(tokens[k] in _NEGACION for j in verbos for k in range(max(0, j - 3), j))
    if pregunta or negado:
        return False                                         # "¿protocolo diario?" no es un pedido
    resto = [w for j, w in enumerate(tokens) if j not in usados]
    return any(w in _DIARIO for w in resto) or all(w in _RELLENO_PROTOCOLO for w in resto)


def _conocimiento():
    """hermes.conocimiento (pieza C), o None si todavía no existe o no carga."""
    try:
        return importlib.import_module("hermes.conocimiento")
    except Exception as e:  # noqa: BLE001 — ImportError o un error al importarlo
        log.warning(f"protocolo: conocimiento no disponible ({type(e).__name__}: {e})")
        return None


def contexto_minimo(ahora: datetime, raiz: Path) -> dict:
    """Contexto del protocolo sin hermes/conocimiento.py: la hora, el mercado y los bots del estado del gestor."""
    eg = leer_estado(Path(raiz) / "output" / "gestor" / "estado.json") or {}
    bots = {}
    for a in eg.get("agentes") or []:
        bid = str(a.get("id") or a.get("celda") or "")
        if not bid:
            continue
        ctrl = a.get("control") or {}
        pausado = bool(ctrl.get("pausado")) or not a.get("activa", True)
        bots[bid] = {"estado": "pausado" if pausado else "activo", "control": ctrl, "ultima_senal": a.get("ultima_senal")}
    c = eg.get("cuenta") or {}
    return {"hora_et": f"{ahora.astimezone(ET):%Y-%m-%d %H:%M}", "hora_col": f"{ahora.astimezone(COL):%H:%M}",
            "mercado": eg.get("mercado") or {}, "eventos_hoy": [], "proximos_48h": [], "bots": bots,
            "cuenta": {k: c[k] for k in ("tipo", "balance", "equity", "moneda") if k in c}, "digest": "",
            "aviso": "sin la base de conocimiento (hermes/conocimiento.py): sin calendario ni estudio de eventos"}


def contexto_del_protocolo(ahora: datetime, raiz: Path) -> tuple[dict, bool]:
    """(contexto, True si salió de conocimiento.contexto_protocolo). Nunca lanza."""
    k = _conocimiento()
    if k is not None:
        try:
            ctx = k.contexto_protocolo(ahora, raiz=raiz)
            if isinstance(ctx, dict) and ctx:
                return dict(ctx), True
        except Exception as e:  # noqa: BLE001
            log.warning(f"protocolo: contexto_protocolo falló ({type(e).__name__}: {e})")
    return contexto_minimo(ahora, raiz), False


def registrar_pronosticos(ahora: datetime, raiz: Path) -> list[dict]:
    """conocimiento.registrar_pronosticos(conocimiento.pronosticar(ahora)) (C.6). Devuelve la lista; [] si no hay."""
    k = _conocimiento()
    if k is None:
        return []
    try:
        lista = list(k.pronosticar(ahora, raiz=raiz) or [])
        if lista:
            k.registrar_pronosticos(lista, raiz=raiz)
        return lista
    except Exception as e:  # noqa: BLE001 — el protocolo sigue aunque los pronósticos fallen
        log.warning(f"protocolo: pronósticos no registrados ({type(e).__name__}: {e})")
        return []


_RE_URL = re.compile(r"https?://[^\s<>\"'|)\]]+")
_RE_LINEA_FUENTES = re.compile(r"^[\s*_#>\-]*fuentes?[\s*_]*:[\s*_]*(.*)$", re.IGNORECASE)
_RE_ENLACE_MD = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_RE_VINETA_P = re.compile(r"^\s*(?:[-*•·]|\d+[.)])\s+")


def separar_fuentes(texto: str) -> tuple[str, list[str]]:
    """(texto para mostrar y decir, fuentes). Quita la línea "FUENTES: ..." y cualquier URL o enlace del texto, y el
    markdown ligero (negritas, títulos, viñetas): el panel y la voz solo reciben frases."""
    fuentes: list[str] = []
    lineas = []
    for ln in str(texto or "").replace("\r\n", "\n").split("\n"):
        m = _RE_LINEA_FUENTES.match(ln)
        if m:
            urls = _RE_URL.findall(m.group(1))
            fuentes += urls or [x.strip() for x in re.split(r"\s*[|,]\s*", m.group(1)) if x.strip()]
            continue
        ln = _RE_ENLACE_MD.sub(lambda mm: fuentes.append(mm.group(2)) or mm.group(1), ln)
        fuentes += _RE_URL.findall(ln)
        ln = re.sub(r"\(?\s*" + _RE_URL.pattern + r"\s*\)?", "", ln)
        ln = _RE_VINETA_P.sub("", re.sub(r"^\s{0,3}#{1,6}\s+", "", ln)).replace("**", "").replace("__", "").strip()
        if ln:
            lineas.append(ln)
    partes = [x if x[-1] in ".!?…:," else x + "." for x in lineas[:-1]] + lineas[-1:]
    limpio = " ".join(" ".join(partes).split()).replace(" .", ".").replace(" ,", ",")
    vistas, unicas = set(), []
    for f in fuentes:
        f = f.rstrip(".,;")
        if f and f not in vistas:
            vistas.add(f)
            unicas.append(f)
    return limpio, unicas


def _unir(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]


def _hora_dicha(h: int, m: int) -> str:
    """'las 8:30 de la mañana', 'la 1 de la tarde', 'las 8 de la noche'."""
    franja = ("de la madrugada" if h < 6 else "de la mañana" if h < 12 else "de la tarde" if h < 19 else "de la noche")
    h12 = h % 12 or 12
    return f"{'la' if h12 == 1 else 'las'} {h12}{f':{m:02d}' if m else ''} {franja}"


def _cuando(fecha: str, hora_et: str) -> tuple[datetime, str] | None:
    """(momento en ET, "a las 8:30 de la mañana en Nueva York, 7:30 en Bogotá") de una fila del calendario."""
    try:
        t = datetime.strptime(f"{str(fecha)[:10]} {str(hora_et)[:5]}", "%Y-%m-%d %H:%M").replace(tzinfo=ET)
    except ValueError:
        return None
    col = t.astimezone(COL)
    dicha = _hora_dicha(t.hour, t.minute)
    if (col.hour, col.minute) == (t.hour, t.minute):
        return t, f"a {dicha}, en Nueva York y en Bogotá"
    hc = f"{col.hour % 12 or 12}{f':{col.minute:02d}' if col.minute else ''}"
    return t, f"a {dicha} en Nueva York, {hc} en Bogotá"


def _nombre_evento(ev: dict) -> str:
    codigo = str(ev.get("evento") or "").upper()
    if codigo in _NOMBRES_EVENTO:
        return _NOMBRES_EVENTO[codigo]
    nombre = str(ev.get("nombre") or "").strip()
    return nombre or (codigo or "un evento")


def _frase_mercado(mercado: dict) -> str:
    if not isinstance(mercado, dict):
        return ""
    campo = "cambio_pct_cierre" if any(isinstance(d, dict) and d.get("cambio_pct_cierre") is not None
                                       for d in mercado.values()) else "cambio_pct_dia"
    partes = []
    for ins, nombre in _NOMBRES_INS.items():
        d = mercado.get(ins)
        if not isinstance(d, dict):
            continue
        try:
            x = float(d.get(campo))
        except (TypeError, ValueError):
            continue
        if abs(x) < 0.05:
            partes.append(f"{nombre} está plano")
        else:
            partes.append(f"{nombre} {'sube' if x > 0 else 'baja'} {_dec(abs(x), 1)} %")
    if not partes:
        return ""
    ref = "frente al cierre anterior" if campo == "cambio_pct_cierre" else "en lo que va del día"
    return f"En el broker {_unir(partes)} {ref}."


def _stats_de(ev: dict, ins: str, stats_fn) -> dict | None:
    for clave in ("stats", "medido", "medido_exploracion", "por_instrumento", "estudio"):
        bloque = ev.get(clave)
        if isinstance(bloque, dict) and isinstance(bloque.get(ins), dict):
            return bloque[ins]
    if stats_fn is not None:
        try:
            return stats_fn(str(ev.get("evento") or ""), ins)
        except Exception:  # noqa: BLE001
            return None
    return None


def _momento(ev: dict, ahora: datetime) -> datetime | None:
    c = _cuando(ev.get("fecha") or f"{ahora.astimezone(ET):%Y-%m-%d}", ev.get("hora_et") or "")
    return c[0] if c else None


def _frase_evento(ev: dict, ahora: datetime, stats_fn) -> str:
    c = _cuando(ev.get("fecha") or f"{ahora.astimezone(ET):%Y-%m-%d}", ev.get("hora_et") or "")
    if c is None:
        return ""
    t, cuando = c
    nombre = _nombre_evento(ev)
    if t <= ahora.astimezone(ET):
        return f"Hoy ya pasó {nombre}, {cuando}."
    frase = f"Hoy sale {nombre} {cuando}"
    for ins in [x.strip() for x in str(ev.get("instrumentos") or "").split(";") if x.strip()]:
        s = _stats_de(ev, ins, stats_fn) or {}
        try:
            ratio = float(s.get("ratio_15m"))
        except (TypeError, ValueError):
            continue
        if ratio >= 1.3 and ins in _NOMBRES_INS:
            frase += (f", y en mi estudio movió {_NOMBRES_INS[ins]} unas {_dec(ratio, 0 if ratio >= 3 else 1)} veces lo "
                      "normal en los primeros 15 minutos")
            break
    return frase + "."


def respaldo_protocolo(ctx: dict, ahora: datetime, stats_fn=None) -> str:
    """El protocolo sin Claude Code: calendario del día y mercado del broker, sin inventar noticias (C.7)."""
    ctx = ctx if isinstance(ctx, dict) else {}
    et = ahora.astimezone(ET)
    frases = ["Le cuento, señor, no alcancé a revisar las noticias en la web, así que le resumo con mi calendario y el "
              "mercado del broker."]
    frases.append(_frase_mercado(ctx.get("mercado") or {}) or "Del mercado no tengo precios frescos del broker ahora mismo.")
    hoy = [e for e in ctx.get("eventos_hoy") or [] if isinstance(e, dict)]
    altos = [e for e in hoy if str(e.get("impacto") or "alto").lower() == "alto"]
    if ctx.get("aviso") and not hoy:
        frases.append("El calendario económico todavía no lo tengo cargado, así que no le puedo decir qué datos salen hoy.")
    elif altos:
        altos.sort(key=lambda e: str(e.get("hora_et") or ""))
        futuros = [e for e in altos if (_momento(e, ahora) or et) > et]
        for e in (futuros or altos[-1:])[:2]:
            f = _frase_evento(e, ahora, stats_fn)
            if f:
                frases.append(f)
        if futuros:
            frases.append("Ojo con los bots que operan cerca de esa hora, porque el spread y el movimiento suelen abrirse.")
    else:
        frases.append("En mi calendario no hay eventos de alto impacto para hoy.")
        prox = [e for e in ctx.get("proximos_48h") or [] if isinstance(e, dict)
                and str(e.get("impacto") or "alto").lower() == "alto" and str(e.get("fecha") or "") > f"{et:%Y-%m-%d}"]
        if prox:
            p = prox[0]
            c = _cuando(p.get("fecha"), p.get("hora_et") or "")
            if c is not None:
                frases.append(f"El próximo es {_nombre_evento(p)}, el {_DIAS_SEMANA[c[0].weekday()]} {c[1]}.")
    bots = ctx.get("bots") or {}
    if isinstance(bots, dict) and bots:
        activos = sum(1 for b in bots.values() if isinstance(b, dict) and str(b.get("estado") or "activo").lower() == "activo")
        n = len(bots)
        if n == 1:
            frases.append("El bot está activo." if activos else "El bot está pausado.")
        elif activos == n:
            frases.append(f"Los {n} bots están activos.")
        elif activos == 0:
            frases.append(f"Los {n} bots están pausados.")
        elif activos == 1:
            frases.append(f"Uno de los {n} bots está activo y los demás, pausados.")
        else:
            frases.append(f"{activos} de los {n} bots están activos.")
    frases.append("Si quiere, lo intento de nuevo con las noticias en un rato.")
    return " ".join(frases)


# ---------------------------------------------------------------- servidor HTTP --
class _Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False          # en Windows SO_REUSEADDR deja que otro proceso use el mismo puerto

    def handle_error(self, request, client_address):
        # el orbe cierra conexiones a medias (se cierra, se reinicia, corta un sondeo): no es un error del servidor
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            log.debug(f"conexión cortada por {client_address}")
            return
        super().handle_error(request, client_address)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _html(token: str) -> str:
    return ("<!doctype html>\n<html lang=\"es\"><head><meta charset=\"utf-8\"><title>Hermes</title></head>\n"
            "<body><p>Hermes · interfaz local del orbe.</p>\n"
            f"<script>const TOKEN = \"{token}\";</script>\n</body></html>\n")


def _manejador(itf: Interfaz):
    class Manejador(BaseHTTPRequestHandler):
        server_version = "Hermes"
        sys_version = ""
        protocol_version = "HTTP/1.1"
        timeout = 120

        def log_message(self, formato, *args):        # sin ruido: el orbe sondea cada 250 ms
            pass

        # ------------------------------------------------------------ respuesta --
        def _enviar(self, codigo: int, cuerpo: bytes, tipo: str, cerrar: bool = False) -> None:
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            if cerrar:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(cuerpo)

        def _json(self, codigo: int, obj, cerrar: bool = False) -> None:
            self._enviar(codigo, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8",
                         cerrar or codigo >= 400)

        def _descartar(self, largo: int) -> None:
            if largo > 1024 * 1024:
                return
            restante = largo
            while restante > 0:
                trozo = self.rfile.read(min(65536, restante))
                if not trozo:
                    break
                restante -= len(trozo)

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            return host in (f"127.0.0.1:{itf.puerto}", f"localhost:{itf.puerto}")

        # -------------------------------------------------------------- métodos --
        def do_GET(self):  # noqa: N802
            if not self._host_ok():
                return self._json(403, {"error": "host no permitido"})
            u = urlsplit(self.path)
            if u.path == "/":
                return self._enviar(200, _html(itf.token).encode("utf-8"), "text/html; charset=utf-8")
            if u.path == "/api/estado":
                try:
                    desde = int(parse_qs(u.query).get("desde", ["0"])[0])
                except ValueError:
                    desde = 0
                return self._json(200, itf.estado(desde))
            return self._json(404, {"error": "no existe"})

        def do_POST(self):  # noqa: N802
            if not self._host_ok():
                return self._json(403, {"error": "host no permitido"})
            token = self.headers.get("X-Hermes-Token") or ""
            if not hmac.compare_digest(token.encode("utf-8", "ignore"), itf.token.encode("utf-8")):
                return self._json(403, {"error": "token inválido"})
            try:
                largo = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._json(400, {"error": "Content-Length inválido"})
            if largo > MAX_CUERPO:
                self._descartar(largo)              # se lee y se tira (hasta 1 MB) para que el 413 llegue entero
                return self._json(413, {"error": "cuerpo de más de 64 KB"})
            if largo < 0:
                return self._json(400, {"error": "Content-Length inválido"})
            crudo = self.rfile.read(largo) if largo else b""
            try:
                cuerpo = json.loads(crudo.decode("utf-8")) if crudo.strip() else {}
            except (UnicodeDecodeError, ValueError):
                return self._json(400, {"error": "JSON inválido"})
            if not isinstance(cuerpo, dict):
                return self._json(400, {"error": "se espera un objeto JSON"})
            try:
                codigo, obj = itf.atender(urlsplit(self.path).path, cuerpo)
            except Exception as e:  # noqa: BLE001 — el servidor no se cae por una petición
                log.exception(f"error atendiendo {self.path}")
                codigo, obj = 500, {"error": f"{type(e).__name__}: {e}"}
            return self._json(codigo, obj)

    return Manejador


# ------------------------------------------------------------------- la interfaz --
class Interfaz:
    """Estado del orbe + conversación + voz + micrófono + avisos + menú + permisos + hibernación.

    Todo se inyecta (conversacion, voz, escucha, acciones, reloj, bitácora, matar, salir) para probarlo sin
    Claude, sin audio y sin tocar procesos reales."""

    def __init__(self, raiz: Path = RAIZ, puerto: int = PUERTO, conversacion=None, voz=None, escucha=None,
                 acciones: Acciones | None = None, reloj: Callable[[], float] = time.time,
                 cfg_voz: dict | None = None, cfg_interfaz: dict | None = None, bitacora=None,
                 expectativas_fn: Callable[[], dict] | None = None, matar: Callable[[int], bool] | None = None,
                 salir: Callable[[], None] | None = None, espera_posiciones_s: float = ESPERA_POSICIONES_S,
                 espera_salida_s: float = 1.0, cfg_protocolo: dict | None = None):
        self.raiz = Path(raiz)
        self.cfg_protocolo = {**PROTOCOLO_DEF, **dict(cfg_protocolo or {})}
        self.ultimo_protocolo: dict | None = None        # el último protocolo corrido (origen, texto, fuentes, ruta)
        self.puerto = int(puerto)
        self.conversacion = conversacion
        self.voz = voz
        self.escucha = escucha
        self.acciones = acciones or Acciones(self.raiz, self.raiz / "state" / "KILL_SWITCH", self.raiz / "state" / "PAUSA",
                                             estado_path=self.raiz / "output" / "agente" / "estado.json", subcomando="gestor")
        self.reloj = reloj
        self.cfg_voz = dict(cfg_voz or {})
        self.cfg_interfaz = dict(cfg_interfaz or {})
        self.hablar_eventos = bool(self.cfg_voz.get("hablar_eventos", True))
        self.token = secrets.token_urlsafe(32)
        self.estado_agente = Path(self.acciones.estado_path or self.raiz / "output" / "agente" / "estado.json")
        self.estado_gestor = self.raiz / "output" / "gestor" / "estado.json"
        self.dir_bots = self.raiz / "output" / "bots"
        self.carpeta_informes = self.raiz / "output" / "bitacora"
        self.hibernando_path = self.raiz / "state" / "hibernando.json"
        self.kill_path = self.raiz / "state" / "KILL_SWITCH"          # el que leen el gestor y los bots
        self._bit = bitacora
        self._expectativas_fn = expectativas_fn
        self._matar_fn = matar
        self._salir = salir
        self.espera_posiciones_s = float(espera_posiciones_s)
        self.espera_salida_s = float(espera_salida_s)

        self._lock = threading.RLock()
        self._lock_comando = threading.Lock()
        self._lock_avisos = threading.Lock()
        self.mensajes: list[dict] = []
        self._ultimo_id = 0
        self.mostrar = 0
        self.detalle = ""
        self.hablar_pref = True                  # el "hablar" del último comando del orbe (por defecto, sí)
        self._en_proceso = 0
        self._nueva_pendiente = False            # /api/nueva llegó con un comando en curso: olvidar otra vez al terminar
        self._t_alerta = -1e18
        self._escena_hasta = -1e18
        self._hablando = False
        self._hibernando = False
        self._permisos: dict[str, dict] = {}
        self._servidor: _Servidor | None = None
        self._sirviendo = False
        self._parar = threading.Event()
        self._hilo_avisos: threading.Thread | None = None
        # avisos: posición en la bitácora y alertas ya vistas (al arrancar no se anuncia lo viejo)
        self._bit_pos = 0
        self._bit_seq = 0
        self._senales: dict[str, dict] = {}
        self._alertas_vistas: set[str] = set()

    # --------------------------------------------------------------- arranque --
    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.puerto}"

    def abrir(self) -> None:
        """Toma el puerto (OSError si está ocupado: ya hay otra interfaz → instancia única)."""
        self._servidor = _Servidor(("127.0.0.1", self.puerto), _manejador(self))
        self.puerto = int(self._servidor.server_address[1])

    def iniciar(self, avisos: bool = True, saludo: bool | None = None, en_hilo: bool = True) -> None:
        if self._servidor is None:
            self.abrir()
        if self.conversacion is not None:
            try:
                self.conversacion.entorno_mcp = {"HERMES_URL": self.url, "HERMES_TOKEN": self.token}
            except AttributeError:
                pass
        try:
            self.hibernando_path.unlink(missing_ok=True)
        except OSError as e:
            log.warning(f"no pude borrar {self.hibernando_path}: {e}")
        self.preparar_avisos()
        if saludo if saludo is not None else bool(self.cfg_interfaz.get("saludo", True)):
            self.saludar()
        if avisos:
            self._hilo_avisos = threading.Thread(target=self._bucle_avisos, name="hermes-avisos", daemon=True)
            self._hilo_avisos.start()
        if en_hilo:
            self._sirviendo = True                   # shutdown() espera a que serve_forever arranque y salga
            threading.Thread(target=self.servir, name="hermes-http", daemon=True).start()
        log.info(f"interfaz en {self.url}")

    def servir(self) -> None:
        if self._servidor is None:
            self.abrir()
        self._sirviendo = True
        try:
            self._servidor.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
        finally:
            self._sirviendo = False

    def detener(self) -> None:
        self._parar.set()
        srv = self._servidor
        if srv is not None:
            if self._sirviendo:
                srv.shutdown()
            srv.server_close()
        for obj, metodo in ((self.voz, "cerrar"), (self.escucha, "detener")):
            if obj is not None and hasattr(obj, metodo):
                try:
                    getattr(obj, metodo)()
                except Exception as e:  # noqa: BLE001
                    log.warning(f"{metodo} falló: {e}")

    # ---------------------------------------------------------------- mensajes --
    def _hhmm(self) -> str:
        return datetime.fromtimestamp(self.reloj(), COL).strftime("%H:%M")

    def _agregar(self, rol: str, texto: str, tipo: str = "", mostrar: bool = False) -> dict:
        with self._lock:
            self._ultimo_id += 1
            m = {"id": self._ultimo_id, "rol": rol, "texto": str(texto), "tipo": tipo, "t": self._hhmm()}
            self.mensajes.append(m)
            del self.mensajes[:-MAX_MENSAJES]
            if mostrar:
                self.mostrar += 1
            if tipo == "alerta":
                self._t_alerta = self.reloj()
        return m

    def _decir(self, texto: str, hablar: bool) -> None:
        """La voz recibe el texto tal cual (VozHermes aplica para_voz). El texto ya está en mensajes."""
        if not hablar or self.voz is None or not texto:
            return
        try:
            self.voz.hablar(texto)
        except Exception as e:  # noqa: BLE001
            log.warning(f"la voz falló: {type(e).__name__}: {e}")

    def _on_voz_estado(self, estado: str) -> None:
        """Callback de VozHermes: "hablando" | "reposo". Mientras habla, el micrófono ignora el audio."""
        self._hablando = estado == "hablando"
        if self.escucha is not None:
            try:
                self.escucha.pausada = self._hablando
            except AttributeError:
                pass

    def _voz_hablando(self) -> bool:
        if self._hablando:
            return True
        try:
            return bool(self.voz is not None and self.voz.hablando())
        except Exception:  # noqa: BLE001
            return False

    def avisar(self, texto: str, tipo: str) -> dict:
        """Mensaje que inicia el agente: estilo JARVIS, sube "mostrar" y se dice si están encendidos los eventos."""
        m = self._agregar("hermes", _estilo_jarvis(texto, tipo), tipo, mostrar=True)
        self._decir(m["texto"], self.hablar_eventos and self.hablar_pref)
        return m

    # ------------------------------------------------------------------ estado --
    def estado_actual(self) -> str:
        if self._permiso_visible() is not None or self.reloj() - self._t_alerta < ALERTA_S:
            return "alerta"
        if self._voz_hablando():
            return "hablando"
        if self._en_proceso > 0:
            return "pensando"
        if self.escucha is not None and bool(getattr(self.escucha, "armado", False)):
            return "escuchando"
        return "reposo"

    def _nivel(self) -> float:
        try:
            n = float(getattr(self.escucha, "nivel", 0.0) or 0.0) if self.escucha is not None else 0.0
        except (TypeError, ValueError):
            n = 0.0
        return round(min(1.0, max(0.0, n)), 3)

    def estado(self, desde: int = 0) -> dict:
        self._vencer_permisos()
        p = self._permiso_visible()
        with self._lock:
            mensajes = [dict(m) for m in self.mensajes if m["id"] > desde]
            mostrar, detalle = self.mostrar, self.detalle
        return {"estado": self.estado_actual(), "nivel": self._nivel(), "detalle": detalle, "mensajes": mensajes,
                "mostrar": mostrar,
                "permiso": None if p is None else {"id": p["id"], "herramienta": p["herramienta"], "texto": p["texto"]},
                "escena": "saludo" if self.reloj() < self._escena_hasta else "",
                "carpeta_informes": str(self.carpeta_informes.resolve()) if self.carpeta_informes.exists() else ""}

    # -------------------------------------------------------------- permisos --
    def solicitar_permiso(self, herramienta: str, texto: str, entrada=None) -> str:
        pid = secrets.token_hex(8)
        with self._lock:
            self._permisos[pid] = {"id": pid, "herramienta": str(herramienta or "una herramienta")[:200],
                                   "texto": str(texto or "")[:1000], "entrada": entrada, "estado": "pendiente",
                                   "creado": self.reloj()}
            primero = self._permiso_visible()["id"] == pid
        log.info(f"permiso pedido: {herramienta}")
        if primero:
            nombre = re.sub(r"\s*\(.*?\)", "", str(herramienta or "")).strip()
            nombre = (nombre[0].lower() + nombre[1:]) if nombre else "seguir"
            self._decir(f"Señor, necesito su autorización para {nombre}. ¿Lo autoriza?", self.hablar_eventos and self.hablar_pref)
        return pid

    def _vencer_permisos(self) -> None:
        ahora = self.reloj()
        with self._lock:
            for p in self._permisos.values():
                if p["estado"] == "pendiente" and ahora - p["creado"] > PERMISO_VENCE_S:
                    p["estado"] = "denegado"
                    p["resuelto"] = ahora
                    log.info(f"permiso vencido sin respuesta (denegado): {p['herramienta']}")
            viejos = [k for k, p in self._permisos.items() if p["estado"] != "pendiente" and ahora - p.get("resuelto", ahora) > 900]
            for k in viejos:
                del self._permisos[k]

    def _permiso_visible(self) -> dict | None:
        with self._lock:
            return next((p for p in self._permisos.values() if p["estado"] == "pendiente"), None)

    def consultar_permiso(self, pid: str) -> str:
        self._vencer_permisos()
        with self._lock:
            p = self._permisos.get(str(pid))
            return p["estado"] if p else "denegado"

    def resolver_permiso(self, pid: str, permitir: bool) -> bool:
        with self._lock:
            p = self._permisos.get(str(pid))
            if p is None or p["estado"] != "pendiente":
                return False
            p["estado"] = "permitido" if permitir else "denegado"
            p["resuelto"] = self.reloj()
        log.info(f"permiso {'permitido' if permitir else 'denegado'}: {p['herramienta']}")
        return True

    def _esperar_permiso(self, pid: str, paso: float = 0.2) -> str:
        fin = time.monotonic() + PERMISO_VENCE_S + 10
        while time.monotonic() < fin:
            est = self.consultar_permiso(pid)
            if est != "pendiente":
                return est
            time.sleep(paso)
        return "denegado"

    # --------------------------------------------------------------- comandos --
    def _fijar_detalle(self, texto: str) -> None:
        with self._lock:
            self.detalle = str(texto or "")[:200]

    def comando(self, texto: str, hablar: bool = True, por_voz: bool = False) -> str:
        """Lo que Esteban escribe o dice. Un comando a la vez; un sí/no con permiso pendiente lo resuelve."""
        texto = " ".join(str(texto or "").split())[:4000]
        if not por_voz:
            self.hablar_pref = bool(hablar)
        if not texto:
            return ""
        if self._hibernando:
            return "Estoy hibernando, señor."
        p = self._permiso_visible()
        if p is not None:
            d = decision_permiso(texto)
            if d is not None:
                self._agregar("esteban", texto)
                self.resolver_permiso(p["id"], d)
                r = "Listo, señor, autorizado." if d else "Entendido, señor, no lo autorizo."
                self._agregar("hermes", r)
                self._decir(r, hablar)
                return r
        self._agregar("esteban", texto)
        if not self._lock_comando.acquire(timeout=240):
            r = "Sigo con lo anterior, señor. Pregúnteme de nuevo en un momento."
            self._agregar("hermes", r)
            return r
        try:
            with self._lock:
                self._en_proceso += 1
                self.detalle = ""
            r = self._protocolo() if self._pide_protocolo(texto) else self._resolver(texto, por_voz)
        finally:
            with self._lock:
                self._en_proceso -= 1
                self.detalle = ""
                olvidar = self._nueva_pendiente
                self._nueva_pendiente = False
            if olvidar:
                # El comando en curso pudo restaurar la sesión vieja al terminar (responder fija session_id):
                # se olvida otra vez ANTES de soltar el turno, para que el siguiente no haga --resume.
                self._olvidar_sesion()
            self._lock_comando.release()
        self._agregar("hermes", r)
        self._decir(r, hablar)
        return r

    def _resolver(self, texto: str, por_voz: bool) -> str:
        conv = self.conversacion
        r = ""
        if conv is not None:
            try:
                r = conv.responder(texto, on_detalle=self._fijar_detalle) or ""
            except Exception as e:  # noqa: BLE001
                log.warning(f"la conversación falló: {type(e).__name__}: {e}")
                r = ""
        if r.strip():
            return r.strip()
        q = texto
        if por_voz:
            try:
                from ..ejecucion.voz import normalizar
                q = normalizar(texto)
            except Exception:  # noqa: BLE001
                q = texto
        try:
            r = responder(q, leer_estado(self.estado_agente), self.acciones) or ""
        except Exception as e:  # noqa: BLE001
            log.warning(f"respuesta determinista falló: {type(e).__name__}: {e}")
            r = ""
        motivo = (str(getattr(conv, "ultimo_error", "") or "") if conv is not None else "") or \
                 ("sin conversación" if conv is None else "sin detalle")
        if not r:
            return f"Claude Code no respondió ({motivo})."
        if r == SIN_ESTADO:
            return f"Claude Code no respondió ({motivo}). {r}"
        return r

    # ------------------------------------------------------ protocolo diario (C.7) --
    def _pide_protocolo(self, texto: str) -> bool:
        activo = self.cfg_protocolo.get("activo", True)
        if isinstance(activo, str):
            activo = activo.strip().lower() not in ("false", "0", "no")
        return bool(activo) and es_protocolo(texto)

    def _ahora(self):
        """Hora de Nueva York del reloj de la interfaz, como pd.Timestamp (lo que espera hermes/conocimiento.py)."""
        dt = datetime.fromtimestamp(self.reloj(), ET)
        try:
            import pandas as pd
            return pd.Timestamp(dt)
        except ImportError:                       # pragma: no cover — pandas está en el venv
            return dt

    def _responder_protocolo(self, mensaje: str, timeout_s: float) -> str:
        conv = self.conversacion

        def on_detalle(d: str) -> None:
            self._fijar_detalle(_DETALLES_PROTOCOLO.get(d, d))

        try:
            params = inspect.signature(conv.responder).parameters
            con_tope = "timeout_s" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
        except (TypeError, ValueError):
            con_tope = False
        if con_tope:
            return str(conv.responder(mensaje, on_detalle=on_detalle, timeout_s=timeout_s) or "")
        return str(conv.responder(mensaje, on_detalle=on_detalle) or "")

    def _protocolo(self) -> str:
        """Resumen del mercado y de las noticias del día que pueden mover NQ, ES, oro y EUR/USD (C.7). Nunca lanza."""
        self._fijar_detalle(DETALLE_PROTOCOLO)
        t0 = time.monotonic()
        ahora = self._ahora()
        ctx, de_conocimiento = contexto_del_protocolo(ahora, self.raiz)
        pronosticos = registrar_pronosticos(ahora, self.raiz)
        if pronosticos and not ctx.get("pronosticos"):          # contexto_protocolo ya los trae; si no, se agregan
            claves = ("evento", "instrumento", "hora_et", "p50_15", "p80_15", "p50_60", "p80_60", "n_previo", "n_forward")
            ctx["pronosticos"] = [{k: p[k] for k in claves if k in p} for p in pronosticos if isinstance(p, dict)][:24]
        try:
            timeout = float(self.cfg_protocolo.get("timeout_s") or PROTOCOLO_DEF["timeout_s"])
        except (TypeError, ValueError):
            timeout = float(PROTOCOLO_DEF["timeout_s"])
        crudo, error, herramientas = "", "", []
        conv = self.conversacion
        if conv is None:
            error = "sin conversación"
        else:
            try:
                from ..ejecucion.conversacion import mensaje_protocolo
                mensaje = mensaje_protocolo(ctx, self.cfg_protocolo.get("palabras_min", 90),
                                            self.cfg_protocolo.get("palabras_max", 140))
                crudo = self._responder_protocolo(mensaje, timeout)
            except Exception as e:  # noqa: BLE001 — si Claude Code falla, va el respaldo
                log.warning(f"protocolo: la conversación falló: {type(e).__name__}: {e}")
                error = f"{type(e).__name__}: {e}"
            error = error or str(getattr(conv, "ultimo_error", "") or "")
            herramientas = [h for h in (getattr(conv, "entradas_herramientas", None) or []) if isinstance(h, dict)]
        if crudo.strip() == "(sin texto)":
            crudo = ""
        texto, fuentes = separar_fuentes(crudo)
        origen = "claude"
        if not texto:
            origen = "respaldo"
            self._fijar_detalle(DETALLE_RESPALDO)
            k = _conocimiento()
            stats_fn = (lambda ev, ins: k.stats_evento(ev, ins, raiz=self.raiz)) if k is not None else None
            texto, fuentes = respaldo_protocolo(ctx, ahora, stats_fn), []
            error = error or "Claude Code no devolvió texto"
        dur = time.monotonic() - t0
        ruta = self._guardar_protocolo(ahora, texto, origen, fuentes, herramientas, ctx, de_conocimiento,
                                       len(pronosticos), dur, error if origen == "respaldo" else "")
        self.ultimo_protocolo = {"origen": origen, "texto": texto, "fuentes": fuentes, "duracion_s": round(dur, 1),
                                 "palabras": len(texto.split()), "ruta": str(ruta) if ruta else "", "error": error,
                                 "pronosticos": len(pronosticos), "de_conocimiento": de_conocimiento}
        log.info(f"protocolo diario: {origen} en {dur:.0f} s, {len(texto.split())} palabras, {len(fuentes)} fuentes")
        return texto

    def _guardar_protocolo(self, ahora, texto: str, origen: str, fuentes: list[str], herramientas: list[dict], ctx: dict,
                           de_conocimiento: bool, n_pronosticos: int, dur: float, error: str) -> Path | None:
        """Agrega el protocolo a output/protocolo/<fecha ET>.md (uno por sección si se corre varias veces el mismo día)."""
        et = ahora.astimezone(ET)
        ruta = self.raiz / "output" / "protocolo" / f"{et:%Y-%m-%d}.md"
        consultas = []
        for h in herramientas:
            nombre, entrada = str(h.get("nombre", "")), h.get("entrada") or {}
            if nombre in ("WebSearch", "WebFetch"):
                consultas.append(f"- {nombre}: {entrada.get('query') or entrada.get('url') or json.dumps(entrada, ensure_ascii=False)}")
            else:
                consultas.append(f"- {nombre.removeprefix('mcp__hermes__')}")
        lineas = [f"## {et:%H:%M} ET ({et.astimezone(COL):%H:%M} Bogotá) · {origen}", "",
                  f"- duración: {dur:.0f} s · palabras: {len(texto.split())} · pronósticos registrados: {n_pronosticos}",
                  f"- contexto: {'hermes/conocimiento.py' if de_conocimiento else 'mínimo (sin hermes/conocimiento.py)'}"]
        if error:
            lineas.append(f"- error de Claude Code: {_limpiar(error, 300)}")
        lineas += ["", texto, "", "### Fuentes que citó Claude", ""]
        lineas += [f"- {f}" for f in fuentes] or ["- (ninguna)"]
        lineas += ["", "### Herramientas y consultas", ""] + (consultas or ["- (ninguna)"])
        lineas += ["", "### Contexto usado", "", "```json",
                   json.dumps(ctx, ensure_ascii=False, indent=1, default=str), "```", "", ""]
        try:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            nuevo = not ruta.exists()
            with open(ruta, "a", encoding="utf-8", newline="\n") as f:
                if nuevo:
                    f.write(f"# Protocolo diario · {et:%Y-%m-%d}\n\n")
                f.write("\n".join(lineas))
            return ruta
        except OSError as e:
            log.warning(f"protocolo: no pude guardar {ruta}: {e}")
            return None

    def comando_voz(self, texto: str) -> None:
        """Callback de Escucha: mismo camino que el texto, en un hilo, y responde con voz."""
        if self._hibernando:
            return
        threading.Thread(target=self.comando, args=(texto, True, True), name="hermes-voz", daemon=True).start()

    def _olvidar_sesion(self) -> None:
        if self.conversacion is not None:
            try:
                self.conversacion.nueva()
            except Exception as e:  # noqa: BLE001
                log.warning(f"nueva conversación falló: {e}")
        _SESION_ORBE["id"] = None

    def nueva(self, hablar: bool | None = None) -> str:
        with self._lock:
            if self._en_proceso > 0:
                self._nueva_pendiente = True     # comando() vuelve a olvidar cuando termine el que está en curso
        self._olvidar_sesion()
        self._agregar("hermes", CONVERSACION_NUEVA, mostrar=True)
        self._decir(CONVERSACION_NUEVA, self.hablar_pref if hablar is None else bool(hablar))
        return CONVERSACION_NUEVA

    def silencio(self) -> None:
        if self.voz is not None:
            try:
                self.voz.callar()
            except Exception as e:  # noqa: BLE001
                log.warning(f"callar falló: {e}")
        self._hablando = False
        if self.escucha is not None and hasattr(self.escucha, "cancelar"):
            try:
                self.escucha.cancelar()
            except Exception as e:  # noqa: BLE001
                log.warning(f"cancelar escucha falló: {e}")

    def escuchar(self, ok: bool) -> str:
        if self.escucha is None:
            return "No tengo micrófono, señor."
        try:
            if ok:
                return str(self.escucha.escuchar_ahora() or "")
            self.escucha.cancelar()
            return ""
        except Exception as e:  # noqa: BLE001
            log.warning(f"escuchar falló: {e}")
            return f"El micrófono falló ({type(e).__name__})."

    # ------------------------------------------------------------ menú (C.4) --
    def _bitacora(self):
        if self._bit is None:
            from ..bots.bitacora import Bitacora
            self._bit = Bitacora(self.carpeta_informes)
        return self._bit

    def _dia_operativo(self) -> str:
        return f"{datetime.fromtimestamp(self.reloj(), ET) + timedelta(hours=6):%Y-%m-%d}"

    def accion(self, nombre: str, hablar: bool = True) -> str:
        self.hablar_pref = bool(hablar)
        if nombre == "kill":
            return self._pedir_kill(hablar)
        if nombre == "hibernar":
            return self.hibernar(hablar)
        tipo = ""
        if nombre == "estado_cuenta":
            r = resumen_natural(leer_estado(self.estado_agente), self.reloj())
        elif nombre == "pausar":
            r = self.acciones.pausar()
        elif nombre == "reanudar":
            r = self.acciones.reanudar()
        elif nombre == "informe":
            r = self._informe()
        elif nombre == "verificar_bitacora":
            ok, n, msg = self._bitacora().verificar()
            if not ok:
                r, tipo = f"Ojo, señor, la bitácora no cuadra. {_limpiar(msg)}.", "alerta"
            elif n == 0:
                r = "La bitácora todavía está vacía, señor."
            else:
                r = f"La bitácora está íntegra, señor, con {n} entradas bien encadenadas."
        else:
            raise ValueError(f"acción desconocida: {nombre}")
        self._agregar("hermes", r, tipo, mostrar=True)
        self._decir(r, hablar)
        return r

    def _informe(self) -> str:
        dia = self._dia_operativo()
        esp = {}
        if self._expectativas_fn is not None:
            try:
                esp = self._expectativas_fn() or {}
            except Exception as e:  # noqa: BLE001
                log.warning(f"expectativas del backtest no disponibles: {e}")
        bit = self._bitacora()
        destino = Path(bit.raiz) / dia / "informe.md"
        auditoria = ""                           # la auditoría de Claude que el gestor anexó a las 17:05 no se pierde
        try:
            previo = destino.read_text(encoding="utf-8") if destino.exists() else ""
            i = previo.find("\n## Auditoría de Claude")
            auditoria = previo[i:] if i >= 0 else ""
        except OSError:
            pass
        p = bit.informe_diario(dia, esp)
        if auditoria:
            with open(p, "a", encoding="utf-8", newline="\n") as f:
                f.write(auditoria)
        tr = bit.trades(dia)
        try:
            ruta = p.resolve().relative_to(self.raiz.resolve())
        except ValueError:
            ruta = p
        if tr is None or len(tr) == 0:
            ops = "No hubo operaciones"
        else:
            ops = (f"Hubo {_plural(len(tr), 'operación', 'operaciones')} y el día va "
                   f"{_dia_en_palabras(float(tr['pnl_usd'].sum()))}, {_dec(float(tr['r'].sum()), 1)} R en total")
        return f"Listo el informe del día {dia}, señor. {ops}. Quedó en {str(ruta).replace(os.sep, '/')}."

    def _pedir_kill(self, hablar: bool) -> str:
        pid = self.solicitar_permiso("Cerrar todo (kill switch)", "Cierra todas las posiciones de los bots y bloquea nuevas.",
                                     {"origen": "menu"})
        threading.Thread(target=self._kill_tras_permiso, args=(pid, hablar), name="hermes-kill", daemon=True).start()
        return "Espero su autorización para cerrar todo, señor."

    def _kill_tras_permiso(self, pid: str, hablar: bool) -> None:
        if self._esperar_permiso(pid) == "permitido":
            r = self.acciones.kill()
            self._agregar("hermes", r, "alerta", mostrar=True)
        else:
            r = "Listo, señor, no cierro nada."
            self._agregar("hermes", r, mostrar=True)
        self._decir(r, hablar)

    # ----------------------------------------------------------- hibernar (C.2) --
    def _pids(self, eg: dict) -> list[tuple[str, int]]:
        out: list[tuple[str, int]] = []
        try:
            if eg.get("pid"):
                out.append(("gestor", int(eg["pid"])))
        except (TypeError, ValueError):
            pass
        if self.dir_bots.exists():
            for d in sorted(self.dir_bots.iterdir()):
                e = leer_estado(d / "estado.json") if d.is_dir() else None
                try:
                    if e and e.get("pid"):
                        out.append((d.name, int(e["pid"])))
                except (TypeError, ValueError):
                    pass
        vistos, limpio = set(), []
        for nombre, pid in out:
            if pid > 0 and pid != os.getpid() and pid not in vistos:
                vistos.add(pid)
                limpio.append((nombre, pid))
        return limpio

    def _matar(self, pid: int) -> bool:
        if self._matar_fn is not None:
            return bool(self._matar_fn(pid))
        return matar_proceso(pid)

    def _esperar_sin_posiciones(self, t0: float, paso: float = 1.0) -> int:
        fin = time.monotonic() + self.espera_posiciones_s
        n = -1
        while True:
            e = leer_estado(self.estado_gestor) or {}
            n = len(e.get("posiciones") or [])
            try:
                fresco = float(e.get("escrito_epoch", 0)) >= t0
            except (TypeError, ValueError):
                fresco = False
            if fresco and n == 0:
                return 0
            if time.monotonic() >= fin:
                return n
            time.sleep(min(paso, max(0.05, self.espera_posiciones_s / 20)))

    def hibernar(self, hablar: bool = True) -> str:
        with self._lock:
            if self._hibernando:
                return "Ya estoy hibernando, señor."
            self._hibernando = True
        aviso = "Hibernando, señor. Cierro lo abierto, detengo el gestor y los bots."
        self._agregar("hermes", aviso, mostrar=True)
        self._decir(aviso, hablar)
        try:
            r = self._hibernar()
        except Exception as e:  # noqa: BLE001 — si algo falla, la interfaz sigue viva y lo dice
            log.exception("la hibernación falló")
            self._quitar_kill_de_hibernacion()
            try:
                self.hibernando_path.unlink(missing_ok=True)
            except OSError:
                pass
            with self._lock:
                self._hibernando = False
            r = f"Qué pena, señor, no pude hibernar ({type(e).__name__}: {e}). Sigo despierto."
            self._agregar("hermes", r, "alerta", mostrar=True)
            return r
        threading.Thread(target=self._salir_despues, name="hermes-salida", daemon=True).start()
        return r

    def _quitar_kill_de_hibernacion(self) -> None:
        try:
            if self.kill_path.exists() and self.kill_path.read_text(encoding="utf-8", errors="ignore").startswith(MARCA_HIBERNAR):
                self.kill_path.unlink()
        except OSError as e:
            log.warning(f"no pude quitar el kill switch de la hibernación: {e}")

    def _hibernar(self) -> str:
        iso = datetime.fromtimestamp(self.reloj(), ET).isoformat(timespec="seconds")
        self.hibernando_path.parent.mkdir(parents=True, exist_ok=True)
        self.hibernando_path.write_text(json.dumps({"desde": iso, "motivo": "menu"}, ensure_ascii=False), encoding="utf-8")
        eg = leer_estado(self.estado_gestor) or {}
        abiertas = len(eg.get("posiciones") or [])
        if abiertas:
            if not self.kill_path.exists():
                self.kill_path.parent.mkdir(parents=True, exist_ok=True)
                self.kill_path.write_text(f"{MARCA_HIBERNAR} {iso}\n", encoding="utf-8")
            abiertas = self._esperar_sin_posiciones(time.time())
        procesos = self._pids(eg)
        detenidos = [nombre for nombre, pid in procesos if self._matar(pid)]
        try:
            self._bitacora().registrar("decision", "hermes", accion="hibernar",
                                       razon="Esteban pidió hibernar desde el orbe: se detienen el gestor, los bots y la interfaz",
                                       procesos={n: p for n, p in procesos}, detenidos=detenidos, posiciones_abiertas=max(0, abiertas))
        except Exception as e:  # noqa: BLE001
            log.warning(f"no pude registrar la hibernación en la bitácora: {e}")
        self._quitar_kill_de_hibernacion()
        n_bots = sum(1 for d in detenidos if d != "gestor")
        partes = []
        if "gestor" in detenidos:
            partes.append("el gestor")
        if n_bots:
            partes.append("un bot" if n_bots == 1 else f"{n_bots} bots")
        if partes:
            r = "Listo, señor. Detuve " + " y ".join(partes) + "."
        elif procesos:
            r = "Listo, señor. No encontré vivos al gestor ni a los bots."
        else:
            r = "Listo, señor. No había procesos del gestor ni de los bots registrados."
        if abiertas > 0:
            quedan = " Ojo, quedó una posición abierta" if abiertas == 1 else f" Ojo, quedaron {abiertas} posiciones abiertas"
            r += quedan + " en el broker con su stop y su objetivo."
        r += " Quedo en reposo, me despierta con un clic."
        self._agregar("hermes", r, mostrar=True)
        log.info(f"hibernación: detenidos {detenidos} · posiciones abiertas {abiertas}")
        return r

    def _salir_despues(self) -> None:
        time.sleep(self.espera_salida_s)
        fin = time.monotonic() + 12
        while self._voz_hablando() and time.monotonic() < fin:
            time.sleep(0.2)
        self.detener()
        if self._salir is not None:
            self._salir()

    # ----------------------------------------------------------------- avisos --
    def preparar_avisos(self) -> None:
        """Arranca desde la última entrada de la bitácora y las alertas actuales: lo viejo no se anuncia."""
        with self._lock_avisos:
            arch = self.carpeta_informes / "bitacora.jsonl"
            self._bit_pos, self._bit_seq = 0, 0
            if arch.exists():
                self._bit_pos = arch.stat().st_size
                try:
                    from ..bots.bitacora import _ultima_linea
                    ult = _ultima_linea(arch)
                    self._bit_seq = int(json.loads(ult)["seq"]) if ult else 0
                except (OSError, ValueError, KeyError, TypeError):
                    self._bit_seq = 0
            e = leer_estado(self.estado_gestor) or {}
            self._alertas_vistas = {_clave_alerta(a) for a in e.get("alertas") or []}

    def _bitacora_nueva(self) -> list[dict]:
        arch = self.carpeta_informes / "bitacora.jsonl"
        try:
            tam = arch.stat().st_size
        except OSError:
            return []
        if tam < self._bit_pos:                    # la bitácora se reemplazó: se relee filtrando por seq
            self._bit_pos = 0
        if tam == self._bit_pos:
            return []
        with open(arch, "rb") as f:
            f.seek(self._bit_pos)
            datos = f.read(tam - self._bit_pos)
        fin = datos.rfind(b"\n")
        if fin < 0:
            return []
        self._bit_pos += fin + 1
        out = []
        for ln in datos[:fin].splitlines():
            try:
                e = json.loads(ln.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            if int(e.get("seq", 0)) <= self._bit_seq:
                continue
            self._bit_seq = int(e["seq"])
            out.append(e)
        return out

    def _aviso_de(self, ent: dict) -> tuple[str, str, str] | None:
        """(texto, tipo, tema) de una entrada de la bitácora, o None si no merece aviso."""
        t, actor, d = ent.get("tipo"), str(ent.get("actor") or ""), ent.get("datos") or {}
        if t == "senal":
            self._senales[str(d.get("senal_id"))] = d
            if len(self._senales) > 200:
                self._senales.pop(next(iter(self._senales)))
            return None
        if t == "orden":
            s = self._senales.pop(str(d.get("senal_id")), {})
            direc = f", {s['direccion']}" if s.get("direccion") else ""
            return f"orden enviada en {actor}{direc} de {_dec(d.get('volumen'))} lotes a {_dec(d.get('precio'), 5)}.", "orden", ""
        if t == "trade_cerrado":
            r, pnl = d.get("r"), d.get("pnl_usd")
            try:
                rr = float(r)
                res = f"{'ganó' if rr >= 0 else 'perdió'} {_dec(abs(rr), 2)} R"
            except (TypeError, ValueError):
                res = "sin R"
            try:
                res += f", {'+' if float(pnl) >= 0 else '-'}{_dec(abs(float(pnl)), 2)} USD"
            except (TypeError, ValueError):
                pass
            salida = f", salida por {d['motivo_salida']}" if d.get("motivo_salida") else ""
            return f"posición cerrada en {actor}, {res}{salida}.", "cierre", ""
        if t == "decision" and actor == "hermes":
            acc, bot, razon = d.get("accion"), d.get("bot"), _limpiar(d.get("razon"))
            if acc == "pausa_global":
                return ("Pausé todo porque se tocó el límite de pérdida diaria. Cierro lo de los bots y no se abre nada "
                        "hasta las 6 de la tarde, hora de Nueva York.", "alerta", "pausa_global")
            if acc == "kill_switch":
                return "La cuenta tocó el piso y activé el kill switch. Se cierra todo hasta que usted decida.", "alerta", "kill_switch"
            if acc == "pausar" and bot:
                return f"Pausé el bot {bot}" + (f" por {razon}" if razon else "") + ".", "alerta", f"bot:{bot}"
            if acc == "reducir" and bot:
                try:
                    m = float(d.get("multiplicador"))
                    cuanto = "a la mitad" if abs(m - 0.5) < 1e-9 else f"a {_dec(m)}"
                except (TypeError, ValueError):
                    cuanto = ""
                return f"Reduje el tamaño del bot {bot} {cuanto}".rstrip() + (f" por {razon}" if razon else "") + ".", "alerta", f"bot:{bot}"
            return None
        if t == "alerta":
            bot = d.get("bot") or (actor if actor != "hermes" else "")
            texto = str(d.get("texto") or "")
            m = re.search(r"sin latido hace (\d+)", texto)
            if bot and m:
                return f"El bot {bot} se quedó sin latido {_duracion(m.group(1))} y lo relancé.", "alerta", f"latido:{bot}"
            quien = f"Con el bot {bot}, " if bot else ""
            cuerpo = _limpiar(texto) or "algo no cuadra"
            return (quien + cuerpo if quien else cuerpo[0].upper() + cuerpo[1:]) + ".", "alerta", ""
        if t == "informe" and actor == "hermes":
            dia = str(d.get("dia_operativo") or "")
            try:
                tr = self._bitacora().trades(dia)
                if tr is None or len(tr) == 0:
                    ops = "No hubo operaciones"
                else:
                    ops = (f"Hubo {_plural(len(tr), 'operación', 'operaciones')} y el día quedó "
                           f"{_dia_en_palabras(float(tr['pnl_usd'].sum()))}")
            except Exception:  # noqa: BLE001
                ops = "Lo tiene en la carpeta de informes"
            return f"Ya quedó el informe del día {dia}. {ops}.", "brief", ""
        return None

    @staticmethod
    def _aviso_de_alerta_estado(a: str) -> tuple[str, str]:
        """(texto, tema) para una alerta de output/gestor/estado.json."""
        a = str(a)
        if a.startswith("límite diario"):
            return "Se tocó el límite de pérdida diaria y los bots no abren nada más hoy.", "pausa_global"
        if a.startswith("piso de cuenta"):
            return "La cuenta tocó el piso y quedó puesto el kill switch. Se cierra todo hasta que usted decida.", "kill_switch"
        m = re.match(r"(\S+) sin latido hace (\d+)", a)
        if m:
            return f"El bot {m.group(1)} lleva {_duracion(m.group(2))} sin dar señales de vida y lo estoy relanzando.", f"latido:{m.group(1)}"
        m = re.match(r"(\S+) caído y ya relanzado (\d+) veces", a)
        if m:
            return f"El bot {m.group(1)} se cayó y ya lo relancé {m.group(2)} veces en la última hora.", f"latido:{m.group(1)}"
        t = _limpiar(a) or "algo no cuadra"
        return t[0].upper() + t[1:] + ".", ""

    def revisar_avisos(self) -> list[dict]:
        """Una pasada: entradas nuevas de la bitácora y alertas nuevas del gestor → avisos."""
        nuevos: list[tuple[str, str]] = []
        with self._lock_avisos:
            temas: set[str] = set()
            for ent in self._bitacora_nueva():
                try:
                    av = self._aviso_de(ent)
                except Exception as e:  # noqa: BLE001
                    log.warning(f"aviso ilegible (seq {ent.get('seq')}): {e}")
                    av = None
                if av:
                    nuevos.append((av[0], av[1]))
                    if av[2]:
                        temas.add(av[2])
            e = leer_estado(self.estado_gestor)
            if e is not None and _fresco(e, time.time()):
                actuales = {}
                for a in e.get("alertas") or []:
                    actuales[_clave_alerta(a)] = a
                for k, a in actuales.items():
                    if k in self._alertas_vistas:
                        continue
                    texto, tema = self._aviso_de_alerta_estado(a)
                    if tema and tema in temas:       # ya lo dijo la bitácora en esta misma pasada
                        continue
                    nuevos.append((texto, "alerta"))
                self._alertas_vistas = set(actuales)
        self._vencer_permisos()
        return [self.avisar(texto, tipo) for texto, tipo in nuevos]

    def _bucle_avisos(self) -> None:
        while not self._parar.wait(INTERVALO_AVISOS_S):
            if self._hibernando:
                continue
            try:
                self.revisar_avisos()
            except Exception as e:  # noqa: BLE001 — el hilo de avisos no se cae
                log.warning(f"avisos: {type(e).__name__}: {e}")

    # ------------------------------------------------------------------ saludo --
    def saludar(self) -> dict:
        self._escena_hasta = self.reloj() + SALUDO_S
        texto = _estilo_jarvis(resumen_saludo(leer_estado(self.estado_gestor), time.time()), "brief")
        m = self._agregar("hermes", texto, "brief", mostrar=True)
        self._decir(texto, self.hablar_eventos and self.hablar_pref)
        return m

    # ------------------------------------------------------------------- rutas --
    def atender(self, ruta: str, cuerpo: dict) -> tuple[int, dict]:
        hablar = bool(cuerpo.get("hablar", True))
        if ruta == "/api/comando":
            return 200, {"respuesta": self.comando(str(cuerpo.get("texto") or ""), hablar)}
        if ruta == "/api/escuchar":
            return 200, {"ok": True, "respuesta": self.escuchar(bool(cuerpo.get("ok", True)))}
        if ruta == "/api/silencio":
            self.silencio()
            return 200, {"ok": True}
        if ruta == "/api/nueva":
            return 200, {"respuesta": self.nueva(cuerpo.get("hablar"))}
        if ruta == "/api/permiso/solicitar":
            return 200, {"id": self.solicitar_permiso(str(cuerpo.get("herramienta") or ""), str(cuerpo.get("texto") or ""),
                                                      cuerpo.get("entrada"))}
        if ruta == "/api/permiso/consultar":
            return 200, {"estado": self.consultar_permiso(str(cuerpo.get("id") or ""))}
        if ruta == "/api/permiso/respuesta":
            return 200, {"ok": self.resolver_permiso(str(cuerpo.get("id") or ""), bool(cuerpo.get("permitir", False)))}
        nombre = ruta.removeprefix("/api/")
        if ruta.startswith("/api/") and nombre in ACCIONES_MENU:
            if self._hibernando and nombre != "hibernar":
                return 200, {"respuesta": "Estoy hibernando, señor."}
            return 200, {"respuesta": self.accion(nombre, hablar)}
        return 404, {"error": "no existe"}


# ------------------------------------------------------------------ procesos --
def _es_python(pid: int) -> bool:
    """Solo se termina un pid que hoy sea un proceso de Python (un pid viejo pudo reutilizarse)."""
    if os.name != "nt":
        return True
    try:
        r = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                           timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return any(ln.strip().strip('"').lower().startswith("python") for ln in (r.stdout or "").splitlines())


def gestor_corriendo(raiz: Path = RAIZ, es_python: Callable[[int], bool] | None = None) -> bool:
    """Estado del gestor fresco (≤ 180 s) Y su pid vivo: tras hibernar, el estado sigue fresco unos minutos
    aunque el proceso ya no exista, y "Despertar" tiene que volver a lanzarlo."""
    from ..app import gestor_vivo
    if not gestor_vivo(raiz):
        return False
    e = leer_estado(raiz / "output" / "gestor" / "estado.json") or {}
    try:
        pid = int(e.get("pid") or 0)
    except (TypeError, ValueError):
        return False
    return pid > 0 and (es_python or _es_python)(pid)


def matar_proceso(pid: int) -> bool:
    """taskkill /PID <pid> /T /F (sin ventana). True si terminó algo."""
    if not _es_python(pid):
        log.info(f"pid {pid} no es un proceso de Python vivo: no lo toco")
        return False
    try:
        r = subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        log.warning(f"taskkill {pid} falló: {e}")
        return False
    return r.returncode == 0


# ------------------------------------------------------------- producción --
def _salir_del_proceso() -> None:
    time.sleep(1.5)
    os._exit(0)


def correr(c=None, puerto: int | None = None, saludo: bool | None = None) -> int:
    """`hermes interfaz`: arma la interfaz con las piezas reales y sirve hasta hibernar (o Ctrl+C)."""
    from ..config import cfg
    c = c or cfg()
    i_cfg = dict(c.raw.get("interfaz", {}))
    v_cfg = dict(c.raw.get("voz", {}))
    o_cfg = dict(c.raw.get("orbe", {}))
    ag = c.agente
    lim = ag["limites"]
    ks, pa = Path(lim["kill_switch"]), Path(lim.get("pausa", "state/PAUSA"))
    estado_path = RAIZ / ag.get("estado", "output/agente/estado.json")
    acciones = Acciones(RAIZ, ks if ks.is_absolute() else RAIZ / ks, pa if pa.is_absolute() else RAIZ / pa,
                        str(ag.get("modo_default", "observar")), None, estado_path=estado_path,
                        subcomando=str(o_cfg.get("proceso", "gestor")))

    def _expectativas() -> dict:
        from ..bots.gestor import bots_desde_config, expectativas_backtest
        return {b.id: b.expectativa for b in bots_desde_config(c, expectativas_backtest(c))}

    itf = Interfaz(RAIZ, int(puerto or i_cfg.get("puerto", PUERTO)), acciones=acciones, cfg_voz=v_cfg, cfg_interfaz=i_cfg,
                   expectativas_fn=_expectativas, salir=_salir_del_proceso,
                   cfg_protocolo=dict(c.raw.get("protocolo", {})))         # [protocolo]; sin la sección, PROTOCOLO_DEF
    try:
        itf.abrir()
    except OSError as e:
        log.warning(f"el puerto {itf.puerto} está ocupado: ya hay una interfaz de Hermes corriendo ({e})")
        return 0
    # conversación con Claude Code (las herramientas de Hermes van por MCP; los permisos, por este servidor)
    try:
        from ..ejecucion.conversacion import Conversacion
        timeout = float(i_cfg.get("timeout_conversacion_s", 220))
        conv_cfg = {"modelo": o_cfg.get("modelo", "claude-opus-5-5"), **dict(c.raw.get("cerebro", {})),
                    "timeout_conversacion_s": timeout}
        itf.conversacion = Conversacion(acciones, lambda: leer_estado(estado_path), conv_cfg, raiz=RAIZ)
    except Exception as e:  # noqa: BLE001
        log.warning(f"conversación no disponible: {type(e).__name__}: {e}")
    if v_cfg.get("activa", True):
        try:
            from .voz_sapi import VozHermes
            voz = VozHermes(v_cfg, RAIZ, on_estado=itf._on_voz_estado)
            motor = voz.iniciar()
            itf.voz = voz
            log.info(f"voz: {motor} {getattr(voz, 'voz', '')}")
        except Exception as e:  # noqa: BLE001
            log.warning(f"voz no disponible: {type(e).__name__}: {e}")
        try:
            from ..ejecucion.voz import Escucha
            esc = Escucha(itf.comando_voz, v_cfg)
            log.info(esc.iniciar())
            itf.escucha = esc
            if itf.voz is not None and hasattr(itf.voz, "escucha"):
                itf.voz.escucha = esc               # mientras Hermes habla, el micrófono no se oye a sí mismo
        except Exception as e:  # noqa: BLE001
            log.warning(f"micrófono no disponible: {type(e).__name__}: {e}")
    try:
        from ..app import lanzar_gestor
        if not gestor_corriendo(RAIZ):
            p = lanzar_gestor(RAIZ)
            log.info(f"gestor lanzado (pid {p.pid})")
    except Exception as e:  # noqa: BLE001
        log.warning(f"no pude lanzar el gestor: {type(e).__name__}: {e}")
    itf.iniciar(avisos=True, saludo=saludo, en_hilo=False)
    try:
        itf.servir()
    finally:
        itf.detener()
    return 0
